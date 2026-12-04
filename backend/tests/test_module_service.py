from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.core import config
from app.services import module_service

SCHOOL_A = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
SCHOOL_B = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
PLATFORM_USER = "cccccccc-cccc-cccc-cccc-cccccccccccc"


class FakeResult:
    def __init__(self, data):
        self.data = data


class FakeQuery:
    def __init__(self, client, table, operation, payload=None):
        self.client = client
        self.table = table
        self.operation = operation
        self.payload = payload or {}
        self.filters = {}
        self.limit_count = None

    def eq(self, column, value):
        self.filters[column] = value
        return self

    def limit(self, count):
        self.limit_count = count
        return self

    def _matching(self):
        rows = self.client.rows[self.table]
        return [
            row for row in rows
            if all(str(row.get(key)) == str(value) for key, value in self.filters.items())
        ]

    def execute(self):
        if self.operation == "select":
            rows = [dict(row) for row in self._matching()]
            if self.limit_count is not None:
                rows = rows[:self.limit_count]
            return FakeResult(rows)

        if self.operation in ("insert", "upsert"):
            payload = dict(self.payload)
            payload.setdefault("id", str(uuid4()))
            if self.operation == "upsert" and any(
                row.get("school_id") == payload.get("school_id")
                and row.get("module_key") == payload.get("module_key")
                for row in self.client.rows[self.table]
            ):
                return FakeResult([])
            self.client.rows[self.table].append(payload)
            self.client.calls.append((self.operation, self.table, dict(payload)))
            return FakeResult([dict(payload)])

        if self.operation == "update":
            updated = []
            for row in self._matching():
                row.update(self.payload)
                updated.append(dict(row))
            self.client.calls.append(("update", self.table, dict(self.payload), dict(self.filters)))
            return FakeResult(updated)

        raise AssertionError(f"Unexpected operation: {self.operation}")


class FakeTable:
    def __init__(self, client, name):
        self.client = client
        self.name = name

    def select(self, columns="*"):
        return FakeQuery(self.client, self.name, "select")

    def insert(self, payload, **kwargs):
        return FakeQuery(self.client, self.name, "insert", payload)

    def upsert(self, payload, **kwargs):
        return FakeQuery(self.client, self.name, "upsert", payload)

    def update(self, payload, **kwargs):
        return FakeQuery(self.client, self.name, "update", payload)


class FakeClient:
    def __init__(self, rows=None):
        self.rows = rows or {"school_modules": [], "schools": []}
        self.calls = []

    def table(self, name):
        return FakeTable(self, name)


def iso(days_from_now):
    return (datetime.now(timezone.utc) + timedelta(days=days_from_now)).isoformat()


def make_row(school_id=SCHOOL_A, status="trial", ends_at=None, **kwargs):
    row = {
        "id": str(uuid4()),
        "school_id": school_id,
        "module_key": "report_cards",
        "status": status,
        "trial_started_at": iso(-5),
        "trial_ends_at": ends_at,
    }
    row.update(kwargs)
    return row


@pytest.fixture
def client(monkeypatch):
    fake = FakeClient()
    monkeypatch.setattr(module_service, "supabase_admin", fake)
    return fake


@pytest.fixture
def activity(monkeypatch):
    events = []

    async def record(**kwargs):
        events.append(kwargs)

    monkeypatch.setattr(module_service, "log_activity", record)
    return events


@pytest.mark.parametrize(
    "row,expected",
    [
        (None, {"state": "locked", "watermark": True, "can_write": False}),
        (make_row(status="trial", ends_at=iso(10)), {"state": "trial", "watermark": True, "can_write": True}),
        (make_row(status="trial", ends_at=iso(-1)), {"state": "trial_expired", "watermark": True, "can_write": False}),
        (make_row(status="active", ends_at=iso(-1)), {"state": "active", "watermark": False, "can_write": True}),
        (make_row(status="suspended", ends_at=iso(10)), {"state": "suspended", "watermark": True, "can_write": False}),
        (make_row(status="something_else"), {"state": "suspended", "watermark": True, "can_write": False}),
    ],
)
def test_get_module_access_states(client, row, expected):
    if row:
        client.rows["school_modules"].append(row)
    assert module_service.get_module_access(SCHOOL_A, "report_cards") == expected


def test_get_module_access_ignores_other_schools(client):
    client.rows["school_modules"].append(make_row(school_id=SCHOOL_B, status="active"))
    assert module_service.get_module_access(SCHOOL_A, "report_cards")["state"] == "locked"


def test_unknown_module_key_rejected(client):
    with pytest.raises(HTTPException) as exc:
        module_service.get_module_access(SCHOOL_A, "subjects")
    assert exc.value.status_code == 400
    assert "module_unknown" in exc.value.detail


def test_start_trial_creates_row_with_configured_days(client, monkeypatch):
    monkeypatch.setattr(config.settings, "MODULE_TRIAL_DAYS", 14)
    row = module_service.start_trial(SCHOOL_A, "report_cards")
    assert row["status"] == "trial"
    assert len(client.rows["school_modules"]) == 1
    assert row["school_id"] == SCHOOL_A
    assert row["module_key"] == "report_cards"
    starts = datetime.fromisoformat(row["trial_started_at"])
    ends = datetime.fromisoformat(row["trial_ends_at"])
    assert 13 <= (ends - starts).days <= 14


def test_start_trial_is_idempotent_and_never_downgrades(client):
    existing = make_row(status="active", activated_at=iso(-2))
    client.rows["school_modules"].append(existing)

    result = module_service.start_trial(SCHOOL_A, "report_cards")
    assert result["status"] == "active"
    assert result["activated_at"] == existing["activated_at"]
    assert client.calls == []
    assert len(client.rows["school_modules"]) == 1


def test_start_trial_rejects_non_positive_days(client):
    with pytest.raises(HTTPException) as exc:
        module_service.start_trial(SCHOOL_A, "report_cards", days=0)
    assert exc.value.status_code == 400


@pytest.mark.asyncio
async def test_activate_creates_missing_row_and_logs(client, activity):
    row = await module_service.activate(
        school_id=SCHOOL_A,
        module_key="report_cards",
        payment_reference="BANK-123",
        amount="25000.50",
        note="Paid after trial",
        platform_user_id=PLATFORM_USER,
    )
    assert row["status"] == "active"
    assert row["payment_reference"] == "BANK-123"
    assert row["amount_paid"] == "25000.50"
    assert row["activated_by"] == PLATFORM_USER
    assert len(activity) == 1
    assert activity[0]["action"] == "module.activated"
    assert activity[0]["school_id"] == SCHOOL_A
    assert activity[0]["user_id"] == PLATFORM_USER
    assert activity[0]["metadata"]["module_key"] == "report_cards"


@pytest.mark.asyncio
async def test_suspend_requires_existing_row_and_logs(client, activity):
    client.rows["school_modules"].append(make_row(status="active"))
    row = await module_service.suspend(
        SCHOOL_A, "report_cards", note="Payment disputed", platform_user_id=PLATFORM_USER
    )
    assert row["status"] == "suspended"
    assert row["note"] == "Payment disputed"
    assert activity[0]["action"] == "module.suspended"

    with pytest.raises(HTTPException) as exc:
        await module_service.suspend(SCHOOL_B, "report_cards", platform_user_id=PLATFORM_USER)
    assert exc.value.status_code == 404


@pytest.mark.asyncio
async def test_extend_trial_reopens_expired_trial_and_logs(client, activity):
    client.rows["school_modules"].append(make_row(status="trial", ends_at=iso(-3)))
    row = await module_service.extend_trial(SCHOOL_A, "report_cards", 30, PLATFORM_USER)
    assert row["status"] == "trial"
    assert module_service.get_module_access(SCHOOL_A, "report_cards")["state"] == "trial"
    assert activity[0]["action"] == "module.trial_extended"
    assert activity[0]["metadata"]["days"] == 30


@pytest.mark.asyncio
@pytest.mark.parametrize("days", [0, -1, "abc"])
async def test_extend_trial_validates_days(client, days):
    client.rows["school_modules"].append(make_row())
    with pytest.raises(HTTPException) as exc:
        await module_service.extend_trial(SCHOOL_A, "report_cards", days)
    assert exc.value.status_code == 400
