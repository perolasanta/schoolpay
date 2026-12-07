# app/services/module_service.py
#
# Generic per-school module gating. There is deliberately no report-card
# domain logic here: a module is just a key in schoolpay.school_modules.
#
# States returned by get_module_access():
#   locked        - no row for this school/module; no access at all
#   trial         - writable, but output must be watermarked
#   trial_expired - read-only, watermarked
#   active        - full access, no watermark
#   suspended     - read-only, watermarked (platform action, reversible)
#
# All school-scoped reads/writes take school_id from the caller's JWT; the
# request body is never trusted for tenant scoping.

from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from typing import Any, Optional, Union

from fastapi import HTTPException, status

from app.core.config import settings
from app.core.constants import ALLOWED_MODULE_KEYS
from app.core.database import supabase_admin
from app.services.activity_service import log_activity

MODULE_TABLE = "school_modules"


def validate_module_key(module_key: str) -> str:
    """Validate a module key before it is used in a query or a write."""
    key = (module_key or "").strip()
    if key not in ALLOWED_MODULE_KEYS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"module_unknown: Unknown or unavailable module '{module_key}'.",
        )
    return key


def _parse_timestamp(value: Any) -> Optional[datetime]:
    if not value:
        return None
    if isinstance(value, datetime):
        parsed = value
    else:
        text = str(value).strip().replace("Z", "+00:00")
        try:
            parsed = datetime.fromisoformat(text)
        except ValueError:
            return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _get_row(school_id: str, module_key: str) -> Optional[dict]:
    result = (
        supabase_admin.table(MODULE_TABLE)
        .select("*")
        .eq("school_id", str(school_id))
        .eq("module_key", module_key)
        .limit(1)
        .execute()
    )
    rows = getattr(result, "data", None) or []
    return rows[0] if rows else None


def get_module_row(school_id: str, module_key: str) -> Optional[dict]:
    """Public read of a school/module row (school_id always from the JWT)."""
    return _get_row(school_id, module_key)


def get_module_access(school_id: str, module_key: str) -> dict:
    """
    Return the access dict for one school/module:
        {state, watermark, can_write}

    This function never raises for an unknown module state: anything
    unexpected is treated as read-only and watermarked (fail closed).
    """
    key = validate_module_key(module_key)
    row = _get_row(school_id, key)

    if not row:
        return {"state": "locked", "watermark": True, "can_write": False}

    state = row.get("status")
    if state == "active":
        return {"state": "active", "watermark": False, "can_write": True}

    if state == "trial":
        ends_at = _parse_timestamp(row.get("trial_ends_at"))
        if ends_at is not None and ends_at <= datetime.now(timezone.utc):
            return {
                "state": "trial_expired",
                "watermark": True,
                "can_write": False,
            }
        return {"state": "trial", "watermark": True, "can_write": True}

    if state == "suspended":
        return {"state": "suspended", "watermark": True, "can_write": False}

    # Unknown status in the database: fail closed.
    return {"state": "suspended", "watermark": True, "can_write": False}


def start_trial(school_id: str, module_key: str, days: Optional[int] = None) -> dict:
    """
    Idempotently start a module trial for a school. If a row already
    exists (trial, active or suspended) it is returned unchanged — an
    existing paid/unlocked module must never be downgraded to a trial.
    """
    key = validate_module_key(module_key)
    existing = _get_row(school_id, key)
    if existing:
        return existing

    trial_days = settings.MODULE_TRIAL_DAYS if days is None else int(days)
    if trial_days <= 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid trial length.",
        )

    now = datetime.now(timezone.utc)
    payload = {
        "school_id": str(school_id),
        "module_key": key,
        "status": "trial",
        "trial_started_at": now.isoformat(),
        "trial_ends_at": (now + timedelta(days=trial_days)).isoformat(),
    }
    try:
        # The unique (school_id, module_key) constraint makes concurrent
        # trial starts safe: a losing request is ignored, not duplicated.
        result = (
            supabase_admin.table(MODULE_TABLE)
            .upsert(payload, on_conflict="school_id,module_key", ignore_duplicates=True)
            .execute()
        )
        rows = getattr(result, "data", None) or []
        if rows:
            return rows[0]
    except Exception:
        # Re-read to stay idempotent if the upsert form is unavailable.
        pass

    existing = _get_row(school_id, key)
    if existing:
        return existing

    result = supabase_admin.table(MODULE_TABLE).insert(payload).execute()
    rows = getattr(result, "data", None) or []
    return rows[0] if rows else payload


async def _write_platform_action(
    action: str,
    school_id: str,
    module_key: str,
    row: dict,
    platform_user_id: Optional[str],
    changes: dict,
    extra_metadata: Optional[dict] = None,
) -> dict:
    metadata = {
        "module_key": module_key,
        "status": changes.get("status", row.get("status")),
    }
    if extra_metadata:
        metadata.update(extra_metadata)

    await log_activity(
        action=action,
        school_id=str(school_id),
        user_id=str(platform_user_id) if platform_user_id else None,
        entity_type="school_module",
        entity_id=str(row.get("id")) if row.get("id") else None,
        metadata=metadata,
    )
    return row


def _require_row(school_id: str, module_key: str) -> dict:
    row = _get_row(school_id, module_key)
    if not row:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"module_not_found: No '{module_key}' module record for this school.",
        )
    return row


def _update_row(school_id: str, module_key: str, payload: dict) -> dict:
    result = (
        supabase_admin.table(MODULE_TABLE)
        .update(payload)
        .eq("school_id", str(school_id))
        .eq("module_key", module_key)
        .execute()
    )
    rows = getattr(result, "data", None) or []
    if not rows:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"module_not_found: No '{module_key}' module record for this school.",
        )
    return rows[0]


async def activate(
    school_id: str,
    module_key: str,
    payment_reference: Optional[str] = None,
    amount: Optional[Union[float, int, str, Decimal]] = None,
    note: Optional[str] = None,
    platform_user_id: Optional[str] = None,
) -> dict:
    """Unlock a module after payment. Creates the row if it does not exist."""
    key = validate_module_key(module_key)

    amount_value: Optional[str] = None
    if amount is not None and str(amount).strip():
        try:
            amount_value = str(Decimal(str(amount)))
        except (InvalidOperation, ValueError):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid payment amount.",
            )

    now = datetime.now(timezone.utc).isoformat()
    payload = {
        "status": "active",
        "activated_at": now,
        "activated_by": str(platform_user_id) if platform_user_id else None,
        "payment_reference": (payment_reference or "").strip() or None,
        "amount_paid": amount_value,
        "note": (note or "").strip() or None,
    }

    row = _get_row(school_id, key)
    if row:
        updated = _update_row(school_id, key, payload)
    else:
        inserted = (
            supabase_admin.table(MODULE_TABLE)
            .insert({**payload, "school_id": str(school_id), "module_key": key})
            .execute()
        )
        rows = getattr(inserted, "data", None) or []
        updated = rows[0] if rows else {**payload, "school_id": str(school_id), "module_key": key}

    return await _write_platform_action(
        "module.activated",
        school_id,
        key,
        updated,
        platform_user_id,
        payload,
        extra_metadata={
            "payment_reference": payload["payment_reference"],
            "amount_paid": amount_value,
        },
    )


async def suspend(
    school_id: str,
    module_key: str,
    note: Optional[str] = None,
    platform_user_id: Optional[str] = None,
) -> dict:
    """Platform-side suspension: read-only and watermarked until reactivated."""
    key = validate_module_key(module_key)
    row = _require_row(school_id, key)

    payload = {
        "status": "suspended",
        "note": (note or "").strip() or None,
    }
    updated = _update_row(school_id, key, payload)
    return await _write_platform_action(
        "module.suspended",
        school_id,
        key,
        updated,
        platform_user_id,
        payload,
        extra_metadata={"note": payload["note"]},
    )


async def extend_trial(
    school_id: str,
    module_key: str,
    days: int,
    platform_user_id: Optional[str] = None,
) -> dict:
    """Extend the trial window. An expired trial becomes writable again."""
    key = validate_module_key(module_key)
    try:
        extra_days = int(days)
    except (TypeError, ValueError):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid trial length.")
    if extra_days <= 0:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid trial length.")

    row = _require_row(school_id, key)
    now_utc = datetime.now(timezone.utc)
    current_end = _parse_timestamp(row.get("trial_ends_at"))
    if current_end is None or current_end < now_utc:
        current_end = now_utc

    payload = {
        "trial_ends_at": (current_end + timedelta(days=extra_days)).isoformat(),
        "trial_started_at": row.get("trial_started_at") or now_utc.isoformat(),
    }
    if row.get("status") != "suspended":
        # Keep a deliberate platform suspension in place.
        payload["status"] = "trial"

    updated = _update_row(school_id, key, payload)
    return await _write_platform_action(
        "module.trial_extended",
        school_id,
        key,
        updated,
        platform_user_id,
        payload,
        extra_metadata={"days": extra_days, "trial_ends_at": payload["trial_ends_at"]},
    )
