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
import time
from collections import deque
from datetime import datetime, timezone
from typing import Optional

import httpx
from fastapi import APIRouter, Depends, HTTPException

from app.core.config import settings
from app.core.database import SchoolDB, supabase_admin
from app.core.security import CurrentUser, get_active_user, require_roles
from app.schemas.bank_account import (
    BankAccountResolveRequest,
    BankAccountResolveResponse,
    BankAccountCreateRequest,
    BankAccountUpdateRequest,
    BankAccountResponse,
)
from app.schemas.common import APIResponse
from app.services.activity_service import log_activity
from app.services.school_mode_service import online_payments_enabled

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/schools/bank-account", tags=["Bank Account"])
resolve_lookup_router = APIRouter(prefix="/bank-account", tags=["Bank Account"])
_RESOLVE_RATE_LIMIT = 10
_RESOLVE_RATE_WINDOW_SECONDS = 60.0
_RESOLVE_ATTEMPTS: dict[str, deque[float]] = {}


def _take_resolve_rate_limit(user_id: str, now: Optional[float] = None) -> bool:
    """Apply a process-local per-user lookup limit without storing account data."""
    current_time = time.monotonic() if now is None else now
    attempts = _RESOLVE_ATTEMPTS.setdefault(user_id, deque())
    while attempts and current_time - attempts[0] >= _RESOLVE_RATE_WINDOW_SECONDS:
        attempts.popleft()
    if len(attempts) >= _RESOLVE_RATE_LIMIT:
        return False
    attempts.append(current_time)
    return True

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


def _account_last4(account_number: Optional[str]) -> str:
    """Return only the last four digits, for logs and audit metadata."""
    digits = "".join(c for c in str(account_number or "") if c.isdigit())
    return digits[-4:] if digits else ""


def _configured_paystack_key() -> tuple[str, Optional[str]]:
    """
    Return (secret_key, key_mode) for bank-account verification.

    Verification is deliberately independent of PAYSTACK_ENABLED and the
    school's online_payments_enabled flag: those switches control online
    checkout, not whether a bank account can be resolved. The primary key is
    preferred so existing live behaviour is unchanged; a test-only
    environment can still verify with PAYSTACK_TEST_SECRET_KEY.
    """
    primary = (settings.PAYSTACK_SECRET_KEY or "").strip()
    test = (settings.PAYSTACK_TEST_SECRET_KEY or "").strip()
    secret = primary or test
    if not secret:
        return "", None
    if secret.startswith("sk_test_"):
        return secret, "test"
    if secret.startswith("sk_live_"):
        return secret, "live"
    # A configured key with a non-standard prefix is still usable, but its
    # mode cannot be asserted.
    return secret, None


async def _try_resolve_account(bank_code: str, account_number: str) -> tuple[Optional[dict], Optional[str]]:
    """
    Resolve an account when Paystack is reachable.

    An explicit 422 means the account details are wrong, so that is surfaced
    and the caller must not save. A missing key, network error, timeout,
    rate limit, auth failure or provider 5xx returns (None, reason) so the
    caller can save the details as unverified instead of losing them.
    """
    try:
        return await _resolve_account(bank_code, account_number), None
    except HTTPException as exc:
        if exc.status_code == 422:
            raise
        if exc.status_code == 429:
            reason = (
                "Paystack rate limit reached; bank details were saved without "
                "verification. Please try again later."
            )
        elif exc.status_code in (401, 403, 503):
            reason = (
                "Paystack could not verify the account with the configured "
                "key; bank details were saved without verification."
            )
        else:
            reason = (
                "Bank verification service is temporarily unavailable; bank "
                "details were saved without verification."
            )
        logger.warning(
            "Paystack account resolve unavailable bank=%s acct=****%s status=%s",
            bank_code, _account_last4(account_number), exc.status_code,
        )
        return None, reason
    except httpx.TimeoutException:
        logger.warning(
            "Paystack account resolve timed out bank=%s acct=****%s",
            bank_code, _account_last4(account_number),
        )
        return None, (
            "Paystack timed out; bank details were saved without verification. "
            "Please try again."
        )
    except Exception as exc:
        # Do not log str(exc): HTTP client errors can include the request URL,
        # which contains the full account number.
        logger.warning(
            "Paystack account resolve failed bank=%s acct=****%s err=%s",
            bank_code, _account_last4(account_number), type(exc).__name__,
        )
        return None, (
            "Paystack could not be reached; bank details were saved without "
            "verification. Please try again."
        )


def _account_name_for_unverified(provided: Optional[str], existing: Optional[str] = None) -> str:
    provided = (provided or "").strip()
    existing = (existing or "").strip()
    if provided:
        return provided
    if existing and existing != "Pending verification":
        return existing
    return "Pending verification"


async def _log_bank_account_verification_reset(
    *,
    user: CurrentUser,
    current: dict,
    new_bank_code: str,
    new_account_number: str,
) -> None:
    """Audit a verified bank account being changed to new details."""
    await log_activity(
        school_id=str(user.school_id),
        user_id=str(user.user_id),
        action="school.bank_account_verification_reset",
        entity_type="school_bank_account",
        entity_id=current.get("id"),
        metadata={
            "actor_id":            str(user.user_id),
            "actor_email":         getattr(user, "email", None),
            "actor_name":          getattr(user, "full_name", None),
            "old_account_last4":   _account_last4(current.get("account_number")),
            "new_account_last4":   _account_last4(new_account_number),
            "old_bank_code":       current.get("bank_code"),
            "new_bank_code":       new_bank_code,
            "reset_at":            datetime.now(timezone.utc).isoformat(),
        },
    )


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
    if resp.status_code == 429:
        try:
            provider_message = str(resp.json().get("message") or "").casefold()
        except Exception:
            provider_message = ""
        reason = "lookup_limit_reached" if "daily limit" in provider_message else "rate_limited"
        raise HTTPException(
            status_code=429,
            detail=reason,
        )
    if resp.status_code in (401, 403):
        raise HTTPException(
            status_code=503,
            detail="Bank verification could not authenticate with Paystack.",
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
        logger.warning("Bank name lookup failed for code %s: %s", bank_code, type(exc).__name__)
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
        # Do not log the response body: it can contain the full account number.
        logger.error(
            "Paystack subaccount creation failed school=%s status=%s",
            school_id, resp.status_code,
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
    secret_key, _ = _configured_paystack_key()
    if not secret_key:
        raise HTTPException(
            status_code=503,
            detail="No Paystack secret key is configured.",
        )
    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.put(
            f"{settings.PAYSTACK_BASE_URL}/subaccount/{subaccount_code}",
            headers={"Authorization": f"Bearer {secret_key}"},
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

@router.get("/key-mode", response_model=APIResponse[dict])
async def get_bank_account_key_mode(
    user: CurrentUser = Depends(require_roles("school_admin")),
):
    """Expose the configured key mode without consuming a Paystack lookup."""
    _, key_mode = _configured_paystack_key()
    return APIResponse(data={"key_mode": key_mode})


@router.post("/resolve", response_model=APIResponse[BankAccountResolveResponse])
async def resolve_bank_account(
    body: BankAccountResolveRequest,
    user: CurrentUser = Depends(require_roles("school_admin")),
):
    """Resolve an account name transiently; this endpoint never persists bank data."""
    known_bank_codes = {bank["code"] for bank in FALLBACK_BANKS}
    if body.bank_code not in known_bank_codes:
        raise HTTPException(status_code=422, detail="Select a bank from the supported list.")

    _, key_mode = _configured_paystack_key()
    if not _take_resolve_rate_limit(str(user.user_id)):
        return APIResponse(
            data=BankAccountResolveResponse(
                resolved=False,
                key_mode=key_mode,
                reason="rate_limit_exceeded",
            ),
            message="Too many account lookups. Please try again in a minute.",
        )

    secret_key, key_mode = _configured_paystack_key()
    if not secret_key:
        return APIResponse(
            data=BankAccountResolveResponse(resolved=False, key_mode=None, reason="no_key"),
            message="Bank verification is unavailable; the account can still be saved for review.",
        )

    try:
        resolved = await _resolve_account(body.bank_code, body.account_number)
        account_name = resolved.get("account_name")
        if not isinstance(account_name, str) or not account_name.strip():
            return APIResponse(
                data=BankAccountResolveResponse(
                    resolved=False, key_mode=key_mode, reason="invalid_account",
                ),
                message="The account could not be verified. Check the bank and number.",
            )
        return APIResponse(
            data=BankAccountResolveResponse(
                resolved=True,
                account_name=account_name.strip(),
                key_mode=key_mode,
                reason=None,
            ),
            message="Account resolved.",
        )
    except HTTPException as exc:
        if exc.status_code == 422:
            reason = "invalid_account"
            message = "The account could not be verified. Check the bank and number."
        elif exc.status_code == 429:
            reason = (
                "lookup_limit_reached"
                if exc.detail == "lookup_limit_reached"
                else "rate_limited"
            )
            message = "The bank verification limit has been reached. You can still save these details."
        elif exc.status_code == 503:
            reason = "invalid_key"
            message = "Bank verification is unavailable with the configured key. You can still save these details."
        else:
            reason = "provider_unavailable"
            message = "Bank verification is temporarily unavailable. You can still save these details."
        return APIResponse(
            data=BankAccountResolveResponse(
                resolved=False, key_mode=key_mode, reason=reason,
            ),
            message=message,
        )
    except httpx.TimeoutException:
        logger.warning(
            "Paystack account lookup timed out bank=%s acct=****%s",
            body.bank_code, _account_last4(body.account_number),
        )
        return APIResponse(
            data=BankAccountResolveResponse(
                resolved=False, key_mode=key_mode, reason="timeout",
            ),
            message="Bank verification timed out. You can still save these details.",
        )
    except Exception as exc:
        logger.warning(
            "Paystack account lookup failed bank=%s acct=****%s err=%s",
            body.bank_code, _account_last4(body.account_number), type(exc).__name__,
        )
        return APIResponse(
            data=BankAccountResolveResponse(
                resolved=False, key_mode=key_mode, reason="provider_unavailable",
            ),
            message="Bank verification is temporarily unavailable. You can still save these details.",
        )


@resolve_lookup_router.post(
    "/resolve", response_model=APIResponse[BankAccountResolveResponse],
)
async def resolve_bank_account_lookup_alias(
    body: BankAccountResolveRequest,
    user: CurrentUser = Depends(require_roles("school_admin")),
):
    """Required public API path; keep the school-settings route compatible."""
    return await resolve_bank_account(body, user)


@router.post("", response_model=APIResponse[BankAccountResponse], status_code=201)
async def create_bank_account(
    body: BankAccountCreateRequest,
    user: CurrentUser = Depends(require_roles("school_admin")),
):
    """
    Set up the school's bank account.
    Steps:
      1. Check no account exists yet
      2. Resolve the account name whenever a Paystack key exists
      3. Create the Paystack subaccount only when online payments are on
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

    # 2. Resolve the account name whenever a Paystack secret key exists.
    #    This is independent of PAYSTACK_ENABLED and the school's
    #    online_payments_enabled flag, which only control online checkout.
    secret_key, key_mode = _configured_paystack_key()
    resolved: Optional[dict] = None
    verification_reason: Optional[str] = None
    if secret_key:
        resolved, verification_reason = await _try_resolve_account(
            body.bank_code, body.account_number,
        )
    else:
        verification_reason = (
            "No Paystack secret key is configured; bank details were saved "
            "without verification."
        )

    # A successful resolve is the only automatic proof of verification.
    verified = bool(resolved)
    subaccount: dict = {}

    if resolved:
        account_name = resolved["account_name"]
        bank_name = await _get_bank_name(body.bank_code)
        if not bank_name or bank_name == body.bank_code:
            bank_name = body.bank_name or _fallback_bank_name(body.bank_code) or body.bank_code

        # 3. Create the Paystack subaccount only when online payments are
        #    enabled for this school. Resolve and subaccount are separate:
        #    a school can have a verified account while online payments stay
        #    switched off. If subaccount creation fails, keep the verified
        #    resolve result but leave online checkout without a subaccount.
        if online_payments_enabled(
            str(user.school_id), bank_account_is_verified=verified,
        ):
            try:
                subaccount = await _create_paystack_subaccount(
                    business_name=await _school_name(str(user.school_id)),
                    bank_code=body.bank_code,
                    account_number=body.account_number,
                    school_id=str(user.school_id),
                )
            except Exception as exc:
                logger.warning(
                    "Bank account resolved but subaccount creation failed school=%s err=%s",
                    user.school_id, type(exc).__name__,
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
        "verification_source":      "paystack_resolve" if verified else None,
        "verification_key_mode":    key_mode if verified else None,
        "verification_reason":      None if verified else verification_reason,
    })

    logger.info(
        "Bank account created school=%s verified=%s subaccount=%s",
        user.school_id, verified, subaccount.get("subaccount_code"),
    )

    return APIResponse(
        data=BankAccountResponse.from_db(row),
        message=(
            f"Bank account verified. Account: {account_name}."
            if verified
            else verification_reason
            or "Bank details saved. Verification is pending review by SchoolPay support."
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
    Re-resolves the account name whenever a Paystack key exists and updates
    the subaccount only when online payments are enabled.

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
    secret_key, key_mode = _configured_paystack_key()

    # Only hit Paystack if the account details changed, an existing account
    # still needs verification, or it was verified with a test key and the
    # live key is now configured.
    changed = (
        new_bank_code != current["bank_code"] or
        new_account_num != current["account_number"]
    )
    needs_verification = (
        changed
        or not current_verified
        or (
            current.get("verification_key_mode") == "test"
            and key_mode == "live"
        )
    )

    if not changed and not needs_verification:
        return APIResponse(
            data=BankAccountResponse.from_db(current),
            message="No changes detected.",
        )

    resolved: Optional[dict] = None
    verification_reason: Optional[str] = None
    if secret_key:
        resolved, verification_reason = await _try_resolve_account(
            new_bank_code, new_account_num,
        )
    else:
        verification_reason = (
            "No Paystack secret key is configured; bank details were saved "
            "without verification."
        )

    # A successful resolve is the only automatic proof of verification.
    verified = bool(resolved)
    subaccount_code = current.get("paystack_subaccount_code")
    subaccount_id = current.get("paystack_subaccount_id")

    # Changing bank details on a verified account invalidates the previous
    # verification. Record who changed it and only the last four digits.
    if changed and current_verified:
        await _log_bank_account_verification_reset(
            user=user,
            current=current,
            new_bank_code=new_bank_code,
            new_account_number=new_account_num,
        )

    if resolved:
        account_name = resolved["account_name"]
        bank_name = await _get_bank_name(new_bank_code)
        if not bank_name or bank_name == new_bank_code:
            bank_name = body.bank_name or _fallback_bank_name(new_bank_code) or new_bank_code

        # A successful resolve verifies the new details before they are saved.
        if online_payments_enabled(
            str(user.school_id), bank_account_is_verified=verified,
        ):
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
            except Exception as exc:
                logger.warning(
                    "Bank account resolved but subaccount update failed school=%s err=%s",
                    user.school_id, type(exc).__name__,
                )
                if changed:
                    subaccount_code = None
                    subaccount_id = None
        elif changed:
            # A changed account must never keep the old subaccount code.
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
        if changed:
            subaccount_code = None
            subaccount_id = None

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
        "verification_source":      "paystack_resolve" if verified else None,
        "verification_key_mode":    key_mode if verified else None,
        "verification_reason":      None if verified else verification_reason,
    }, record_id=current["id"])

    logger.info("Bank account updated school=%s verified=%s", user.school_id, verified)

    return APIResponse(
        data=BankAccountResponse.from_db(updated),
        message=(
            f"Bank account updated. New account: {account_name}."
            if verified
            else verification_reason
            or "Bank details saved. Verification is pending review by SchoolPay support."
        ),
    )


@router.get("/banks", response_model=APIResponse[list[dict]])
async def list_banks(
    user: CurrentUser = Depends(require_roles("school_admin")),
):
    """
    Returns Paystack bank list for dropdowns.
    Falls back to a static list when no Paystack key is configured or the
    provider is unreachable, so a school can still save transfer details.
    Only school_admin can call this.
    """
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
    except Exception as exc:
        logger.warning("Bank list unavailable, using fallback list: %s", type(exc).__name__)
        return APIResponse(data=FALLBACK_BANKS)
