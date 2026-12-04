# ============================================================
# app/api/v1/endpoints/platform_admin.py
#
# SUPER ADMIN ENDPOINTS — Only YOU can call these.
# Protected by require_platform_admin (is_platform_admin=True in JWT).
#
# These endpoints are your control panel over all schools.
# School admins never see these. They operate on YOUR platform tables:
#   - schools
#   - platform_subscriptions
#   - platform_users (you + your team)
#
# Endpoints:
#   POST /platform/auth/login           Platform admin login
#   GET  /platform/dashboard            KPI summary
#   GET  /platform/schools              All schools + status
#   GET  /platform/schools/{id}         One school detail
#   POST /platform/schools/{id}/activate
#   POST /platform/schools/{id}/suspend
#   GET  /platform/subscriptions        All subscription invoices
#   POST /platform/subscriptions/{id}/mark-paid
#   GET  /platform/revenue              Monthly revenue chart data
# ============================================================

from datetime import datetime, timezone, date, timedelta
from decimal import Decimal
from uuid import UUID
from typing import Optional
from app.schemas.common import APIResponse
import logging
import httpx
import secrets, string

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, EmailStr, StrictBool
from jose import JWTError, jwt
from supabase import create_client
from supabase.lib.client_options import SyncClientOptions

from app.core.config import settings
from app.core.database import supabase_admin, make_query_client
from app.core.security import require_platform_admin, get_current_user, CurrentUser, create_access_token, create_refresh_token, TokenData
from app.services.referral_service import generate_referral_code, record_referral, mark_onboarding_paid, mark_first_subscription_paid
from app.services.notification_service import _termii_api_url
from app.services.activity_service import log_activity
from app.api.v1.endpoints.bank_account import (
    FALLBACK_BANKS,
    _configured_paystack_key,
    _try_resolve_account,
)
from app.services.school_mode_service import online_payments_enabled
from app.services.demo_school_service import reset_demo_school as reset_demo_school_service
from app.utils.seed_demo_school import seed_demo_school as seed_demo_school_util, reset_demo_school_to_seed

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/platform", tags=["Platform Admin"])


async def require_platform_school_reader(
    current_user: CurrentUser = Depends(get_current_user),
) -> CurrentUser:
    """Allow platform admins and support to read school information only."""
    if current_user.role == "platform_admin" and current_user.is_platform_admin:
        return current_user
    if current_user.role == "platform_support" and not current_user.is_platform_admin:
        return current_user
    raise HTTPException(status_code=403, detail="Platform school access required.")


def _without_school_secrets(row: dict) -> dict:
    secret_names = {
        "api_key", "secret", "secret_key", "access_token", "refresh_token", "token", "password",
    }
    secret_suffixes = (
        "_api_key", "_secret", "_secret_key", "_access_token", "_refresh_token", "_token",
        "_password", "_password_hash",
    )
    return {
        key: value
        for key, value in row.items()
        if key.lower() not in secret_names and not key.lower().endswith(secret_suffixes)
    }


# ── Platform admin login ──────────────────────────────────────
# Separate from school login. Uses platform_users table.

class PlatformLoginRequest(BaseModel):
    email: str
    password: str   # plaintext — hashed in DB via Supabase Auth


class PlatformLoginResponse(BaseModel):
    access_token: str
    refresh_token: str
    admin_name: str
    admin_email: str
    admin_role: str


class PlatformRefreshRequest(BaseModel):
    refresh_token: str
    
class OnboardSchoolRequest(BaseModel):
    # School info
    name: str
    subdomain: str
    email: EmailStr
    phone: Optional[str] = None
    address: Optional[str] = None
    state: Optional[str] = None
    minimum_billing_floor: int = 100

    # First admin account
    admin_name: str
    admin_email: EmailStr
    admin_password: str

    # Subscription
    start_trial: bool = True          # True = 30-day trial, False = active immediately
    referred_by_subdomain: Optional[str] = None   # for referral tracking
    referral_code: Optional[str] = None           # referral code entered during onboarding

    # Optional: save bank details (subaccount only if online payments are on)
    bank_code: Optional[str] = None
    account_number: Optional[str] = None
    bank_name: Optional[str] = None
    account_name: Optional[str] = None

    # Optional: Termii credentials for SMS
    termii_api_key: Optional[str] = None
    termii_sender_id: Optional[str] = None


class OnboardSchoolResponse(BaseModel):
    school_id: str
    school_name: str
    subdomain: str
    admin_user_id: str
    subscription_status: str
    trial_ends_at: Optional[str] = None
    message: str




def _normalize_platform_role(raw_role: Optional[str]) -> str:
    role = (raw_role or "").strip().lower()
    if role == "platform_admin":
        return "platform_admin"
    if role == "platform_support":
        return "platform_support"
    raise HTTPException(status_code=403, detail="Invalid platform role configuration.")


@router.get("/banks", response_model=APIResponse[list[dict]])
async def list_banks(
    admin: CurrentUser = Depends(require_platform_admin),
):
    """Return Paystack bank list for onboarding dropdowns."""
    secret_key, _ = _configured_paystack_key()
    if not secret_key:
        return APIResponse(data=FALLBACK_BANKS)

    try:
        banks = await _fetch_banks()
        simplified = [
            {"name": b.get("name"), "code": str(b.get("code"))}
            for b in banks
            if b.get("name") and b.get("code") and b.get("active", True)
        ]
        simplified.sort(key=lambda b: b["name"].lower())
        return APIResponse(data=simplified or FALLBACK_BANKS)
    except Exception:
        return APIResponse(data=FALLBACK_BANKS)


@router.get("/banks/resolve", response_model=APIResponse[dict])
async def resolve_bank_account(
    account_number: str,
    bank_code: str,
    admin: CurrentUser = Depends(require_platform_admin),
):
    account_number = "".join([c for c in (account_number or "") if c.isdigit()])
    if len(account_number) != 10:
        raise HTTPException(status_code=422, detail="Account number must be 10 digits.")
    if not bank_code:
        raise HTTPException(status_code=422, detail="Bank code is required.")
    resolved, reason = await _try_resolve_account(bank_code, account_number)
    if not resolved:
        raise HTTPException(
            status_code=503,
            detail=reason or "Bank verification is temporarily unavailable. Please try again.",
        )
    return APIResponse(data={"account_name": resolved["account_name"]})


async def _resolve_account(bank_code: str, account_number: str) -> dict:
    secret_key, _ = _configured_paystack_key()
    if not secret_key:
        raise HTTPException(
            status_code=503,
            detail="No Paystack secret key is configured for bank verification.",
        )
    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.get(
            f"{settings.PAYSTACK_BASE_URL}/bank/resolve",
            headers={"Authorization": f"Bearer {secret_key}"},
            params={"account_number": account_number, "bank_code": bank_code},
        )
    if resp.status_code in (400, 404, 422):
        raise HTTPException(
            status_code=422,
            detail="Could not verify this account. Check the account number and bank, then try again.",
        )
    if resp.status_code != 200:
        raise HTTPException(
            status_code=502,
            detail="Bank verification service is temporarily unavailable. Please try again shortly.",
        )
    data = resp.json().get("data", {})
    if not data.get("account_name"):
        raise HTTPException(
            status_code=422,
            detail="Account not found. Please check the account number and bank.",
        )
    return data


async def _get_bank_name(bank_code: str) -> str:
    try:
        banks = await _fetch_banks()
        for bank in banks:
            if str(bank.get("code", "")) == str(bank_code):
                return bank["name"]
    except Exception:
        pass
    return bank_code


async def _fetch_banks() -> list[dict]:
    secret_key, _ = _configured_paystack_key()
    if not secret_key:
        raise HTTPException(
            status_code=503,
            detail="No Paystack secret key is configured.",
        )
    async with httpx.AsyncClient(timeout=10.0) as client:
        resp = await client.get(
            f"{settings.PAYSTACK_BASE_URL}/bank",
            headers={"Authorization": f"Bearer {secret_key}"},
            params={"country": "nigeria", "perPage": 200},
        )
    if resp.status_code != 200:
        raise HTTPException(
            status_code=502,
            detail="Bank list is temporarily unavailable. Please try again shortly.",
        )
    return resp.json().get("data", [])


async def _create_paystack_subaccount(
    *,
    business_name: str,
    bank_code: str,
    account_number: str,
    school_id: str,
) -> dict:
    secret_key, _ = _configured_paystack_key()
    if not secret_key:
        raise HTTPException(
            status_code=503,
            detail="No Paystack secret key is configured.",
        )
    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.post(
            f"{settings.PAYSTACK_BASE_URL}/subaccount",
            headers={"Authorization": f"Bearer {secret_key}"},
            json={
                "business_name":      business_name,
                "settlement_bank":    bank_code,
                "account_number":     account_number,
                "percentage_charge":  0,
                "description":        f"SchoolPay school account — {school_id}",
                "metadata": {
                    "school_id": school_id,
                    "platform":  "schoolpay",
                },
            },
        )
    if resp.status_code not in (200, 201):
        raise HTTPException(
            status_code=502,
            detail="Could not register school with payment provider. Please try again.",
        )
    return resp.json().get("data", {})


@router.post("/auth/login", response_model=PlatformLoginResponse)
async def platform_login(body: PlatformLoginRequest):
    """
    Platform admin login. Completely separate from school staff login.

    Uses Supabase Auth to verify password, then issues a JWT with
    is_platform_admin=True. This flag is what unlocks all /platform/* routes.

    Setup: Create your platform admin account in Supabase Auth, then
    insert a matching row in platform_users with the same email.
    """
    # Verify with Supabase Auth
    try:
        auth_client = create_client(
            settings.SUPABASE_URL,
            settings.SUPABASE_ANON_KEY,
            options=SyncClientOptions(schema=settings.DB_SCHEMA),
        )
        auth_res = auth_client.auth.sign_in_with_password({
            "email": body.email,
            "password": body.password,
        })
        if not auth_res.user:
            raise HTTPException(status_code=401, detail="Invalid email or password")
    except Exception:
        raise HTTPException(status_code=401, detail="Invalid email or password")

    # Verify this user is in platform_users (not just any Supabase user)
    admin = (
        make_query_client().table("platform_users")
        .select("id, full_name, email, role, is_active")
        .eq("email", body.email)
        .eq("is_active", True)
        .limit(1)
        .execute()
    )
    if not admin.data:
        raise HTTPException(
            status_code=403,
            detail="This account does not have platform admin access."
        )

    a = admin.data[0]

    admin_role = _normalize_platform_role(a.get("role"))

    # Issue JWT with is_platform_admin=True
    # school_id is set to a placeholder UUID since platform admins
    # don't belong to a school
    token = create_access_token(TokenData(
        user_id=str(a["id"]),
        school_id="00000000-0000-0000-0000-000000000000",
        role=admin_role,
        email=a["email"],
        full_name=a["full_name"],
        is_platform_admin=(admin_role == "platform_admin"),
    ))
    refresh_token = create_refresh_token(
        user_id=str(a["id"]),
        school_id="00000000-0000-0000-0000-000000000000",
    )

    return PlatformLoginResponse(
        access_token=token,
        refresh_token=refresh_token,
        admin_name=a["full_name"],
        admin_email=a["email"],
        admin_role=admin_role,
    )


@router.post("/auth/refresh", response_model=PlatformLoginResponse)
async def platform_refresh(body: PlatformRefreshRequest):
    """
    PRIORITY-0: Platform refresh endpoint for silent token renewal in super-admin UI.
    """
    try:
        payload = jwt.decode(
            body.refresh_token,
            settings.JWT_SECRET_KEY,
            algorithms=[settings.JWT_ALGORITHM],
        )
        if payload.get("type") != "refresh":
            raise HTTPException(status_code=401, detail="Invalid or expired refresh token")
        user_id = str(payload.get("user_id") or "")
        if not user_id:
            raise HTTPException(status_code=401, detail="Invalid or expired refresh token")
    except (JWTError, HTTPException):
        raise HTTPException(status_code=401, detail="Invalid or expired refresh token")

    admin = (
        make_query_client().table("platform_users")
        .select("id, full_name, email, role, is_active")
        .eq("id", user_id)
        .eq("is_active", True)
        .limit(1)
        .execute()
    )
    if not admin.data:
        raise HTTPException(status_code=401, detail="Platform user not found")

    a = admin.data[0]
    admin_role = _normalize_platform_role(a.get("role"))
    token = create_access_token(TokenData(
        user_id=str(a["id"]),
        school_id="00000000-0000-0000-0000-000000000000",
        role=admin_role,
        email=a["email"],
        full_name=a["full_name"],
        is_platform_admin=(admin_role == "platform_admin"),
    ))
    refresh_token = create_refresh_token(
        user_id=str(a["id"]),
        school_id="00000000-0000-0000-0000-000000000000",
    )
    return PlatformLoginResponse(
        access_token=token,
        refresh_token=refresh_token,
        admin_name=a["full_name"],
        admin_email=a["email"],
        admin_role=admin_role,
    )


@router.get("/sms/balance")
async def get_platform_sms_balance(
    admin: CurrentUser = Depends(require_platform_admin),
):
    """
    Returns platform Termii wallet balance (uses platform API key).
    """
    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            resp = await client.get(
                _termii_api_url("/get-balance"),
                params={"api_key": settings.TERMII_API_KEY},
            )
            data = resp.json()
            balance = float(data.get("balance", 0))
            return {"success": True, "data": {"balance": balance, "currency": "NGN"}}
    except Exception:
        return {"success": False, "data": None, "message": "Could not reach Termii"}


@router.get("/settings")
async def get_platform_settings(
    admin: CurrentUser = Depends(require_platform_admin),
):
    row = (
        supabase_admin.table("platform_settings")
        .select("*")
        .eq("id", 1)
        .maybe_single()
        .execute()
    )
    if row.data:
        return {"success": True, "data": row.data}
    created = supabase_admin.table("platform_settings").insert({"id": 1}).execute()
    return {"success": True, "data": (created.data or [{}])[0]}


class UpdatePlatformSettingsRequest(BaseModel):
    onboarding_fee_small: Optional[float] = None
    onboarding_fee_medium: Optional[float] = None
    onboarding_fee_large: Optional[float] = None
    sms_unit_price: Optional[float] = None
    bank_name: Optional[str] = None
    bank_account_name: Optional[str] = None
    bank_account_number: Optional[str] = None
    paystack_payment_link: Optional[str] = None


@router.patch("/settings")
async def update_platform_settings(
    body: UpdatePlatformSettingsRequest,
    admin: CurrentUser = Depends(require_platform_admin),
):
    updates = {k: v for k, v in body.model_dump().items() if v is not None}
    if not updates:
        raise HTTPException(status_code=400, detail="No fields to update.")
    updates["updated_at"] = datetime.now(timezone.utc).isoformat()
    res = (
        supabase_admin.table("platform_settings")
        .update(updates)
        .eq("id", 1)
        .execute()
    )
    if not res.data:
        # if settings row doesn't exist, create it
        res = supabase_admin.table("platform_settings").insert({"id": 1, **updates}).execute()
    return {"success": True, "data": res.data[0] if res.data else updates}


# ── Dashboard KPIs ────────────────────────────────────────────

@router.get("/dashboard")
async def platform_dashboard(
    admin: CurrentUser = Depends(require_platform_admin)
):
    """
    Your top-level numbers. Loaded on the super admin home page.
    - Total schools (by subscription status)
    - Total active students across all schools
    - Revenue this term vs last term
    - Overdue subscriptions count
    """
    # School counts by status
    schools_res = supabase_admin.table("schools").select("id, subscription_status, is_active").execute()
    schools = schools_res.data or []

    total_schools    = len(schools)
    active_schools   = sum(1 for s in schools if s["subscription_status"] == "active")
    trial_schools    = sum(1 for s in schools if s["subscription_status"] == "trial")
    suspended_schools = sum(1 for s in schools if s["subscription_status"] == "suspended")

    # Subscription revenue
    subs_res = supabase_admin.table("platform_subscriptions").select(
        "amount_due, status, created_at, paid_at"
    ).execute()
    subs = subs_res.data or []

    total_billed   = sum(Decimal(str(s["amount_due"])) for s in subs)
    total_collected = sum(Decimal(str(s["amount_due"])) for s in subs if s["status"] == "paid")
    pending_amount  = sum(Decimal(str(s["amount_due"])) for s in subs if s["status"] == "pending")
    overdue_count   = sum(1 for s in subs if s["status"] == "overdue")

    # Active students across all schools
    enrollments_res = supabase_admin.table("student_enrollments").select("id", count="exact").eq("is_active", True).execute()
    total_students = enrollments_res.count or 0

    return {
        "schools": {
            "total":     total_schools,
            "active":    active_schools,
            "trial":     trial_schools,
            "suspended": suspended_schools,
        },
        "revenue": {
            "total_billed":    float(total_billed),
            "total_collected": float(total_collected),
            "pending":         float(pending_amount),
            "overdue_count":   overdue_count,
            "collection_rate": round(float(total_collected / total_billed * 100) if total_billed else 0, 1),
        },
        "students": {
            "total_active": total_students,
        },
    }


# ── All schools ───────────────────────────────────────────────

@router.get("/schools")
async def list_schools(
    status_filter: Optional[str] = None,
    search: Optional[str] = None,
    admin: CurrentUser = Depends(require_platform_school_reader),
):
    """
    All schools on the platform with their subscription status.
    Filterable by status (trial, active, suspended, cancelled).
    """
    query = supabase_admin.table("schools").select(
        "id, name, subdomain, email, phone, subscription_status, "
        "is_active, trial_ends_at, referred_by, referral_discount, online_payments_enabled, "
        "created_at, mode, demo_last_reset_at, demo_expires_at"
    ).order("created_at", desc=True)

    if status_filter:
        query = query.eq("subscription_status", status_filter)

    res = query.execute()
    schools = res.data or []

    if search:
        s = search.lower()
        schools = [sc for sc in schools if s in sc.get("name", "").lower() or s in sc.get("subdomain", "").lower()]

    # Enrich each school with latest subscription and student count
    enriched = []
    for sc in schools:
        # Latest subscription
        sub_res = (
            supabase_admin.table("platform_subscriptions")
            .select("term_label, amount_due, status, due_date, grace_period_ends")
            .eq("school_id", sc["id"])
            .order("created_at", desc=True)
            .limit(1)
            .execute()
        )
        latest_sub = sub_res.data[0] if sub_res.data else None

        # Student count
        enroll_res = (
            supabase_admin.table("student_enrollments")
            .select("id", count="exact")
            .eq("school_id", sc["id"])
            .eq("is_active", True)
            .execute()
        )
        student_count = enroll_res.count or 0

        school_summary = {**sc}
        if admin.role == "platform_support" and latest_sub:
            latest_sub = {
                key: latest_sub.get(key)
                for key in ("term_label", "status", "due_date")
            }
        enriched.append({
            **school_summary,
            "latest_subscription": latest_sub,
            "active_students": student_count,
        })

    return {"data": enriched, "total": len(enriched)}


# ── Single school detail ──────────────────────────────────────

@router.get("/schools/{school_id}")
async def get_school_detail(
    school_id: str,
    admin: CurrentUser = Depends(require_platform_school_reader),
):
    """Full detail view for one school — all subscriptions, staff count, payment totals."""
    school = (
        supabase_admin.table("schools")
        .select("*")
        .eq("id", school_id)
        .limit(1)
        .execute()
    )
    if not school.data:
        raise HTTPException(status_code=404, detail="School not found")

    # All subscription history
    subs = (
        supabase_admin.table("platform_subscriptions")
        .select("*")
        .eq("school_id", school_id)
        .order("created_at", desc=True)
        .execute()
    )

    # Staff count
    staff = (
        supabase_admin.table("users")
        .select("id", count="exact")
        .eq("school_id", school_id)
        .eq("is_active", True)
        .execute()
    )

    # Total payments (all time)
    payments = (
        supabase_admin.table("payments")
        .select("amount")
        .eq("school_id", school_id)
        .eq("status", "success")
        .eq("is_voided", False)
        .execute()
    )
    total_payments = sum(Decimal(str(p["amount"])) for p in (payments.data or []))

    # Bank / subaccount status
    bank_account = (
        supabase_admin.table("school_bank_accounts")
        .select("id, bank_name, bank_code, account_number, account_name, paystack_subaccount_code, is_verified, verification_status, verification_source, verification_key_mode, verification_reason, created_at, updated_at")
        .eq("school_id", school_id)
        .limit(1)
        .execute()
    )
    bank_row = bank_account.data[0] if bank_account.data else None

    school_data = _without_school_secrets(school.data[0])
    _, current_key_mode = _configured_paystack_key()
    school_data["key_mode"] = current_key_mode
    school_data["effective_online_payments_enabled"] = online_payments_enabled(school_id)

    response = {
        "school": school_data,
        "subscriptions": subs.data or [],
        "staff_count": staff.count or 0,
        "total_payments_processed": float(total_payments),
        "bank_account": bank_row,
        "paystack_enabled": bool(settings.PAYSTACK_ENABLED),
    }
    if admin.role == "platform_support":
        school_fields = {
            "id", "name", "subdomain", "email", "phone", "address", "state",
            "subscription_status", "is_active", "trial_ends_at", "created_at",
            "mode", "demo_last_reset_at", "demo_expires_at",
            "online_payments_enabled", "key_mode", "effective_online_payments_enabled",
        }
        bank_fields = {
            "bank_name", "account_name", "is_verified", "verification_status",
            "verification_source", "verification_key_mode", "verification_reason",
            "created_at", "updated_at",
        }
        response.update({
            "school": {key: value for key, value in school_data.items() if key in school_fields},
            "subscriptions": [],
            "staff_count": None,
            "total_payments_processed": None,
            "bank_account": (
                {key: value for key, value in bank_row.items() if key in bank_fields}
                if bank_row else None
            ),
            "read_only": True,
        })
    return response


class OnlinePaymentsUpdateRequest(BaseModel):
    enabled: StrictBool


@router.post("/schools/{school_id}/online-payments")
async def update_school_online_payments(
    school_id: str,
    body: OnlinePaymentsUpdateRequest,
    admin: CurrentUser = Depends(require_platform_admin),
):
    """Platform-admin-only, audited change to a school's Paystack flag."""
    current = (
        supabase_admin.table("schools")
        .select("id, online_payments_enabled")
        .eq("id", school_id)
        .limit(1)
        .execute()
    )
    if not current.data:
        raise HTTPException(status_code=404, detail="School not found")

    previous = bool(current.data[0].get("online_payments_enabled"))
    now = datetime.now(timezone.utc).isoformat()
    result = (
        supabase_admin.table("schools")
        .update({"online_payments_enabled": body.enabled, "updated_at": now})
        .eq("id", school_id)
        .execute()
    )
    if not result.data:
        raise HTTPException(status_code=404, detail="School not found")

    await log_activity(
        school_id=school_id,
        user_id=str(admin.user_id),
        action="school.online_payments_toggled",
        entity_type="school",
        entity_id=school_id,
        metadata={
            "actor_id": str(admin.user_id),
            "actor_email": admin.email,
            "actor_name": admin.full_name,
            "old": previous,
            "new": body.enabled,
            "changed_at": now,
        },
    )
    return {
        "data": {"online_payments_enabled": body.enabled},
        "message": "Online payments updated.",
    }


# ── Manually verify a school bank account ─────────────────────

class VerifyBankAccountRequest(BaseModel):
    account_name: Optional[str] = None
    note: Optional[str] = None


@router.post("/schools/{school_id}/bank-account/verify")
async def verify_school_bank_account(
    school_id: str,
    body: VerifyBankAccountRequest = VerifyBankAccountRequest(),
    admin: CurrentUser = Depends(require_platform_admin),
):
    """
    Explicit platform-admin action: mark a school's saved bank account as
    verified without a Paystack /bank/resolve call. This is the only way
    verification can be set without Paystack. The action is written to
    activity_logs with the actor and timestamp.
    """
    bank = (
        supabase_admin.table("school_bank_accounts")
        .select("id, bank_name, account_name, verification_status")
        .eq("school_id", school_id)
        .limit(1)
        .execute()
    )
    if not bank.data:
        raise HTTPException(status_code=404, detail="No bank account saved for this school.")

    bank_row = bank.data[0]
    now = datetime.now(timezone.utc)
    updates = {
        "is_verified":           True,
        "verification_status":   "verified",
        "verification_source":   "manual",
        "verification_key_mode": None,
        "verification_reason":   None,
        "updated_at":            now.isoformat(),
    }
    if body.account_name and body.account_name.strip():
        updates["account_name"] = body.account_name.strip()

    result = (
        supabase_admin.table("school_bank_accounts")
        .update(updates)
        .eq("id", bank_row["id"])
        .eq("school_id", school_id)
        .execute()
    )
    if not result.data:
        raise HTTPException(status_code=404, detail="Bank account not found.")

    await log_activity(
        school_id=school_id,
        action="school.bank_account_manually_verified",
        entity_type="school_bank_account",
        entity_id=bank_row["id"],
        metadata={
            "actor_id":            str(admin.user_id),
            "actor_email":         admin.email,
            "actor_name":          admin.full_name,
            "verified_at":         now.isoformat(),
            "verification_source": "manual",
            "note":                body.note,
            "account_name":        result.data[0].get("account_name"),
        },
    )

    return {
        "data": result.data[0],
        "message": "Bank account marked as manually verified.",
    }


# ── Activate school ───────────────────────────────────────────

@router.post("/schools/{school_id}/activate")
async def activate_school(
    school_id: str,
    admin: CurrentUser = Depends(require_platform_admin),
):
    """
    Activate a suspended or trial school.
    Sets subscription_status → active, is_active → true.
    """
    result = (
        supabase_admin.table("schools")
        .update({
            "subscription_status": "active",
            "is_active": True,
            "updated_at": datetime.now(timezone.utc).isoformat(),
        })
        .eq("id", school_id)
        .execute()
    )
    if not result.data:
        raise HTTPException(status_code=404, detail="School not found")

    return {"success": True, "message": "School activated successfully"}


# ── Suspend school ────────────────────────────────────────────

class SuspendRequest(BaseModel):
    reason: Optional[str] = None


@router.post("/schools/{school_id}/suspend")
async def suspend_school(
    school_id: str,
    body: SuspendRequest = SuspendRequest(),
    admin: CurrentUser = Depends(require_platform_admin),
):
    """
    Suspend a school for non-payment or policy violation.
    Sets subscription_status → suspended.
    School can still log in but cannot generate invoices or record payments.
    The subscription middleware in FastAPI blocks those endpoints automatically.
    """
    result = (
        supabase_admin.table("schools")
        .update({
            "subscription_status": "suspended",
            "updated_at": datetime.now(timezone.utc).isoformat(),
        })
        .eq("id", school_id)
        .execute()
    )
    if not result.data:
        raise HTTPException(status_code=404, detail="School not found")

    return {"success": True, "message": "School suspended"}


# ── All subscriptions ─────────────────────────────────────────

@router.get("/subscriptions")
async def list_subscriptions(
    status_filter: Optional[str] = None,
    admin: CurrentUser = Depends(require_platform_admin),
):
    """
    All platform subscription invoices — what schools owe you.
    Filterable by status: pending, paid, overdue, waived, suspended.
    """
    query = (
        supabase_admin.table("platform_subscriptions")
        .select("*, schools(name, subdomain, email, phone)")
        .order("created_at", desc=True)
    )
    if status_filter:
        query = query.eq("status", status_filter)

    res = query.execute()
    return {"data": res.data or []}


# ── Mark subscription paid ────────────────────────────────────

class MarkPaidRequest(BaseModel):
    payment_reference: Optional[str] = None
    notes: Optional[str] = None


@router.post("/subscriptions/{sub_id}/mark-paid")
async def mark_subscription_paid(
    sub_id: str,
    body: MarkPaidRequest = MarkPaidRequest(),
    admin: CurrentUser = Depends(require_platform_admin),
):
    """
    Mark a school's subscription invoice as paid.
    Also re-activates the school if it was suspended for non-payment.
    """
    # Get the subscription to find the school
    sub = (
        supabase_admin.table("platform_subscriptions")
        .select("school_id, status, includes_onboarding_fee")
        .eq("id", sub_id)
        .limit(1)
        .execute()
    )
    if not sub.data:
        raise HTTPException(status_code=404, detail="Subscription not found")

    # Mark paid
    supabase_admin.table("platform_subscriptions").update({
        "status": "paid",
        "paid_at": datetime.now(timezone.utc).isoformat(),
        "payment_reference": body.payment_reference,
        "notes": body.notes,
    }).eq("id", sub_id).execute()

    # If onboarding fee was included, mark it as paid on the school
    if sub.data[0].get("includes_onboarding_fee"):
        supabase_admin.table("schools").update({
            "onboarding_fee_paid": True,
        }).eq("id", sub.data[0]["school_id"]).execute()
        mark_onboarding_paid(sub.data[0]["school_id"])

    # Gate 2: first subscription paid
    mark_first_subscription_paid(sub.data[0]["school_id"], sub_id)

    # Re-activate the school if it was suspended due to this subscription
    school = supabase_admin.table("schools").select("subscription_status").eq("id", sub.data[0]["school_id"]).limit(1).execute()
    if school.data and school.data[0]["subscription_status"] == "suspended":
        supabase_admin.table("schools").update({
            "subscription_status": "active",
            "is_active": True,
        }).eq("id", sub.data[0]["school_id"]).execute()
    return {"success": True, "message": "Subscription marked as paid. School re-activated if suspended."}


@router.post("/schools", response_model=OnboardSchoolResponse, status_code=201)
async def onboard_school(
    body: OnboardSchoolRequest,
    admin: CurrentUser = Depends(require_platform_admin),
):
    """
    Onboard a new school in one transaction:
    1. Create school record
    2. Create Supabase Auth user for school admin
    3. Create school users table record
    4. Create initial platform_subscription record

    Only platform_admin can do this (not platform_support).
    """
    # ── 1. Check subdomain is unique ─────────────────────────
    existing = (
        supabase_admin.table("schools")
        .select("id")
        .eq("subdomain", body.subdomain.lower().strip())
        .limit(1)
        .execute()
    )
    if existing.data:
        raise HTTPException(
            status_code=400,
            detail=f"Subdomain '{body.subdomain}' is already taken."
        )

    # ── 2. Check admin email not already registered ──────────
    existing_email = (
        supabase_admin.table("schools")
        .select("id")
        .eq("email", body.email.lower().strip())
        .limit(1)
        .execute()
    )
    if existing_email.data:
        raise HTTPException(
            status_code=400,
            detail=f"A school with email '{body.email}' already exists."
        )

    # ── 3. Resolve referral (legacy subdomain field) ─────────
    referred_by_id = None
    referral_discount = 0
    if body.referred_by_subdomain and not body.referral_code:
        ref_school = (
            supabase_admin.table("schools")
            .select("id, referral_discount")
            .eq("subdomain", body.referred_by_subdomain.lower().strip())
            .limit(1)
            .execute()
        )
        if ref_school.data:
            referred_by_id = ref_school.data[0]["id"]
            referral_discount = ref_school.data[0].get("referral_discount") or 0

    # ── 4. Create school record ──────────────────────────────
    now = datetime.now(timezone.utc)
    trial_ends_at = None
    subscription_status = "active"

    if body.start_trial:
        subscription_status = "trial"
        trial_ends_at = (now + timedelta(days=30)).isoformat()

    school_row = supabase_admin.table("schools").insert({
        "name":                   body.name.strip(),
        "subdomain":              body.subdomain.lower().strip(),
        "email":                  body.email.lower().strip(),
        "phone":                  body.phone,
        "address":                body.address,
        "state":                  body.state,
        "termii_api_key":         body.termii_api_key,
        "termii_sender_id":       body.termii_sender_id,
        "subscription_status":    subscription_status,
        "is_active":              True,
        "trial_ends_at":          trial_ends_at,
        "referred_by":            referred_by_id,
        "referral_discount":      referral_discount,
        "minimum_billing_floor":  body.minimum_billing_floor,
    }).execute()

    if not school_row.data:
        raise HTTPException(status_code=500, detail="Failed to create school record.")

    school = school_row.data[0]
    school_id = school["id"]

    # ── 4a. Generate referral code for this school ───────────
    try:
        generate_referral_code(school["name"], school_id)
    except Exception:
        pass

    # ── 4b. Record referral if code provided ─────────────────
    if body.referral_code:
        record_referral(school_id, body.referral_code)

    # ── 4b. Optional: Save bank details / create Paystack subaccount ──
    # Resolve runs whenever a Paystack key exists, independent of online
    # payment switches. Subaccount creation is separate and only happens
    # when online payments are enabled for the new school. If Paystack is
    # unreachable, keep the account as unverified instead of failing the
    # whole onboarding.
    if body.bank_code and body.account_number:
        try:
            secret_key, key_mode = _configured_paystack_key()
            resolved = None
            verification_reason = None
            if secret_key:
                resolved, verification_reason = await _try_resolve_account(
                    body.bank_code, body.account_number,
                )
            else:
                verification_reason = (
                    "No Paystack secret key is configured; bank details were "
                    "saved without verification."
                )

            verified = bool(resolved)
            subaccount = {}
            if resolved:
                account_name = resolved["account_name"]
                bank_name = await _get_bank_name(body.bank_code)
                if not bank_name or bank_name == body.bank_code:
                    bank_name = body.bank_name or body.bank_code
                if online_payments_enabled(
                    school_id, bank_account_is_verified=verified,
                ):
                    try:
                        subaccount = await _create_paystack_subaccount(
                            business_name=school["name"],
                            bank_code=body.bank_code,
                            account_number=body.account_number,
                            school_id=school_id,
                        )
                    except Exception as exc:
                        logger.warning(
                            "Paystack onboarding subaccount creation failed school=%s err=%s",
                            school_id, type(exc).__name__,
                        )
                        subaccount = {}
            else:
                account_name = (body.account_name or "").strip() or "Pending verification"
                bank_name = body.bank_name or body.bank_code

            supabase_admin.table("school_bank_accounts").insert({
                "school_id":                school_id,
                "bank_name":                bank_name,
                "bank_code":                body.bank_code,
                "account_number":           body.account_number,
                "account_name":             account_name,
                "paystack_subaccount_code": subaccount.get("subaccount_code") if verified else None,
                "paystack_subaccount_id":   subaccount.get("id") if verified else None,
                "is_verified":              verified,
                "verification_status":      "verified" if verified else "unverified",
                "verification_source":      "paystack_resolve" if verified else None,
                "verification_key_mode":    key_mode if verified else None,
                "verification_reason":      None if verified else verification_reason,
            }).execute()
        except HTTPException:
            supabase_admin.table("schools").delete().eq("id", school_id).execute()
            raise
        except Exception as exc:
            supabase_admin.table("schools").delete().eq("id", school_id).execute()
            raise exc

    # ── 5. Create Supabase Auth user for school admin ────────
    try:
        auth_response = supabase_admin.auth.admin.create_user({
            "email":            body.admin_email.lower().strip(),
            "password":         body.admin_password,
            "email_confirm":    True,   # skip email confirmation
            "user_metadata": {
                "full_name":    body.admin_name.strip(),
                "school_id":    school_id,
                "role":         "school_admin",
            }
        })
        auth_user = auth_response.user
        if not auth_user:
            raise Exception("Auth user creation returned no user")
    except Exception as exc:
        # Rollback school if auth fails
        supabase_admin.table("schools").delete().eq("id", school_id).execute()
        raise HTTPException(
            status_code=400,
            detail=f"Could not create admin account: {str(exc)}"
        )

    # ── 6. Create school users table record ─────────────────
    try:
        user_row = supabase_admin.table("users").insert({
            "school_id":  school_id,
            "auth_id":    str(auth_user.id),
            "full_name":  body.admin_name.strip(),
            "email":      body.admin_email.lower().strip(),
            "role":       "school_admin",
            "is_active":  True,
            "created_by": None,
        }).execute()

        if not user_row.data:
            raise Exception("User row insert returned no data")

        admin_user_id = user_row.data[0]["id"]

    except Exception as exc:
        # Rollback auth user and school
        try:
            supabase_admin.auth.admin.delete_user(str(auth_user.id))
        except Exception:
            pass
        supabase_admin.table("schools").delete().eq("id", school_id).execute()
        raise HTTPException(
            status_code=500,
            detail=f"Could not create admin user record: {str(exc)}"
        )

    # ── 7. Log the action ────────────────────────────────────
    try:
        supabase_admin.table("activity_logs").insert({
            "school_id":   school_id,
            "action":      "school.onboarded",
            "entity_type": "school",
            "entity_id":   school_id,
            "metadata": {
                "onboarded_by":    str(admin.user_id),
                "admin_email":     body.admin_email,
                "subscription":    subscription_status,
                "trial_ends_at":   trial_ends_at,
            }
        }).execute()
    except Exception:
        pass  # logging failure should never block onboarding

    return OnboardSchoolResponse(
        school_id=school_id,
        school_name=school["name"],
        subdomain=school["subdomain"],
        admin_user_id=admin_user_id,
        subscription_status=subscription_status,
        trial_ends_at=trial_ends_at,
        message=(
            f"School '{school['name']}' onboarded successfully. "
            f"Admin account created for {body.admin_email}. "
            + (f"Trial ends {trial_ends_at[:10]}." if trial_ends_at else "Subscription active.")
        ),
    )


# ── Also add this EDIT endpoint for updating school details ──
class UpdateSchoolRequest(BaseModel):
    name: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None
    address: Optional[str] = None
    state: Optional[str] = None
    minimum_billing_floor: Optional[int] = None


@router.patch("/schools/{school_id}")
async def update_school(
    school_id: str,
    body: UpdateSchoolRequest,
    admin: CurrentUser = Depends(require_platform_admin),
):
    """Update school details. Platform admin only."""
    updates = {k: v for k, v in body.model_dump().items() if v is not None}
    if not updates:
        raise HTTPException(status_code=400, detail="No fields to update.")

    now = datetime.now(timezone.utc)
    updates["updated_at"] = now.isoformat()

    result = (
        supabase_admin.table("schools")
        .update(updates)
        .eq("id", school_id)
        .execute()
    )
    if not result.data:
        raise HTTPException(status_code=404, detail="School not found.")

    return {"data": _without_school_secrets(result.data[0]), "message": "School updated."}

# ── Revenue chart data ────────────────────────────────────────

@router.get("/revenue")
async def revenue_chart(
    months: int = 12,
    admin: CurrentUser = Depends(require_platform_admin),
):
    """
    Monthly revenue data for the chart on the dashboard.
    Returns the last N months of subscription collections.
    """
    res = (
        supabase_admin.table("platform_subscriptions")
        .select("amount_due, status, paid_at, created_at")
        .order("created_at", desc=False)
        .execute()
    )
    subs = res.data or []

    # Group by month
    monthly: dict[str, dict] = {}
    for s in subs:
        # Use created_at for billed, paid_at for collected
        billed_month = s["created_at"][:7] if s.get("created_at") else None
        if billed_month:
            if billed_month not in monthly:
                monthly[billed_month] = {"month": billed_month, "billed": 0, "collected": 0}
            monthly[billed_month]["billed"] += float(s["amount_due"] or 0)
            if s["status"] == "paid" and s.get("paid_at"):
                monthly[billed_month]["collected"] += float(s["amount_due"] or 0)

    # Return last N months, fill gaps
    result = sorted(monthly.values(), key=lambda x: x["month"])[-months:]
    return {"data": result}


@router.post("/schools/{school_id}/demo/reset")
async def reset_demo_school(
    school_id: str,
    admin: CurrentUser = Depends(require_platform_admin),
):
    """
    Reset demo school back to seeded state.
    Keeps students, classes, fee structures.
    Clears payments and invoices.
    """

    school = (
        supabase_admin.table("schools")
        .select("mode")
        .eq("id", school_id)
        .limit(1)
        .execute()
    )

    if not school.data:
        raise HTTPException(status_code=404, detail="School not found")

    if school.data[0]["mode"] != "demo":
        raise HTTPException(status_code=400, detail="Can only reset demo schools")

    try:
        reset_demo_school_service(school_id, triggered_by=f"platform_admin:{admin.user_id}")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    return APIResponse(
        success=True,
        message="Demo school reset to initial seeded state"
    )


@router.post("/schools/demo/seed")
async def seed_demo_school(
    force_seed: bool = False,
    admin: CurrentUser = Depends(require_platform_admin),
):
    """
    Create demo school + demo user if missing, and seed data.
    Safe by default — will skip if data already exists unless force_seed=True.
    """
    if force_seed:
        result = reset_demo_school_to_seed(ensure_demo_user=True)
    else:
        result = seed_demo_school_util(ensure_demo_user=True, force_seed=False)
    return APIResponse(
        success=True,
        data=result,
        message="Demo school seed complete"
    )
