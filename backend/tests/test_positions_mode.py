"""Whole-arm completeness rules when school positions are enabled."""
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.services import report_calc_service as calc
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


async def _access(*a, **kw): return {"can_write": True}


async def _context(*a, **kw):
    return {"id": TERM, "session_id": "session-a"}, {"class_id": "class-a", "arm": "A"}


def setup(monkeypatch, *, show_position, students, statuses=None):
    db = FakeDB({
        "terms": [{"id": TERM, "school_id": SCHOOL, "session_id": "session-a"}],
        "report_settings": [{"school_id": SCHOOL, "show_position": show_position}],
        "grade_scales": [{"id": "scale-a", "school_id": SCHOOL, "is_default": True}],
        "report_cards": [
            {"id": f"card-{sid}", "school_id": SCHOOL, "student_id": sid,
             "term_id": TERM, "status": (statuses or {}).get(sid, "draft"),
             "revision": 1, "arm": "A", "class_id": "class-a",
             "hold_reason": None, "public_token": None}
            for sid, _ in students
        ],
        "report_card_events": [],
    })
    monkeypatch.setattr(workflow, "supabase_admin", db)
    monkeypatch.setattr(workflow, "_access", _access)
    monkeypatch.setattr(workflow, "_context", _context)
    async def ensure_card(user, term_id, student_id):
        return next(r for r in db.rows["report_cards"] if r["student_id"] == student_id)
    monkeypatch.setattr(workflow, "_ensure_card", ensure_card)

    async def results_stub(*a, **kw):
        return {"students": [{"student_id": sid, "full_name": f"Student {sid}",
                              "complete": complete,
                              "missing": [] if complete else [{"subject": "Maths", "component": "CA1"}]}
                             for sid, complete in students]}
    monkeypatch.setattr(workflow.results, "get_results", results_stub)

    async def log(**kwargs): pass
    monkeypatch.setattr(workflow, "log_activity", log)
    return db


@pytest.mark.asyncio
async def test_positions_on_blocks_submit_and_names_missing_item(monkeypatch):
    setup(monkeypatch, show_position=True,
          students=[("s1", True), ("s2", False)])
    with pytest.raises(HTTPException) as exc:
        await workflow.transition(ADMIN, "submit", TERM, "s1")
    assert exc.value.status_code == 409
    assert "arm_incomplete:" in exc.value.detail
    assert "Student s2" in exc.value.detail
    assert "Maths — CA1" in exc.value.detail


@pytest.mark.asyncio
async def test_positions_on_all_complete_submits(monkeypatch):
    setup(monkeypatch, show_position=True,
          students=[("s1", True), ("s2", True)])
    row = await workflow.transition(ADMIN, "submit", TERM, "s1")
    assert row["status"] == "submitted"


@pytest.mark.asyncio
async def test_positions_on_blocks_approve_while_student_in_progress(monkeypatch):
    setup(monkeypatch, show_position=True,
          students=[("s1", True), ("s2", True)],
          statuses={"s1": "reviewed", "s2": "draft"})
    with pytest.raises(HTTPException) as exc:
        await workflow.transition(ADMIN, "approve", TERM, "s1")
    assert exc.value.status_code == 409
    assert "arm_in_progress:" in exc.value.detail
    assert "Student s2" in exc.value.detail


@pytest.mark.asyncio
async def test_positions_off_allows_independent_submit(monkeypatch):
    setup(monkeypatch, show_position=False,
          students=[("s1", True), ("s2", False)])
    row = await workflow.transition(ADMIN, "submit", TERM, "s1")
    assert row["status"] == "submitted"


def test_snapshot_has_no_positions_when_show_position_false():
    data = {
        "students": [{"id": "s1", "full_name": "Ada"}],
        "subjects": [{"id": "sub1", "name": "Maths", "components": [
            {"id": "c1", "name": "CA1", "max_score": "20"}]}],
        "scores": [{"student_id": "s1", "subject_id": "sub1", "component_id": "c1", "score": "15"}],
        "bands": [{"min_percent": 0, "max_percent": 100, "grade": "A"}],
        "decimals": 1,
        "show_position": False,
    }
    result = calc.compute_arm_results(data)
    assert result["students"][0]["position"] is None
    assert result["subjects"][0]["positions"] == {}
    assert result["students"][0]["subjects"][0]["position"] is None


def test_positions_are_computed_when_show_position_true():
    data = {
        "students": [{"id": "s1", "full_name": "Ada"}],
        "subjects": [{"id": "sub1", "name": "Maths", "components": [
            {"id": "c1", "name": "CA1", "max_score": "20"}]}],
        "scores": [{"student_id": "s1", "subject_id": "sub1", "component_id": "c1", "score": "15"}],
        "bands": [{"min_percent": 0, "max_percent": 100, "grade": "A"}],
        "decimals": 1,
        "show_position": True,
    }
    result = calc.compute_arm_results(data)
    assert result["students"][0]["position"] == 1
