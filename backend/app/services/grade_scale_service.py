# app/services/grade_scale_service.py
#
# Percent-based grade scales for report cards. Bands are validated so
# they cover 0–100 exactly (0.01 granularity), without gaps, overlaps
# or duplicate grade letters. Scales never rewrite stored scores.

from decimal import Decimal, InvalidOperation
from typing import Any, Optional

from fastapi import HTTPException, status

from app.core.database import supabase_admin
from app.core.module_guard import require_module
from app.core.security import CurrentUser
from app.services.activity_service import log_activity

MODULE_KEY = "report_cards"
STEP = Decimal("0.01")

NIGERIAN_DEFAULT_BANDS = [
    {"min_percent": "0", "max_percent": "39.99", "grade": "F", "descriptor": "Fail", "sort_order": 1},
    {"min_percent": "40", "max_percent": "44.99", "grade": "E", "descriptor": "Pass", "sort_order": 2},
    {"min_percent": "45", "max_percent": "49.99", "grade": "D", "descriptor": "Fair", "sort_order": 3},
    {"min_percent": "50", "max_percent": "59.99", "grade": "C", "descriptor": "Good", "sort_order": 4},
    {"min_percent": "60", "max_percent": "69.99", "grade": "B", "descriptor": "Very Good", "sort_order": 5},
    {"min_percent": "70", "max_percent": "100", "grade": "A", "descriptor": "Excellent", "sort_order": 6},
]
DEFAULT_SCALE_NAME = "Nigerian Default Scale"


def _school_id(user: CurrentUser) -> str:
    return str(user.school_id)


def _fail(code: int, message: str) -> HTTPException:
    return HTTPException(status_code=code, detail=message)


def _rows(result: Any) -> list[dict]:
    return list(getattr(result, "data", None) or [])


async def _check_module(user: CurrentUser, write: bool = False) -> dict:
    return await require_module(MODULE_KEY, write=write)(user)


def _require_admin(user: CurrentUser) -> None:
    if user.role != "school_admin":
        raise _fail(
            status.HTTP_403_FORBIDDEN,
            "school_admin_required: Only a school administrator can manage grade scales.",
        )


def _select(table: str, school_id: str, **filters: Any) -> list[dict]:
    query = supabase_admin.table(table).select("*").eq("school_id", school_id)
    for column, value in filters.items():
        if value is not None:
            query = query.eq(column, value)
    return _rows(query.execute())


def _insert(table: str, payload: dict) -> dict:
    rows = _rows(supabase_admin.table(table).insert(payload).execute())
    return rows[0] if rows else payload


def _update(table: str, school_id: str, record_id: str, payload: dict) -> dict:
    rows = _rows(
        supabase_admin.table(table)
        .update(payload)
        .eq("school_id", school_id)
        .eq("id", record_id)
        .execute()
    )
    if not rows:
        raise _fail(status.HTTP_404_NOT_FOUND, f"{table}_not_found")
    return rows[0]


def _delete_bands(school_id: str, scale_id: str) -> None:
    supabase_admin.table("grade_scale_bands").delete().eq(
        "school_id", school_id
    ).eq("scale_id", scale_id).execute()


def _decimal(value: Any) -> Optional[Decimal]:
    try:
        return None if value is None else Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        return None


def validate_bands(bands: Any) -> list[dict]:
    """Return normalized bands sorted by min_percent, or raise a clear 400."""
    prefix = "grade_bands_invalid: "
    if not isinstance(bands, list) or not bands:
        raise _fail(status.HTTP_400_BAD_REQUEST, prefix + "At least one band is required.")

    normalized: list[dict] = []
    for index, band in enumerate(bands):
        if not isinstance(band, dict):
            raise _fail(status.HTTP_400_BAD_REQUEST, prefix + f"Band {index + 1} is invalid.")
        low, high = _decimal(band.get("min_percent")), _decimal(band.get("max_percent"))
        grade = str(band.get("grade") or "").strip().upper()
        if low is None or high is None:
            raise _fail(status.HTTP_400_BAD_REQUEST, prefix + f"Band {index + 1} needs numeric min and max percent.")
        if low < 0 or high > 100 or low > high:
            raise _fail(status.HTTP_400_BAD_REQUEST, prefix + f"Band {index + 1} must stay within 0–100 with min <= max.")
        if not grade:
            raise _fail(status.HTTP_400_BAD_REQUEST, prefix + f"Band {index + 1} needs a grade letter.")
        normalized.append({
            "min_percent": str(low),
            "max_percent": str(high),
            "grade": grade,
            "descriptor": str(band.get("descriptor") or "").strip() or None,
            "sort_order": int(band.get("sort_order") or index + 1),
        })

    normalized.sort(key=lambda item: Decimal(item["min_percent"]))

    grades = [item["grade"] for item in normalized]
    if len(set(grades)) != len(grades):
        raise _fail(status.HTTP_400_BAD_REQUEST, prefix + "Grade letters must be unique.")

    first, last = normalized[0], normalized[-1]
    if Decimal(first["min_percent"]) != 0 or Decimal(last["max_percent"]) != 100:
        raise _fail(status.HTTP_400_BAD_REQUEST, prefix + "Bands must cover 0 to 100 exactly.")

    for previous, current in zip(normalized, normalized[1:]):
        prev_max = Decimal(previous["max_percent"])
        next_min = Decimal(current["min_percent"])
        if next_min == prev_max:
            raise _fail(status.HTTP_400_BAD_REQUEST, prefix + "Bands must not overlap at their shared edge.")
        if next_min - prev_max != STEP:
            raise _fail(
                status.HTTP_400_BAD_REQUEST,
                prefix + f"Gap between {previous['grade']} and {current['grade']}: coverage must be continuous in 0.01 steps.",
            )
    return normalized


def grade_for(bands: list[dict], percent: Any) -> Optional[dict]:
    """Find the band containing a percent value (full precision input)."""
    value = _decimal(percent)
    if value is None:
        return None
    for band in bands:
        if Decimal(band["min_percent"]) <= value <= Decimal(band["max_percent"]):
            return band
    return None


def _clear_other_defaults(school_id: str, keep_id: Optional[str] = None) -> None:
    for scale in _select("grade_scales", school_id, is_default=True):
        if keep_id and str(scale["id"]) == str(keep_id):
            continue
        supabase_admin.table("grade_scales").update({"is_default": False}).eq(
            "school_id", school_id
        ).eq("id", scale["id"]).execute()


def _store_bands(school_id: str, scale_id: str, bands: list[dict]) -> None:
    _delete_bands(school_id, scale_id)
    for band in bands:
        _insert("grade_scale_bands", {**band, "school_id": school_id, "scale_id": scale_id})


async def list_scales(user: CurrentUser) -> list[dict]:
    await _check_module(user)
    school_id = _school_id(user)
    scales = _select("grade_scales", school_id)
    bands = _select("grade_scale_bands", school_id)
    for scale in scales:
        scale["bands"] = sorted(
            [band for band in bands if str(band.get("scale_id")) == str(scale["id"])],
            key=lambda band: band.get("sort_order", 0),
        )
    return sorted(scales, key=lambda scale: str(scale.get("name", "")).lower())


async def create_scale(user: CurrentUser, data: dict) -> dict:
    await _check_module(user, write=True)
    _require_admin(user)
    school_id = _school_id(user)
    bands = validate_bands(data.get("bands"))
    name = str(data.get("name") or "").strip()
    if not name:
        raise _fail(status.HTTP_400_BAD_REQUEST, "Grade scale name is required.")
    if _select("grade_scales", school_id, name=name):
        raise _fail(status.HTTP_409_CONFLICT, "A grade scale with this name already exists.")

    is_default = bool(data.get("is_default", False))
    if is_default:
        _clear_other_defaults(school_id)
    scale = _insert("grade_scales", {
        "school_id": school_id, "name": name, "is_default": is_default
    })
    _store_bands(school_id, str(scale["id"]), bands)
    await log_activity(
        action="report_cards.grade_scale_created",
        school_id=school_id,
        user_id=str(user.user_id),
        entity_type="grade_scale",
        entity_id=str(scale.get("id")),
        metadata={"name": name, "band_count": len(bands), "is_default": is_default},
    )
    return {**scale, "bands": bands}


async def update_scale(user: CurrentUser, scale_id: str, data: dict) -> dict:
    await _check_module(user, write=True)
    _require_admin(user)
    school_id = _school_id(user)
    existing = _select("grade_scales", school_id, id=scale_id)
    if not existing:
        raise _fail(status.HTTP_404_NOT_FOUND, "grade_scale_not_found")

    payload: dict[str, Any] = {}
    if "name" in data:
        payload["name"] = str(data["name"]).strip()
    if "is_default" in data:
        payload["is_default"] = bool(data["is_default"])
    if not payload and "bands" not in data:
        raise _fail(status.HTTP_400_BAD_REQUEST, "No fields to update.")

    bands = validate_bands(data["bands"]) if "bands" in data else None
    if payload.get("is_default"):
        _clear_other_defaults(school_id, keep_id=scale_id)
    updated = _update("grade_scales", school_id, scale_id, payload) if payload else existing[0]
    if bands is not None:
        _store_bands(school_id, scale_id, bands)
    await log_activity(
        action="report_cards.grade_scale_updated",
        school_id=school_id,
        user_id=str(user.user_id),
        entity_type="grade_scale",
        entity_id=scale_id,
        metadata={"fields": sorted(payload), "bands_updated": bands is not None},
    )
    stored = _select("grade_scale_bands", school_id, scale_id=scale_id)
    return {
        **updated,
        "bands": bands if bands is not None else sorted(stored, key=lambda row: row.get("sort_order", 0)),
    }


async def set_default(user: CurrentUser, scale_id: str) -> dict:
    return await update_scale(user, scale_id, {"is_default": True})


async def delete_scale(user: CurrentUser, scale_id: str) -> dict:
    await _check_module(user, write=True)
    _require_admin(user)
    school_id = _school_id(user)
    existing = _select("grade_scales", school_id, id=scale_id)
    if not existing:
        raise _fail(status.HTTP_404_NOT_FOUND, "grade_scale_not_found")
    _delete_bands(school_id, scale_id)
    supabase_admin.table("grade_scales").delete().eq("school_id", school_id).eq(
        "id", scale_id
    ).execute()
    await log_activity(
        action="report_cards.grade_scale_deleted",
        school_id=school_id,
        user_id=str(user.user_id),
        entity_type="grade_scale",
        entity_id=scale_id,
        metadata={"name": existing[0].get("name")},
    )
    return {"deleted": True, "id": scale_id}


async def use_nigerian_default(user: CurrentUser) -> dict:
    """Explicit school action only — migration does not seed this scale."""
    await _check_module(user, write=True)
    _require_admin(user)
    school_id = _school_id(user)
    existing = _select("grade_scales", school_id, name=DEFAULT_SCALE_NAME)
    bands = validate_bands(NIGERIAN_DEFAULT_BANDS)
    if existing:
        scale = await set_default(user, str(existing[0]["id"]))
        return {**scale, "bands": bands}

    _clear_other_defaults(school_id)
    scale = _insert("grade_scales", {
        "school_id": school_id, "name": DEFAULT_SCALE_NAME, "is_default": True
    })
    _store_bands(school_id, str(scale["id"]), bands)
    await log_activity(
        action="report_cards.nigerian_default_scale_created",
        school_id=school_id,
        user_id=str(user.user_id),
        entity_type="grade_scale",
        entity_id=str(scale.get("id")),
        metadata={"band_count": len(bands)},
    )
    return {**scale, "bands": bands}


def default_bands_for_school(school_id: str) -> list[dict]:
    """
    Thin DB layer for calculation: current default scale bands, or the
    built-in Nigerian bands when a school has not configured one.
    """
    scales = [
        scale for scale in _select("grade_scales", str(school_id), is_default=True)
    ]
    if not scales:
        return validate_bands(NIGERIAN_DEFAULT_BANDS)
    scale_id = str(scales[0]["id"])
    bands = _select("grade_scale_bands", str(school_id), scale_id=scale_id)
    return validate_bands(bands) if bands else validate_bands(NIGERIAN_DEFAULT_BANDS)
