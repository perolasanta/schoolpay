"""Workflow status is server-driven: allowed actions and the class next step."""
from types import SimpleNamespace

import pytest

from app.services import report_workflow_service as workflow


SCHOOL = "school-a"
TERM = "term-a"
CLASS = "class-a"
SESSION = "session-a"
ADMIN = SimpleNamespace(role="school_admin", school_id=SCHOOL, user_id="admin-a")
TEACHER = SimpleNamespace(role="teacher", school_id=SCHOOL, user_id="teacher-a")


class FakeResult:
    def __init__(self, data): self.data = data


class FakeQuery:
    def __init__(self, db, table):
        self.db, self.table, self.filters, self.limit_n = db, table, {}, None

    def select(self, *args): return self

    def eq(self, column, value):
        self.filters[column] = value
        return self

    def limit(self, n):
        self.limit_n = n
        return self

    def execute(self):
        rows = [dict(r) for r in self.db.rows.get(self.table, [])
                if all(str(r.get(k)) == str(v) for k, v in self.filters.items())]
        if self.limit_n is not None:
            rows = rows[:self.limit_n]
        return FakeResult(rows)


class FakeDB:
    def __init__(self, rows): self.rows = rows

    def table(self, name): return FakeQuery(self, name)


def setup(monkeypatch, cards, complete, class_teacher=True, can_write=True, hold=False, show_position=True):
    db = FakeDB({
        "terms": [{"id": TERM, "school_id": SCHOOL, "session_id": SESSION}],
        "report_cards": cards,
        "report_settings": [{"school_id": SCHOOL, "hold_until_fees_cleared": hold, "show_position": show_position}],
        "class_teacher_assignments": ([{
            "school_id": SCHOOL, "user_id": str(TEACHER.user_id), "class_id": CLASS,
            "session_id": SESSION, "arm": "A", "is_active": True,
        }] if class_teacher else []),
    })
    monkeypatch.setattr(workflow, "supabase_admin", db)

    async def access(*args, **kwargs): return {"can_write": can_write}
    monkeypatch.setattr(workflow, "_access", access)

    async def get_results(*args, **kwargs):
        students = []
        for sid, is_complete in complete.items():
            students.append({
                "student_id": sid, "full_name": f"Student {sid}",
                "complete": is_complete,
                "missing": [] if is_complete else [{"subject": "Maths", "component": "CA1"}],
            })
        return {"students": students}
    monkeypatch.setattr(workflow.results, "get_results", get_results)
    return db


def card(sid, status, **kwargs):
    return {
        "student_id": sid, "status": status, "revision": 1, "arm": "A",
        "school_id": SCHOOL, "term_id": TERM, "class_id": CLASS,
        "hold_reason": None, "public_token": None, **kwargs,
    }


@pytest.mark.asyncio
async def test_admin_gets_release_next_action_and_no_class_teacher_requirement(monkeypatch):
    setup(monkeypatch,
          [card("s1", "draft"), card("s2", "submitted"), card("s3", "reviewed"),
           card("s4", "approved"), card("s5", "released")],
          {sid: True for sid in ("s1", "s2", "s3", "s4", "s5")},
          show_position=False)
    result = await workflow.status_for_arm(ADMIN, TERM, CLASS, "A")
    by_id = {row["student_id"]: row for row in result["students"]}
    assert by_id["s1"]["allowed_actions"] == []
    assert by_id["s2"]["allowed_actions"] == ["approve_class", "return_to_draft"]
    assert by_id["s3"]["allowed_actions"] == ["approve", "return_to_draft"]
    assert by_id["s4"]["allowed_actions"] == ["reopen"]
    assert by_id["s5"]["allowed_actions"] == ["reopen"]
    assert result["next_action"]["action"] == "release"
    assert result["next_action"]["student_ids"] == ["s4"]
    assert result["next_action"]["skipped_count"] == 4
    assert result["message"] == "1 students are approved and ready to be released."


@pytest.mark.asyncio
@pytest.mark.parametrize("status,action", [("reviewed", "approve"), ("approved", "release")])
async def test_admin_next_action_follows_state(monkeypatch, status, action):
    setup(monkeypatch, [card("s1", "draft"), card("s2", status)],
          {"s1": True, "s2": True}, show_position=False)
    result = await workflow.status_for_arm(ADMIN, TERM, CLASS, "A")
    assert result["next_action"]["action"] == action
    assert result["next_action"]["student_ids"] == ["s2"]


@pytest.mark.asyncio
async def test_class_teacher_submit_blocked_when_positions_on_and_incomplete(monkeypatch):
    setup(monkeypatch, [card("s1", "draft"), card("s2", "draft")],
          {"s1": True, "s2": False})
    result = await workflow.status_for_arm(TEACHER, TERM, CLASS, "A")
    assert result["positions_on"] is True
    assert result["next_action"] is None
    assert "Missing scores: Student s2" in result["blocked_message"]
    assert "Maths — CA1" in result["blocked_message"]


@pytest.mark.asyncio
async def test_positions_off_skips_incomplete_students(monkeypatch):
    setup(monkeypatch, [card("s1", "draft"), card("s2", "draft")],
          {"s1": True, "s2": False}, show_position=False)
    result = await workflow.status_for_arm(TEACHER, TERM, CLASS, "A")
    assert result["positions_on"] is False
    assert result["next_action"]["action"] == "submit"
    assert result["next_action"]["student_ids"] == ["s1"]
    assert result["next_action"]["skipped_count"] == 1
    assert "Maths — CA1" in result["next_action"]["skipped"][0]["reason"]


@pytest.mark.asyncio
async def test_subject_teacher_never_gets_admin_actions(monkeypatch):
    setup(monkeypatch, [card("s1", "submitted"), card("s2", "reviewed")],
          {"s1": True, "s2": True}, class_teacher=False)
    result = await workflow.status_for_arm(TEACHER, TERM, CLASS, "A")
    assert all(row["allowed_actions"] == [] for row in result["students"])
    assert result["next_action"] is None


@pytest.mark.asyncio
async def test_hold_enabled_arm_reports_held_students(monkeypatch):
    setup(monkeypatch,
          [card("s1", "approved", hold_reason="Outstanding fee balance."),
           card("s2", "approved")],
          {"s1": True, "s2": True}, hold=True)
    result = await workflow.status_for_arm(ADMIN, TERM, CLASS, "A")
    assert result["hold_until_fees_cleared"] is True
    assert result["counts"]["held"] == 1
    assert result["next_action"]["action"] == "release"
    assert result["next_action"]["student_ids"] == ["s2"]
    assert result["next_action"]["skipped"][0]["reason"] == "Outstanding fee balance."


@pytest.mark.asyncio
async def test_read_only_module_has_no_actions(monkeypatch):
    setup(monkeypatch, [card("s1", "submitted")], {"s1": True}, can_write=False)
    result = await workflow.status_for_arm(ADMIN, TERM, CLASS, "A")
    assert all(row["allowed_actions"] == [] for row in result["students"])
    assert result["next_action"] is None
