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

    # 2. Verify account with Paystack — get confirmed account_name
    resolved = await _resolve_account(body.bank_code, body.account_number)
    account_name = resolved["account_name"]

    # 3. Get human-readable bank name
    bank_name = await _get_bank_name(body.bank_code)

    # 4. Fetch school name for Paystack subaccount business_name
    school_result = (
        supabase_admin.table("schools")
        .select("name")
        .eq("id", str(user.school_id))
        .maybe_single()
        .execute()
    )
    school_name = (school_result.data or {}).get("name", f"School {str(user.school_id)[:8]}")

    # 5. Create Paystack subaccount
    subaccount = await _create_paystack_subaccount(
        business_name=school_name,
        bank_code=body.bank_code,
        account_number=body.account_number,
        school_id=str(user.school_id),
    )

    # 6. Store in DB
    row = db.insert("school_bank_accounts", {
        "bank_name":                bank_name,
        "bank_code":                body.bank_code,
        "account_number":           body.account_number,
        "account_name":             account_name,
        "paystack_subaccount_code": subaccount.get("subaccount_code"),
        "paystack_subaccount_id":   subaccount.get("id"),
        "is_verified":              True,
    })

    logger.info(
        "Bank account created school=%s subaccount=%s",
        user.school_id, subaccount.get("subaccount_code"),
    )

    return APIResponse(
        data=BankAccountResponse.from_db(row),
        message=f"Bank account verified and registered. Account: {account_name}.",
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

    # Only hit Paystack if something actually changed
    changed = (
        new_bank_code != current["bank_code"] or
        new_account_num != current["account_number"]
    )

    if not changed:
        return APIResponse(
            data=BankAccountResponse.from_db(current),
            message="No changes detected.",
        )

    # Re-verify new account details
    resolved = await _resolve_account(new_bank_code, new_account_num)
    account_name = resolved["account_name"]
    bank_name = await _get_bank_name(new_bank_code)

    # Update Paystack subaccount if it exists
    subaccount_code = current.get("paystack_subaccount_code")
    if subaccount_code:
        school_result = (
            supabase_admin.table("schools")
            .select("name")
            .eq("id", str(user.school_id))
            .maybe_single()
            .execute()
        )
        school_name = (school_result.data or {}).get("name", "School")
        await _update_paystack_subaccount(
            subaccount_code=subaccount_code,
            bank_code=new_bank_code,
            account_number=new_account_num,
            business_name=school_name,
        )

    # Update DB
    updated = db.update("school_bank_accounts", {
        "bank_name":      bank_name,
        "bank_code":      new_bank_code,
        "account_number": new_account_num,
        "account_name":   account_name,
        "is_verified":    True,
    }, record_id=current["id"])

    logger.info("Bank account updated school=%s", user.school_id)

    return APIResponse(
        data=BankAccountResponse.from_db(updated),
        message=f"Bank account updated. New account: {account_name}.",
    )


@router.get("/banks", response_model=APIResponse[list[dict]])
async def list_banks(
    user: CurrentUser = Depends(require_roles("school_admin")),
):
    """
    Returns Paystack bank list for dropdowns.
    Only school_admin can call this.
    """
    banks = await _fetch_banks()
    simplified = [
        {"name": b.get("name"), "code": str(b.get("code"))}
        for b in banks
        if b.get("name") and b.get("code") and b.get("active", True)
    ]
    simplified.sort(key=lambda b: b["name"].lower())
    return APIResponse(data=simplified)
