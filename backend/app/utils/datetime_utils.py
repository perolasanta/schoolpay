from __future__ import annotations

from datetime import datetime, timezone
from typing import Any


def ensure_aware(dt: datetime, tz: timezone = timezone.utc) -> datetime:
    """
    Ensure a datetime is timezone-aware. If naive, assume the provided tz.
    """
    if dt.tzinfo is None or dt.tzinfo.utcoffset(dt) is None:
        return dt.replace(tzinfo=tz)
    return dt


def parse_iso_datetime(value: Any, tz: timezone = timezone.utc) -> datetime | None:
    """
    Parse an ISO8601 string (or datetime) into a timezone-aware datetime.
    Returns None if value is falsy or cannot be parsed.
    """
    if not value:
        return None
    if isinstance(value, datetime):
        return ensure_aware(value, tz)
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except Exception:
        return None
    return ensure_aware(dt, tz)
