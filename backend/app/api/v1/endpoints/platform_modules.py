# app/api/v1/endpoints/platform_modules.py
#
# Platform-side module administration for a school.
#
#   reads  -> platform_admin and platform_support
#   writes -> platform_admin only
#
# All school rows are looked up by the school_id path parameter using
# supabase_admin (privileged, platform-only). School JWTs cannot reach
# these routes: the platform role guard rejects them.

from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from app.core.constants import ALLOWED_MODULE_KEYS
from app.core.database import supabase_admin
from app.core.security import CurrentUser, get_current_user
from app.schemas.common import APIResponse
from app.services import module_service

router = APIRouter(prefix="/platform/schools", tags=["Platform Modules"])

PLATFORM_ROLES = ("platform_admin", "platform_support")


async def require_platform_read(
    user: CurrentUser = Depends(get_current_user),
) -> CurrentUser:
    if user.role not in PLATFORM_ROLES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="platform_access_required: Platform staff access required.",
        )
    return user


async def require_platform_write(
    user: CurrentUser = Depends(get_current_user),
) -> CurrentUser:
    if user.role != "platform_admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="platform_admin_required: Only a platform admin can change module access.",
        )
    return user


class ActivateModuleRequest(BaseModel):
    payment_reference: Optional[str] = None
    amount: Optional[float] = Field(default=None, ge=0)
    note: Optional[str] = None


class SuspendModuleRequest(BaseModel):
    note: Optional[str] = None


class ExtendTrialRequest(BaseModel):
    days: int = Field(ge=1, le=365)


def _check_school(school_id: str) -> None:
    result = (
        supabase_admin.table("schools")
        .select("id")
        .eq("id", school_id)
        .limit(1)
        .execute()
    )
    if not (getattr(result, "data", None) or []):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="School not found")


def _module_list(school_id: str) -> list[dict[str, Any]]:
    result = (
        supabase_admin.table("school_modules")
        .select("*")
        .eq("school_id", school_id)
        .execute()
    )
    rows = getattr(result, "data", None) or []
    by_key = {row.get("module_key"): row for row in rows}

    payload = []
    for key in ALLOWED_MODULE_KEYS:
        row = by_key.get(key)
        item = {
            "module_key": key,
            "state": "locked",
            "watermark": True,
            "can_write": False,
            "status": None,
            "trial_started_at": None,
            "trial_ends_at": None,
            "activated_at": None,
            "activated_by": None,
            "payment_reference": None,
            "amount_paid": None,
            "note": None,
            "id": None,
        }
        if row:
            item.update(row)
            access = module_service.get_module_access(school_id, key)
            item.update(access)
        payload.append(item)
    return payload


@router.get("/{school_id}/modules", response_model=APIResponse[list[dict[str, Any]]])
async def list_school_modules(
    school_id: str,
    admin: CurrentUser = Depends(require_platform_read),
):
    """Module states for one school, for the platform school detail view."""
    _check_school(school_id)
    return APIResponse(data=_module_list(school_id))


@router.post(
    "/{school_id}/modules/{module_key}/activate",
    response_model=APIResponse[dict[str, Any]],
)
async def activate_school_module(
    school_id: str,
    module_key: str,
    body: ActivateModuleRequest,
    admin: CurrentUser = Depends(require_platform_write),
):
    """Unlock a module after a bank transfer has been verified."""
    key = module_service.validate_module_key(module_key)
    _check_school(school_id)
    row = await module_service.activate(
        school_id=school_id,
        module_key=key,
        payment_reference=body.payment_reference,
        amount=body.amount,
        note=body.note,
        platform_user_id=str(admin.user_id),
    )
    return APIResponse(
        data=row,
        message=f"Module '{key}' activated for this school.",
    )


@router.post(
    "/{school_id}/modules/{module_key}/suspend",
    response_model=APIResponse[dict[str, Any]],
)
async def suspend_school_module(
    school_id: str,
    module_key: str,
    body: SuspendModuleRequest,
    admin: CurrentUser = Depends(require_platform_write),
):
    """Make a module read-only and watermarked without deleting its data."""
    key = module_service.validate_module_key(module_key)
    _check_school(school_id)
    row = await module_service.suspend(
        school_id=school_id,
        module_key=key,
        note=body.note,
        platform_user_id=str(admin.user_id),
    )
    return APIResponse(
        data=row,
        message=f"Module '{key}' suspended for this school.",
    )


@router.post(
    "/{school_id}/modules/{module_key}/extend-trial",
    response_model=APIResponse[dict[str, Any]],
)
async def extend_school_module_trial(
    school_id: str,
    module_key: str,
    body: ExtendTrialRequest,
    admin: CurrentUser = Depends(require_platform_write),
):
    """Extend the trial window by a number of days."""
    key = module_service.validate_module_key(module_key)
    _check_school(school_id)
    row = await module_service.extend_trial(
        school_id=school_id,
        module_key=key,
        days=body.days,
        platform_user_id=str(admin.user_id),
    )
    return APIResponse(
        data=row,
        message=f"Module '{key}' trial extended by {body.days} days.",
    )
