from types import SimpleNamespace
from uuid import UUID

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.v1.endpoints import report_cards
from app.core.security import CurrentUser, get_current_user
from app.services import report_academic_service as service

SCHOOL_A = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
ADMIN_ID = "11111111-1111-1111-1111-111111111111"
TEACHER_ID = "22222222-2222-2222-2222-222222222222"
SUBJ_A = "77777777-7777-7777-7777-777777777777"
TERM_A = "bbbb1111-1111-1111-1111-111111111111"
CLASS_A = "55555555-5555-5555-5555-555555555555"
COMP_A = "dddd1111-1111-1111-1111-111111111111"
STU_A = "33333333-3333-3333-3333-333333333333"


def user(role, user_id=None):
    return CurrentUser(
        user_id=UUID(user_id or (ADMIN_ID if role == "school_admin" else TEACHER_ID)),
        school_id=UUID(SCHOOL_A), role=role, email="u@example.com", full_name="U",
    )


def client_for(current):
    app = FastAPI()
    app.include_router(report_cards.router, prefix="/api/v1")
    app.dependency_overrides[get_current_user] = lambda: current
    return TestClient(app)


@pytest.fixture
def stub(monkeypatch):
    calls = []

    async def subjects(current, active_only=True):
        calls.append(("subjects", str(current.school_id)))
        return [{"id": SUBJ_A, "name": "Maths"}]

    async def assignments(current, term_id=None):
        calls.append(("my_assignments", str(current.user_id)))
        return {"subject_teacher": [], "class_teacher": [], "scorable": []}

    async def bulk(current, data):
        calls.append(("bulk", str(current.school_id), data))
        return {"saved": 0, "errors": [{"field": "score", "message": "too high"}]}

    monkeypatch.setattr(service, "list_subjects", subjects)
    monkeypatch.setattr(service, "list_my_assignments", assignments)
    monkeypatch.setattr(service, "bulk_upsert_scores", bulk)
    return calls


def test_config_endpoint_requires_admin(stub):
    assert client_for(user("teacher")).get("/api/v1/report-cards/subjects").status_code == 403
    assert client_for(user("bursar")).get("/api/v1/report-cards/subjects").status_code == 403
    response = client_for(user("school_admin")).get("/api/v1/report-cards/subjects")
    assert response.status_code == 200
    assert response.json()["data"][0]["name"] == "Maths"
    assert stub == [("subjects", SCHOOL_A)]


def test_score_endpoints_allow_admin_and_teacher(stub):
    for role in ("school_admin", "teacher"):
        response = client_for(user(role)).get("/api/v1/report-cards/scores/my-assignments")
        assert response.status_code == 200
    assert client_for(user("bursar")).get("/api/v1/report-cards/scores/my-assignments").status_code == 403


def test_bulk_endpoint_returns_per_row_errors(stub):
    body = {
        "class_id": CLASS_A, "subject_id": SUBJ_A, "term_id": TERM_A,
        "rows": [{"student_id": STU_A, "component_id": COMP_A, "score": "99"}],
    }
    response = client_for(user("teacher")).put("/api/v1/report-cards/scores/bulk", json=body)
    assert response.status_code == 200
    assert response.json()["data"]["saved"] == 0
    assert response.json()["data"]["errors"][0]["field"] == "score"
    assert stub[-1][0] == "bulk"
    assert stub[-1][1] == SCHOOL_A  # school_id from JWT, not the body
