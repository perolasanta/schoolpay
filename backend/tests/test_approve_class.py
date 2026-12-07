"""Approve class reviews and approves submitted cards in one action."""
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.services import report_workflow_service as workflow


SCHOOL = "school-a"
TERM = "term-a"
ADMIN = SimpleNamespace(role="school_admin", school_id=SCHOOL, user_id="admin-a")


class FakeResult:
    def __init__(self, data): self.data = data


class FakeQuery:
    def __init__(self, db, table, op="select", payload=None):
        self.db, self.table, self.op, self.payload = db, table, op, payload
        self.filters, self.limit_n = {}, None

    def select(self, *a): return self

    def insert(self, payload):
        self.op, self.payload = "insert", payload
        return self

    def update(self, payload):
        self.op, self.payload = "update", payload
        return self

    def eq(self, key, value):
        self.filters[key] = value
        return self

    def limit(self, n):
        self.limit_n = n
        return self

    def _matching(self):
        return [r for r in self.db.rows.get(self.table, [])
                if all(str(r.get(k)) == str(v) for k, v in self.filters.items())]

    def execute(self):
        if self.op == "select":
            rows = self._matching()
            if self.limit_n is not None:
                rows = rows[:self.limit_n]
            return FakeResult([dict(r) for r in rows])
        if self.op == "update":
            out = []
            for row in self._matching():
                row.update(self.payload)
                out.append(dict(row))
            return FakeResult(out)
        if self.op == "insert":
            row = dict(self.payload)
            self.db.rows.setdefault(self.table, []).append(row)
            return FakeResult([row])
        raise AssertionError(self.op)


class FakeDB:
    def __init__(self, rows): self.rows = rows

    def table(self, name): return FakeQuery(self, name)


@pytest.fixture
def env(monkeypatch):
    db = FakeDB({
        "terms": [{"id": TERM, "school_id": SCHOOL, "session_id": "session-a"}],
        "report_settings": [{"school_id": SCHOOL, "show_position": False}],
        "report_cards": [{
            "id": "card-a", "school_id": SCHOOL, "student_id": "s1", "term_id": TERM,
            "status": "submitted", "revision": 1, "arm": "A", "class_id": "class-a",
            "hold_reason": None, "public_token": None,
        }],
        "report_card_events": [],
        "report_card_snapshots": [],
    })
    monkeypatch.setattr(workflow, "supabase_admin", db)

    async def access(*a, **kw): return {"can_write": True}
    async def context(*a, **kw):
        return {"session_id": "session-a"}, {"class_id": "class-a", "arm": "A"}
    async def ensure(user, term_id, student_id):
        return next(r for r in db.rows["report_cards"] if r["student_id"] == student_id)
    async def get_results(*a, **kw):
        return {"students": [{"student_id": "s1", "full_name": "Ada", "complete": True}],
                "school": {}, "session": {}, "term": {}, "class": {}, "settings": {},
                "remarks": {}, "grading": [], "subjects": [], "number_in_class": 1}
    monkeypatch.setattr(workflow, "_access", access)
    monkeypatch.setattr(workflow, "_context", context)
    monkeypatch.setattr(workflow, "_ensure_card", ensure)
    monkeypatch.setattr(workflow.results, "get_results", get_results)

    logged = []

    async def log(**kwargs): logged.append(kwargs)
    monkeypatch.setattr(workflow, "log_activity", log)
    return db, logged


@pytest.mark.asyncio
async def test_approve_class_writes_both_events_and_one_snapshot(env):
    db, logged = env
    row = await workflow.transition(ADMIN, "approve_class", TERM, "s1")
    assert row["status"] == "approved"
    events = db.rows["report_card_events"]
    assert [e["action"] for e in events] == ["review", "approve"]
    assert events[0]["from_status"] == "submitted" and events[0]["to_status"] == "reviewed"
    assert events[1]["from_status"] == "reviewed" and events[1]["to_status"] == "approved"
    assert all(e["actor_id"] == str(ADMIN.user_id) and e["actor_role"] == "school_admin" for e in events)
    assert len(db.rows["report_card_snapshots"]) == 1
    assert [e["action"] for e in logged] == ["report_cards.review", "report_cards.approve"]
    assert all(e["user_id"] == str(ADMIN.user_id) for e in logged)


@pytest.mark.asyncio
async def test_approve_class_is_idempotent_on_repeat(env):
    db, logged = env
    await workflow.transition(ADMIN, "approve_class", TERM, "s1")
    with pytest.raises(HTTPException) as exc:
        await workflow.transition(ADMIN, "approve_class", TERM, "s1")
    assert exc.value.status_code == 409
    assert "already moved to another stage" in exc.value.detail
    assert len(db.rows["report_card_events"]) == 2
    assert len(db.rows["report_card_snapshots"]) == 1
    assert len(logged) == 2


@pytest.mark.asyncio
async def test_approve_class_rejects_draft_and_released(env):
    db, logged = env
    db.rows["report_cards"][0]["status"] = "draft"
    with pytest.raises(HTTPException) as exc:
        await workflow.transition(ADMIN, "approve_class", TERM, "s1")
    assert exc.value.status_code == 409
    assert "already moved to another stage" in exc.value.detail
    db.rows["report_cards"][0]["status"] = "released"
    with pytest.raises(HTTPException) as exc:
        await workflow.transition(ADMIN, "approve_class", TERM, "s1")
    assert exc.value.status_code == 409
    assert db.rows["report_card_events"] == []
