from types import SimpleNamespace
from uuid import UUID

import pytest
from fastapi import FastAPI, HTTPException, Response
from fastapi.testclient import TestClient

from app.api.v1.endpoints import modules, platform_modules
from app.core import module_guard
from app.core.security import get_current_user
from app.services import module_service
from tests.test_module_service import (
    PLATFORM_USER,
    SCHOOL_A,
    SCHOOL_B,
    FakeClient,
    iso,
    make_row,
)


def school_user(school_id=SCHOOL_A, role="school_admin"):
    return SimpleNamespace(
        school_id=UUID(school_id), user_id=UUID(PLATFORM_USER), role=role
    )


def platform_user(role="platform_admin"):
    return SimpleNamespace(
        school_id=UUID("00000000-0000-0000-0000-000000000000"),
        user_id=UUID(PLATFORM_USER),
        role=role,
    )


class FakeSchoolDB:
    def __init__(self, client, school_id):
        self.client = client
        self.school_id = school_id

    def select(self, table, columns="*"):
        query = self.client.table(table).select(columns)
        return query.eq("school_id", self.school_id)


def client_for(user):
    """Real FastAPI dependency resolution, with the JWT user overridden."""
    app = FastAPI()
    app.include_router(modules.router, prefix="/api/v1")
    app.include_router(platform_modules.router, prefix="/api/v1")
    app.dependency_overrides[get_current_user] = lambda: user
    return TestClient(app)


@pytest.fixture
def wire(monkeypatch):
    client = FakeClient()
    client.rows["schools"] = [{"id": SCHOOL_A}, {"id": SCHOOL_B}]
    monkeypatch.setattr(module_service, "supabase_admin", client)
    monkeypatch.setattr(platform_modules, "supabase_admin", client)
    monkeypatch.setattr(modules, "SchoolDB", lambda school_id: FakeSchoolDB(client, school_id))

    logged = []

    async def record(**kwargs):
        logged.append(kwargs)

    monkeypatch.setattr(modules, "log_activity", record)
    monkeypatch.setattr(module_service, "log_activity", record)
    return client, logged


@pytest.mark.asyncio
async def test_platform_read_guard_allows_both_platform_roles():
    for role in ("platform_admin", "platform_support"):
        assert (await platform_modules.require_platform_read(platform_user(role))).role == role


@pytest.mark.asyncio
async def test_platform_read_guard_rejects_school_users():
    with pytest.raises(HTTPException) as exc:
        await platform_modules.require_platform_read(school_user())
    assert exc.value.status_code == 403
    assert "platform_access_required" in exc.value.detail


@pytest.mark.asyncio
async def test_platform_write_guard_rejects_support():
    with pytest.raises(HTTPException) as exc:
        await platform_modules.require_platform_write(platform_user("platform_support"))
    assert exc.value.status_code == 403
    assert "platform_admin_required" in exc.value.detail


def test_platform_write_endpoints_reject_support_without_db_writes(wire):
    fake_db, logged = wire
    client = client_for(platform_user("platform_support"))
    base = f"/api/v1/platform/schools/{SCHOOL_A}/modules/report_cards"

    for path, body in (
        ("activate", {"payment_reference": "BANK-1"}),
        ("suspend", {}),
        ("extend-trial", {"days": 7}),
    ):
        response = client.post(f"{base}/{path}", json=body)
        assert response.status_code == 403
        assert "platform_admin_required" in response.json()["detail"]

    assert fake_db.rows["school_modules"] == []
    assert logged == []


def test_platform_write_endpoint_rejects_school_jwt(wire):
    client = client_for(school_user())
    response = client.post(
        f"/api/v1/platform/schools/{SCHOOL_A}/modules/report_cards/activate",
        json={"payment_reference": "BANK-1"},
    )
    assert response.status_code == 403
    assert "platform_admin_required" in response.json()["detail"]


def test_invalid_module_key_returns_400(wire):
    client = client_for(platform_user())
    response = client.post(
        f"/api/v1/platform/schools/{SCHOOL_A}/modules/subjects/activate",
        json={"payment_reference": "BANK-1"},
    )
    assert response.status_code == 400
    assert "module_unknown" in response.json()["detail"]


def test_platform_read_endpoint_allows_support_and_rejects_school_users(wire):
    client = client_for(platform_user("platform_support"))
    response = client.get(f"/api/v1/platform/schools/{SCHOOL_A}/modules")
    assert response.status_code == 200

    school_client = client_for(school_user())
    response = school_client.get(f"/api/v1/platform/schools/{SCHOOL_A}/modules")
    assert response.status_code == 403
    assert "platform_access_required" in response.json()["detail"]


@pytest.mark.asyncio
async def test_platform_admin_can_list_activate_suspend_and_extend(wire):
    client, logged = wire
    admin = platform_user()
    data = await platform_modules.list_school_modules(SCHOOL_A, admin)
    assert data.data[0]["module_key"] == "report_cards"
    assert data.data[0]["state"] == "locked"

    activated = await platform_modules.activate_school_module(
        SCHOOL_A, "report_cards",
        platform_modules.ActivateModuleRequest(
            payment_reference="BANK-123", amount=25000, note="Paid"
        ),
        admin,
    )
    assert activated.data["status"] == "active"
    assert module_service.get_module_access(SCHOOL_A, "report_cards") == {
        "state": "active", "watermark": False, "can_write": True,
    }

    suspended = await platform_modules.suspend_school_module(
        SCHOOL_A, "report_cards", platform_modules.SuspendModuleRequest(), admin
    )
    assert suspended.data["status"] == "suspended"

    extended = await platform_modules.extend_school_module_trial(
        SCHOOL_A, "report_cards", platform_modules.ExtendTrialRequest(days=14), admin
    )
    assert extended.data["status"] == "suspended"  # deliberate suspension preserved
    assert [event["action"] for event in logged] == [
        "module.activated", "module.suspended", "module.trial_extended",
    ]


@pytest.mark.asyncio
async def test_school_cannot_see_or_modify_another_schools_modules(wire):
    client, logged = wire
    client.rows["school_modules"].append(
        make_row(school_id=SCHOOL_B, status="active", payment_reference="B-SECRET")
    )

    result = await modules.list_modules(school_user(SCHOOL_A))
    assert result.data[0]["state"] == "locked"
    assert result.data[0]["payment_reference"] is None

    result_b = await modules.list_modules(school_user(SCHOOL_B))
    assert result_b.data[0]["state"] == "active"
    assert result_b.data[0]["payment_reference"] == "B-SECRET"

    response = await modules.start_module_trial(
        "report_cards", Response(), school_user(SCHOOL_A)
    )
    assert response.data["state"] == "trial"
    assert len(client.rows["school_modules"]) == 2
    assert all(row["school_id"] in (SCHOOL_A, SCHOOL_B) for row in client.rows["school_modules"])
    assert [row for row in client.rows["school_modules"] if row["school_id"] == SCHOOL_B][0]["status"] == "active"
    assert logged[0]["school_id"] == SCHOOL_A


def test_start_trial_requires_school_admin(wire):
    client = client_for(school_user(role="bursar"))
    response = client.post("/api/v1/modules/report_cards/start-trial")
    assert response.status_code == 403
    assert "school_admin" in response.json()["detail"]


@pytest.mark.asyncio
async def test_school_trial_start_is_idempotent(wire):
    client, logged = wire
    client.rows["school_modules"].append(make_row(school_id=SCHOOL_A, status="active"))

    await modules.start_module_trial("report_cards", Response(), school_user(SCHOOL_A))
    await modules.start_module_trial("report_cards", Response(), school_user(SCHOOL_A))

    assert len(client.rows["school_modules"]) == 1
    assert client.rows["school_modules"][0]["status"] == "active"
    assert logged == []


@pytest.mark.asyncio
@pytest.mark.parametrize("key", ["subjects", "scores", "assessments", ""])
async def test_report_card_domain_keys_are_rejected(wire, key):
    with pytest.raises(HTTPException) as exc:
        await modules.start_module_trial(key, Response(), school_user())
    assert exc.value.status_code == 400


@pytest.mark.asyncio
async def test_school_start_trial_with_no_row_creates_trial(wire):
    client, logged = wire
    # No school_modules row exists for SCHOOL_A.
    assert client.rows["school_modules"] == []
    response = await modules.start_module_trial(
        "report_cards", Response(), school_user(SCHOOL_A)
    )
    assert response.data["state"] == "trial"
    assert response.data["can_write"] is True
    assert response.data["watermark"] is True
    assert response.data["trial_ends_at"] is not None
    assert len(client.rows["school_modules"]) == 1
    assert client.rows["school_modules"][0]["status"] == "trial"
    assert client.rows["school_modules"][0]["school_id"] == SCHOOL_A
    assert logged and logged[0]["action"] == "module.trial_started"
    assert logged[0]["school_id"] == SCHOOL_A


@pytest.mark.asyncio
async def test_start_trial_endpoint_rejects_unknown_module_key(wire):
    client, logged = wire
    with pytest.raises(HTTPException) as exc:
        await modules.start_module_trial(
            "not_a_module", Response(), school_user(SCHOOL_A)
        )
    assert exc.value.status_code == 400
    assert "module_unknown" in exc.value.detail
    assert len(client.rows["school_modules"]) == 0


@pytest.mark.asyncio
async def test_require_module_uses_jwt_school_id(monkeypatch):
    seen = []

    def fake_get(school_id, key):
        seen.append((str(school_id), key))
        return {"state": "trial", "watermark": True, "can_write": True}

    monkeypatch.setattr(module_guard, "get_module_access", fake_get)
    dependency = module_guard.require_module("report_cards", write=True)
    assert await dependency(school_user(SCHOOL_A)) == {
        "state": "trial", "watermark": True, "can_write": True,
    }
    assert seen == [(SCHOOL_A, "report_cards")]
