# app/api/v1/endpoints/modules.py
#
# School-facing module state and trial start.
#
# All queries are scoped to the school_id in the caller's JWT. The request
# body never carries a school_id.

from fastapi import APIRouter, Depends, HTTPException, Response, status
from typing import Any

from app.core.constants import ALLOWED_MODULE_KEYS
from app.core.database import SchoolDB
from app.core.security import CurrentUser, get_current_user, require_roles
from app.schemas.common import APIResponse
from app.services import module_service
from app.services.activity_service import log_activity

router = APIRouter(prefix="/modules", tags=["Modules"])


def _access_payload(module_key: str, row: dict | None, school_id: str) -> dict:
    """Merge stored module state with the computed access flags."""
    payload = {
        "module_key": module_key,
        "state": "locked",
        "watermark": True,
        "can_write": False,
        "trial_started_at": None,
        "trial_ends_at": None,
        "activated_at": None,
        "payment_reference": None,
    }
    if row:
        payload.update({
            "state": row.get("status", "locked"),
            "trial_started_at": row.get("trial_started_at"),
            "trial_ends_at": row.get("trial_ends_at"),
            "activated_at": row.get("activated_at"),
            "payment_reference": row.get("payment_reference"),
        })
    # get_module_access derives trial_expired from trial_ends_at, so it is
    # the authoritative state for the caller.
    access = module_service.get_module_access(school_id, module_key)
    payload.update(access)
    return payload


@router.get("", response_model=APIResponse[list[dict[str, Any]]])
async def list_modules(
    user: CurrentUser = Depends(get_current_user),
):
    """State of every available module for the caller's school."""
    school_id = str(user.school_id)
    db = SchoolDB(school_id)
    result = db.select("school_modules").execute()
    rows = getattr(result, "data", None) or []
    by_key = {row.get("module_key"): row for row in rows}

    return APIResponse(
        data=[_access_payload(key, by_key.get(key), school_id) for key in ALLOWED_MODULE_KEYS]
    )


@router.post("/{module_key}/start-trial", response_model=APIResponse[dict[str, Any]])
async def start_module_trial(
    module_key: str,
    response: Response,
    user: CurrentUser = Depends(require_roles("school_admin")),
):
    """Start the 30-day trial for one module. Idempotent."""
    key = module_service.validate_module_key(module_key)
    school_id = str(user.school_id)

    existing = module_service.get_module_row(school_id, key)
    row = module_service.start_trial(school_id, key)
    if not existing:
        await log_activity(
            action="module.trial_started",
            school_id=school_id,
            user_id=str(user.user_id),
            entity_type="school_module",
            entity_id=str(row.get("id")) if isinstance(row, dict) else None,
            metadata={"module_key": key, "trial_days": module_service.settings.MODULE_TRIAL_DAYS},
        )
    else:
        response.status_code = status.HTTP_200_OK

    return APIResponse(
        data={
            "module_key": key,
            **module_service.get_module_access(school_id, key),
            "trial_ends_at": row.get("trial_ends_at") if isinstance(row, dict) else None,
        }
    )
