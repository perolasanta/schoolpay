"""Backend rejection messages must be plain sentences, never bare codes."""
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.api.v1.endpoints import report_cards
from app.core import module_guard
from app.services import grade_scale_service as scales
from app.services import report_results_service as results
from app.services import report_workflow_service as workflow


USER = SimpleNamespace(role="school_admin", school_id="school-a", user_id="admin-a")


@pytest.mark.asyncio
async def test_invalid_transition_is_a_plain_sentence(monkeypatch):
    async def access(*args, **kwargs): return {"can_write": True}
    async def card(*args, **kwargs): return {"id": "c1", "status": "released", "student_id": "s1", "term_id": "t1"}
    monkeypatch.setattr(workflow, "_access", access)
    monkeypatch.setattr(workflow, "_ensure_card", card)
    with pytest.raises(HTTPException) as exc:
        await workflow.transition(USER, "review", "t1", "s1")
    assert exc.value.status_code == 409
    assert "invalid_transition:" in exc.value.detail
    assert "already moved to another stage. Refresh the page." in exc.value.detail


@pytest.mark.asyncio
async def test_forbidden_role_is_a_plain_sentence(monkeypatch):
    async def access(*args, **kwargs): return {"can_write": True}
    monkeypatch.setattr(workflow, "_access", access)
    user = SimpleNamespace(role="bursar", school_id="school-a", user_id="u1")
    with pytest.raises(HTTPException) as exc:
        await workflow.transition(user, "submit", "t1", "s1")
    assert exc.value.status_code == 403
    assert "do not have permission to change report card stages" in exc.value.detail


@pytest.mark.asyncio
async def test_missing_scores_is_a_plain_sentence(monkeypatch):
    async def access(*args, **kwargs): return {"can_write": True}
    async def card(*args, **kwargs): return {"id": "c1", "status": "draft", "student_id": "s1", "term_id": "t1"}
    async def context(*args, **kwargs):
        return {"session_id": "session-a"}, {"class_id": "class-a", "arm": "A"}
    async def get_results(*args, **kwargs):
        return {"students": [{"student_id": "s1", "complete": False}]}
    monkeypatch.setattr(workflow, "_access", access)
    monkeypatch.setattr(workflow, "_ensure_card", card)
    monkeypatch.setattr(workflow, "_context", context)
    monkeypatch.setattr(workflow.results, "get_results", get_results)

    class DB:
        def table(self, name):
            return self
        def select(self, *a): return self
        def eq(self, *a): return self
        def limit(self, *a): return self
        def execute(self):
            return SimpleNamespace(data=[{"id": "settings"}, {"id": "scale"}])

    monkeypatch.setattr(workflow, "supabase_admin", DB())
    with pytest.raises(HTTPException) as exc:
        await workflow.transition(USER, "submit", "t1", "s1")
    assert exc.value.status_code == 409
    assert "Some students are incomplete and cannot be submitted" in exc.value.detail


@pytest.mark.asyncio
async def test_fee_hold_reason_is_a_plain_sentence(monkeypatch):
    class DB:
        def table(self, name): return self
        def select(self, *a): return self
        def eq(self, *a): return self
        def execute(self):
            return SimpleNamespace(data=[{"total_amount": 1000, "amount_paid": 250}])

    monkeypatch.setattr(workflow, "supabase_admin", DB())
    held, reason = await workflow._fee_held(USER, "s1", "t1")
    assert held is True
    assert "outstanding fee balance" in reason.lower()
    assert "stay Approved" in reason


def test_module_locked_and_read_only_are_plain_sentences(monkeypatch):
    for state, detail in (
        ("locked", "This module is not available for your school"),
        ("trial_expired", "free trial has ended"),
    ):
        monkeypatch.setattr(
            module_guard, "get_module_access",
            lambda school_id, key, state=state: {
                "state": state, "watermark": True, "can_write": False,
            },
        )
        with pytest.raises(HTTPException) as exc:
            import asyncio
            asyncio.run(module_guard.require_module("report_cards", write=True)(USER))
        assert exc.value.status_code == 403
        assert detail.lower() in exc.value.detail.lower()


def test_grade_bands_invalid_is_a_plain_sentence():
    with pytest.raises(HTTPException) as exc:
        scales.validate_bands([])
    assert exc.value.status_code == 400
    assert exc.value.detail.startswith("grade_bands_invalid:")
    assert "At least one band is required." in exc.value.detail


def test_pdf_rate_limit_is_a_plain_sentence(monkeypatch):
    report_cards._PDF_ATTEMPTS.clear()
    for _ in range(report_cards._PDF_MAX_PER_WINDOW):
        report_cards._check_pdf_rate(USER)
    with pytest.raises(HTTPException) as exc:
        report_cards._check_pdf_rate(USER)
    assert exc.value.status_code == 429
    assert "Too many report PDF previews" in exc.value.detail


@pytest.mark.asyncio
async def test_not_found_is_a_plain_sentence(monkeypatch):
    class DB:
        def table(self, name): return self
        def select(self, *a): return self
        def eq(self, *a): return self
        def execute(self): return SimpleNamespace(data=[])

    monkeypatch.setattr(results, "supabase_admin", DB())

    async def access(*args, **kwargs): return {"state": "active", "can_write": True}
    monkeypatch.setattr(results, "_report_access", access)
    with pytest.raises(HTTPException) as exc:
        await results.get_remarks(USER, "t1", "s1")
    assert exc.value.status_code == 404
    assert "term_not_found: The selected term was not found." == exc.value.detail
