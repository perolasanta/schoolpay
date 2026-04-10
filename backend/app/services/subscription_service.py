# app/services/subscription_service.py
#
# Enforces subscription billing rules automatically.
# Runs as a scheduled background task (same pattern as overdue_scheduler_loop).
#
# What this scheduler does daily:
#   1. Finds subscriptions past due_date but within grace period  → sends warning SMS to you
#   2. Finds subscriptions past grace_period_ends + not paid      → applies 5% penalty (once only)
#   3. Finds subscriptions past grace_period_ends + 7 days        → suspends school (locked out)

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from app.core.config import settings
from app.core.database import supabase_admin
from app.utils.datetime_utils import parse_iso_datetime
from app.services.pricing_service import calculate_late_penalty, calculate_subscription_quote, BillingCycle
from app.services.notification_service import (
    send_subscription_overdue_reminders,
    _try_acquire_scheduler_lock,
)
from app.services.referral_service import apply_referral_credits
from app.services.school_mode_service import is_demo


logger = logging.getLogger(__name__)


# ═══════════════════════════════════════════════════════════════
# PENALTY ENFORCEMENT
# Runs daily. Applies 5% penalty once grace period expires.
# ═══════════════════════════════════════════════════════════════

async def apply_late_penalties() -> int:
    """
    Find overdue subscriptions past grace_period_ends.
    Apply 5% penalty once. Never applies twice to the same subscription.
    """
    now = datetime.now(timezone.utc).isoformat()

    result = (
        supabase_admin.table("platform_subscriptions")
        .select("id, school_id, amount_due, penalty_amount, penalty_waived, grace_period_ends, schools(name)")
        .eq("status", "overdue")
        .eq("penalty_amount", 0)        # penalty not yet applied
        .eq("penalty_waived", False)
        .lt("grace_period_ends", now)   # grace period has expired
        .execute()
    )
    rows = result.data or []
    if not rows:
        logger.info("Penalty check: no eligible subscriptions")
        return 0

    applied = 0
    for row in rows:
        try:
            penalty = calculate_late_penalty(row["amount_due"])
            supabase_admin.table("platform_subscriptions").update({
                "penalty_amount":     float(penalty.penalty_amount),
                "amount_due":         float(penalty.total_due),   # update amount_due to include penalty
                "penalty_applied_at": datetime.now(timezone.utc).isoformat(),
            }).eq("id", row["id"]).execute()

            school_name = (row.get("schools") or {}).get("name", row["school_id"])
            logger.info(
                "Penalty applied: school=%s sub=%s penalty=₦%s total=₦%s",
                school_name, row["id"], penalty.penalty_amount, penalty.total_due,
            )
            applied += 1
        except Exception as exc:
            logger.error("Failed to apply penalty for sub=%s err=%s", row["id"], exc)

    return applied


async def mark_overdue_subscriptions() -> int:
    """
    Mark subscriptions as overdue once due_date has passed.
    """
    now = datetime.now(timezone.utc).isoformat()
    res = (
        supabase_admin.table("platform_subscriptions")
        .select("id")
        .eq("status", "pending")
        .lt("due_date", now)
        .execute()
    )
    rows = res.data or []
    if not rows:
        return 0
    updated = (
        supabase_admin.table("platform_subscriptions")
        .update({"status": "overdue"})
        .in_("id", [r["id"] for r in rows])
        .execute()
    )
    return len(updated.data or [])


# ═══════════════════════════════════════════════════════════════
# SUSPENSION ENFORCEMENT
# Schools that ignore penalty + 7 more days → suspended
# ═══════════════════════════════════════════════════════════════

async def suspend_overdue_schools() -> int:
    """
    Suspend schools that are overdue + past grace + 7 day penalty window.
    Sets subscription_status = 'suspended' on the schools table.
    The FastAPI subscription middleware already blocks suspended schools.
    """
    suspension_cutoff = (
        datetime.now(timezone.utc) - timedelta(days=7)
    ).isoformat()

    result = (
        supabase_admin.table("platform_subscriptions")
        .select("id, school_id, penalty_applied_at, schools(name, subscription_status)")
        .eq("status", "overdue")
        .eq("penalty_waived", False)
        .lt("penalty_applied_at", suspension_cutoff)
        .execute()
    )
    rows = result.data or []
    if not rows:
        return 0

    suspended = 0
    for row in rows:
        school = row.get("schools") or {}
        if school.get("subscription_status") == "suspended":
            continue  # already suspended

        try:
            supabase_admin.table("schools").update({
                "subscription_status": "suspended",
            }).eq("id", row["school_id"]).execute()

            supabase_admin.table("platform_subscriptions").update({
                "status": "suspended",
            }).eq("id", row["id"]).execute()

            logger.warning(
                "School SUSPENDED for non-payment: school_id=%s name=%s",
                row["school_id"], school.get("name", "unknown"),
            )
            suspended += 1
        except Exception as exc:
            logger.error("Failed to suspend school=%s err=%s", row["school_id"], exc)

    return suspended


# ═══════════════════════════════════════════════════════════════
# SUBSCRIPTION INVOICE GENERATION
# Call this at the start of each new term for all active schools.
# It now triggers immediately after schools create term invoices (fees endpoint),
# so it runs before the term starts.
# This is no longer scheduled in the daily subscription loop.
# ═══════════════════════════════════════════════════════════════

async def generate_term_subscription_invoices(
    term_id: str,
    triggered_by: str,   # platform_user_id
) -> dict:
    """
    Generate platform_subscriptions rows for all active schools for a new term.

    Steps:
    1. Find all active schools
    2. Count their enrolled students for the new term
    3. Calculate quote using pricing_service
    4. Insert subscription row (status = pending, due_date = 14 days from now)
    5. Skip schools that already have a subscription for this term

    Returns summary of what was generated.
    """

    
    now = datetime.now(timezone.utc)
    due_date = (now + timedelta(days=14)).isoformat()
    grace_ends = (now + timedelta(days=14 + 30)).isoformat()  # due + 30 day grace

    # Active schools only
    schools_result = (
        supabase_admin.table("schools")
        .select("id, name, subscription_status, created_at, onboarding_fee_paid")
        .in_("subscription_status", ["active", "trial"])
        .execute()
    )
    schools = schools_result.data or []

    generated = 0
    skipped   = 0
    errors    = 0

    # Fetch onboarding fee tiers (editable in platform settings)
    settings_row = (
        supabase_admin.table("platform_settings")
        .select("onboarding_fee_small, onboarding_fee_medium, onboarding_fee_large")
        .eq("id", 1)
        .maybe_single()
        .execute()
    )
    s = settings_row.data or {}
    onboarding_small = Decimal(str(s.get("onboarding_fee_small", 75000)))
    onboarding_medium = Decimal(str(s.get("onboarding_fee_medium", 100000)))
    onboarding_large = Decimal(str(s.get("onboarding_fee_large", 150000)))

    for school in schools:
        school_id = school["id"]

        # Skip demo schools — they are never billed
        if is_demo(school_id):
            logger.info("Skipping subscription invoice — demo school=%s", school_id)
            skipped += 1
            continue

        # Skip if subscription already exists for this term
        existing = (
            supabase_admin.table("platform_subscriptions")
            .select("id")
            .eq("school_id", school_id)
            .eq("term_id", term_id)
            .limit(1)
            .execute()
        )
        if existing.data:
            skipped += 1
            continue

        # Snapshot billing: count students from invoices created for this term.
        # This prevents mid-term transfers from changing the current term’s bill.
        invoice_rows = (
            supabase_admin.table("invoices")
            .select("student_id")
            .eq("school_id", school_id)
            .eq("term_id", term_id)
            .execute()
        )
        if invoice_rows.data:
            student_ids = {row.get("student_id") for row in (invoice_rows.data or []) if row.get("student_id")}
            student_count = len(student_ids)
        else:
            # Fallback: if invoices are not yet generated, use enrollments as a best-effort count.
            enrollment_result = (
                supabase_admin.table("student_enrollments")
                .select("id", count="exact")
                .eq("school_id", school_id)
                .execute()
            )
            student_count = enrollment_result.count or 0

        # Is this school's second year? (renewal fee applies)
        created = parse_iso_datetime(school.get("created_at"))
        is_renewal = (now - created).days >= 365 if created else False

        quote = calculate_subscription_quote(
            school_id=school_id,
            student_count=student_count,
            billing_cycle=BillingCycle.TERMLY,
            is_renewal=is_renewal,
        )
        onboarding_fee = Decimal("0")
        includes_onboarding_fee = False
        if not school.get("onboarding_fee_paid"):
            if student_count <= 200:
                onboarding_fee = onboarding_small
            elif student_count <= 500:
                onboarding_fee = onboarding_medium
            else:
                onboarding_fee = onboarding_large
            includes_onboarding_fee = True

        try:
            insert_res = supabase_admin.table("platform_subscriptions").insert({
                "school_id":           school_id,
                "term_id":             term_id,
                "total_amount":        float(quote.base_amount),
                "amount_due":          float(quote.final_amount + onboarding_fee),
                "base_amount":         float(quote.base_amount),
                "discount_amount":     float(quote.discount_amount),
                "penalty_amount":      0,
                "student_count":       quote.student_count,
                "billable_students":   quote.billable_students,
                "billable_student_count": quote.billable_students,  # snapshot at billing time
                "billing_locked_at":   now.isoformat(),
                "tier_label":          quote.tier_label,
                "rate_per_student":    float(quote.rate_per_student),
                "billing_cycle":       quote.billing_cycle,
                "terms_covered":       quote.terms_covered,
                "includes_renewal_fee": quote.includes_renewal_fee,
                "onboarding_fee_amount": float(onboarding_fee),
                "includes_onboarding_fee": includes_onboarding_fee,
                "status":              "pending",
                "due_date":            due_date,
                "grace_period_ends":   grace_ends,
                "created_by":          triggered_by,
            }).execute()

            # Apply referral credits (adjusts amount + billable students)
            if insert_res.data:
                sub_id = insert_res.data[0]["id"]
                adjusted_students, adjusted_amount, _reward = apply_referral_credits(
                    school_id=school_id,
                    base_billable_students=quote.billable_students,
                    base_amount=quote.final_amount,
                    subscription_id=sub_id,
                )
                if adjusted_students != quote.billable_students or adjusted_amount != quote.final_amount:
                    supabase_admin.table("platform_subscriptions").update({
                        "billable_students": adjusted_students,
                        "billable_student_count": adjusted_students,
                        "amount_due": float(adjusted_amount + onboarding_fee),
                    }).eq("id", sub_id).execute()
            generated += 1
            logger.info(
                "Subscription generated: school=%s students=%s billable=%s tier=%s amount=₦%s",
                school["name"], student_count, quote.billable_students,
                quote.tier_label, quote.final_amount,
            )
        except Exception as exc:
            logger.error("Failed to generate subscription for school=%s err=%s", school_id, exc)
            errors += 1

    return {
        "generated": generated,
        "skipped":   skipped,
        "errors":    errors,
        "total":     len(schools),
    }


# ═══════════════════════════════════════════════════════════════
# DAILY SCHEDULER LOOP
# Same pattern as overdue_scheduler_loop in notification_service.py
# Register this in main.py lifespan alongside the SMS scheduler.
# ═══════════════════════════════════════════════════════════════

async def subscription_scheduler_loop(stop_event: asyncio.Event) -> None:
    """
    Runs daily at 08:00 WAT (07:00 UTC).
    Checks for penalties and suspensions.
    """
    logger.info("Subscription scheduler started")
    while not stop_event.is_set():
        # Sleep until next 07:00 UTC
        now = datetime.now(timezone.utc)
        next_run = now.replace(hour=7, minute=0, second=0, microsecond=0)
        if now >= next_run:
            next_run += timedelta(days=1)
        sleep_for = (next_run - now).total_seconds()

        try:
            await asyncio.wait_for(stop_event.wait(), timeout=sleep_for)
            break
        except asyncio.TimeoutError:
            pass

        if stop_event.is_set():
            break

        try:
            if not _try_acquire_scheduler_lock("subscription_scheduler"):
                logger.info("subscription_scheduler: skipped (lock not acquired)")
                continue
            overdue    = await mark_overdue_subscriptions()
            await send_subscription_overdue_reminders()
            penalties  = await apply_late_penalties()
            suspended  = await suspend_overdue_schools()
            logger.info(
                "Subscription scheduler run complete: overdue=%s penalties=%s suspensions=%s",
                overdue, penalties, suspended,
            )
            logger.info("subscription_scheduler: cycle complete")
        except Exception as exc:
            logger.error("subscription_scheduler: error — %s", exc)
            logger.error("Subscription scheduler run failed: %s", exc, exc_info=True)
