from copy import deepcopy
from types import SimpleNamespace
from uuid import UUID

import httpx
import pytest
from fastapi import FastAPI

from app.api.v1.endpoints import platform_admin
from app.core.security import CurrentUser, get_current_user
from app.services import school_mode_service

SCHOOL_ID = UUID("aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa")
OTHER_SCHOOL_ID = UUID("cccccccc-cccc-cccc-cccc-cccccccccccc")
USER_ID = UUID("bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb")


class Result:
    def __init__(self, data, count=None):
        self.data = data
        self.count = len(data) if count is None else count


class FakeQuery:
    def __init__(self, client, table):
        self.client = client
        self.table_name = table
        self.filters = []
        self.operation = "select"
        self.payload = None
        self.count_requested = False

    def select(self, *_args, **kwargs):
        self.count_requested = kwargs.get("count") == "exact"
        return self

    def eq(self, key, value):
        self.filters.append((key, str(value)))
        return self

    def limit(self, _count):
        return self

    def order(self, *_args, **_kwargs):
        return self

    def update(self, payload):
        self.operation = "update"
        self.payload = dict(payload)
        return self

    def execute(self):
        rows = self.client.tables.setdefault(self.table_name, [])
        matching = [
            row for row in rows
            if all(str(row.get(key)) == value for key, value in self.filters)
        ]
        if self.operation == "update":
            for row in matching:
                row.update(self.payload)
        data = [deepcopy(row) for row in matching]
        return Result(data, count=len(matching) if self.count_requested else None)


class FakeSupabase:
    def __init__(self, **tables):
        self.tables = tables

    def table(self, name):
        return FakeQuery(self, name)


def make_user(role="platform_admin", *, platform_admin_flag=True):
    return CurrentUser(
        user_id=USER_ID,
        school_id=UUID("00000000-0000-0000-0000-000000000000"),
        role=role,
        email="platform@example.com",
        full_name="Platform User",
        is_platform_admin=platform_admin_flag,
    )


def install_app(user):
    app = FastAPI()
    app.include_router(platform_admin.router, prefix="/api/v1")
    app.dependency_overrides[get_current_user] = lambda: user
    return app


def school_rows(flag=True):
    return [
        {
            "id": str(SCHOOL_ID),
            "name": "Test School",
            "online_payments_enabled": flag,
            "termii_api_key": "school_termii_secret_never_return",
        },
        {"id": str(OTHER_SCHOOL_ID), "name": "Other School", "online_payments_enabled": False},
    ]


@pytest.mark.asyncio
async def test_online_payments_write_is_admin_only_and_audits_actor_and_values(monkeypatch):
    db = FakeSupabase(schools=school_rows(flag=False))
    monkeypatch.setattr(platform_admin, "supabase_admin", db)
    events = []

    async def record_activity(**kwargs):
        events.append(kwargs)

    monkeypatch.setattr(platform_admin, "log_activity", record_activity)
    app = install_app(make_user("platform_admin", platform_admin_flag=True))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.post(
            f"/api/v1/platform/schools/{SCHOOL_ID}/online-payments",
            json={"enabled": True, "school_id": str(OTHER_SCHOOL_ID)},
        )

    assert response.status_code == 200
    assert response.json()["data"] == {"online_payments_enabled": True}
    assert "school_termii_secret_never_return" not in response.text
    assert db.tables["schools"][0]["online_payments_enabled"] is True
    assert db.tables["schools"][1]["online_payments_enabled"] is False
    assert len(events) == 1
    event = events[0]
    assert event["school_id"] == str(SCHOOL_ID)
    assert event["user_id"] == str(USER_ID)
    assert event["action"] == "school.online_payments_toggled"
    assert event["metadata"]["actor_id"] == str(USER_ID)
    assert event["metadata"]["actor_email"] == "platform@example.com"
    assert event["metadata"]["old"] is False
    assert event["metadata"]["new"] is True


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "user",
    [
        make_user("platform_support", platform_admin_flag=False),
        make_user("school_admin", platform_admin_flag=False),
    ],
)
async def test_platform_support_and_school_admin_cannot_write(user, monkeypatch):
    db = FakeSupabase(schools=school_rows(flag=False))
    monkeypatch.setattr(platform_admin, "supabase_admin", db)
    app = install_app(user)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.post(
            f"/api/v1/platform/schools/{SCHOOL_ID}/online-payments",
            json={"enabled": True},
        )

    assert response.status_code == 403
    assert db.tables["schools"][0]["online_payments_enabled"] is False


@pytest.mark.asyncio
async def test_online_payments_missing_school_is_not_written_or_audited(monkeypatch):
    db = FakeSupabase(schools=school_rows(flag=False))
    monkeypatch.setattr(platform_admin, "supabase_admin", db)
    events = []

    async def record_activity(**kwargs):
        events.append(kwargs)

    monkeypatch.setattr(platform_admin, "log_activity", record_activity)
    app = install_app(make_user())
    unknown_id = UUID("eeeeeeee-eeee-eeee-eeee-eeeeeeeeeeee")
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.post(
            f"/api/v1/platform/schools/{unknown_id}/online-payments",
            json={"enabled": True},
        )

    assert response.status_code == 404
    assert events == []
    assert db.tables["schools"][0]["online_payments_enabled"] is False
    assert db.tables["schools"][1]["online_payments_enabled"] is False


def test_effective_payment_gate_requires_global_school_and_verified_bank(monkeypatch):
    db = FakeSupabase(
        schools=[{"id": str(SCHOOL_ID), "online_payments_enabled": True}],
        school_bank_accounts=[{
            "school_id": str(SCHOOL_ID),
            "is_verified": True,
            "verification_status": "verified",
        }],
    )
    monkeypatch.setattr(school_mode_service, "supabase_admin", db)
    monkeypatch.setattr(school_mode_service.settings, "PAYSTACK_ENABLED", True)
    assert school_mode_service.online_payments_enabled(str(SCHOOL_ID)) is True

    db.tables["school_bank_accounts"][0]["is_verified"] = False
    assert school_mode_service.online_payments_enabled(str(SCHOOL_ID)) is False

    db.tables["school_bank_accounts"][0]["is_verified"] = True
    db.tables["schools"][0]["online_payments_enabled"] = False
    assert school_mode_service.online_payments_enabled(str(SCHOOL_ID)) is False

    db.tables["schools"][0]["online_payments_enabled"] = True
    monkeypatch.setattr(school_mode_service.settings, "PAYSTACK_ENABLED", False)
    assert school_mode_service.online_payments_enabled(str(SCHOOL_ID)) is False


def test_freshly_verified_bank_can_be_used_for_subaccount_before_persistence(monkeypatch):
    db = FakeSupabase(schools=[{"id": str(SCHOOL_ID), "online_payments_enabled": True}])
    monkeypatch.setattr(school_mode_service, "supabase_admin", db)
    monkeypatch.setattr(school_mode_service.settings, "PAYSTACK_ENABLED", True)
    assert school_mode_service.online_payments_enabled(
        str(SCHOOL_ID), bank_account_is_verified=True
    ) is True


@pytest.mark.asyncio
async def test_platform_support_can_read_redacted_school_detail_with_key_mode(monkeypatch):
    db = FakeSupabase(
        schools=[{
            "id": str(SCHOOL_ID),
            "name": "Test School",
            "email": "school@example.com",
            "termii_api_key": "school_termii_secret_never_return",
            "online_payments_enabled": True,
            "subscription_status": "active",
            "mode": "live",
        }],
        platform_subscriptions=[],
        users=[],
        payments=[],
        school_bank_accounts=[{
            "school_id": str(SCHOOL_ID),
            "bank_name": "Test Bank",
            "account_name": "Account Holder",
            "account_number": "1234567890",
            "paystack_subaccount_code": "ACCT_secretish",
            "is_verified": True,
            "verification_status": "verified",
        }],
    )
    monkeypatch.setattr(platform_admin, "supabase_admin", db)
    monkeypatch.setattr(platform_admin, "_configured_paystack_key", lambda: ("sk_live_hidden", "live"))
    monkeypatch.setattr(platform_admin, "online_payments_enabled", lambda _school_id: True)
    monkeypatch.setattr(platform_admin.settings, "PAYSTACK_ENABLED", True)

    result = await platform_admin.get_school_detail(
        str(SCHOOL_ID), make_user("platform_support", platform_admin_flag=False)
    )

    assert result["school"]["online_payments_enabled"] is True
    assert result["school"]["key_mode"] == "live"
    assert result["school"]["effective_online_payments_enabled"] is True
    assert result["paystack_enabled"] is True
    assert result["read_only"] is True
    assert result["total_payments_processed"] is None
    assert "account_number" not in result["bank_account"]
    assert "paystack_subaccount_code" not in result["bank_account"]
    assert "sk_live_hidden" not in repr(result)
    assert "school_termii_secret_never_return" not in repr(result)


@pytest.mark.asyncio
async def test_generic_school_patch_cannot_bypass_the_audited_online_payments_route(monkeypatch):
    db = FakeSupabase(schools=school_rows(flag=False))
    monkeypatch.setattr(platform_admin, "supabase_admin", db)
    app = install_app(make_user())
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.patch(
            f"/api/v1/platform/schools/{SCHOOL_ID}",
            json={"online_payments_enabled": True},
        )

    assert response.status_code == 400
    assert db.tables["schools"][0]["online_payments_enabled"] is False


@pytest.mark.asyncio
async def test_generic_school_patch_redacts_school_credentials(monkeypatch):
    db = FakeSupabase(schools=school_rows(flag=False))
    monkeypatch.setattr(platform_admin, "supabase_admin", db)
    app = install_app(make_user())
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.patch(
            f"/api/v1/platform/schools/{SCHOOL_ID}",
            json={"name": "Renamed School"},
        )

    assert response.status_code == 200
    assert response.json()["data"]["name"] == "Renamed School"
    assert "school_termii_secret_never_return" not in response.text
