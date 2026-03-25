# app/services/demo_school_service.py
#
# Handles demo school resets and the scheduled refresh loop.

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from app.core.config import settings
from app.core.database import supabase_admin
from app.utils.seed_demo_school import seed_demo_school
from app.utils.datetime_utils import parse_iso_datetime

logger = logging.getLogger(__name__)


def _parse_iso(ts: str | None) -> datetime | None:
    return parse_iso_datetime(ts)


def _seconds_until_next_daily_run(hour: int, minute: int, tz_name: str) -> float:
    tz = ZoneInfo(tz_name)
    now_local = datetime.now(tz)
    run_today = now_local.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if now_local >= run_today:
        run_today += timedelta(days=1)
    return max((run_today - now_local).total_seconds(), 1.0)


def _safe_delete_table(table_name: str, school_id: str) -> None:
    try:
        supabase_admin.table(table_name).delete().eq("school_id", school_id).execute()
    except Exception as exc:
        msg = str(exc).lower()
        if "relation" in msg and "does not exist" in msg:
            logger.warning("Skipping delete for missing table: %s", table_name)
            return
        raise


def _clear_demo_school_data(school_id: str) -> None:
    # Order matters for FK constraints.
    for table_name in [
        "payments",
        "invoice_line_items",
        "invoices",
        "notification_logs",
        "activity_logs",
        "student_enrollments",
        "students",
        "fee_line_items",
        "fee_structures",
        "classes",
        "terms",
        "academic_sessions",
    ]:
        _safe_delete_table(table_name, school_id)


def reset_demo_school(school_id: str, triggered_by: str = "manual") -> None:
    school = (
        supabase_admin.table("schools")
        .select("id, name, mode")
        .eq("id", school_id)
        .limit(1)
        .execute()
    )
    if not school.data:
        raise ValueError("School not found")
    if school.data[0].get("mode") != "demo":
        raise ValueError("Can only reset demo schools")

    _clear_demo_school_data(school_id)
    seed_demo_school(school_id=school_id, ensure_demo_user=False, force_seed=True)

    now = datetime.now(timezone.utc).isoformat()
    supabase_admin.table("schools").update({
        "demo_last_reset_at": now,
        "demo_expires_at": None,
        "updated_at": now,
    }).eq("id", school_id).execute()

    logger.info("Demo school reset school=%s by=%s", school_id, triggered_by)


async def reset_due_demo_schools() -> int:
    now = datetime.now(timezone.utc)
    interval = timedelta(days=settings.DEMO_SCHOOL_RESET_INTERVAL_DAYS)
    result = (
        supabase_admin.table("schools")
        .select("id, name, demo_last_reset_at")
        .eq("mode", "demo")
        .execute()
    )
    rows = result.data or []
    if not rows:
        return 0

    reset_count = 0
    for row in rows:
        last_reset = _parse_iso(row.get("demo_last_reset_at"))
        if not last_reset or (now - last_reset) >= interval:
            try:
                reset_demo_school(row["id"], triggered_by="scheduler")
                reset_count += 1
            except Exception as exc:
                logger.error("Failed demo reset school=%s err=%s", row.get("id"), exc)

    return reset_count


async def demo_reset_scheduler_loop(stop_event: asyncio.Event) -> None:
    hour = settings.DEMO_SCHOOL_RESET_HOUR
    minute = settings.DEMO_SCHOOL_RESET_MINUTE
    tz_name = settings.TIMEZONE
    logger.info("Demo reset scheduler started at %02d:%02d (%s)", hour, minute, tz_name)
    while not stop_event.is_set():
        sleep_for = _seconds_until_next_daily_run(hour, minute, tz_name)
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=sleep_for)
            break
        except asyncio.TimeoutError:
            pass
        if stop_event.is_set():
            break
        try:
            reset_count = await reset_due_demo_schools()
            logger.info("Demo reset scheduler run complete: reset=%s", reset_count)
        except Exception as exc:
            logger.error("Demo reset scheduler run failed: %s", exc, exc_info=True)
