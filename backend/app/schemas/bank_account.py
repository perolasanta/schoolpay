# app/schemas/bank_account.py
#
# Schemas for school bank account setup and Paystack subaccount management.

from pydantic import BaseModel, Field, field_validator
from typing import Optional
from uuid import UUID
import re


class BankAccountResolveRequest(BaseModel):
    """Inputs for a one-off account-name lookup; no school identifier is accepted."""
    bank_code: str = Field(..., min_length=1, max_length=12)
    account_number: str = Field(..., description="Exactly 10 digits")

    @field_validator("bank_code")
    @classmethod
    def validate_bank_code_value(cls, value: str) -> str:
        code = value.strip()
        if not code:
            raise ValueError("Bank code is required")
        return code

    @field_validator("account_number")
    @classmethod
    def validate_resolve_account_number(cls, value: str) -> str:
        if not re.fullmatch(r"\d{10}", value or ""):
            raise ValueError("Account number must be exactly 10 digits (NUBAN format)")
        return value


class BankAccountResolveResponse(BaseModel):
    """Safe result of a transient account lookup; provider details are omitted."""
    resolved: bool
    account_name: Optional[str] = None
    key_mode: Optional[str] = None
    reason: Optional[str] = None


class BankAccountCreateRequest(BaseModel):
    """
    School admin submits their bank details.
    Backend verifies account name via Paystack, then creates subaccount.
    """
    bank_code: str = Field(
        ...,
        description="CBN 3-digit bank code. Full list: GET https://api.paystack.co/bank?country=nigeria",
        examples=["058"],   # GTBank
    )
    account_number: str = Field(
        ...,
        description="10-digit NUBAN account number",
        examples=["0123456789"],
    )
    # Optional when Paystack is unavailable. These are stored for display
    # only and never used as proof that the account was verified.
    bank_name: Optional[str] = None
    account_name: Optional[str] = None

    @field_validator("account_number")
    @classmethod
    def validate_nuban(cls, v: str) -> str:
        digits = re.sub(r"\D", "", v)
        if len(digits) != 10:
            raise ValueError("Account number must be exactly 10 digits (NUBAN format)")
        return digits

    @field_validator("bank_code")
    @classmethod
    def validate_bank_code(cls, v: str) -> str:
        code = v.strip()
        if not code:
            raise ValueError("Bank code is required")
        return code


class BankAccountUpdateRequest(BaseModel):
    """
    School admin updates their bank details.
    Triggers re-verification and subaccount update with Paystack.
    All fields optional — only send what's changing.
    """
    bank_code: Optional[str] = None
    account_number: Optional[str] = None
    bank_name: Optional[str] = None
    account_name: Optional[str] = None

    @field_validator("account_number")
    @classmethod
    def validate_nuban(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return v
        digits = re.sub(r"\D", "", v)
        if len(digits) != 10:
            raise ValueError("Account number must be exactly 10 digits (NUBAN format)")
        return digits


class BankAccountResponse(BaseModel):
    """
    Returned after create/update and on GET.
    Note: account_number is masked for display (last 4 digits only).
    Full number is never returned to the frontend after storage.
    """
    id: UUID
    school_id: UUID
    bank_name: str
    bank_code: str
    account_number_masked: str      # e.g. "******6789"
    account_name: str
    paystack_subaccount_code: Optional[str]
    is_verified: bool
    verification_status: str
    verification_source: Optional[str] = None
    verification_key_mode: Optional[str] = None
    verification_reason: Optional[str] = None
    created_at: str
    updated_at: str

    @classmethod
    def from_db(cls, row: dict) -> "BankAccountResponse":
        acct = row.get("account_number", "")
        masked = ("*" * (len(acct) - 4) + acct[-4:]) if len(acct) >= 4 else acct
        is_verified = bool(row.get("is_verified", False))
        verification_status = row.get("verification_status") or (
            "verified" if is_verified else "unverified"
        )
        return cls(
            id=row["id"],
            school_id=row["school_id"],
            bank_name=row["bank_name"],
            bank_code=row["bank_code"],
            account_number_masked=masked,
            account_name=row["account_name"],
            paystack_subaccount_code=row.get("paystack_subaccount_code"),
            is_verified=is_verified,
            verification_status=verification_status,
            verification_source=row.get("verification_source"),
            verification_key_mode=row.get("verification_key_mode"),
            verification_reason=row.get("verification_reason"),
            created_at=str(row["created_at"]),
            updated_at=str(row["updated_at"]),
        )


class PublicBankAccountResponse(BaseModel):
    """
    Shown to parents on the payment page.
    Account number is shown in full here — parent needs it to make a transfer.
    No subaccount or internal IDs exposed.
    """
    bank_name: str
    account_number: str             # full number for parent to copy
    account_name: str

    @classmethod
    def from_db(cls, row: dict) -> "PublicBankAccountResponse":
        return cls(
            bank_name=row["bank_name"],
            account_number=row["account_number"],
            account_name=row["account_name"],
        )
