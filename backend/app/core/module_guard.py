# app/core/module_guard.py
#
# FastAPI dependency factory for per-school module gating.
#
# Usage:
#   @router.get("/something")
#   async def handler(access: dict = Depends(require_module("report_cards"))): ...
#
#   @router.post("/something")
#   async def handler(access: dict = Depends(require_module("report_cards", write=True))): ...
#
# The returned dict is {state, watermark, can_write} from module_service.
# Failures are 403s with a machine-readable code embedded in detail:
#   module_locked / module_read_only

from fastapi import Depends, HTTPException, status

from app.core.security import CurrentUser, get_current_user
from app.services.module_service import get_module_access, validate_module_key

CODE_LOCKED = "module_locked"
CODE_READ_ONLY = "module_read_only"


def _error(code: str, message: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail=f"{code}: {message}",
    )


def require_module(module_key: str, write: bool = False):
    """
    Build a dependency that checks module access for the caller's school.

    school_id always comes from the JWT via get_current_user; it is never
    read from the request body or query string.
    """
    key = validate_module_key(module_key)

    async def check_access(
        current_user: CurrentUser = Depends(get_current_user),
    ) -> dict:
        access = get_module_access(str(current_user.school_id), key)
        state = access["state"]

        if state == "locked":
            raise _error(
                CODE_LOCKED,
                "This module is not available for your school. "
                "Contact SchoolPay to enable it.",
            )

        if write and not access["can_write"]:
            if state == "suspended":
                reason = "This module has been suspended by SchoolPay."
            else:
                reason = "The free trial has ended. Contact SchoolPay to unlock this module."
            raise _error(CODE_READ_ONLY, reason)

        return access

    return check_access
