from types import SimpleNamespace
from uuid import UUID

import httpx
import pytest
from fastapi import HTTPException

from app.api.v1.endpoints import bank_account, platform_admin
from app.schemas.bank_account import (
    BankAccountCreateRequest,
    BankAccountUpdateRequest,
)


SCHOOL_ID = UUID("aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa")
USER_ID = UUID("bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb")
ADMIN_ID = UUID("ffffffff-ffff-ffff-ffff-ffffffffffff")
BANK_ID = UUID("eeeeeeee-eeee-eeee-eeee-eeeeeeeeeeee")


class Result:
    def __init__(self, data):
        self.data = data


class FakeBankDB:
    """Minimal SchoolDB stand-in for the bank-account endpoints."""

    def __init__(self, existing=None):
        self.existing = existing or []
        self.insert_payload = None
        self.update_payload = None

    def select(self, table, columns="*"):
        return self

    def limit(self, *args, **kwargs):
        return self

    def execute(self):
        return Result(self.existing)

    def insert(self, table, payload):
        self.insert_payload = payload.copy()
        return {
            **payload,
            "id": str(BANK_ID),
            "school_id": str(SCHOOL_ID),
            "created_at": "2026-01-01T00:00:00+00:00",
            "updated_at": "2026-01-01T00:00:00+00:00",
        }

    def update(self, table, payload, record_id):
        self.update_payload = payload.copy()
        return {**self.existing[0], **payload}


class FakePlatformBankTable:
    def __init__(self, row):
        self.row = row
        self.mode = "select"
        self.updates = None

    def select(self, *args, **kwargs):
        self.mode = "select"
        return self

    def update(self, payload):
        self.mode = "update"
        self.updates = payload
        return self

    def eq(self, *args, **kwargs):
        return self

    def limit(self, *args, **kwargs):
        return self

    def execute(self):
        if self.mode == "update":
            self.row = {**self.row, **self.updates}
        return Result([self.row])


class FakePlatformDB:
    def __init__(self, row):
        self.bank = FakePlatformBankTable(row)

    def table(self, name):
        assert name == "school_bank_accounts"
        return self.bank


def make_user():
    return SimpleNamespace(
        school_id=SCHOOL_ID,
        user_id=USER_ID,
        role="school_admin",
        email="admin@example.com",
        full_name="School Admin",
    )


def make_admin():
    return SimpleNamespace(
        user_id=ADMIN_ID,
        email="platform@example.com",
        full_name="Platform Admin",
    )


def make_create_body():
    return BankAccountCreateRequest(
        bank_code="058",
        account_number="0123456789",
        bank_name="Guaranty Trust Bank",
        account_name="Bright Future Academy",
    )


def make_existing_verified():
    return {
        "id": str(BANK_ID),
        "school_id": str(SCHOOL_ID),
        "bank_name": "Guaranty Trust Bank",
        "bank_code": "058",
        "account_number": "0123456789",
        "account_name": "Bright Future Academy",
        "paystack_subaccount_code": "ACCT_old",
        "paystack_subaccount_id": 123,
        "is_verified": True,
        "verification_status": "verified",
        "verification_source": "paystack_resolve",
        "verification_key_mode": "live",
        "verification_reason": None,
        "created_at": "2026-01-01T00:00:00+00:00",
        "updated_at": "2026-01-01T00:00:00+00:00",
    }


def set_keys(monkeypatch, primary="sk_live_example", test=""):
    monkeypatch.setattr(bank_account.settings, "PAYSTACK_SECRET_KEY", primary)
    monkeypatch.setattr(bank_account.settings, "PAYSTACK_TEST_SECRET_KEY", test)


@pytest.mark.asyncio
async def test_resolves_with_key_while_online_payments_are_off(monkeypatch):
    db = FakeBankDB()
    monkeypatch.setattr(bank_account, "SchoolDB", lambda school_id: db)
    monkeypatch.setattr(bank_account.settings, "PAYSTACK_ENABLED", False)
    monkeypatch.setattr(bank_account, "online_payments_enabled", lambda school_id, **kwargs: False)
    set_keys(monkeypatch)

    async def resolve(*args, **kwargs):
        return {"account_name": "Resolved Account Name"}

    async def bank_name(*args, **kwargs):
        return "Guaranty Trust Bank"

    async def unexpected_subaccount(**kwargs):
        raise AssertionError("Subaccount must stay off when online payments are disabled")

    monkeypatch.setattr(bank_account, "_resolve_account", resolve)
    monkeypatch.setattr(bank_account, "_get_bank_name", bank_name)
    monkeypatch.setattr(bank_account, "_create_paystack_subaccount", unexpected_subaccount)

    result = await bank_account.create_bank_account(make_create_body(), make_user())

    assert result.data.is_verified is True
    assert result.data.verification_status == "verified"
    assert result.data.verification_source == "paystack_resolve"
    assert result.data.verification_key_mode == "live"
    assert result.data.account_name == "Resolved Account Name"
    assert db.insert_payload["paystack_subaccount_code"] is None
    assert db.insert_payload["verification_source"] == "paystack_resolve"


@pytest.mark.asyncio
async def test_test_key_is_used_when_primary_key_is_absent(monkeypatch):
    db = FakeBankDB()
    monkeypatch.setattr(bank_account, "SchoolDB", lambda school_id: db)
    monkeypatch.setattr(bank_account, "online_payments_enabled", lambda school_id, **kwargs: False)
    set_keys(monkeypatch, primary="", test="sk_test_example")

    async def resolve(*args, **kwargs):
        return {"account_name": "Test Resolved Name"}

    async def bank_name(*args, **kwargs):
        return "Guaranty Trust Bank"

    monkeypatch.setattr(bank_account, "_resolve_account", resolve)
    monkeypatch.setattr(bank_account, "_get_bank_name", bank_name)

    result = await bank_account.create_bank_account(make_create_body(), make_user())

    assert result.data.is_verified is True
    assert result.data.verification_source == "paystack_resolve"
    assert result.data.verification_key_mode == "test"


@pytest.mark.asyncio
async def test_cannot_resolve_is_rejected_and_not_saved(monkeypatch):
    db = FakeBankDB()
    monkeypatch.setattr(bank_account, "SchoolDB", lambda school_id: db)
    set_keys(monkeypatch)

    async def cannot_resolve(*args, **kwargs):
        raise HTTPException(status_code=422, detail="Could not verify this account.")

    monkeypatch.setattr(bank_account, "_resolve_account", cannot_resolve)

    with pytest.raises(HTTPException) as exc:
        await bank_account.create_bank_account(make_create_body(), make_user())

    assert exc.value.status_code == 422
    assert "could not verify" in exc.value.detail.lower()
    assert db.insert_payload is None


@pytest.mark.asyncio
async def test_unreachable_paystack_saves_unverified_with_reason(monkeypatch):
    db = FakeBankDB()
    monkeypatch.setattr(bank_account, "SchoolDB", lambda school_id: db)
    set_keys(monkeypatch)

    async def unreachable(*args, **kwargs):
        raise httpx.ConnectError("connection refused")

    monkeypatch.setattr(bank_account, "_resolve_account", unreachable)

    result = await bank_account.create_bank_account(make_create_body(), make_user())

    assert result.data.is_verified is False
    assert result.data.verification_status == "unverified"
    assert result.data.verification_source is None
    assert result.data.verification_key_mode is None
    assert "could not be reached" in result.data.verification_reason
    assert db.insert_payload["verification_reason"] == result.data.verification_reason


@pytest.mark.asyncio
async def test_account_change_resets_verification_and_logs_actor_and_last4(monkeypatch):
    existing = make_existing_verified()
    db = FakeBankDB(existing=[existing])
    monkeypatch.setattr(bank_account, "SchoolDB", lambda school_id: db)
    set_keys(monkeypatch)

    async def unreachable(*args, **kwargs):
        raise httpx.ConnectError("connection refused")

    activity = []

    async def record_activity(**kwargs):
        activity.append(kwargs)

    monkeypatch.setattr(bank_account, "_resolve_account", unreachable)
    monkeypatch.setattr(bank_account, "log_activity", record_activity)

    body = BankAccountUpdateRequest(account_number="0987654321")
    result = await bank_account.update_bank_account(body, make_user())

    assert result.data.is_verified is False
    assert result.data.verification_status == "unverified"
    assert result.data.verification_source is None
    assert result.data.verification_key_mode is None
    assert db.update_payload["verification_status"] == "unverified"
    assert db.update_payload["verification_source"] is None
    assert db.update_payload["paystack_subaccount_code"] is None

    assert len(activity) == 1
    entry = activity[0]
    assert entry["action"] == "school.bank_account_verification_reset"
    assert entry["user_id"] == str(USER_ID)
    metadata = entry["metadata"]
    assert metadata["actor_id"] == str(USER_ID)
    assert metadata["actor_email"] == "admin@example.com"
    assert metadata["old_account_last4"] == "6789"
    assert metadata["new_account_last4"] == "4321"
    assert "0123456789" not in str(metadata)
    assert "0987654321" not in str(metadata)


@pytest.mark.asyncio
async def test_test_key_verification_can_be_refreshed_with_live_key(monkeypatch):
    existing = make_existing_verified()
    existing["verification_key_mode"] = "test"
    db = FakeBankDB(existing=[existing])
    monkeypatch.setattr(bank_account, "SchoolDB", lambda school_id: db)
    monkeypatch.setattr(bank_account, "online_payments_enabled", lambda school_id, **kwargs: False)
    set_keys(monkeypatch, primary="sk_live_new")

    async def resolve(*args, **kwargs):
        return {"account_name": "Bright Future Academy"}

    async def bank_name(*args, **kwargs):
        return "Guaranty Trust Bank"

    monkeypatch.setattr(bank_account, "_resolve_account", resolve)
    monkeypatch.setattr(bank_account, "_get_bank_name", bank_name)

    result = await bank_account.update_bank_account(
        BankAccountUpdateRequest(), make_user(),
    )

    assert result.data.is_verified is True
    assert result.data.verification_status == "verified"
    assert result.data.verification_source == "paystack_resolve"
    assert result.data.verification_key_mode == "live"
    assert db.update_payload["verification_key_mode"] == "live"
    db = FakeBankDB()
    monkeypatch.setattr(bank_account, "SchoolDB", lambda school_id: db)
    monkeypatch.setattr(bank_account, "online_payments_enabled", lambda school_id, **kwargs: True)
    set_keys(monkeypatch)

    async def resolve(*args, **kwargs):
        return {"account_name": "Resolved Account Name"}

    async def bank_name(*args, **kwargs):
        return "Guaranty Trust Bank"

    async def school_name(school_id):
        return "Bright Future Academy"

    async def subaccount(**kwargs):
        return {"subaccount_code": "ACCT_new", "id": 456}

    monkeypatch.setattr(bank_account, "_resolve_account", resolve)
    monkeypatch.setattr(bank_account, "_get_bank_name", bank_name)
    monkeypatch.setattr(bank_account, "_school_name", school_name)
    monkeypatch.setattr(bank_account, "_create_paystack_subaccount", subaccount)

    result = await bank_account.create_bank_account(make_create_body(), make_user())

    assert result.data.is_verified is True
    assert db.insert_payload["paystack_subaccount_code"] == "ACCT_new"
    assert db.insert_payload["paystack_subaccount_id"] == 456


@pytest.mark.asyncio
async def test_platform_admin_manual_verification_sets_manual_source(monkeypatch):
    row = {
        "id": str(BANK_ID),
        "school_id": str(SCHOOL_ID),
        "bank_name": "Guaranty Trust Bank",
        "account_name": "Bright Future Academy",
        "verification_status": "unverified",
    }
    fake_db = FakePlatformDB(row)
    activity = []

    async def record_activity(**kwargs):
        activity.append(kwargs)

    monkeypatch.setattr(platform_admin, "supabase_admin", fake_db)
    monkeypatch.setattr(platform_admin, "log_activity", record_activity)

    body = platform_admin.VerifyBankAccountRequest(
        account_name="Bright Future Academy",
        note="Confirmed by phone",
    )
    result = await platform_admin.verify_school_bank_account(
        str(SCHOOL_ID), body, make_admin(),
    )

    assert result["data"]["verification_status"] == "verified"
    assert result["data"]["verification_source"] == "manual"
    assert result["data"]["verification_key_mode"] is None
    assert fake_db.bank.updates["verification_source"] == "manual"

    assert len(activity) == 1
    entry = activity[0]
    assert entry["action"] == "school.bank_account_manually_verified"
    assert entry["metadata"]["actor_id"] == str(ADMIN_ID)
    assert entry["metadata"]["actor_email"] == "platform@example.com"
    assert entry["metadata"]["verified_at"]
    assert entry["metadata"]["verification_source"] == "manual"


def test_production_defaults_unchanged():
    from app.core.config import Settings

    assert Settings.model_fields["ENVIRONMENT"].default == "production"
    assert Settings.model_fields["DEBUG"].default is False
    assert Settings.model_fields["SCHEDULERS_ENABLED"].default is True
    assert Settings.model_fields["PAYSTACK_ENABLED"].default is True
    assert Settings.model_fields["PAYSTACK_TEST_SECRET_KEY"].default == ""