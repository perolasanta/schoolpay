from types import SimpleNamespace
from uuid import UUID

import pytest
from fastapi import HTTPException

from app.api.v1.endpoints import bank_account, pay_page, payments
from app.schemas.bank_account import BankAccountCreateRequest
from app.schemas.payments import InitializePaymentRequest


SCHOOL_ID = UUID("aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa")
USER_ID = UUID("bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb")
INVOICE_ID = UUID("cccccccc-cccc-cccc-cccc-cccccccccccc")
TOKEN = UUID("dddddddd-dddd-dddd-dddd-dddddddddddd")
BANK_ID = UUID("eeeeeeee-eeee-eeee-eeee-eeeeeeeeeeee")


class Result:
    def __init__(self, data):
        self.data = data


class Query:
    def __init__(self, result):
        self.result = result

    def select(self, *args, **kwargs):
        return self

    def eq(self, *args, **kwargs):
        return self

    def limit(self, *args, **kwargs):
        return self

    def maybe_single(self, *args, **kwargs):
        return self

    def execute(self):
        return self.result


class BankDB:
    """Just enough of SchoolDB for the bank-account endpoint."""

    def __init__(self, existing=None):
        self.existing = existing or []
        self.payload = None

    def select(self, table, columns="*"):
        return Query(Result(self.existing))

    def insert(self, table, payload):
        self.payload = payload.copy()
        return {
            **payload,
            "id": str(BANK_ID),
            "school_id": str(SCHOOL_ID),
            "created_at": "2026-01-01T00:00:00+00:00",
            "updated_at": "2026-01-01T00:00:00+00:00",
        }


def make_user():
    return SimpleNamespace(school_id=SCHOOL_ID, user_id=USER_ID, role="school_admin")


def make_create_body():
    return BankAccountCreateRequest(
        bank_code="058",
        account_number="0123456789",
        bank_name="Guaranty Trust Bank",
        account_name="Bright Future Academy",
    )


@pytest.mark.asyncio
async def test_bank_account_saved_unverified_without_key(monkeypatch):
    db = BankDB()
    monkeypatch.setattr(bank_account, "SchoolDB", lambda school_id: db)
    monkeypatch.setattr(bank_account.settings, "PAYSTACK_ENABLED", False)
    monkeypatch.setattr(bank_account.settings, "PAYSTACK_SECRET_KEY", "")
    monkeypatch.setattr(bank_account.settings, "PAYSTACK_TEST_SECRET_KEY", "")

    resolve_called = False

    async def unexpected_resolve(*args, **kwargs):
        nonlocal resolve_called
        resolve_called = True
        raise AssertionError("Paystack resolve must not be called without a key")

    async def unexpected_subaccount(*args, **kwargs):
        raise AssertionError("Subaccount must not be created without a key")

    monkeypatch.setattr(bank_account, "_resolve_account", unexpected_resolve)
    monkeypatch.setattr(bank_account, "_create_paystack_subaccount", unexpected_subaccount)

    result = await bank_account.create_bank_account(make_create_body(), make_user())

    assert resolve_called is False
    assert result.data.is_verified is False
    assert result.data.verification_status == "unverified"
    assert result.data.verification_source is None
    assert result.data.verification_key_mode is None
    assert result.data.verification_reason
    assert db.payload["is_verified"] is False
    assert db.payload["verification_status"] == "unverified"
    assert db.payload["paystack_subaccount_code"] is None
    assert db.payload["account_name"] == "Bright Future Academy"


@pytest.mark.asyncio
async def test_bank_account_still_verified_when_paystack_enabled(monkeypatch):
    db = BankDB()
    monkeypatch.setattr(bank_account, "SchoolDB", lambda school_id: db)
    monkeypatch.setattr(bank_account.settings, "PAYSTACK_ENABLED", True)
    monkeypatch.setattr(bank_account.settings, "PAYSTACK_SECRET_KEY", "sk_live_example")
    monkeypatch.setattr(bank_account.settings, "PAYSTACK_TEST_SECRET_KEY", "")
    monkeypatch.setattr(bank_account, "online_payments_enabled", lambda school_id, **kwargs: True)

    async def resolve(*args, **kwargs):
        return {"account_name": "Bright Future Academy"}

    async def bank_name(*args, **kwargs):
        return "Guaranty Trust Bank"

    async def school_name(school_id):
        return "Bright Future Academy"

    async def subaccount(**kwargs):
        return {"subaccount_code": "ACCT_test", "id": 123}

    monkeypatch.setattr(bank_account, "_resolve_account", resolve)
    monkeypatch.setattr(bank_account, "_get_bank_name", bank_name)
    monkeypatch.setattr(bank_account, "_school_name", school_name)
    monkeypatch.setattr(bank_account, "_create_paystack_subaccount", subaccount)

    result = await bank_account.create_bank_account(make_create_body(), make_user())

    assert result.data.is_verified is True
    assert result.data.verification_status == "verified"
    assert result.data.verification_source == "paystack_resolve"
    assert result.data.verification_key_mode == "live"
    assert result.data.verification_reason is None
    assert db.payload["paystack_subaccount_code"] == "ACCT_test"
    assert db.payload["paystack_subaccount_id"] == 123


class BankQueryClient:
    def __init__(self, bank):
        self.bank = bank

    def table(self, name):
        assert name == "school_bank_accounts"
        return Query(Result([self.bank] if self.bank else []))


@pytest.mark.asyncio
async def test_pay_page_flag_false_and_bank_details_present_when_disabled(monkeypatch):
    monkeypatch.setattr(pay_page.settings, "PAYSTACK_ENABLED", False)

    async def invoice_by_token(token):
        return {
            "school_id": str(SCHOOL_ID),
            "balance": "125.00",
            "status": "unpaid",
            "school_name": "Bright Future Academy",
        }

    monkeypatch.setattr(pay_page, "get_invoice_by_token", invoice_by_token)
    monkeypatch.setattr(
        pay_page,
        "make_query_client",
        lambda: BankQueryClient({
            "bank_name": "Guaranty Trust Bank",
            "account_number": "0123456789",
            "account_name": "Bright Future Academy",
            "is_verified": False,
            "verification_status": "unverified",
        }),
    )

    result = await pay_page.get_payment_page(str(TOKEN))

    assert result["online_payments_enabled"] is False
    assert result["online_payments_available"] is False
    assert result["can_pay_online"] is False
    assert result["bank_account"]["account_number"] == "0123456789"


class InvoiceAdmin:
    def table(self, name):
        assert name == "invoices"
        return Query(Result([{
            "id": str(INVOICE_ID),
            "school_id": str(SCHOOL_ID),
            "student_id": "student-1",
            "total_amount": "100.00",
            "amount_paid": "0.00",
            "status": "unpaid",
            "currency": "NGN",
        }]))


@pytest.mark.asyncio
async def test_initialize_rejected_cleanly_when_disabled(monkeypatch):
    monkeypatch.setattr(payments.settings, "PAYSTACK_ENABLED", False)
    monkeypatch.setattr(payments, "supabase_admin", InvoiceAdmin())
    monkeypatch.setattr(payments, "capture_payment_error", lambda **kwargs: None)

    async def unexpected_client(*args, **kwargs):
        raise AssertionError("Paystack HTTP client must not be used when disabled")

    monkeypatch.setattr(payments.httpx, "AsyncClient", unexpected_client)

    body = InitializePaymentRequest(
        invoice_id=INVOICE_ID,
        payment_token=TOKEN,
        email="parent@example.com",
    )
    request = SimpleNamespace(headers={})

    with pytest.raises(HTTPException) as exc:
        await payments.initialize_payment(body, request)

    assert exc.value.status_code == 403
    assert "not enabled" in exc.value.detail.lower()
