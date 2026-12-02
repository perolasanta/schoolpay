# ============================================================
# app/api/v1/endpoints/bank_account.py
#
# School bank account management.
#
# Three jobs:
#   1. Verify account via Paystack /bank/resolve (get account_name)
#   2. Create Paystack subaccount for split payments
#   3. Store everything in school_bank_accounts table
#
# Who calls these:
#   - School admin only (require_roles enforced)
#   - Parent payment page fetches PublicBankAccountResponse
#     via the public pay_page router (no JWT needed there)
#
# Paystack split payment model:
#   bearer = "subaccount" means the school bears Paystack's
#   transaction fee. The platform_percentage is YOUR cut.
#   Paystack routes it automatically on every charge.
# ============================================================

import logging
from typing import Optional

import httpx
from fastapi import APIRouter, Depends, HTTPException

from app.core.config import settings
from app.core.database import SchoolDB, supabase_admin
from app.core.security import CurrentUser, get_active_user, require_roles
from app.schemas.bank_account import (
    BankAccountCreateRequest,
    BankAccountUpdateRequest,
    BankAccountResponse,
)
from app.schemas.common import APIResponse

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/schools/bank-account", tags=["Bank Account"])

# Used only to keep the bank dropdown usable when Paystack cannot be
# reached. It is a convenience list, not a verification source.
FALLBACK_BANKS = [
    {"name": "Access Bank", "code": "044"},
    {"name": "Citibank Nigeria", "code": "023"},
    {"name": "Ecobank Nigeria", "code": "050"},
    {"name": "Fidelity Bank", "code": "070"},
    {"name": "First Bank of Nigeria", "code": "011"},
    {"name": "First City Monument Bank", "code": "214"},
    {"name": "Guaranty Trust Bank", "code": "058"},
    {"name": "Heritage Bank", "code": "030"},
    {"name": "Keystone Bank", "code": "082"},
    {"name": "Polaris Bank", "code": "076"},
    {"name": "Providus Bank", "code": "101"},
    {"name": "Stanbic IBTC Bank", "code": "221"},
    {"name": "Standard Chartered Bank", "code": "068"},
    {"name": "Sterling Bank", "code": "232"},
    {"name": "Union Bank of Nigeria", "code": "032"},
    {"name": "United Bank for Africa", "code": "033"},
    {"name": "Unity Bank", "code": "215"},
    {"name": "Wema Bank", "code": "035"},
    {"name": "Zenith Bank", "code": "057"},
]


def _fallback_bank_name(bank_code: str) -> Optional[str]:
    for bank in FALLBACK_BANKS:
        if bank["code"] == str(bank_code):
            return bank["name"]
    return None


async def _try_resolve_account(bank_code: str, account_number: str) -> tuple[Optional[dict], Optional[Exception]]:
    """
    Resolve an account when Paystack is reachable.

    An explicit 422 means the account details are wrong, so that is surfaced.
    A network error, timeout, auth failure or provider 5xx returns (None, exc)
    so the caller can save the details as unverified instead of losing them.
    """
    try:
        return await _resolve_account(bank_code, account_number), None
    except HTTPException as exc:
        if exc.status_code == 422:
            raise
        logger.warning(
            "Paystack account resolve unavailable bank=%s acct=%s status=%s",
            bank_code, account_number, exc.status_code,
        )
        return None, exc
    except Exception as exc:
        logger.warning(
            "Paystack account resolve failed bank=%s acct=%s err=%s",
            bank_code, account_number, exc,
        )
        return None, exc


def _account_name_for_unverified(provided: Optional[str], existing: Optional[str] = None) -> str:
    provided = (provided or "").strip()
    existing = (existing or "").strip()
    if provided:
        return provided
    if existing and existing != "Pending verification":
        return existing
    return "Pending verification"


async def _school_name(school_id: str) -> str:
    school_result = (
        supabase_admin.table("schools")
        .select("name")
        .eq("id", school_id)
        .maybe_single()
        .execute()
    )
    return (school_result.data or {}).get("name", f"School {school_id[:8]}")


# ═══════════════════════════════════════════════════════════
# Paystack helpers
# ═══════════════════════════════════════════════════════════

async def _resolve_account(bank_code: str, account_number: str) -> dict:
    """
    Call Paystack /bank/resolve to confirm account exists and get account_name.
    Returns {"account_number": ..., "account_name": ..., "bank_id": ...}
    Raises HTTPException if account cannot be resolved.
    """
    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.get(
            f"{settings.PAYSTACK_BASE_URL}/bank/resolve",
            headers={"Authorization": f"Bearer {settings.PAYSTACK_SECRET_KEY}"},
            params={"account_number": account_number, "bank_code": bank_code},
        )

    if resp.status_code == 422:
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


async def _fetch_banks() -> list[dict]:
    """
    Fetch Paystack bank list for dropdowns and lookups.
    Returns raw bank objects from Paystack.
    """
    async with httpx.AsyncClient(timeout=10.0) as client:
        resp = await client.get(
            f"{settings.PAYSTACK_BASE_URL}/bank",
            headers={"Authorization": f"Bearer {settings.PAYSTACK_SECRET_KEY}"},
            params={"country": "nigeria", "perPage": 200},
        )
    if resp.status_code != 200:
        raise HTTPException(
            status_code=502,
            detail="Bank list is temporarily unavailable. Please try again shortly.",
        )
    return resp.json().get("data", [])


async def _get_bank_name(bank_code: str) -> str:
    """
    Fetch human-readable bank name from Paystack /bank list.
    Falls back to bank_code if lookup fails — not critical.
    """
    try:
        banks = await _fetch_banks()
        for bank in banks:
            if str(bank.get("code", "")) == str(bank_code):
                return bank["name"]
    except Exception as exc:
        logger.warning("Bank name lookup failed for code %s: %s", bank_code, exc)
    return bank_code     # fallback — not critical


async def _create_paystack_subaccount(
    *,
    business_name: str,
    bank_code: str,
    account_number: str,
    school_id: str,
) -> dict:
    """
    Create a Paystack subaccount for this school.
    Returns the full subaccount object from Paystack.

    percentage_charge = PAYSTACK_PLATFORM_FEE_PERCENT from .env
    bearer = "subaccount" → school bears Paystack transaction fees,
    your platform fee is deducted from the school's settlement.
    """
    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.post(
            f"{settings.PAYSTACK_BASE_URL}/subaccount",
            headers={"Authorization": f"Bearer {settings.PAYSTACK_SECRET_KEY}"},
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
        logger.error(
            "Paystack subaccount creation failed school=%s status=%s body=%s",
            school_id, resp.status_code, resp.text[:500],
        )
        raise HTTPException(
            status_code=502,
            detail="Could not register school with payment provider. Please try again.",
        )

    return resp.json().get("data", {})


async def _update_paystack_subaccount(
    *,
    subaccount_code: str,
    bank_code: str,
    account_number: str,
    business_name: str,
) -> dict:
    """Update an existing Paystack subaccount with new bank details."""
    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.put(
            f"{settings.PAYSTACK_BASE_URL}/subaccount/{subaccount_code}",
            headers={"Authorization": f"Bearer {settings.PAYSTACK_SECRET_KEY}"},
            json={
                "settlement_bank": bank_code,
                "account_number":  account_number,
                "business_name":   business_name,
            },
        )

    if resp.status_code not in (200, 201):
        raise HTTPException(
            status_code=502,
            detail="Could not update payment provider account. Please try again.",
        )
    return resp.json().get("data", {})


# ═══════════════════════════════════════════════════════════
# Endpoints
# ═══════════════════════════════════════════════════════════

@router.post("", response_model=APIResponse[BankAccountResponse], status_code=201)
async def create_bank_account(
    body: BankAccountCreateRequest,
    user: CurrentUser = Depends(require_roles("school_admin")),
):
    """
    Set up the school's bank account.
    Steps:
      1. Check no account exists yet
      2. Verify account via Paystack /bank/resolve → get account_name
      3. Create Paystack subaccount → get subaccount_code
      4. Store everything in school_bank_accounts

    Only school_admin can call this.
    """
    db = SchoolDB(str(user.school_id))

    # 1. Ensure no account exists yet
    existing = (
        db.select("school_bank_accounts", "id")
        .limit(1)
        .execute()
    )
    if existing.data:
        raise HTTPException(
            status_code=409,
            detail="A bank account is already set up for this school. Use PATCH to update it.",
        )

    # 2. Verify with Paystack only when online payments are switched on.
    #    If it is off or unreachable, keep the school's details and mark
    #    them unverified — never pretend the account was checked.
    resolved: Optional[dict] = None
    if settings.PAYSTACK_ENABLED:
        resolved, _ = await _try_resolve_account(body.bank_code, body.account_number)

    verified = False
    subaccount: dict = {}

    if resolved:
        account_name = resolved["account_name"]
        bank_name = await _get_bank_name(body.bank_code)
        if not bank_name or bank_name == body.bank_code:
            bank_name = body.bank_name or _fallback_bank_name(body.bank_code) or body.bank_code

        # 3. Create Paystack subaccount. If this call fails, still save
        #    the bank details but leave the account unverified.
        try:
            subaccount = await _create_paystack_subaccount(
                business_name=await _school_name(str(user.school_id)),
                bank_code=body.bank_code,
                account_number=body.account_number,
                school_id=str(user.school_id),
            )
            verified = bool(subaccount.get("subaccount_code"))
        except Exception as exc:
            logger.warning(
                "Bank account saved without subaccount school=%s err=%s",
                user.school_id, exc,
            )
            subaccount = {}
    else:
        account_name = _account_name_for_unverified(body.account_name)
        bank_name = (
            body.bank_name
            or _fallback_bank_name(body.bank_code)
            or body.bank_code
        )

    # 4. Store in DB. Subaccount fields are only written after a real
    #    Paystack check and subaccount creation.
    row = db.insert("school_bank_accounts", {
        "bank_name":                bank_name,
        "bank_code":                body.bank_code,
        "account_number":           body.account_number,
        "account_name":             account_name,
        "paystack_subaccount_code": subaccount.get("subaccount_code") if verified else None,
        "paystack_subaccount_id":   subaccount.get("id") if verified else None,
        "is_verified":              verified,
        "verification_status":      "verified" if verified else "unverified",
    })

    logger.info(
        "Bank account created school=%s verified=%s subaccount=%s",
        user.school_id, verified, subaccount.get("subaccount_code"),
    )

    return APIResponse(
        data=BankAccountResponse.from_db(row),
        message=(
            f"Bank account verified and registered. Account: {account_name}."
            if verified
            else "Bank details saved. Verification is pending review by SchoolPay support."
        ),
    )




@router.get("", response_model=APIResponse[BankAccountResponse])
async def get_bank_account(
    user: CurrentUser = Depends(get_active_user),
):
    """
    Fetch the school's bank account details.
    Available to all school staff (admin, bursar, staff).
    Account number is masked — last 4 digits only.
    """
    db = SchoolDB(str(user.school_id))

    result = (
        db.select("school_bank_accounts", "*")
        .limit(1)
        .execute()
    )

    if not result.data:
        raise HTTPException(
            status_code=404,
            detail="No bank account set up yet. Please add one in Settings.",
        )

    return APIResponse(data=BankAccountResponse.from_db(result.data[0]))


@router.patch("", response_model=APIResponse[BankAccountResponse])
async def update_bank_account(
    body: BankAccountUpdateRequest,
    user: CurrentUser = Depends(require_roles("school_admin")),
):
    """
    Update the school's bank account.
    Re-verifies account with Paystack and updates the subaccount.

    Use case: school changes their bank or account number.
    Only school_admin can call this.
    """
    db = SchoolDB(str(user.school_id))

    # Fetch existing
    existing = (
        db.select("school_bank_accounts", "*")
        .limit(1)
        .execute()
    )
    if not existing.data:
        raise HTTPException(
            status_code=404,
            detail="No bank account found. Please create one first.",
        )

    current = existing.data[0]
    new_bank_code    = body.bank_code or current["bank_code"]
    new_account_num  = body.account_number or current["account_number"]
    current_verified = bool(current.get("is_verified")) and (
        current.get("verification_status") in (None, "verified")
    )

    # Only hit Paystack if the account details changed, or an existing
    # account still needs verification.
    changed = (
        new_bank_code != current["bank_code"] or
        new_account_num != current["account_number"]
    )
    needs_verification = changed or not current_verified

    if not changed and not needs_verification:
        return APIResponse(
            data=BankAccountResponse.from_db(current),
            message="No changes detected.",
        )

    resolved: Optional[dict] = None
    if settings.PAYSTACK_ENABLED:
        resolved, _ = await _try_resolve_account(new_bank_code, new_account_num)

    verified = False
    subaccount_code = current.get("paystack_subaccount_code")
    subaccount_id = current.get("paystack_subaccount_id")

    if resolved:
        account_name = resolved["account_name"]
        bank_name = await _get_bank_name(new_bank_code)
        if not bank_name or bank_name == new_bank_code:
            bank_name = body.bank_name or _fallback_bank_name(new_bank_code) or new_bank_code

        try:
            school_name = await _school_name(str(user.school_id))
            if subaccount_code:
                await _update_paystack_subaccount(
                    subaccount_code=subaccount_code,
                    bank_code=new_bank_code,
                    account_number=new_account_num,
                    business_name=school_name,
                )
            else:
                subaccount = await _create_paystack_subaccount(
                    business_name=school_name,
                    bank_code=new_bank_code,
                    account_number=new_account_num,
                    school_id=str(user.school_id),
                )
                subaccount_code = subaccount.get("subaccount_code")
                subaccount_id = subaccount.get("id")
            verified = bool(subaccount_code)
        except Exception as exc:
            logger.warning(
                "Bank account updated without Paystack verification school=%s err=%s",
                user.school_id, exc,
            )
            subaccount_code = None
            subaccount_id = None
    else:
        account_name = _account_name_for_unverified(body.account_name, current.get("account_name"))
        bank_name = (
            body.bank_name
            or _fallback_bank_name(new_bank_code)
            or current.get("bank_name")
            or new_bank_code
        )

    # A changed account must never keep the old subaccount code. Clearing
    # it also guarantees online checkout cannot route to stale details.
    if changed and not verified:
        subaccount_code = None
        subaccount_id = None

    updated = db.update("school_bank_accounts", {
        "bank_name":                bank_name,
        "bank_code":                new_bank_code,
        "account_number":           new_account_num,
        "account_name":             account_name,
        "paystack_subaccount_code": subaccount_code,
        "paystack_subaccount_id":   subaccount_id,
        "is_verified":              verified,
        "verification_status":      "verified" if verified else "unverified",
    }, record_id=current["id"])

    logger.info("Bank account updated school=%s verified=%s", user.school_id, verified)

    return APIResponse(
        data=BankAccountResponse.from_db(updated),
        message=(
            f"Bank account updated. New account: {account_name}."
            if verified
            else "Bank details saved. Verification is pending review by SchoolPay support."
        ),
    )


@router.get("/banks", response_model=APIResponse[list[dict]])
async def list_banks(
    user: CurrentUser = Depends(require_roles("school_admin")),
):
    """
    Returns Paystack bank list for dropdowns.
    Falls back to a static list when Paystack is disabled or unreachable,
    so a school can still save transfer details.
    Only school_admin can call this.
    """
    if not settings.PAYSTACK_ENABLED:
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
    except Exception as exc:
        logger.warning("Bank list unavailable, using fallback list: %s", exc)
        return APIResponse(data=FALLBACK_BANKS)
