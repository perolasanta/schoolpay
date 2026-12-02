import pytest

from app.core.config import settings
from app.services import notification_service
from app.services.notification_service import TermiiCredentials, _send_termii
from app.utils import whatsapp_cloud
from app.utils.notification_guard import (
    STAGING_ALLOWLIST_STATUS,
    allowed_recipients,
    is_recipient_allowed,
)


class _FakeTermiiResponse:
    status_code = 200
    text = '{"code": "ok"}'

    def json(self):
        return {"code": "ok", "message_id": "mid-1"}


class _FakeTermiiClient:
    is_closed = False

    def __init__(self):
        self.calls = []

    async def post(self, url, json, timeout):
        self.calls.append({"url": url, "json": json, "timeout": timeout})
        return _FakeTermiiResponse()


class _FakeMetaResponse:
    status_code = 200
    text = '{"messages": [{"id": "wamid.1"}]}'

    def json(self):
        return {"messages": [{"id": "wamid.1"}]}


class _FakeMetaClient:
    def __init__(self, *args, **kwargs):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False

    async def post(self, url, json, headers):
        return _FakeMetaResponse()


def _credentials() -> TermiiCredentials:
    return TermiiCredentials(api_key="test-key", sender_id="SchoolPay", is_school_key=False)


def test_allowlist_is_normalized_with_existing_phone_normalizer(monkeypatch):
    monkeypatch.setattr(settings, "ENVIRONMENT", "staging")
    monkeypatch.setattr(
        settings, "NOTIFY_ALLOWLIST", "08012345678, +234 809 876 5432"
    )

    assert allowed_recipients() == {"2348012345678", "2348098765432"}
    assert is_recipient_allowed("08012345678") is True
    assert is_recipient_allowed("+2348012345678") is True
    assert is_recipient_allowed("08000000000") is False


@pytest.mark.asyncio
async def test_termii_allowed_recipient_is_sent(monkeypatch):
    monkeypatch.setattr(settings, "ENVIRONMENT", "staging")
    monkeypatch.setattr(settings, "NOTIFY_ALLOWLIST", "08012345678")
    fake_client = _FakeTermiiClient()
    monkeypatch.setattr(notification_service, "get_http_client", lambda: fake_client)

    result = await _send_termii(
        "generic", "+2348012345678", "Hello", _credentials()
    )

    assert result.status == "ok"
    assert len(fake_client.calls) == 1


@pytest.mark.asyncio
async def test_termii_blocked_recipient_is_skipped_and_not_sent(monkeypatch):
    monkeypatch.setattr(settings, "ENVIRONMENT", "staging")
    monkeypatch.setattr(settings, "NOTIFY_ALLOWLIST", "08012345678")
    fake_client = _FakeTermiiClient()
    monkeypatch.setattr(notification_service, "get_http_client", lambda: fake_client)

    result = await _send_termii(
        "generic", "08099999999", "Hello", _credentials()
    )

    assert result.status == STAGING_ALLOWLIST_STATUS
    assert fake_client.calls == []


@pytest.mark.asyncio
async def test_empty_allowlist_sends_to_nobody_in_staging(monkeypatch):
    monkeypatch.setattr(settings, "ENVIRONMENT", "staging")
    monkeypatch.setattr(settings, "NOTIFY_ALLOWLIST", "")
    fake_client = _FakeTermiiClient()
    monkeypatch.setattr(notification_service, "get_http_client", lambda: fake_client)

    result = await _send_termii(
        "generic", "08012345678", "Hello", _credentials()
    )

    assert result.status == STAGING_ALLOWLIST_STATUS
    assert fake_client.calls == []


@pytest.mark.asyncio
async def test_production_ignores_allowlist_and_sends(monkeypatch):
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    monkeypatch.setattr(settings, "NOTIFY_ALLOWLIST", "")
    fake_client = _FakeTermiiClient()
    monkeypatch.setattr(notification_service, "get_http_client", lambda: fake_client)

    result = await _send_termii(
        "generic", "08099999999", "Hello", _credentials()
    )

    assert result.status == "ok"
    assert len(fake_client.calls) == 1


@pytest.mark.asyncio
async def test_meta_cloud_blocked_recipient_is_skipped(monkeypatch):
    monkeypatch.setattr(settings, "ENVIRONMENT", "staging")
    monkeypatch.setattr(settings, "NOTIFY_ALLOWLIST", "")
    monkeypatch.setattr(settings, "WHATSAPP_CLOUD_ACCESS_TOKEN", "token")
    monkeypatch.setattr(settings, "WHATSAPP_CLOUD_PHONE_NUMBER_ID", "phone-id")

    result = await whatsapp_cloud.send_whatsapp_template(
        "2348012345678", "payment_receipt", []
    )

    assert result.status == STAGING_ALLOWLIST_STATUS


@pytest.mark.asyncio
async def test_meta_cloud_allowed_recipient_is_sent(monkeypatch):
    monkeypatch.setattr(settings, "ENVIRONMENT", "staging")
    monkeypatch.setattr(settings, "NOTIFY_ALLOWLIST", "08012345678")
    monkeypatch.setattr(settings, "WHATSAPP_CLOUD_ACCESS_TOKEN", "token")
    monkeypatch.setattr(settings, "WHATSAPP_CLOUD_PHONE_NUMBER_ID", "phone-id")
    monkeypatch.setattr(whatsapp_cloud.httpx, "AsyncClient", _FakeMetaClient)

    result = await whatsapp_cloud.send_whatsapp_template(
        "+2348012345678", "payment_receipt", []
    )

    assert result.status == "sent"


@pytest.mark.asyncio
async def test_meta_cloud_production_ignores_empty_allowlist(monkeypatch):
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    monkeypatch.setattr(settings, "NOTIFY_ALLOWLIST", "")
    monkeypatch.setattr(settings, "WHATSAPP_CLOUD_ACCESS_TOKEN", "token")
    monkeypatch.setattr(settings, "WHATSAPP_CLOUD_PHONE_NUMBER_ID", "phone-id")
    monkeypatch.setattr(whatsapp_cloud.httpx, "AsyncClient", _FakeMetaClient)

    result = await whatsapp_cloud.send_whatsapp_template(
        "2348012345678", "payment_receipt", []
    )

    assert result.status == "sent"