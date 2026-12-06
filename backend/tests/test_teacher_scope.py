"""Teachers can only list and open what they are assigned to."""
from types import SimpleNamespace
from uuid import UUID

import pytest
from fastapi import HTTPException

from app.core import module_guard
from app.core.security import CurrentUser
from app.services import report_academic_service as academic
from app.services import report_results_service as results


SCHOOL = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
ADMIN_ID = "11111111-1111-1111-1111-111111111111"
CT_ID = "22222222-2222-2222-2222-222222222222"
ST_ID = "33333333-3333-3333-3333-333333333333"
STU_A = "44444444-4444-4444-4444-444444444444"
CLASS_A = "55555555-5555-5555-5555-555555555555"
CLASS_B = "66666666-6666-6666-6666-666666666666"
SUBJ_A = "77777777-7777-7777-7777-777777777777"
SUBJ_B = "88888888-8888-8888-8888-888888888888"
SESSION = "99999999-9999-9999-9999-999999999999"
TERM = "aaaa1111-1111-1111-1111-111111111111"


class FakeResult:
    def __init__(self, data): self.data = data


class FakeQuery:
    def __init__(self, db, table):
        self.db, self.table, self.filters, self.limit_n = db, table, {}, None

    def select(self, *a): return self

    def eq(self, key, value):
        self.filters[key] = value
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


def user(role, uid):
    return CurrentUser(user_id=UUID(uid), school_id=UUID(SCHOOL), role=role,
                       email="u@example.com", full_name="U")


@pytest.fixture
def env(monkeypatch):
    db = FakeDB({
        "terms": [{"id": TERM, "school_id": SCHOOL, "session_id": SESSION}],
        "classes": [
            {"id": CLASS_A, "school_id": SCHOOL, "name": "JSS 1"},
            {"id": CLASS_B, "school_id": SCHOOL, "name": "JSS 2"},
        ],
        "subjects": [
            {"id": SUBJ_A, "school_id": SCHOOL, "name": "Maths", "is_active": True},
            {"id": SUBJ_B, "school_id": SCHOOL, "name": "English", "is_active": True},
        ],
        "class_subjects": [
            {"id": "cs1", "school_id": SCHOOL, "class_id": CLASS_A, "arm": "A",
             "subject_id": SUBJ_A, "is_active": True},
            {"id": "cs2", "school_id": SCHOOL, "class_id": CLASS_A, "arm": "A",
             "subject_id": SUBJ_B, "is_active": True},
        ],
        "subject_teacher_assignments": [
            {"id": "sta1", "school_id": SCHOOL, "user_id": ST_ID, "class_id": CLASS_A,
             "arm": "A", "subject_id": SUBJ_A, "session_id": SESSION, "is_active": True},
        ],
        "class_teacher_assignments": [
            {"id": "cta1", "school_id": SCHOOL, "user_id": CT_ID, "class_id": CLASS_A,
             "arm": "A", "session_id": SESSION, "is_active": True},
        ],
        "student_enrollments": [
            {"id": "e1", "school_id": SCHOOL, "student_id": STU_A, "session_id": SESSION,
             "class_id": CLASS_A, "arm": "A", "is_active": True},
        ],
        "students": [{"id": STU_A, "school_id": SCHOOL, "first_name": "Ada", "last_name": "Okafor"}],
        "assessment_components": [],
        "scores": [],
        "student_remarks": [],
    })
    monkeypatch.setattr(academic, "supabase_admin", db)
    monkeypatch.setattr(results, "supabase_admin", db)

    async def access(*a, **kw): return {"state": "active", "watermark": False, "can_write": True}
    monkeypatch.setattr(module_guard, "get_module_access", lambda *a, **kw: {
        "state": "active", "watermark": False, "can_write": True,
    })
    return db


@pytest.mark.asyncio
async def test_class_teacher_arms_list_only_their_arm(env):
    arms = await academic.list_my_arms(user("teacher", CT_ID), TERM)
    assert [(a["class_id"], a["arm"], a["scope"]) for a in arms] == [(CLASS_A, "A", "class_teacher")]


@pytest.mark.asyncio
async def test_subject_teacher_arms_list_only_their_arm(env):
    arms = await academic.list_my_arms(user("teacher", ST_ID), TERM)
    assert [(a["class_id"], a["arm"], a["scope"]) for a in arms] == [(CLASS_A, "A", "subject_teacher")]


@pytest.mark.asyncio
async def test_admin_arms_list_every_armed_class(env):
    arms = await academic.list_my_arms(user("school_admin", ADMIN_ID), TERM)
    assert any(a["class_id"] == CLASS_A and a["arm"] == "A" for a in arms)
    assert all(a["scope"] == "admin" for a in arms)


@pytest.mark.asyncio
async def test_scorable_list_hides_other_subjects_and_arms(env):
    result = await academic.list_my_assignments(user("teacher", CT_ID), TERM)
    scorables = [(i["subject_id"], i["arm"]) for i in result["scorable"]]
    assert (SUBJ_B, "A") in scorables  # no subject teacher assigned
    assert (SUBJ_A, "A") not in scorables  # assigned to ST_ID, so class teacher is not scorer
    assert all(arm == "A" for _, arm in scorables)
    result_admin = await academic.list_my_assignments(user("school_admin", ADMIN_ID), TERM)
    assert len(result_admin["scorable"]) == 2


@pytest.mark.asyncio
async def test_subject_teacher_cannot_open_remarks(env):
    with pytest.raises(HTTPException) as exc:
        await results.get_remarks(user("teacher", ST_ID), TERM, STU_A)
    assert exc.value.status_code == 403
    assert "class_teacher_only" in exc.value.detail


@pytest.mark.asyncio
async def test_class_teacher_can_open_remarks(env):
    row = await results.get_remarks(user("teacher", CT_ID), TERM, STU_A)
    assert row["student_id"] == STU_A


@pytest.mark.asyncio
async def test_unassigned_teacher_cannot_open_results(env):
    other = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
    with pytest.raises(HTTPException) as exc:
        await results.get_results(user("teacher", other), TERM, CLASS_A, "A")
    assert exc.value.status_code == 403


@pytest.mark.asyncio
async def test_unassigned_teacher_cannot_read_score_grid(env):
    other = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
    with pytest.raises(HTTPException) as exc:
        await academic.get_score_grid(user("teacher", other), CLASS_A, "A", SUBJ_A, TERM)
    assert exc.value.status_code == 403
