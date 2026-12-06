from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException

from app.core import module_guard
from app.core.security import CurrentUser
from app.services import report_academic_service as service
from app.services import report_results_service as results_service

SCHOOL_A = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
SCHOOL_B = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
ADMIN_ID = "11111111-1111-1111-1111-111111111111"
TEACHER_ID = "22222222-2222-2222-2222-222222222222"
TEACHER_2_ID = "22222222-2222-2222-2222-222222222223"
STU_A = "33333333-3333-3333-3333-333333333333"
STU_B = "44444444-4444-4444-4444-444444444444"
CLASS_A = "55555555-5555-5555-5555-555555555555"
CLASS_B = "66666666-6666-6666-6666-666666666666"
SUBJ_A = "77777777-7777-7777-7777-777777777777"
SUBJ_B = "88888888-8888-8888-8888-888888888888"
SUBJ_C = "99999999-9999-9999-9999-999999999998"
SESSION_A = "99999999-9999-9999-9999-999999999999"
SESSION_B = "aaaa1111-1111-1111-1111-111111111111"
TERM_A = "bbbb1111-1111-1111-1111-111111111111"
TERM_B = "cccc1111-1111-1111-1111-111111111111"
COMP_A = "dddd1111-1111-1111-1111-111111111111"


class FakeResult:
    def __init__(self, data):
        self.data = data


class FakeQuery:
    def __init__(self, client, table, operation, payload=None):
        self.client = client
        self.table = table
        self.operation = operation
        self.payload = payload
        self.filters = {}
        self.limit_count = None

    def eq(self, column, value):
        self.filters[column] = value
        return self

    def limit(self, count):
        self.limit_count = count
        return self

    def _matching(self):
        return [
            row for row in self.client.rows[self.table]
            if all(str(row.get(key)) == str(value) for key, value in self.filters.items())
        ]

    def execute(self):
        if self.operation == "select":
            rows = [dict(row) for row in self._matching()]
            if self.limit_count is not None:
                rows = rows[:self.limit_count]
            return FakeResult(rows)

        if self.operation in ("insert", "upsert"):
            payloads = self.payload if isinstance(self.payload, list) else [self.payload]
            results = []
            for payload in payloads:
                payload = dict(payload)
                payload.setdefault("id", str(uuid4()))
                if self.operation == "upsert":
                    existing = next((
                        row for row in self.client.rows[self.table]
                        if all(
                            str(row.get(key)) == str(payload.get(key))
                            for key in ("student_id", "term_id", "subject_id", "component_id")
                        )
                    ), None)
                    if existing:
                        existing.update(payload)
                        results.append(dict(existing))
                        continue
                self.client.rows[self.table].append(payload)
                results.append(dict(payload))
            self.client.calls.append((self.operation, self.table, len(payloads)))
            return FakeResult(results)

        if self.operation == "update":
            updated = []
            for row in self._matching():
                row.update(self.payload)
                updated.append(dict(row))
            self.client.calls.append(("update", self.table, dict(self.payload)))
            return FakeResult(updated)

        raise AssertionError(self.operation)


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
    def __init__(self, rows):
        self.rows = rows
        self.calls = []

    def table(self, name):
        return FakeTable(self, name)


def make_user(role, school_id=SCHOOL_A, user_id=None):
    return CurrentUser(
        user_id=UUID(user_id or (ADMIN_ID if role == "school_admin" else TEACHER_ID)),
        school_id=UUID(school_id),
        role=role,
        email="user@example.com",
        full_name="Test User",
    )


def seed_rows():
    return {
        "schools": [{"id": SCHOOL_A}, {"id": SCHOOL_B}],
        "academic_sessions": [
            {"id": SESSION_A, "school_id": SCHOOL_A, "name": "2026/2027"},
            {"id": SESSION_B, "school_id": SCHOOL_B, "name": "2026/2027"},
        ],
        "terms": [
            {"id": TERM_A, "school_id": SCHOOL_A, "session_id": SESSION_A, "name": "First Term"},
            {"id": TERM_B, "school_id": SCHOOL_B, "session_id": SESSION_B, "name": "First Term"},
        ],
        "classes": [
            {"id": CLASS_A, "school_id": SCHOOL_A, "name": "JSS 1"},
            {"id": CLASS_B, "school_id": SCHOOL_B, "name": "JSS 1"},
        ],
        "subjects": [
            {"id": SUBJ_A, "school_id": SCHOOL_A, "name": "Maths", "is_active": True},
            {"id": SUBJ_B, "school_id": SCHOOL_B, "name": "Maths", "is_active": True},
            {"id": SUBJ_C, "school_id": SCHOOL_A, "name": "English", "is_active": True},
        ],
        "class_subjects": [
            {"id": str(uuid4()), "school_id": SCHOOL_A, "class_id": CLASS_A, "arm": "A", "subject_id": SUBJ_A, "is_active": True},
            {"id": str(uuid4()), "school_id": SCHOOL_A, "class_id": CLASS_A, "arm": "A", "subject_id": SUBJ_C, "is_active": True},
            {"id": str(uuid4()), "school_id": SCHOOL_B, "class_id": CLASS_B, "arm": "A", "subject_id": SUBJ_B, "is_active": True},
        ],
        "subject_teacher_assignments": [
            {"id": str(uuid4()), "school_id": SCHOOL_A, "user_id": TEACHER_ID, "subject_id": SUBJ_A, "class_id": CLASS_A, "arm": "A", "session_id": SESSION_A, "is_active": True},
        ],
        "class_teacher_assignments": [
            {"id": str(uuid4()), "school_id": SCHOOL_A, "user_id": TEACHER_ID, "class_id": CLASS_A, "arm": "A", "session_id": SESSION_A, "is_active": True},
            {"id": str(uuid4()), "school_id": SCHOOL_A, "user_id": TEACHER_2_ID, "class_id": CLASS_A, "arm": "B", "session_id": SESSION_A, "is_active": True},
        ],
        "assessment_components": [
            {"id": COMP_A, "school_id": SCHOOL_A, "name": "CA1", "max_score": "20", "sort_order": 1, "is_active": True},
        ],
        "student_enrollments": [
            {"id": str(uuid4()), "school_id": SCHOOL_A, "student_id": STU_A, "session_id": SESSION_A, "class_id": CLASS_A, "arm": "A", "is_active": True},
            {"id": str(uuid4()), "school_id": SCHOOL_B, "student_id": STU_B, "session_id": SESSION_B, "class_id": CLASS_B, "arm": "A", "is_active": True},
        ],
        "students": [
            {"id": STU_A, "school_id": SCHOOL_A, "first_name": "Ada", "last_name": "Okafor", "admission_number": "A-1"},
            {"id": STU_B, "school_id": SCHOOL_B, "first_name": "Bola", "last_name": "Ali", "admission_number": "B-1"},
        ],
        "users": [
            {"id": TEACHER_ID, "school_id": SCHOOL_A, "role": "teacher", "full_name": "Mr Teacher"},
            {"id": TEACHER_2_ID, "school_id": SCHOOL_A, "role": "teacher", "full_name": "Ms Other"},
        ],
        "scores": [],
        "student_remarks": [],
        "report_cards": [],
        "report_card_events": [],
        "activity_logs": [],
    }


@pytest.fixture
def env(monkeypatch):
    fake = FakeClient(seed_rows())
    holder = {"state": "active"}

    def fake_access(school_id, key):
        state = holder["state"]
        return {
            "state": state,
            "watermark": state != "active",
            "can_write": state in ("trial", "active"),
        }

    events = []

    async def record(**kwargs):
        events.append(kwargs)

    monkeypatch.setattr(module_guard, "get_module_access", fake_access)
    monkeypatch.setattr(service, "supabase_admin", fake)
    monkeypatch.setattr(service, "log_activity", record)
    monkeypatch.setattr(results_service, "supabase_admin", fake)
    monkeypatch.setattr(results_service, "log_activity", record)
    return fake, holder, events


def payload(student_id=STU_A, component_id=COMP_A, score="15", **kwargs):
    return {
        "class_id": CLASS_A,
        "arm": "A",
        "subject_id": SUBJ_A,
        "term_id": TERM_A,
        "rows": [{"student_id": student_id, "component_id": component_id, "score": score}],
        **kwargs,
    }


@pytest.mark.asyncio
@pytest.mark.parametrize("role,user_id", [("school_admin", ADMIN_ID), ("teacher", TEACHER_ID)])
async def test_admin_and_assigned_teacher_can_write(env, role, user_id):
    fake, holder, events = env
    result = await service.bulk_upsert_scores(make_user(role, user_id=user_id), payload())
    assert result == {"saved": 1, "errors": []}
    assert len(fake.rows["scores"]) == 1
    assert events[0]["action"] == "report_cards.scores_saved"
    assert events[0]["metadata"]["count"] == 1
    assert "15" not in str(events[0]["metadata"])


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "overrides",
    [
        {"subject_id": SUBJ_B},
        {"class_id": CLASS_B},
        {"arm": "B"},
        {"term_id": TERM_B},
    ],
)
async def test_teacher_cannot_write_outside_assignment(env, overrides):
    fake, _, _ = env
    body = payload(**overrides)
    # Use a context valid for school A where possible; assignment must still fail.
    with pytest.raises(HTTPException) as exc:
        await service.bulk_upsert_scores(make_user("teacher"), body)
    assert exc.value.status_code in (403, 404)
    assert fake.calls == []


@pytest.mark.asyncio
async def test_teacher_can_read_own_grid(env):
    fake, _, _ = env
    grid = await service.get_score_grid(make_user("teacher"), CLASS_A, "A", SUBJ_A, TERM_A)
    assert grid["students"][0]["student_id"] == STU_A
    assert grid["components"][0]["max_score"] == "20"


@pytest.mark.asyncio
@pytest.mark.parametrize("role", ["bursar", "accountant", "demo_viewer"])
async def test_other_roles_are_denied(env, role):
    fake, _, _ = env
    with pytest.raises(HTTPException) as exc:
        await service.bulk_upsert_scores(make_user(role), payload())
    assert exc.value.status_code == 403
    assert fake.calls == []


@pytest.mark.asyncio
async def test_score_above_max_is_rejected_without_writes(env):
    fake, _, _ = env
    result = await service.bulk_upsert_scores(make_user("school_admin"), payload(score="21"))
    assert result["saved"] == 0
    assert result["errors"][0]["field"] == "score"
    assert "maximum" in result["errors"][0]["message"]
    assert fake.rows["scores"] == []


@pytest.mark.asyncio
async def test_non_enrolled_student_is_rejected(env):
    fake, _, _ = env
    result = await service.bulk_upsert_scores(make_user("school_admin"), payload(student_id=STU_B))
    assert result["saved"] == 0
    assert result["errors"][0]["field"] == "student_id"
    assert fake.rows["scores"] == []


@pytest.mark.asyncio
async def test_bulk_upsert_is_atomic_and_returns_all_errors(env):
    fake, _, events = env
    body = payload()
    body["rows"] = [
        {"student_id": STU_A, "component_id": COMP_A, "score": "10"},
        {"student_id": STU_B, "component_id": COMP_A, "score": "5"},
        {"student_id": STU_A, "component_id": COMP_A, "score": "99"},
    ]
    result = await service.bulk_upsert_scores(make_user("school_admin"), body)
    assert result["saved"] == 0
    assert {error["row"] for error in result["errors"]} == {1, 2}
    assert len(result["errors"]) >= 2
    assert fake.rows["scores"] == []
    assert events == []


@pytest.mark.asyncio
async def test_school_a_cannot_read_or_write_school_b(env):
    fake, _, _ = env
    with pytest.raises(HTTPException) as exc:
        await service.get_score_grid(make_user("school_admin"), CLASS_B, "A", SUBJ_B, TERM_B)
    assert exc.value.status_code == 404
    assert "term_not_found" in exc.value.detail

    with pytest.raises(HTTPException) as exc:
        await service.get_score_grid(make_user("school_admin"), CLASS_B, "A", SUBJ_B, TERM_A)
    assert exc.value.status_code == 404

    result = await service.bulk_upsert_scores(
        make_user("school_admin"), payload(student_id=STU_B)
    )
    assert result["saved"] == 0
    assert fake.rows["scores"] == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "state,expected_code",
    [("locked", "module_locked"), ("trial_expired", "module_read_only")],
)
async def test_locked_and_expired_modules_block_writes(env, state, expected_code):
    fake, holder, _ = env
    holder["state"] = state
    with pytest.raises(HTTPException) as exc:
        await service.bulk_upsert_scores(make_user("school_admin"), payload())
    assert exc.value.status_code == 403
    assert expected_code in exc.value.detail
    assert fake.rows["scores"] == []


@pytest.mark.asyncio
async def test_trial_allows_writes(env):
    _, holder, _ = env
    holder["state"] = "trial"
    result = await service.bulk_upsert_scores(make_user("teacher"), payload())
    assert result["saved"] == 1


@pytest.mark.asyncio
async def test_configuration_writes_require_admin(env):
    fake, _, _ = env
    with pytest.raises(HTTPException) as exc:
        await service.create_subject(make_user("teacher"), {"name": "Physics"})
    assert exc.value.status_code == 403
    assert fake.calls == []


@pytest.mark.asyncio
async def test_assignment_change_writes_activity_summary(env):
    _, _, events = env
    await service.create_assignment(make_user("school_admin"), "class_teacher", {
        "user_id": TEACHER_ID,
        "class_id": CLASS_A,
        "session_id": SESSION_A,
        "arm": "B",
    })
    assert events[0]["action"] == "report_cards.assignment_created"
    assert events[0]["metadata"]["assignment_type"] == "class_teacher"


def _score_payload(subject_id=SUBJ_C, student_id=STU_A, component_id=COMP_A, score="12", arm="A"):
    return {
        "class_id": CLASS_A,
        "arm": arm,
        "subject_id": subject_id,
        "term_id": TERM_A,
        "rows": [{"student_id": student_id, "component_id": component_id, "score": score}],
    }


@pytest.mark.asyncio
async def test_class_teacher_can_write_unassigned_subject(env):
    fake, _, _ = env
    # TEACHER_ID is the class teacher of CLASS A arm A and SUBJ_C has no subject teacher.
    result = await service.bulk_upsert_scores(make_user("teacher", user_id=TEACHER_ID), _score_payload())
    assert result == {"saved": 1, "errors": []}
    assert len(fake.rows["scores"]) == 1


@pytest.mark.asyncio
async def test_other_teacher_denied_unassigned_subject(env):
    fake, _, _ = env
    # TEACHER_2_ID is not the class teacher of CLASS A arm A and SUBJ_C has no subject teacher.
    with pytest.raises(HTTPException) as exc:
        await service.bulk_upsert_scores(make_user("teacher", user_id=TEACHER_2_ID), _score_payload())
    assert exc.value.status_code == 403
    assert fake.rows["scores"] == []


@pytest.mark.asyncio
async def test_class_teacher_of_another_arm_gets_nothing(env):
    fake, _, _ = env
    # TEACHER_ID is class teacher of arm A only; arm B is unassigned to them.
    with pytest.raises(HTTPException) as exc:
        await service.bulk_upsert_scores(
            make_user("teacher", user_id=TEACHER_ID),
            _score_payload(subject_id=SUBJ_C, arm="B"),
        )
    assert exc.value.status_code == 403
    assert fake.rows["scores"] == []


@pytest.mark.asyncio
async def test_assigned_subject_writable_by_subject_teacher_and_admin(env):
    fake, _, _ = env
    body = _score_payload(subject_id=SUBJ_A)
    # SUBJ_A has an assigned subject teacher (TEACHER_ID).
    result = await service.bulk_upsert_scores(make_user("teacher", user_id=TEACHER_ID), body)
    assert result == {"saved": 1, "errors": []}
    result = await service.bulk_upsert_scores(make_user("school_admin"), body)
    assert result == {"saved": 1, "errors": []}


@pytest.mark.asyncio
async def test_assigned_subject_not_writable_by_class_teacher(env):
    fake, _, _ = env
    # SUBJ_A has an assigned subject teacher, so the class teacher (TEACHER_2_ID) is locked out.
    with pytest.raises(HTTPException) as exc:
        await service.bulk_upsert_scores(make_user("teacher", user_id=TEACHER_2_ID), _score_payload(subject_id=SUBJ_A))
    assert exc.value.status_code == 403
    assert fake.rows["scores"] == []


@pytest.mark.asyncio
async def test_module_write_guard_still_applies_to_class_teacher(env):
    fake, holder, _ = env
    holder["state"] = "locked"
    with pytest.raises(HTTPException) as exc:
        await service.bulk_upsert_scores(make_user("teacher", user_id=TEACHER_ID), _score_payload())
    assert exc.value.status_code == 403
    assert "module_locked" in exc.value.detail
    assert fake.rows["scores"] == []


def _remark_card(status):
    return {
        "id": "card-remark-a",
        "school_id": SCHOOL_A,
        "student_id": STU_A,
        "term_id": TERM_A,
        "status": status,
    }


@pytest.mark.asyncio
async def test_admin_can_edit_remarks_when_submitted(env):
    fake, _, events = env
    fake.rows["report_cards"].append(_remark_card("submitted"))
    row = await results_service.put_remark(make_user("school_admin"), TERM_A, STU_A, {"principal_remark": "Well done"})
    assert row["principal_remark"] == "Well done"
    assert any(e["action"] == "remark_edit" for e in fake.rows["report_card_events"])
    assert any(e["action"] == "report_cards.remark_saved" for e in events)


@pytest.mark.asyncio
async def test_admin_can_edit_remarks_when_reviewed(env):
    fake, _, events = env
    fake.rows["report_cards"].append(_remark_card("reviewed"))
    row = await results_service.put_remark(make_user("school_admin"), TERM_A, STU_A, {"class_teacher_remark": "Keep it up"})
    assert row["class_teacher_remark"] == "Keep it up"
    assert any(e["action"] == "remark_edit" for e in fake.rows["report_card_events"])


@pytest.mark.asyncio
async def test_admin_cannot_edit_remarks_when_approved(env):
    fake, _, _ = env
    fake.rows["report_cards"].append(_remark_card("approved"))
    with pytest.raises(HTTPException) as exc:
        await results_service.put_remark(make_user("school_admin"), TERM_A, STU_A, {"principal_remark": "x"})
    assert exc.value.status_code == 409
    assert "remark_edit_requires_reopen" in exc.value.detail
    assert fake.rows["student_remarks"] == []


@pytest.mark.asyncio
async def test_admin_cannot_edit_remarks_when_released(env):
    fake, _, _ = env
    fake.rows["report_cards"].append(_remark_card("released"))
    with pytest.raises(HTTPException) as exc:
        await results_service.put_remark(make_user("school_admin"), TERM_A, STU_A, {"principal_remark": "x"})
    assert exc.value.status_code == 409
    assert fake.rows["student_remarks"] == []


@pytest.mark.asyncio
async def test_teacher_cannot_edit_remarks_when_submitted(env):
    fake, _, _ = env
    fake.rows["report_cards"].append(_remark_card("submitted"))
    with pytest.raises(HTTPException) as exc:
        await results_service.put_remark(make_user("teacher", user_id=TEACHER_ID), TERM_A, STU_A, {"class_teacher_remark": "x"})
    assert exc.value.status_code == 409
    assert "remark_locked_after_submit" in exc.value.detail
    assert "ask the school admin to return it to draft" in exc.value.detail.lower()


@pytest.mark.asyncio
async def test_teacher_can_edit_remarks_when_draft(env):
    fake, _, events = env
    fake.rows["report_cards"].append(_remark_card("draft"))
    row = await results_service.put_remark(make_user("teacher", user_id=TEACHER_ID), TERM_A, STU_A, {"class_teacher_remark": "x"})
    assert row["class_teacher_remark"] == "x"
    assert any(e["action"] == "remark_edit" for e in fake.rows["report_card_events"])


@pytest.mark.asyncio
async def test_teacher_cannot_edit_principal_remark(env):
    fake, _, _ = env
    fake.rows["report_cards"].append(_remark_card("draft"))
    with pytest.raises(HTTPException) as exc:
        await results_service.put_remark(make_user("teacher", user_id=TEACHER_ID), TERM_A, STU_A, {"principal_remark": "x"})
    assert exc.value.status_code == 403


def _scorers(result, subject_id):
    return [item["scorer"] for item in result["scorable"] if item["subject_id"] == subject_id]


@pytest.mark.asyncio
async def test_class_teacher_sees_unassigned_subject(env):
    fake, _, _ = env
    result = await service.list_my_assignments(make_user("teacher", user_id=TEACHER_ID), TERM_A)
    # SUBJ_A is an assigned subject; SUBJ_C is unassigned but mapped to the
    # class teacher's arm, so it must appear with the default scorer.
    assert _scorers(result, SUBJ_A) == ["assigned"]
    assert _scorers(result, SUBJ_C) == ["class_teacher_default"]
    subj_c = next(i for i in result["scorable"] if i["subject_id"] == SUBJ_C)
    assert subj_c["class_id"] == CLASS_A and subj_c["arm"] == "A"
    assert subj_c["subject_name"] == "English"
    assert subj_c["session_id"] == SESSION_A


@pytest.mark.asyncio
async def test_class_teacher_does_not_see_subject_assigned_to_another_teacher(env):
    fake, _, _ = env
    # TEACHER_2 becomes class teacher of arm A, where SUBJ_A is assigned to TEACHER_ID.
    fake.rows["class_teacher_assignments"].append({
        "id": str(uuid4()), "school_id": SCHOOL_A, "user_id": TEACHER_2_ID,
        "class_id": CLASS_A, "arm": "A", "session_id": SESSION_A, "is_active": True,
    })
    result = await service.list_my_assignments(make_user("teacher", user_id=TEACHER_2_ID), TERM_A)
    assert _scorers(result, SUBJ_A) == []
    assert _scorers(result, SUBJ_C) == ["class_teacher_default"]


@pytest.mark.asyncio
async def test_class_teacher_does_not_see_subject_of_another_arm(env):
    fake, _, _ = env
    # TEACHER_2 is class teacher of arm B; class subjects are mapped to arm A.
    result = await service.list_my_assignments(make_user("teacher", user_id=TEACHER_2_ID), TERM_A)
    assert result["scorable"] == []


@pytest.mark.asyncio
async def test_admin_sees_all_active_class_subjects(env):
    fake, _, _ = env
    result = await service.list_my_assignments(make_user("school_admin"), TERM_A)
    assert _scorers(result, SUBJ_A) == ["admin"]
    assert _scorers(result, SUBJ_C) == ["admin"]
    # SUBJ_B belongs to another school.
    assert _scorers(result, SUBJ_B) == []
    assert len(result["scorable"]) == 2


@pytest.mark.asyncio
async def test_inactive_subject_is_not_listed(env):
    fake, _, _ = env
    for subject in fake.rows["subjects"]:
        if subject["id"] == SUBJ_C:
            subject["is_active"] = False
    for user in (make_user("school_admin"), make_user("teacher", user_id=TEACHER_ID)):
        result = await service.list_my_assignments(user, TERM_A)
        assert _scorers(result, SUBJ_C) == []


@pytest.mark.asyncio
async def test_subject_not_mapped_in_class_subjects_is_not_listed(env):
    fake, _, _ = env
    unassigned = "f1111111-1111-1111-1111-111111111111"
    fake.rows["subjects"].append({
        "id": unassigned, "school_id": SCHOOL_A, "name": "Unmapped", "is_active": True,
    })
    for user in (make_user("school_admin"), make_user("teacher", user_id=TEACHER_ID)):
        result = await service.list_my_assignments(user, TERM_A)
        assert _scorers(result, unassigned) == []
