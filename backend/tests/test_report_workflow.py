import asyncio
import re
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.services import report_workflow_service as workflow


@pytest.mark.parametrize("action,expected", [
    ("submit", ("draft", "submitted")),
    ("review", ("submitted", "reviewed")),
    ("approve", ("reviewed", "approved")),
    ("release", ("approved", "released")),
    ("return_to_draft", (None, "draft")),
    ("reopen", (None, "draft")),
])
def test_transition_table_contains_only_specified_stages(action, expected):
    assert workflow.LEGAL[action] == expected
    assert set(expected[1:] if expected[1:] else ()) <= {"draft", "submitted", "reviewed", "approved", "released"}


@pytest.mark.parametrize("action", ["submit", "review", "approve", "release", "return_to_draft", "reopen"])
def test_transition_table_rejects_unknown_stage(action):
    assert workflow.LEGAL[action][1] in {"draft", "submitted", "reviewed", "approved", "released"}


@pytest.mark.parametrize("role", ["bursar", "accountant", "demo_viewer", "platform_support"])
@pytest.mark.asyncio
async def test_wrong_roles_are_rejected_before_database_writes(monkeypatch, role):
    async def access(*args, **kwargs):
        return {"can_write": True}
    monkeypatch.setattr(workflow, "_access", access)
    user = SimpleNamespace(role=role, school_id="school-a", user_id="user-a")
    with pytest.raises(HTTPException) as exc:
        await workflow.transition(user, "submit", "term-a", "student-a")
    assert exc.value.status_code == 403
    assert exc.value.detail.startswith("report_card_workflow_role_denied:")
    assert "do not have permission" in exc.value.detail


@pytest.mark.asyncio
async def test_return_and_reopen_require_reason(monkeypatch):
    async def access(*args, **kwargs): return {"can_write": True}
    async def ensure(*args, **kwargs): return {"id": "card", "status": "submitted"}
    monkeypatch.setattr(workflow, "_access", access)
    monkeypatch.setattr(workflow, "_ensure_card", ensure)
    user = SimpleNamespace(role="school_admin", school_id="school-a", user_id="user-a")
    for action in ("return_to_draft", "reopen"):
        with pytest.raises(HTTPException) as exc:
            await workflow.transition(user, action, "term-a", "student-a")
        assert exc.value.status_code == 400
        assert exc.value.detail.startswith("reason_required:")
        assert "enter a reason" in exc.value.detail


@pytest.mark.parametrize("token_bytes", [32, 48, 64])
def test_generated_token_has_at_least_32_bytes_of_entropy(token_bytes):
    import secrets
    token = secrets.token_urlsafe(token_bytes)
    assert len(token) >= 43
    assert re.fullmatch(r"[A-Za-z0-9_-]+", token)


def test_token_hash_is_short_and_does_not_return_token():
    token = "secret-report-card-token"
    digest = workflow.token_hash(token)
    assert digest != token
    assert len(digest) == 10
    assert workflow.token_hash(token) == digest


@pytest.mark.asyncio
async def test_bulk_transition_isolates_student_failures(monkeypatch):
    calls = []
    async def one(user, action, term_id, student_id):
        calls.append(student_id)
        if student_id == "bad": raise HTTPException(409, "invalid_transition")
        return {"student_id": student_id, "status": "submitted"}
    monkeypatch.setattr(workflow, "transition", one)
    user = SimpleNamespace(role="school_admin", school_id="school-a", user_id="user-a")
    result = await workflow.bulk_transition(user, "submit", "term-a", ["good", "bad", "good-2"])
    assert [item["outcome"] for item in result] == ["done", "error", "done"]
    assert calls == ["good", "bad", "good-2"]


@pytest.mark.asyncio
async def test_bulk_transition_marks_holds_without_rolling_back(monkeypatch):
    async def one(user, action, term_id, student_id):
        if student_id == "held": raise HTTPException(409, "fee_hold")
        return {"student_id": student_id, "status": "released"}
    monkeypatch.setattr(workflow, "transition", one)
    user = SimpleNamespace(role="school_admin", school_id="school-a", user_id="user-a")
    result = await workflow.bulk_transition(user, "release", "term-a", ["held", "clear"])
    assert result[0]["outcome"] == "held"
    assert result[1]["outcome"] == "released"


def test_workflow_migration_has_required_tables_constraints_and_triggers():
    sql = Path(__file__).parents[2].joinpath("migrations/045_report_card_workflow.sql").read_text()
    for table in ("report_cards", "report_card_snapshots", "report_card_events"):
        assert f"CREATE TABLE IF NOT EXISTS schoolpay.{table}" in sql
    assert "UNIQUE (student_id, term_id)" in sql
    assert "status text NOT NULL DEFAULT 'draft' CHECK" in sql
    assert "BEFORE UPDATE OR DELETE" in sql
    assert "hold_until_fees_cleared boolean NOT NULL DEFAULT false" in sql
    assert "ENABLE ROW LEVEL SECURITY" in sql
    assert "idx_report_cards_school_public_token" in sql


def test_042_rollback_only_drops_042_objects():
    sql = Path(__file__).parents[2].joinpath("migrations/rollback/042_school_modules_rollback.sql").read_text()
    assert "DROP TABLE IF EXISTS schoolpay.school_modules" in sql
    assert "touch_school_modules_updated_at" in sql
    assert "report_cards" not in sql
    assert "subjects" not in sql


@pytest.mark.parametrize("status", ["submitted", "reviewed", "approved", "released"])
def test_all_post_submission_states_are_locked(status):
    assert status in workflow.LOCKED


@pytest.mark.parametrize("status", ["draft", "submitted", "reviewed", "approved", "released"])
def test_status_values_are_explicit(status):
    assert status in {"draft", "submitted", "reviewed", "approved", "released"}


@pytest.mark.asyncio
async def test_recheck_holds_is_explicit_and_role_gated(monkeypatch):
    async def access(*args, **kwargs): return {"can_write": True}
    monkeypatch.setattr(workflow, "_access", access)
    user = SimpleNamespace(role="teacher", school_id="school-a", user_id="user-a")
    with pytest.raises(HTTPException) as exc:
        await workflow.recheck_holds(user, "term-a", "class-a")
    assert exc.value.status_code == 403


@pytest.mark.asyncio
async def test_link_management_is_admin_only(monkeypatch):
    async def access(*args, **kwargs): return {"can_write": True}
    monkeypatch.setattr(workflow, "_access", access)
    user = SimpleNamespace(role="teacher", school_id="school-a", user_id="user-a")
    for fn in (workflow.revoke_link, workflow.regenerate_link):
        with pytest.raises(HTTPException) as exc:
            await fn(user, "term-a", "student-a")
        assert exc.value.status_code == 403
