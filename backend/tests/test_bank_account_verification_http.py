from types import SimpleNamespace
from uuid import UUID

import httpx
import pytest
from fastapi import HTTPException

from app.api.v1.endpoints import bank_account, platform_admin
from app.schemas.bank_account import BankAccountCreateRequest, BankAccountUpdateRequest


SCHOOL_ID = UUID("aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa")
OTHER_SCHOOL_ID = UUID("cccccccc-cccc-cccc-cccc-cccccccccccc")
USER_ID = UUID("bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb")
BANK_ID = UUID("eeeeeeee-eeee-eeee-eeee-eeeeeeeeeeee")
ACCOUNT_NUMBER = "0123456789"
SECRET_KEY = "sk_live_secret_that_must_not_be_logged"


class Result:
    def __init__(self, data):
        self.data = data


class FakeBankDB:
    def __init__(self, existing=None):
        self.existing = list(existing or [])
        self.insert_payload = None
        self.update_payload = None

    def select(self, table, columns="*"):
        assert table == "school_bank_accounts"
        return self

    def limit(self, *args, **kwargs):
        return self

    def execute(self):
        return Result(self.existing)

    def insert(self, table, payload):
        assert table == "school_bank_accounts"
        self.insert_payload = payload.copy()
        row = {
            **payload,
            "id": str(BANK_ID),
            "school_id": str(SCHOOL_ID),
            "created_at": "2026-01-01T00:00:00+00:00",
            "updated_at": "2026-01-01T00:00:00+00:00",
        }
        self.existing = [row]
        return row

    def update(self, table, payload, record_id):
        assert table == "school_bank_accounts"
        self.update_payload = payload.copy()
        self.existing[0] = {**self.existing[0], **payload}
        return self.existing[0]


def make_user(school_id=SCHOOL_ID):
    return SimpleNamespace(
        school_id=school_id,
        user_id=USER_ID,
        role="school_admin",
        email="admin@example.com",
        full_name="School Admin",
    )


def make_admin():
    return SimpleNamespace(
        user_id=UUID("ffffffff-ffff-ffff-ffff-ffffffffffff"),
        email="platform@example.com",
        full_name="Platform Admin",
    )


def make_create_body(**overrides):
    fields = {
        "bank_code": "058",
        "account_number": ACCOUNT_NUMBER,
        "bank_name": "Guaranty Trust Bank",
        "account_name": "Bright Future Academy",
    }
    fields.update(overrides)
    return BankAccountCreateRequest(**fields)


def make_existing_verified(key_mode="live"):
    return {
        "id": str(BANK_ID),
        "school_id": str(SCHOOL_ID),
        "bank_name": "Guaranty Trust Bank",
        "bank_code": "058",
        "account_number": ACCOUNT_NUMBER,
        "account_name": "Bright Future Academy",
        "paystack_subaccount_code": "ACCT_old",
        "paystack_subaccount_id": 123,
        "is_verified": True,
        "verification_status": "verified",
        "verification_source": "paystack_resolve",
        "verification_key_mode": key_mode,
        "verification_reason": None,
        "created_at": "2026-01-01T00:00:00+00:00",
        "updated_at": "2026-01-01T00:00:00+00:00",
    }


def set_keys(monkeypatch, primary=SECRET_KEY, test=""):
    monkeypatch.setattr(bank_account.settings, "PAYSTACK_SECRET_KEY", primary)
    monkeypatch.setattr(bank_account.settings, "PAYSTACK_TEST_SECRET_KEY", test)


def install_http_mock(monkeypatch, handler):
    """Route every HTTPX request made by the endpoint through MockTransport."""
    original_client = httpx.AsyncClient
    transport = httpx.MockTransport(handler)

    def mock_client(*args, **kwargs):
        kwargs["transport"] = transport
        return original_client(*args, **kwargs)

    monkeypatch.setattr(bank_account.httpx, "AsyncClient", mock_client)
    return transport


def paystack_success_handler(request):
    if request.url.path.endswith("/bank/resolve"):
        return httpx.Response(
            200,
            json={
                "status": True,
                "data": {
                    "account_number": request.url.params.get("account_number"),
                    "account_name": "Resolved Academy Account",
                },
            },
        )
    if request.url.path.endswith("/bank"):
        return httpx.Response(
            200,
            json={"status": True, "data": [{"code": "058", "name": "Guaranty Trust Bank"}]},
        )
    raise AssertionError(f"Unexpected mocked Paystack request: {request.method} {request.url.path}")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("primary", "test", "expected_mode", "expected_key"),
    [
        ("", "sk_test_sandbox_only", "test", "sk_test_sandbox_only"),
        (SECRET_KEY, "sk_test_fallback", "live", SECRET_KEY),
    ],
)
async def test_http_resolve_runs_with_test_or_live_key_while_online_payments_are_off(
    monkeypatch, primary, test, expected_mode, expected_key,
):
    db = FakeBankDB()
    db_scopes = []
    monkeypatch.setattr(bank_account, "SchoolDB", lambda school_id: (db_scopes.append(school_id) or db))
    monkeypatch.setattr(bank_account.settings, "PAYSTACK_ENABLED", False)
    monkeypatch.setattr(bank_account, "online_payments_enabled", lambda school_id, **kwargs: False)
    set_keys(monkeypatch, primary=primary, test=test)
    requests = []

    def handler(request):
        requests.append(request)
        return paystack_success_handler(request)

    install_http_mock(monkeypatch, handler)
    result = await bank_account.create_bank_account(make_create_body(), make_user())

    assert result.data.is_verified is True
    assert result.data.verification_source == "paystack_resolve"
    assert result.data.verification_key_mode == expected_mode
    assert db.insert_payload["verification_source"] == "paystack_resolve"
    assert db.insert_payload["verification_key_mode"] == expected_mode
    assert db.insert_payload["paystack_subaccount_code"] is None
    assert db_scopes == [str(SCHOOL_ID)]
    resolve_requests = [request for request in requests if request.url.path.endswith("/bank/resolve")]
    assert len(resolve_requests) == 1
    assert resolve_requests[0].headers["Authorization"] == f"Bearer {expected_key}"


@pytest.mark.asyncio
async def test_missing_paystack_key_saves_unverified_with_clear_message_and_no_http(monkeypatch):
    db = FakeBankDB()
    monkeypatch.setattr(bank_account, "SchoolDB", lambda school_id: db)
    monkeypatch.setattr(bank_account, "online_payments_enabled", lambda school_id, **kwargs: False)
    set_keys(monkeypatch, primary="", test="")
    calls = []

    def forbidden_request(request):
        calls.append(request)
        raise AssertionError("Paystack must not be called without a configured key")

    install_http_mock(monkeypatch, forbidden_request)
    result = await bank_account.create_bank_account(make_create_body(), make_user())

    assert result.data.is_verified is False
    assert result.data.verification_status == "unverified"
    assert result.data.verification_reason == result.message
    assert "No Paystack secret key is configured" in result.message
    assert db.insert_payload["verification_source"] is None
    assert db.insert_payload["verification_key_mode"] is None
    assert calls == []


@pytest.mark.asyncio
@pytest.mark.parametrize("status_code", [401, 403, 429, 500, 503])
async def test_provider_auth_rate_limit_and_server_errors_save_unverified_safely(
    monkeypatch, caplog, status_code,
):
    db = FakeBankDB()
    monkeypatch.setattr(bank_account, "SchoolDB", lambda school_id: db)
    monkeypatch.setattr(bank_account, "online_payments_enabled", lambda school_id, **kwargs: False)
    set_keys(monkeypatch)

    def handler(request):
        assert request.url.path.endswith("/bank/resolve")
        return httpx.Response(
            status_code,
            json={"message": f"{SECRET_KEY} {ACCOUNT_NUMBER} must never escape"},
        )

    install_http_mock(monkeypatch, handler)
    result = await bank_account.create_bank_account(make_create_body(), make_user())

    assert result.data.is_verified is False
    assert result.data.verification_status == "unverified"
    assert result.data.verification_reason == result.message
    assert db.insert_payload["verification_source"] is None
    assert SECRET_KEY not in result.message
    assert ACCOUNT_NUMBER not in result.message
    assert SECRET_KEY not in caplog.text
    assert ACCOUNT_NUMBER not in caplog.text
    assert "****6789" in caplog.text


@pytest.mark.asyncio
async def test_paystack_timeout_saves_unverified_and_redacts_exception(caplog, monkeypatch):
    db = FakeBankDB()
    monkeypatch.setattr(bank_account, "SchoolDB", lambda school_id: db)
    monkeypatch.setattr(bank_account, "online_payments_enabled", lambda school_id, **kwargs: False)
    set_keys(monkeypatch)

    def handler(request):
        raise httpx.ReadTimeout(f"{SECRET_KEY} {ACCOUNT_NUMBER} timeout details")

    install_http_mock(monkeypatch, handler)
    result = await bank_account.create_bank_account(make_create_body(), make_user())

    assert result.data.is_verified is False
    assert result.data.verification_status == "unverified"
    assert "timed out" in result.message
    assert SECRET_KEY not in result.message
    assert ACCOUNT_NUMBER not in result.message
    assert SECRET_KEY not in caplog.text
    assert ACCOUNT_NUMBER not in caplog.text
    assert "****6789" in caplog.text


@pytest.mark.asyncio
async def test_changed_account_and_bank_code_are_resolved_again_and_reset(monkeypatch):
    db = FakeBankDB(existing=[make_existing_verified()])
    monkeypatch.setattr(bank_account, "SchoolDB", lambda school_id: db)
    monkeypatch.setattr(bank_account, "online_payments_enabled", lambda school_id, **kwargs: False)
    monkeypatch.setattr(bank_account, "log_activity", _noop_activity)
    set_keys(monkeypatch)
    requests = []

    def handler(request):
        requests.append(request)
        return paystack_success_handler(request)

    install_http_mock(monkeypatch, handler)
    result = await bank_account.update_bank_account(
        BankAccountUpdateRequest(bank_code="044", account_number="0987654321"),
        make_user(),
    )

    resolve = next(request for request in requests if request.url.path.endswith("/bank/resolve"))
    assert resolve.url.params["bank_code"] == "044"
    assert resolve.url.params["account_number"] == "0987654321"
    assert result.data.is_verified is True
    assert result.data.verification_source == "paystack_resolve"
    assert db.update_payload["bank_code"] == "044"
    assert db.update_payload["account_number"] == "0987654321"
    assert db.update_payload["paystack_subaccount_code"] is None


async def _noop_activity(**kwargs):
    return None


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("key_mode", "primary", "test"),
    [
        ("live", SECRET_KEY, ""),
        ("test", "", "sk_test_current"),
    ],
)
async def test_unchanged_verified_live_or_test_record_is_not_resolved_again(
    monkeypatch, key_mode, primary, test,
):
    db = FakeBankDB(existing=[make_existing_verified(key_mode)])
    monkeypatch.setattr(bank_account, "SchoolDB", lambda school_id: db)
    set_keys(monkeypatch, primary=primary, test=test)
    requests = []

    def forbidden_request(request):
        requests.append(request)
        raise AssertionError("Unchanged verified details must not call Paystack")

    install_http_mock(monkeypatch, forbidden_request)
    result = await bank_account.update_bank_account(BankAccountUpdateRequest(), make_user())

    assert result.message == "No changes detected."
    assert result.data.is_verified is True
    assert result.data.verification_key_mode == key_mode
    assert db.update_payload is None
    assert requests == []


@pytest.mark.asyncio
async def test_platform_bank_resolve_returns_safe_error_on_paystack_auth_failure(monkeypatch, caplog):
    set_keys(monkeypatch)

    def handler(request):
        return httpx.Response(
            401,
            json={"message": f"{SECRET_KEY} {ACCOUNT_NUMBER} provider response"},
        )

    install_http_mock(monkeypatch, handler)
    with pytest.raises(HTTPException) as exc:
        await platform_admin.resolve_bank_account(
            account_number=ACCOUNT_NUMBER,
            bank_code="058",
            admin=make_admin(),
        )

    assert exc.value.status_code == 503
    assert SECRET_KEY not in exc.value.detail
    assert ACCOUNT_NUMBER not in exc.value.detail
    assert SECRET_KEY not in caplog.text
    assert ACCOUNT_NUMBER not in caplog.text


@pytest.mark.asyncio
async def test_school_read_and_write_are_scoped_to_jwt_school_not_extra_body_field(monkeypatch):
    db = FakeBankDB()
    scopes = []

    def school_db(school_id):
        scopes.append(school_id)
        return db

    monkeypatch.setattr(bank_account, "SchoolDB", school_db)
    monkeypatch.setattr(bank_account, "online_payments_enabled", lambda school_id, **kwargs: False)
    set_keys(monkeypatch, primary="", test="")
    install_http_mock(monkeypatch, lambda request: (_ for _ in ()).throw(AssertionError("unexpected HTTP")))

    body = BankAccountCreateRequest.model_validate({
        "bank_code": "058",
        "account_number": ACCOUNT_NUMBER,
        "bank_name": "Guaranty Trust Bank",
        "account_name": "Bright Future Academy",
        "school_id": str(OTHER_SCHOOL_ID),
    })
    assert "school_id" not in body.model_dump()

    created = await bank_account.create_bank_account(body, make_user(SCHOOL_ID))
    read = await bank_account.get_bank_account(make_user(SCHOOL_ID))

    assert created.data.school_id == SCHOOL_ID
    assert read.data.school_id == SCHOOL_ID
    assert scopes == [str(SCHOOL_ID), str(SCHOOL_ID)]
    assert str(OTHER_SCHOOL_ID) not in scopes
