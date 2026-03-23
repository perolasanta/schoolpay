# app/api/v1/endpoints/daily_collection.py
#
# Registration — add to app/api/v1/router.py:
#
#   from app.api.v1.endpoints import daily_collection
#   api_router.include_router(daily_collection.router, prefix="/reports", tags=["Reports"])
#
# This gives you:  GET /api/v1/reports/daily

from datetime import date, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, Query

from app.core.database import SchoolDB
from app.schemas.common import APIResponse
from app.core.security import CurrentUser, get_active_user

router = APIRouter()


@router.get("/daily")
async def daily_collection(
    date_from: Optional[date] = Query(None, description="Defaults to Monday of current week"),
    date_to:   Optional[date] = Query(None, description="Defaults to today"),
    user: CurrentUser = Depends(get_active_user),
):
    """
    Bursar end-of-day and weekly collection view.

    Always returns 3 summary cards:
      today_total · yesterday_total · this_week_total

    These 3 are always calculated fresh regardless of date_from / date_to.
    The date range only affects the detailed rows below the cards.

    Detailed rows: one row per day + payment method combination.
    e.g. Mar 10 / Paystack / 42 transactions / ₦2,140,000

    Powered by: v_daily_collection (already in your DB from migration 002)
    Only counts: status='success', is_voided=false (already filtered in the view)
    """
    school_id = str(user.school_id)
    db        = SchoolDB(school_id)

    today      = date.today()
    yesterday  = today - timedelta(days=1)
    week_start = today - timedelta(days=today.weekday())   # Monday

    if date_to   is None: date_to   = today
    if date_from is None: date_from = week_start

    # The view already filters success + non-voided payments.
    # We fetch a window wide enough to cover both the summary cards
    # and the requested range, then split in Python.
    fetch_from = min(week_start, date_from)

    result = (
        db.raw()
        .from_("v_daily_collection")
        .select("payment_date, payment_method, transaction_count, total_amount")
        .eq("school_id", school_id)
        .gte("payment_date", fetch_from.isoformat())
        .lte("payment_date", date_to.isoformat())
        .order("payment_date", desc=True)
        .execute()
    )
    all_rows = result.data or []

    # ── Summary cards ─────────────────────────────────────────
    def _sum(from_d: date, to_d: date) -> float:
        return sum(
            float(r.get("total_amount") or 0)
            for r in all_rows
            if r.get("payment_date") and
               from_d <= date.fromisoformat(str(r["payment_date"])[:10]) <= to_d
        )

    today_total     = _sum(today,      today)
    yesterday_total = _sum(yesterday,  yesterday)
    this_week_total = _sum(week_start, today)

    # ── Detailed rows for the requested range ─────────────────
    rows = [
        {
            "collection_date":   str(r["payment_date"])[:10],
            "payment_method":    r.get("payment_method"),
            "transaction_count": int(r.get("transaction_count") or 0),
            "total_amount":      float(r.get("total_amount") or 0),
        }
        for r in all_rows
        if r.get("payment_date") and
           date_from <= date.fromisoformat(str(r["payment_date"])[:10]) <= date_to
    ]
    
    # following just to test sentry
    #raise ValueError("Sentry is working from production server")
    return APIResponse(
        data={
            "today_total":     today_total,
            "yesterday_total": yesterday_total,
            "this_week_total": this_week_total,
            "date_from":       date_from.isoformat(),
            "date_to":         date_to.isoformat(),
            "rows":            rows,
        },
        message="Daily collection retrieved",
    )


# In any router, temporarily
#@router.get("/sentry-test")
#async def sentry_test():
#    raise ValueError("Sentry is working from local development")
