# app/services/referral_service.py
#
# Referral lifecycle:
#
#   generate_referral_code(school_name, school_id)
#       → called once at school creation
#
#   record_referral(referred_school_id, referral_code)
#       → called at onboarding when code is entered in Appsmith
#       → creates referrals row, status=pending, both gates=False
#
#   mark_onboarding_paid(referred_school_id)
#       → called when onboarding fee payment is confirmed
#       → sets onboarding_fee_paid=True
#       → if first_subscription_paid already True, trigger fires
#
#   mark_first_subscription_paid(referred_school_id, subscription_id)
#       → called when first subscription invoice is marked paid
#       → sets first_subscription_paid=True
#       → if onboarding_fee_paid already True, trigger fires
#
#   apply_referral_credits(school_id, ...)
#       → called inside generate_term_subscription_invoices()
#       → deducts student credit, free terms, or amount credit from invoice
#
#   send_referral_nudge(school_id, collection_rate, term_name)
#       → called at term end when collection rate >= 90%
#       → sends SMS praising the school and showing their referral code

from __future__ import annotations

import logging
from datetime import datetime, timezone
from decimal import Decimal

from app.core.database import supabase_admin
from app.utils.datetime_utils import parse_iso_datetime
from app.services.pricing_service import (
    MINIMUM_BILLABLE_STUDENTS,
    calculate_subscription_quote,
    BillingCycle,
)

logger = logging.getLogger(__name__)

FREE_TERM_CAP_SINGLE = Decimal("200000")   # 1 free term cap
FREE_TERM_CAP_DOUBLE = Decimal("400000")   # 2 free terms cap


# ═══════════════════════════════════════════════════════════════
# 1. GENERATE REFERRAL CODE
# ═══════════════════════════════════════════════════════════════

def generate_referral_code(school_name: str, school_id: str) -> str:
    result = supabase_admin.rpc(
        "fn_generate_referral_code",
        {"p_school_name": school_name},
    ).execute()

    code = result.data
    if not code:
        import random
        prefix = "".join(c for c in school_name.upper() if c.isalpha())[:3].ljust(3, "X")
        code = f"{prefix}-{random.randint(1000, 9999)}"

    supabase_admin.table("schools").update({
        "referral_code": code,
    }).eq("id", school_id).execute()

    logger.info("Referral code generated: school=%s code=%s", school_id, code)
    return code


# ═══════════════════════════════════════════════════════════════
# 2. RECORD REFERRAL AT ONBOARDING
# ═══════════════════════════════════════════════════════════════

def record_referral(referred_school_id: str, referral_code: str) -> dict | None:
    """
    Called during onboarding when you enter a referral code in Appsmith.
    Creates a pending referral row. No reward fires yet.
    Both gates (onboarding fee + first subscription) must pass first.
    """
    result = (
        supabase_admin.table("schools")
        .select("id, name")
        .eq("referral_code", referral_code.upper().strip())
        .limit(1)
        .execute()
    )
    if not result.data:
        logger.warning("Invalid referral code entered: %s", referral_code)
        return None

    referring = result.data[0]
    if referring["id"] == referred_school_id:
        logger.warning("School tried to refer itself: %s", referred_school_id)
        return None

    # Idempotent — don't create duplicates
    existing = (
        supabase_admin.table("referrals")
        .select("id, status")
        .eq("referring_school_id", referring["id"])
        .eq("referred_school_id", referred_school_id)
        .limit(1)
        .execute()
    )
    if existing.data:
        return existing.data[0]

    # Link schools
    supabase_admin.table("schools").update({
        "referred_by_school_id": referring["id"],
    }).eq("id", referred_school_id).execute()

    row = supabase_admin.table("referrals").insert({
        "referring_school_id":     referring["id"],
        "referred_school_id":      referred_school_id,
        "referral_code_used":      referral_code.upper().strip(),
        "status":                  "pending",
        "onboarding_fee_paid":     False,
        "first_subscription_paid": False,
    }).execute()

    logger.info(
        "Referral recorded (pending): referring=%s referred=%s",
        referring["name"], referred_school_id,
    )
    return row.data[0] if row.data else None


# ═══════════════════════════════════════════════════════════════
# 3a. GATE 1 — ONBOARDING FEE PAID
# Call this when you mark an onboarding_fee row as paid
# ═══════════════════════════════════════════════════════════════

def mark_onboarding_paid(referred_school_id: str) -> None:
    """
    Gate 1 passed. If Gate 2 already passed, trigger fires automatically.
    """
    result = (
        supabase_admin.table("referrals")
        .select("id, onboarding_fee_paid")
        .eq("referred_school_id", referred_school_id)
        .eq("status", "pending")
        .limit(1)
        .execute()
    )
    if not result.data:
        return  # no pending referral — school wasn't referred

    if result.data[0].get("onboarding_fee_paid"):
        return  # already marked

    supabase_admin.table("referrals").update({
        "onboarding_fee_paid":    True,
        "onboarding_fee_paid_at": datetime.now(timezone.utc).isoformat(),
    }).eq("id", result.data[0]["id"]).execute()
    # If first_subscription_paid is already True, the BEFORE UPDATE
    # trigger fn_qualify_referral fires and stacks the reward.
    logger.info("Referral gate 1 passed (onboarding fee): referred=%s", referred_school_id)


# ═══════════════════════════════════════════════════════════════
# 3b. GATE 2 — FIRST SUBSCRIPTION PAID
# Call this when first platform_subscription is marked paid
# ═══════════════════════════════════════════════════════════════

def mark_first_subscription_paid(
    referred_school_id: str,
    subscription_id: str,
) -> None:
    """
    Gate 2 passed. If Gate 1 already passed, trigger fires automatically.
    Only fires on the FIRST subscription — subsequent payments are ignored.
    """
    result = (
        supabase_admin.table("referrals")
        .select("id, first_subscription_paid")
        .eq("referred_school_id", referred_school_id)
        .eq("status", "pending")
        .limit(1)
        .execute()
    )
    if not result.data:
        return

    if result.data[0].get("first_subscription_paid"):
        return  # already marked — don't fire twice

    supabase_admin.table("referrals").update({
        "first_subscription_paid":    True,
        "first_subscription_paid_at": datetime.now(timezone.utc).isoformat(),
        "reward_subscription_id":     subscription_id,
    }).eq("id", result.data[0]["id"]).execute()

    logger.info(
        "Referral gate 2 passed (first subscription): referred=%s sub=%s",
        referred_school_id, subscription_id,
    )


# ═══════════════════════════════════════════════════════════════
# 4. APPLY CREDITS AT INVOICE GENERATION
# Called inside generate_term_subscription_invoices()
# ═══════════════════════════════════════════════════════════════

def apply_referral_credits(
    school_id: str,
    base_billable_students: int,
    base_amount: Decimal,
    subscription_id: str,
) -> tuple[int, Decimal, str | None]:
    """
    Returns (adjusted_students, adjusted_amount, reward_type_applied).

    Priority order:
      1. Free terms (reduces amount, capped)
      2. Student credit (reduces billable count, floored at minimum)

    All credits consumed after application.
    Expired credits cleared silently.
    """
    result = (
        supabase_admin.table("schools")
        .select(
            "referral_credit_students, referral_credit_amount, "
            "referral_free_terms, referral_credit_expires_at"
        )
        .eq("id", school_id)
        .limit(1)
        .execute()
    )
    if not result.data:
        return base_billable_students, base_amount, None

    school     = result.data[0]
    now        = datetime.now(timezone.utc)
    expires_at = school.get("referral_credit_expires_at")

    # Check expiry
    if expires_at:
        expiry = parse_iso_datetime(expires_at)
        if expiry and now > expiry:
            _clear_credits(school_id)
            logger.info("Referral credits expired and cleared: school=%s", school_id)
            return base_billable_students, base_amount, None

    credit_students = int(school.get("referral_credit_students") or 0)
    free_terms      = int(school.get("referral_free_terms") or 0)

    if credit_students == 0 and free_terms == 0:
        return base_billable_students, base_amount, None

    adjusted_students = base_billable_students
    adjusted_amount   = base_amount
    reward_applied    = None

    # Apply free terms first
    if free_terms > 0:
        cap = FREE_TERM_CAP_DOUBLE if free_terms >= 2 else FREE_TERM_CAP_SINGLE
        discount = min(base_amount, cap)
        adjusted_amount = max(base_amount - discount, Decimal("0"))
        reward_applied  = "two_terms_free" if free_terms >= 2 else "term_free"
        logger.info(
            "Free term credit applied: school=%s free_terms=%s discount=₦%s final=₦%s",
            school_id, free_terms, discount, adjusted_amount,
        )

    # Apply student credit
    if credit_students > 0:
        adjusted_students = max(
            base_billable_students - credit_students,
            MINIMUM_BILLABLE_STUDENTS,
        )
        reward_applied = reward_applied or "student_credit"
        logger.info(
            "Student credit applied: school=%s -%s students → %s billable",
            school_id, credit_students, adjusted_students,
        )

    # Consume all credits
    _clear_credits(school_id)

    # Mark referral rows as rewarded
    supabase_admin.table("referrals").update({
        "status":                "rewarded",
        "reward_subscription_id": subscription_id,
    }).eq("referring_school_id", school_id).eq("status", "qualified").execute()

    return adjusted_students, adjusted_amount, reward_applied


def _clear_credits(school_id: str) -> None:
    supabase_admin.table("schools").update({
        "referral_credit_students":   0,
        "referral_credit_amount":     0,
        "referral_free_terms":        0,
        "referral_credit_expires_at": None,
    }).eq("id", school_id).execute()


# ═══════════════════════════════════════════════════════════════
# 5. REFERRAL NUDGE SMS — send after 90%+ collection rate term
# ═══════════════════════════════════════════════════════════════

async def send_referral_nudge(
    school_id: str,
    school_name: str,
    referral_code: str,
    collection_rate: float,
    term_name: str,
) -> None:
    """
    Sends a congratulatory SMS to the school admin praising their collection
    rate and nudging them to refer other schools.

    Call this at term-end from your term closing logic when:
        collection_rate >= 0.90

    The message is sent to the school's primary admin phone number.
    """
    if collection_rate < 0.90:
        return

    # Get school admin phone
    admin_result = (
        supabase_admin.table("users")
        .select("phone")
        .eq("school_id", school_id)
        .eq("role", "school_admin")
        .limit(1)
        .execute()
    )
    if not admin_result.data:
        logger.warning("No admin phone for referral nudge: school=%s", school_id)
        return

    phone = admin_result.data[0].get("phone")
    if not phone:
        return

    rate_pct  = int(collection_rate * 100)
    short_name = school_name.split()[0]   # "Greenfield Academy" → "Greenfield"

    sms = (
        f"{short_name}, great {term_name}! You collected {rate_pct}% of fees. "
        f"Know another school struggling with fee collection? "
        f"Refer them with code {referral_code} and get ₦15,000 off your next bill. "
        f"3 referrals = a FULL TERM FREE. - SchoolPay"
    )

    # Import here to avoid circular imports
    from app.services.notification_service import (
        _send_termii,
        _resolve_termii_credentials,
        _log_notification,
    )
    from app.utils.notification_guard import STAGING_ALLOWLIST_STATUS

    creds = _resolve_termii_credentials(school_id)
    sms_result = await _send_termii("generic", phone, sms, creds)

    # Non-production allowlist blocks are recorded just like the other
    # notification flows. This branch never runs in production.
    if sms_result.status == STAGING_ALLOWLIST_STATUS:
        await _log_notification(
            school_id=school_id,
            student_id=None,
            payment_id=None,
            phone=phone,
            channel="sms",
            notification_type="referral_nudge",
            status="skipped",
            sms_status=sms_result.status,
            message_preview=sms,
        )

    logger.info(
        "Referral nudge sent: school=%s rate=%s%% code=%s",
        school_id, rate_pct, referral_code,
    )
