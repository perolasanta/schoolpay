from types import SimpleNamespace
from uuid import UUID

import httpx
import pytest
from fastapi import FastAPI, HTTPException
from pydantic import ValidationError

from app.api.v1.endpoints import bank_account
from app.core.security import CurrentUser, get_current_user
from app.schemas.bank_account import BankAccountResolveRequest

SCHOOL_ID = UUID("aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa")
OTHER_SCHOOL_ID = UUID("cccccccc-cccc-cccc-cccc-cccccccccccc")
USER_ID = UUID("bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb")
OTHER_USER_ID = UUID("dddddddd-dddd-dddd-dddd-dddddddddddd")
ACCOUNT_NUMBER = "0123456789"
SECRET_KEY = "sk_live_resolve_secret_never_expose"


@pytest.fixture(autouse=True)
def clear_resolve_limits():
    bank_account._RESOLVE_ATTEMPTS.clear()
    yield
    bank_account._RESOLVE_ATTEMPTS.clear()


def make_user(school_id=SCHOOL_ID, user_id=USER_ID, role="school_admin"):
    return SimpleNamespace(
        school_id=school_id,
        user_id=user_id,
        role=role,
        email="admin@example.com",
        full_name="School Admin",
    )


def resolve_body(**overrides):
    values = {"bank_code": "058", "account_number": ACCOUNT_NUMBER}
    values.update(overrides)
    return BankAccountResolveRequest(**values)


def install_transport(monkeypatch, handler):
    original_client = httpx.AsyncClient
    transport = httpx.MockTransport(handler)

    def mock_client(*args, **kwargs):
        kwargs["transport"] = transport
        return original_client(*args, **kwargs)

    monkeypatch.setattr(bank_account.httpx, "AsyncClient", mock_client)
    return transport


def set_keys(monkeypatch, primary=SECRET_KEY, test=""):
    monkeypatch.setattr(bank_account.settings, "PAYSTACK_SECRET_KEY", primary)
    monkeypatch.setattr(bank_account.settings, "PAYSTACK_TEST_SECRET_KEY", test)


@pytest.mark.asyncio
async def test_resolve_success_uses_mocktransport_and_returns_only_name_and_mode(monkeypatch):
    set_keys(monkeypatch)
    requests = []

    def handler(request):
        requests.append(request)
        return httpx.Response(200, json={"data": {"account_name": "Resolved School Account"}})

    install_transport(monkeypatch, handler)
    result = await bank_account.resolve_bank_account(resolve_body(), make_user())

    assert result.data.resolved is True
    assert result.data.account_name == "Resolved School Account"
    assert result.data.key_mode == "live"
    assert result.data.reason is None
    assert requests[0].headers["Authorization"] == f"Bearer {SECRET_KEY}"
    assert requests[0].url.params["account_number"] == ACCOUNT_NUMBER
    assert SECRET_KEY not in result.model_dump_json()
    assert ACCOUNT_NUMBER not in result.model_dump_json()


@pytest.mark.asyncio
async def test_resolve_without_key_returns_safe_failure_without_http(monkeypatch):
    set_keys(monkeypatch, primary="", test="")
    requests = []
    install_transport(monkeypatch, lambda request: requests.append(request))

    result = await bank_account.resolve_bank_account(resolve_body(), make_user())

    assert result.data.resolved is False
    assert result.data.key_mode is None
    assert result.data.reason == "no_key"
    assert requests == []


@pytest.mark.asyncio
async def test_invalid_paystack_key_is_sanitized_in_response_and_logs(monkeypatch, caplog):
    set_keys(monkeypatch)

    def handler(request):
        return httpx.Response(
            401,
            json={"message": f"Invalid credential {SECRET_KEY}; account {ACCOUNT_NUMBER}"},
        )

    install_transport(monkeypatch, handler)
    result = await bank_account.resolve_bank_account(resolve_body(), make_user())

    assert result.data.resolved is False
    assert result.data.reason == "invalid_key"
    assert SECRET_KEY not in result.model_dump_json()
    assert ACCOUNT_NUMBER not in result.model_dump_json()
    assert SECRET_KEY not in caplog.text
    assert ACCOUNT_NUMBER not in caplog.text


@pytest.mark.asyncio
async def test_paystack_daily_limit_is_distinguished_and_provider_text_is_hidden(monkeypatch, caplog):
    set_keys(monkeypatch)

    def handler(request):
        return httpx.Response(
            429,
            json={"message": f"Daily limit reached: {SECRET_KEY} {ACCOUNT_NUMBER}"},
        )

    install_transport(monkeypatch, handler)
    result = await bank_account.resolve_bank_account(resolve_body(), make_user())

    assert result.data.resolved is False
    assert result.data.reason == "lookup_limit_reached"
    assert SECRET_KEY not in result.model_dump_json()
    assert ACCOUNT_NUMBER not in result.model_dump_json()
    assert SECRET_KEY not in caplog.text
    assert ACCOUNT_NUMBER not in caplog.text


@pytest.mark.asyncio
async def test_resolve_timeout_returns_safe_failure_and_does_not_log_request_url(monkeypatch, caplog):
    set_keys(monkeypatch)

    def handler(request):
        raise httpx.ReadTimeout(f"timeout {SECRET_KEY} {ACCOUNT_NUMBER}")

    install_transport(monkeypatch, handler)
    result = await bank_account.resolve_bank_account(resolve_body(), make_user())

    assert result.data.resolved is False
    assert result.data.reason == "timeout"
    assert SECRET_KEY not in result.model_dump_json()
    assert ACCOUNT_NUMBER not in result.model_dump_json()
    assert SECRET_KEY not in caplog.text
    assert ACCOUNT_NUMBER not in caplog.text


@pytest.mark.asyncio
async def test_other_provider_errors_are_safe_and_never_500(monkeypatch, caplog):
    set_keys(monkeypatch)

    def handler(request):
        return httpx.Response(
            500,
            json={"message": f"Internal details {SECRET_KEY} {ACCOUNT_NUMBER}"},
        )

    install_transport(monkeypatch, handler)
    result = await bank_account.resolve_bank_account(resolve_body(), make_user())

    assert result.data.resolved is False
    assert result.data.reason == "provider_unavailable"
    assert SECRET_KEY not in result.model_dump_json()
    assert ACCOUNT_NUMBER not in result.model_dump_json()
    assert SECRET_KEY not in caplog.text
    assert ACCOUNT_NUMBER not in caplog.text


@pytest.mark.asyncio
async def test_resolve_request_rejects_non_ten_digit_numbers_and_unknown_banks():
    with pytest.raises(ValidationError):
        BankAccountResolveRequest(bank_code="058", account_number="123456789")
    with pytest.raises(ValidationError):
        BankAccountResolveRequest(bank_code="058", account_number="12345abcde")

    with pytest.raises(HTTPException) as exc:
        await bank_account.resolve_bank_account(
            BankAccountResolveRequest(bank_code="999", account_number=ACCOUNT_NUMBER),
            make_user(),
        )
    assert exc.value.status_code == 422
    assert "supported list" in exc.value.detail


def test_resolve_limiter_allows_ten_per_minute_and_is_per_user():
    for index in range(10):
        assert bank_account._take_resolve_rate_limit(str(USER_ID), now=100.0 + index) is True
    assert bank_account._take_resolve_rate_limit(str(USER_ID), now=109.5) is False
    assert bank_account._take_resolve_rate_limit(str(OTHER_USER_ID), now=109.5) is True
    assert bank_account._take_resolve_rate_limit(str(USER_ID), now=160.0) is True


@pytest.mark.asyncio
async def test_resolve_endpoint_stops_after_ten_requests_per_user(monkeypatch):
    set_keys(monkeypatch)
    requests = []

    def handler(request):
        requests.append(request)
        return httpx.Response(200, json={"data": {"account_name": "Resolved Account"}})

    install_transport(monkeypatch, handler)
    outcomes = [
        await bank_account.resolve_bank_account(resolve_body(), make_user())
        for _ in range(11)
    ]

    assert all(outcome.data.resolved for outcome in outcomes[:10])
    assert outcomes[10].data.resolved is False
    assert outcomes[10].data.reason == "rate_limit_exceeded"
    assert len(requests) == 10


@pytest.mark.asyncio
async def test_resolve_ignores_body_school_id_and_never_uses_school_database(monkeypatch):
    set_keys(monkeypatch)

    def forbidden_school_db(*args, **kwargs):
        raise AssertionError("Transient account lookup must not read or write school data")

    monkeypatch.setattr(bank_account, "SchoolDB", forbidden_school_db)
    monkeypatch.setattr(bank_account, "supabase_admin", forbidden_school_db)
    install_transport(
        monkeypatch,
        lambda request: httpx.Response(200, json={"data": {"account_name": "Verified Name"}}),
    )
    body = BankAccountResolveRequest.model_validate({
        "bank_code": "058",
        "account_number": ACCOUNT_NUMBER,
        "school_id": str(OTHER_SCHOOL_ID),
    })

    result = await bank_account.resolve_bank_account(body, make_user(school_id=SCHOOL_ID))

    assert "school_id" not in body.model_dump()
    assert result.data.account_name == "Verified Name"


@pytest.mark.asyncio
async def test_resolve_route_is_school_admin_only(monkeypatch):
    app = FastAPI()
    app.include_router(bank_account.router, prefix="/api/v1")
    app.include_router(bank_account.resolve_lookup_router, prefix="/api/v1")
    app.dependency_overrides[get_current_user] = lambda: CurrentUser(
        user_id=USER_ID,
        school_id=SCHOOL_ID,
        role="bursar",
        email="bursar@example.com",
        full_name="Bursar",
    )

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        for path in (
            "/api/v1/schools/bank-account/resolve",
            "/api/v1/bank-account/resolve",
        ):
            response = await client.post(
                path,
                json={"bank_code": "058", "account_number": ACCOUNT_NUMBER},
            )
            assert response.status_code == 403
            assert "school_admin" in response.json()["detail"]


@pytest.mark.asyncio
async def test_required_bank_account_resolve_path_uses_school_admin_jwt_and_sanitized_resolver(monkeypatch):
    asgi_client = httpx.AsyncClient
    set_keys(monkeypatch)
    install_transport(
        monkeypatch,
        lambda request: httpx.Response(
            200, json={"data": {"account_name": "Verified School Account"}}
        ),
    )
    app = FastAPI()
    app.include_router(bank_account.resolve_lookup_router, prefix="/api/v1")
    app.dependency_overrides[get_current_user] = lambda: CurrentUser(
        user_id=USER_ID,
        school_id=SCHOOL_ID,
        role="school_admin",
        email="admin@example.com",
        full_name="School Admin",
    )

    async with asgi_client(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.post(
            "/api/v1/bank-account/resolve",
            json={"bank_code": "058", "account_number": ACCOUNT_NUMBER},
        )

    assert response.status_code == 200
    payload = response.json()
    assert payload.get("data", {}).get("resolved") is True, payload
    assert payload.get("data", {}).get("account_name") == "Verified School Account"
    assert SECRET_KEY not in response.text
    assert ACCOUNT_NUMBER not in response.text
