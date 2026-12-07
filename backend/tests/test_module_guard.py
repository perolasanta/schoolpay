from types import SimpleNamespace
from uuid import UUID

import pytest
from fastapi import HTTPException

from app.core import module_guard
from app.core.module_guard import CODE_LOCKED, CODE_READ_ONLY, require_module

SCHOOL_ID = UUID("aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa")
USER = SimpleNamespace(school_id=SCHOOL_ID, user_id=UUID(int=1), role="school_admin")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "access,write,expected_state",
    [
        ({"state": "trial", "watermark": True, "can_write": True}, True, "trial"),
        ({"state": "trial", "watermark": True, "can_write": True}, False, "trial"),
        ({"state": "active", "watermark": False, "can_write": True}, True, "active"),
        ({"state": "suspended", "watermark": True, "can_write": False}, False, "suspended"),
        ({"state": "trial_expired", "watermark": True, "can_write": False}, False, "trial_expired"),
    ],
)
async def test_require_module_allows_reads_and_writable_states(
    monkeypatch, access, write, expected_state
):
    seen = {}

    def fake_get(school_id, module_key):
        seen["school_id"] = str(school_id)
        seen["module_key"] = module_key
        return access

    monkeypatch.setattr(module_guard, "get_module_access", fake_get)
    result = await require_module("report_cards", write=write)(USER)
    assert result == access
    assert result["state"] == expected_state
    assert seen == {"school_id": str(SCHOOL_ID), "module_key": "report_cards"}


@pytest.mark.asyncio
async def test_require_module_blocks_locked_module(monkeypatch):
    monkeypatch.setattr(
        module_guard,
        "get_module_access",
        lambda school_id, key: {"state": "locked", "watermark": True, "can_write": False},
    )
    with pytest.raises(HTTPException) as exc:
        await require_module("report_cards")(USER)
    assert exc.value.status_code == 403
    assert CODE_LOCKED in exc.value.detail


@pytest.mark.asyncio
@pytest.mark.parametrize("state", ["trial_expired", "suspended"])
async def test_require_module_blocks_writes_on_read_only_states(monkeypatch, state):
    monkeypatch.setattr(
        module_guard,
        "get_module_access",
        lambda school_id, key, state=state: {
            "state": state, "watermark": True, "can_write": False
        },
    )
    with pytest.raises(HTTPException) as exc:
        await require_module("report_cards", write=True)(USER)
    assert exc.value.status_code == 403
    assert CODE_READ_ONLY in exc.value.detail


def test_require_module_rejects_unknown_key():
    with pytest.raises(HTTPException) as exc:
        require_module("not_a_module")
    assert exc.value.status_code == 400
