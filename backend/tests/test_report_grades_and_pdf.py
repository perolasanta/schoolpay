from io import BytesIO
from uuid import uuid4

import pytest
from fastapi import HTTPException
from reportlab.pdfgen import canvas

from app.core import module_guard
from app.core.security import CurrentUser
from app.services import grade_scale_service as scales
from app.services import report_calc_service as calc
from app.services import report_results_service as results
from app.utils.report_pdf import WATERMARK_TEXT, render_report_pdf
from app.utils.report_templates import build_card, list_templates

SCHOOL_A = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
SCHOOL_B = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"
ADMIN_ID = "11111111-1111-1111-1111-111111111111"
TEACHER_ID = "22222222-2222-2222-2222-222222222222"
CLASS_A = "55555555-5555-5555-5555-555555555555"
SUBJ_A = "77777777-7777-7777-7777-777777777777"
SUBJ_B = "88888888-8888-8888-8888-888888888888"
SESSION_A = "99999999-9999-9999-9999-999999999999"
TERM_A = "bbbb1111-1111-1111-1111-111111111111"
COMP_A = "dddd1111-1111-1111-1111-111111111111"
STU_A = "33333333-3333-3333-3333-333333333333"
STU_B = "44444444-4444-4444-4444-444444444444"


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

    def eq(self, column, value):
        self.filters[column] = value
        return self

    def limit(self, count):
        return self

    def _matching(self):
        return [
            row for row in self.client.rows[self.table]
            if all(str(row.get(key)) == str(value) for key, value in self.filters.items())
        ]

    def execute(self):
        if self.operation == "select":
            return FakeResult([dict(row) for row in self._matching()])
        if self.operation in ("insert", "upsert"):
            payloads = self.payload if isinstance(self.payload, list) else [self.payload]
            out = []
            for payload in payloads:
                payload = dict(payload)
                payload.setdefault("id", str(uuid4()))
                unique = None
                if self.table == "student_remarks":
                    unique = ("student_id", "term_id")
                elif self.table == "report_settings":
                    unique = ("school_id",)
                existing = next((
                    row for row in self.client.rows[self.table]
                    if unique and all(str(row.get(k)) == str(payload.get(k)) for k in unique)
                ), None)
                if existing and self.operation == "upsert":
                    existing.update(payload)
                    out.append(dict(existing))
                else:
                    self.client.rows[self.table].append(payload)
                    out.append(dict(payload))
            return FakeResult(out)
        if self.operation == "update":
            out = []
            for row in self._matching():
                row.update(self.payload)
                out.append(dict(row))
            return FakeResult(out)
        if self.operation == "delete":
            keep = []
            for row in self.client.rows[self.table]:
                (keep if not all(str(row.get(k)) == str(v) for k, v in self.filters.items()) else []).append(row) \
                    if all(str(row.get(k)) == str(v) for k, v in self.filters.items()) is False else None
            # simpler explicit filter
            self.client.rows[self.table] = [
                row for row in self.client.rows[self.table]
                if not all(str(row.get(k)) == str(v) for k, v in self.filters.items())
            ]
            return FakeResult([])
        raise AssertionError(self.operation)


class FakeTable:
    def __init__(self, client, name):
        self.client = client
        self.name = name

    def select(self, *args, **kwargs):
        return FakeQuery(self.client, self.name, "select")

    def insert(self, payload, **kwargs):
        return FakeQuery(self.client, self.name, "insert", payload)

    def upsert(self, payload, **kwargs):
        return FakeQuery(self.client, self.name, "upsert", payload)

    def update(self, payload, **kwargs):
        return FakeQuery(self.client, self.name, "update", payload)

    def delete(self, **kwargs):
        return FakeQuery(self.client, self.name, "delete")


class FakeClient:
    def __init__(self, rows):
        self.rows = rows

    def table(self, name):
        return FakeTable(self, name)


def seed():
    return {
        "schools": [{"id": SCHOOL_A, "name": "Test School"}],
        "academic_sessions": [{"id": SESSION_A, "school_id": SCHOOL_A, "name": "2026/2027"}],
        "terms": [{"id": TERM_A, "school_id": SCHOOL_A, "session_id": SESSION_A, "name": "First Term"}],
        "classes": [{"id": CLASS_A, "school_id": SCHOOL_A, "name": "JSS 1"}],
        "subjects": [
            {"id": SUBJ_A, "school_id": SCHOOL_A, "name": "Maths", "is_active": True},
            {"id": SUBJ_B, "school_id": SCHOOL_A, "name": "English", "is_active": True},
        ],
        "class_subjects": [
            {"id": str(uuid4()), "school_id": SCHOOL_A, "class_id": CLASS_A, "arm": "A", "subject_id": sid, "is_active": True}
            for sid in (SUBJ_A, SUBJ_B)
        ],
        "assessment_components": [
            {"id": COMP_A, "school_id": SCHOOL_A, "name": "CA1", "max_score": "20", "sort_order": 1, "is_active": True},
        ],
        "student_enrollments": [
            {"id": str(uuid4()), "school_id": SCHOOL_A, "student_id": STU_A, "session_id": SESSION_A, "class_id": CLASS_A, "arm": "A", "is_active": True},
            {"id": str(uuid4()), "school_id": SCHOOL_A, "student_id": STU_B, "session_id": SESSION_A, "class_id": CLASS_A, "arm": "A", "is_active": True},
        ],
        "students": [
            {"id": STU_A, "school_id": SCHOOL_A, "first_name": "Ada", "last_name": "A", "admission_number": "A1", "status": "active"},
            {"id": STU_B, "school_id": SCHOOL_A, "first_name": "Withdrawn", "last_name": "B", "admission_number": "B1", "status": "withdrawn"},
        ],
        "scores": [
            {"id": str(uuid4()), "school_id": SCHOOL_A, "student_id": STU_A, "term_id": TERM_A, "subject_id": SUBJ_A, "component_id": COMP_A, "score": "15"},
            {"id": str(uuid4()), "school_id": SCHOOL_A, "student_id": STU_A, "term_id": TERM_A, "subject_id": SUBJ_B, "component_id": COMP_A, "score": "10"},
        ],
        "grade_scales": [],
        "grade_scale_bands": [],
        "report_settings": [],
        "report_class_settings": [],
        "student_remarks": [],
        "class_teacher_assignments": [],
        "subject_teacher_assignments": [
            {"id": str(uuid4()), "school_id": SCHOOL_A, "user_id": TEACHER_ID, "subject_id": SUBJ_A, "class_id": CLASS_A, "arm": "A", "session_id": SESSION_A, "is_active": True},
        ],
        "users": [{"id": TEACHER_ID, "school_id": SCHOOL_A, "role": "teacher"}],
    }


def make_user(role="school_admin", user_id=None, school_id=SCHOOL_A):
    return CurrentUser(
        user_id=user_id or (ADMIN_ID if role == "school_admin" else TEACHER_ID),
        school_id=school_id, role=role, email="u@example.com", full_name="U",
    )


@pytest.fixture
def env(monkeypatch):
    fake = FakeClient(seed())
    holder = {"state": "active"}

    def fake_access(school_id, key):
        state = holder["state"]
        return {
            "state": state, "watermark": state != "active",
            "can_write": state in ("trial", "active"),
        }

    async def no_log(**kwargs):
        return None

    monkeypatch.setattr(module_guard, "get_module_access", fake_access)
    for module in (scales, calc, results):
        monkeypatch.setattr(module, "supabase_admin", fake)
    monkeypatch.setattr(results.log_activity if hasattr(results, "log_activity") else scales.log_activity, "__class__", object.__class__) if False else None
    monkeypatch.setattr(scales, "log_activity", no_log)
    monkeypatch.setattr(results, "log_activity", no_log)
    return fake, holder


def band(min_pct, max_pct, grade):
    return {"min_percent": min_pct, "max_percent": max_pct, "grade": grade, "descriptor": grade}


@pytest.mark.parametrize("bands,message", [
    ([band("0", "50", "A"), band("51", "100", "B")], "Gap"),
    ([band("0", "60", "A"), band("50", "100", "B")], "overlap"),
    ([band("10", "100", "A")], "cover 0 to 100"),
    ([band("0", "50", "A"), band("50.01", "100", "A")], "unique"),
])
def test_grade_band_validation_rejects_bad_sets(bands, message):
    with pytest.raises(HTTPException) as exc:
        scales.validate_bands(bands)
    assert exc.value.status_code == 400
    assert message in exc.value.detail


def test_nigerian_default_bands_validate():
    validated = scales.validate_bands(scales.NIGERIAN_DEFAULT_BANDS)
    assert [item["grade"] for item in validated] == ["F", "E", "D", "C", "B", "A"]


@pytest.mark.asyncio
async def test_default_scale_is_unique_per_school(env):
    fake, _ = env
    first = await scales.create_scale(make_user(), {"name": "First", "is_default": True, "bands": scales.NIGERIAN_DEFAULT_BANDS})
    second = await scales.create_scale(make_user(), {"name": "Second", "is_default": True, "bands": scales.NIGERIAN_DEFAULT_BANDS})
    stored = [row for row in fake.rows["grade_scales"] if row.get("is_default")]
    assert len(stored) == 1
    assert stored[0]["id"] == second["id"]
    assert first["id"] != second["id"]


def test_db_loader_excludes_withdrawn_students_and_other_schools(env):
    fake, _ = env
    data = calc.load_arm_data(SCHOOL_A, CLASS_A, "A", TERM_A)
    assert [row["id"] for row in data["students"]] == [STU_A]
    with pytest.raises(HTTPException) as exc:
        calc.load_arm_data(SCHOOL_B, CLASS_A, "A", TERM_A)
    assert exc.value.status_code == 404


@pytest.mark.asyncio
async def test_subject_teacher_sees_only_assigned_subjects(env):
    result = await results.get_results(make_user("teacher"), TERM_A, CLASS_A, "A")
    assert result["scope"] == "subject_teacher"
    assert [row["name"] for row in result["students"][0]["subjects"]] == ["Maths"]
    assert result["students"][0]["position"] is None


@pytest.mark.asyncio
async def test_class_teacher_must_be_assigned_to_the_arm(env):
    with pytest.raises(HTTPException) as exc:
        await results.get_results(make_user("teacher"), TERM_A, CLASS_A, "B")
    assert exc.value.status_code == 403


@pytest.mark.asyncio
async def test_other_school_cannot_read_results(env):
    with pytest.raises(HTTPException) as exc:
        await results.get_results(make_user(school_id=SCHOOL_B), TERM_A, CLASS_A, "A")
    assert exc.value.status_code == 404


@pytest.mark.asyncio
@pytest.mark.parametrize("state", ["locked", "trial_expired", "suspended"])
async def test_locked_module_blocks_results(env, state):
    _, holder = env
    holder["state"] = state
    with pytest.raises(HTTPException) as exc:
        await results.get_results(make_user(), TERM_A, CLASS_A, "A")
    assert exc.value.status_code == 403


def sample_card(template_key="classic", logo=False, subjects=2):
    names = [f"Very Long Subject Name Number {i} With Additional Words" for i in range(subjects)]
    data = calc.compute_arm_results({
        "students": [{"id": "s1", "full_name": "A Very Long Student Name With Many Parts", "admission_number": "ADM-12345"}],
        "subjects": [{"id": f"sub{i}", "name": name, "components": [
            {"id": f"c{i}", "name": "Continuous Assessment 1", "max_score": "20"}
        ]} for i, name in enumerate(names)],
        "scores": [
            {"student_id": "s1", "subject_id": f"sub{i}", "component_id": f"c{i}", "score": "15"}
            for i in range(subjects)
        ],
        "bands": scales.validate_bands(scales.NIGERIAN_DEFAULT_BANDS),
        "decimals": 1,
        "settings": {"template_key": template_key, "school_motto": "Learn and Serve", "headteacher_name": "Dr Example"},
        "school": {"name": "Test School With A Long Name"},
        "term": {"name": "First Term"}, "session": {"name": "2026/2027"},
        "class": {"name": "JSS 1"}, "arm": "A",
    })
    card = build_card(data, "s1")
    if logo:
        buffer = BytesIO()
        pdf_canvas = canvas.Canvas(buffer)
        pdf_canvas.rect(0, 0, 20, 20, fill=1)
        pdf_canvas.showPage()
        pdf_canvas.save()
        card["logo_bytes"] = buffer.getvalue()
    return card


@pytest.mark.parametrize("template_key", ["classic", "compact"])
def test_pdf_generation_for_both_templates(template_key):
    pdf = render_report_pdf([sample_card(template_key)])
    assert pdf.startswith(b"%PDF")
    assert len(pdf) > 1000


def test_pdf_with_and_without_logo_and_long_subject_list():
    assert render_report_pdf([sample_card(logo=True)]).startswith(b"%PDF")
    assert render_report_pdf([sample_card(subjects=30)]).startswith(b"%PDF")


def test_watermark_only_in_trial_pdf():
    card = sample_card()
    trial_pdf = render_report_pdf([card], watermark=True)
    active_pdf = render_report_pdf([card], watermark=False)
    assert WATERMARK_TEXT.encode("ascii") in trial_pdf
    assert WATERMARK_TEXT.encode("ascii") not in active_pdf


def test_template_registry():
    keys = [item["key"] for item in list_templates()]
    assert keys == ["classic", "compact"]
