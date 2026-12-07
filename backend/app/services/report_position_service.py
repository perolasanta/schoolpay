# app/services/report_position_service.py
#
# One source of truth for whether report-card positions are shown for a class.
# A per-class override wins; otherwise the school-wide report_settings value
# is used. school_id always comes from the authenticated user's JWT.

from datetime import datetime, timezone
from typing import Any, Optional

from fastapi import HTTPException, status

from app.core.database import supabase_admin
from app.core.module_guard import require_module
from app.core.security import CurrentUser
from app.services.activity_service import log_activity

MODULE_KEY = "report_cards"


def _rows(result: Any) -> list[dict]:
    return list(getattr(result, "data", None) or [])


def school_default_show_position(settings: Optional[dict]) -> bool:
    """Pure reader of the school default; a missing row means positions on."""
    return bool((settings or {}).get("show_position", True))


def _school_settings(client, school_id: str) -> dict:
    rows = _rows(
        client.table("report_settings")
        .select("show_position").eq("school_id", str(school_id)).limit(1).execute()
    )
    return rows[0] if rows else {}


def effective_show_position(school_id: str, class_id: str, client=None) -> bool:
    """Return the class override when present, otherwise the school default."""
    db = client or supabase_admin
    if class_id:
        rows = _rows(
            db.table("report_class_settings")
            .select("show_position")
            .eq("school_id", str(school_id))
            .eq("class_id", str(class_id))
            .limit(1)
            .execute()
        )
        if rows:
            return bool(rows[0].get("show_position"))
    return school_default_show_position(_school_settings(db, school_id))


async def _admin_access(user: CurrentUser, write: bool) -> None:
    access = await require_module(MODULE_KEY, write=write)(user)
    if user.role != "school_admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="school_admin_required: Only a school administrator can change report card settings.",
        )
    if write and not access.get("can_write"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="module_read_only: Report cards are read-only for your school. Contact SchoolPay to unlock them.",
        )


async def list_class_positions(user: CurrentUser) -> dict:
    """Every class in the school with its override and effective value."""
    await _admin_access(user, False)
    school_id = str(user.school_id)
    db = supabase_admin
    classes = _rows(db.table("classes").select("id,name").eq("school_id", school_id).execute())
    overrides = {
        str(row["class_id"]): row
        for row in _rows(db.table("report_class_settings").select("*").eq("school_id", school_id).execute())
    }
    default = school_default_show_position(_school_settings(db, school_id))
    rows = []
    for school_class in classes:
        class_id = str(school_class["id"])
        override = overrides.get(class_id)
        rows.append({
            "class_id": class_id,
            "class_name": school_class.get("name") or class_id,
            "show_position": None if override is None else bool(override.get("show_position")),
            "effective": default if override is None else bool(override.get("show_position")),
        })
    return {"school_default": default, "classes": rows}


async def set_class_positions(user: CurrentUser, updates: list[dict]) -> dict:
    """Set or clear (show_position=null) several class overrides at once."""
    await _admin_access(user, True)
    school_id = str(user.school_id)
    db = supabase_admin
    classes = {
        str(row["id"]) for row in
        _rows(db.table("classes").select("id").eq("school_id", school_id).execute())
    }
    requested = [str(item.get("class_id") or "") for item in updates]
    if any(class_id not in classes for class_id in requested):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="class_not_found: That class was not found in your school.",
        )
    for item in updates:
        class_id = str(item.get("class_id") or "")
        value = item.get("show_position")
        if value is not None:
            db.table("report_class_settings").upsert({
                "school_id": school_id, "class_id": class_id,
                "show_position": bool(value), "updated_by": str(user.user_id),
                "updated_at": datetime.now(timezone.utc).isoformat(),
            }, on_conflict="school_id,class_id").execute()
        else:
            db.table("report_class_settings").delete() \
                .eq("school_id", school_id).eq("class_id", class_id).execute()
    await log_activity(
        action="report_cards.class_positions_updated",
        school_id=school_id, user_id=str(user.user_id),
        entity_type="report_class_settings", entity_id=None,
        metadata={"classes": [str(item.get("class_id")) for item in updates]},
    )
    return await list_class_positions(user)
