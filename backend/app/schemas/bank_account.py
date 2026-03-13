# app/schemas/bank_account.py
#
# Schemas for school bank account setup and Paystack subaccount management.

from pydantic import BaseModel, Field, field_validator
from typing import Optional
from uuid import UUID
import re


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
    created_at: str
    updated_at: str

    @classmethod
    def from_db(cls, row: dict) -> "BankAccountResponse":
        acct = row.get("account_number", "")
        masked = ("*" * (len(acct) - 4) + acct[-4:]) if len(acct) >= 4 else acct
        return cls(
            id=row["id"],
            school_id=row["school_id"],
            bank_name=row["bank_name"],
            bank_code=row["bank_code"],
            account_number_masked=masked,
            account_name=row["account_name"],
            paystack_subaccount_code=row.get("paystack_subaccount_code"),
            is_verified=row.get("is_verified", False),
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
