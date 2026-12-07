"""Report settings summary and sample previews contain configuration, never real pupil data."""

from types import SimpleNamespace
from uuid import UUID

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.v1.endpoints import report_cards
from app.core.security import CurrentUser, get_current_user
from app.services import report_preview_service as previews
from app.utils.pdf_watermark import DEFAULT_WATERMARK_TEXT

SCHOOL = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
OTHER_SCHOOL = "cccccccc-cccc-cccc-cccc-cccccccccccc"
CLASS_ID = "55555555-5555-5555-5555-555555555555"
FOREIGN_CLASS_ID = "77777777-7777-7777-7777-777777777777"


class Result:
    def __init__(self, data):
        self.data = data


class Query:
    def __init__(self, db, table):
        self.db = db
        self.table = table
        self.filters = {}
        self.limit_n = None

    def select(self, *args):
        return self

    def eq(self, key, value):
        self.filters[key] = value
        return self

    def limit(self, value):
        self.limit_n = value
        return self

    def execute(self):
        self.db.queried_tables.append(self.table)
        rows = [
            row for row in self.db.rows.get(self.table, [])
            if all(str(row.get(key)) == str(value) for key, value in self.filters.items())
        ]
        if self.limit_n is not None:
            rows = rows[:self.limit_n]
        return Result([dict(row) for row in rows])


class FakeDB:
    def __init__(self):
        self.queried_tables = []
        self.rows = {
            "schools": [{"id": SCHOOL, "name": "Perola Academy", "logo_url": None}],
            "classes": [
                {"id": CLASS_ID, "school_id": SCHOOL, "name": "SS 1"},
                {"id": FOREIGN_CLASS_ID, "school_id": OTHER_SCHOOL, "name": "Foreign class"},
            ],
            "report_settings": [{
                "school_id": SCHOOL,
                "template_key": "compact",
                "school_motto": "Learn with purpose",
                "headteacher_name": "Ada Principal",
                "show_position": True,
                "show_class_average": False,
                "decimals": 2,
                "next_term_begins": "2027-01-12",
                "accent_color": "#123456",
                "hold_until_fees_cleared": True,
            }],
            "report_class_settings": [{
                "school_id": SCHOOL, "class_id": CLASS_ID, "show_position": False,
            }],
            "grade_scales": [{
                "id": "scale-1", "school_id": SCHOOL,
                "name": "Perola Scale", "is_default": True,
            }],
            "grade_scale_bands": [
                {"school_id": SCHOOL, "scale_id": "scale-1", "min_percent": "0",
                 "max_percent": "49.99", "grade": "F", "descriptor": "Needs work", "sort_order": 1},
                {"school_id": SCHOOL, "scale_id": "scale-1", "min_percent": "50",
                 "max_percent": "100", "grade": "A", "descriptor": "Excellent", "sort_order": 2},
            ],
            "assessment_components": [
                {"id": "comp-ca", "school_id": SCHOOL, "name": "CA", "max_score": "20",
                 "sort_order": 1, "is_active": True},
                {"id": "comp-exam", "school_id": SCHOOL, "name": "Exam", "max_score": "80",
                 "sort_order": 2, "is_active": True},
            ],
            "class_subjects": [
                {"school_id": SCHOOL, "class_id": CLASS_ID, "subject_id": "sub-math",
                 "arm": "A", "is_active": True},
                {"school_id": SCHOOL, "class_id": CLASS_ID, "subject_id": "sub-agri",
                 "arm": None, "is_active": True},
                {"school_id": OTHER_SCHOOL, "class_id": FOREIGN_CLASS_ID,
                 "subject_id": "foreign-subject", "is_active": True},
            ],
            "subjects": [
                {"id": "sub-math", "school_id": SCHOOL, "name": "Mathematics", "is_active": True},
                {"id": "sub-agri", "school_id": SCHOOL, "name": "Agricultural Science", "is_active": True},
                {"id": "foreign-subject", "school_id": OTHER_SCHOOL,
                 "name": "Foreign Subject", "is_active": True},
            ],
            # This record must never be queried or copied into a sample PDF.
            "students": [{"id": "student-real", "school_id": SCHOOL,
                          "first_name": "Real Pupil", "last_name": "Confidential"}],
        }

    def table(self, name):
        return Query(self, name)


ADMIN = SimpleNamespace(role="school_admin", school_id=SCHOOL, user_id="admin-user")
TEACHER = SimpleNamespace(role="teacher", school_id=SCHOOL, user_id="teacher-user")


@pytest.fixture
def fake_preview_db(monkeypatch):
    db = FakeDB()
    monkeypatch.setattr(previews, "supabase_admin", db)
    monkeypatch.setattr(previews.grade_scale_service, "supabase_admin", db)

    async def read_access(_user, write=False):
        assert write is False
        return {"state": "trial", "watermark": True, "can_write": False}

    monkeypatch.setattr(previews.report_results_service, "_report_access", read_access)
    monkeypatch.setattr(previews, "get_school_logo_bytes", lambda _url: None)
    return db


@pytest.mark.asyncio
async def test_settings_summary_matches_saved_configuration_and_class_override(fake_preview_db):
    summary = await previews.get_settings_summary(ADMIN, CLASS_ID)
    assert summary["template_key"] == "compact"
    assert summary["school_motto"] == "Learn with purpose"
    assert summary["headteacher_name"] == "Ada Principal"
    assert summary["decimals"] == 2
    assert summary["next_term_begins"] == "2027-01-12"
    assert summary["accent_color"] == "#123456"
    assert summary["show_class_average"] is False
    assert summary["positions_on"] is False
    assert summary["positions_override"] is False
    assert summary["hold_until_fees_cleared"] is True
    assert summary["grade_scale"]["name"] == "Perola Scale"
    assert [row["grade"] for row in summary["grade_scale"]["bands"]] == ["F", "A"]
    assert summary["assessment_components"] == [
        {"id": "comp-ca", "name": "CA", "max_score": "20", "sort_order": 1},
        {"id": "comp-exam", "name": "Exam", "max_score": "80", "sort_order": 2},
    ]
    assert summary["assessment_total_maximum"] == "100"
    assert summary["subjects_offered"] == 2
    assert summary["module"] == {"state": "trial", "watermark": True}


@pytest.mark.asyncio
async def test_sample_pdf_is_watermarked_fictional_and_never_reads_students(fake_preview_db):
    pdf = await previews.build_sample_pdf(ADMIN, CLASS_ID, "classic")
    assert pdf.startswith(b"%PDF")
    assert b"SAMPLE - NOT A REAL REPORT CARD" in pdf
    assert DEFAULT_WATERMARK_TEXT.encode() in pdf
    assert b"Sample Student" in pdf
    assert b"Perola Academy" in pdf
    assert b"Mathematics" in pdf
    assert b"Agricultural Science" in pdf
    assert b"Real Pupil" not in pdf and b"Confidential" not in pdf
    assert b"SAMPLE" in pdf  # also present in the fictional admission number
    assert not ({"students", "student_enrollments", "scores", "student_remarks"}
                & set(fake_preview_db.queried_tables))
    assert "schools" in fake_preview_db.queried_tables


@pytest.mark.asyncio
async def test_summary_rejects_class_from_another_school(fake_preview_db):
    from fastapi import HTTPException

    with pytest.raises(HTTPException) as exc:
        await previews.get_settings_summary(ADMIN, FOREIGN_CLASS_ID)
    assert exc.value.status_code == 404


def test_summary_and_sample_pdf_endpoints_are_school_admin_only():
    def client_for(role):
        user = CurrentUser(
            user_id=UUID("11111111-1111-1111-1111-111111111111"),
            school_id=UUID(SCHOOL), role=role,
            email="user@example.com", full_name="Test User",
        )
        app = FastAPI()
        app.include_router(report_cards.router, prefix="/api/v1")
        app.dependency_overrides[get_current_user] = lambda: user
        return TestClient(app)

    client = client_for("teacher")
    summary = client.get(f"/api/v1/report-cards/settings/summary?class_id={CLASS_ID}")
    sample = client.get(f"/api/v1/report-cards/preview/sample?class_id={CLASS_ID}&template_key=classic")
    assert summary.status_code == 403
    assert sample.status_code == 403
