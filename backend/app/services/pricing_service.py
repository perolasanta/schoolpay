# app/services/pricing_service.py
#
# Single source of truth for all SchoolPay billing rules.
# Every pricing decision lives here. Nothing is hardcoded elsewhere.
#
# Rules enforced:
#   - Tiered per-student pricing (Starter / Growth / Scale)
#   - Minimum billing floor (100 students)
#   - Annual prepay discount (10%)
#   - Late payment penalty (5% after grace period)
#   - Paystack convenience fee passed to parent

from __future__ import annotations
from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP
from enum import Enum


# ═══════════════════════════════════════════════════════════════
# PRICING CONSTANTS — change here, changes everywhere
# ═══════════════════════════════════════════════════════════════

MINIMUM_BILLABLE_STUDENTS   = 100        # floor — schools with fewer still pay for 100
ANNUAL_PREPAY_DISCOUNT_PCT  = Decimal("0.10")   # 10% off if all 3 terms paid upfront
LATE_PENALTY_PCT            = Decimal("0.05")   # 5% added after grace period expires
GRACE_PERIOD_DAYS           = 30                # days after due date before penalty kicks in
ANNUAL_RENEWAL_FEE          = Decimal("30000")  # ₦30,000 charged from year 2 onwards

# Paystack fee structure (passed to parent as convenience fee)
PAYSTACK_PERCENTAGE         = Decimal("0.015")  # 1.5%
PAYSTACK_FLAT_FEE           = Decimal("100")    # ₦100
PAYSTACK_FEE_CAP            = Decimal("2000")   # ₦2,000 max

# Onboarding fees by school size
ONBOARDING_FEES = {
    "small":  Decimal("75000"),   # 1–200 students
    "medium": Decimal("100000"),  # 201–500 students
    "large":  Decimal("150000"),  # 501+ students
}

# Per-student per-term tiers
PRICING_TIERS = [
    {"label": "Starter", "min": 1,    "max": 200,  "rate": Decimal("1000")},
    {"label": "Growth",  "min": 201,  "max": 500,  "rate": Decimal("900")},
    {"label": "Scale",   "min": 501,  "max": 1000, "rate": Decimal("800")},
    # 1000+ → negotiated (falls back to Scale rate until manually overridden)
]


# ═══════════════════════════════════════════════════════════════
# DATA CLASSES
# ═══════════════════════════════════════════════════════════════

class BillingCycle(str, Enum):
    TERMLY = "termly"
    ANNUAL = "annual"   # all 3 terms paid upfront → 10% discount


@dataclass
class SubscriptionQuote:
    """
    Full breakdown of what a school owes for a subscription period.
    """
    school_id:            str
    student_count:        int          # actual enrolled students
    billable_students:    int          # max(student_count, MINIMUM_BILLABLE_STUDENTS)
    tier_label:           str          # Starter / Growth / Scale
    rate_per_student:     Decimal      # ₦ per student per term
    base_amount:          Decimal      # billable_students × rate × terms_covered
    terms_covered:        int          # 1 (termly) or 3 (annual)
    discount_amount:      Decimal      # prepay discount if annual
    final_amount:         Decimal      # base_amount − discount_amount
    billing_cycle:        BillingCycle
    includes_renewal_fee: bool
    renewal_fee:          Decimal


@dataclass
class ConvenienceFee:
    """
    Paystack fee passed to parent for online payments.
    """
    original_amount:    Decimal   # what the school is owed
    convenience_fee:    Decimal   # 1.5% + ₦100, capped at ₦2,000
    total_charged:      Decimal   # what parent actually pays
    paystack_deduction: Decimal   # what Paystack takes from total_charged
    school_receives:    Decimal   # total_charged − paystack_deduction ≈ original_amount


@dataclass
class PenaltyResult:
    original_amount:  Decimal
    penalty_amount:   Decimal
    total_due:        Decimal
    penalty_pct:      Decimal


# ═══════════════════════════════════════════════════════════════
# PRICING ENGINE
# ═══════════════════════════════════════════════════════════════

def get_pricing_tier(student_count: int) -> dict:
    """Return the matching pricing tier for a given student count."""
    for tier in PRICING_TIERS:
        if tier["min"] <= student_count <= tier["max"]:
            return tier
    # 1000+ → use Scale rate (should be overridden manually for large schools)
    return {**PRICING_TIERS[-1], "label": "Enterprise (negotiated)"}


def calculate_subscription_quote(
    school_id: str,
    student_count: int,
    billing_cycle: BillingCycle = BillingCycle.TERMLY,
    is_renewal: bool = False,        # True from year 2 → adds annual renewal fee
) -> SubscriptionQuote:
    """
    Calculate what a school owes for their next subscription period.

    Examples:
        200 students, termly  → ₦200,000  (200 × ₦1,000 × 1 term)
        80  students, termly  → ₦100,000  (floor: 100 × ₦1,000 × 1 term)
        300 students, termly  → ₦270,000  (300 × ₦900 × 1 term)
        300 students, annual  → ₦729,000  (300 × ₦900 × 3 terms × 0.90 discount)
    """
    billable   = max(student_count, MINIMUM_BILLABLE_STUDENTS)
    tier       = get_pricing_tier(billable)
    rate       = tier["rate"]
    terms      = 3 if billing_cycle == BillingCycle.ANNUAL else 1
    base       = Decimal(str(billable)) * rate * Decimal(str(terms))
    discount   = (base * ANNUAL_PREPAY_DISCOUNT_PCT).quantize(Decimal("1"), rounding=ROUND_HALF_UP) \
                 if billing_cycle == BillingCycle.ANNUAL else Decimal("0")
    final      = base - discount
    renewal    = ANNUAL_RENEWAL_FEE if is_renewal else Decimal("0")

    return SubscriptionQuote(
        school_id=school_id,
        student_count=student_count,
        billable_students=billable,
        tier_label=tier["label"],
        rate_per_student=rate,
        base_amount=base,
        terms_covered=terms,
        discount_amount=discount,
        final_amount=final + renewal,
        billing_cycle=billing_cycle,
        includes_renewal_fee=is_renewal,
        renewal_fee=renewal,
    )


def calculate_convenience_fee(invoice_amount: Decimal | float) -> ConvenienceFee:
    """
    Calculate the Paystack convenience fee to be added to parent's payment.

    Paystack charges: 1.5% + ₦100, capped at ₦2,000.
    We pass this to the parent so the school receives their full invoice amount.

    Formula to gross up (so school receives exactly invoice_amount):
        total = (invoice_amount + 100) / (1 - 0.015)
        convenience_fee = total - invoice_amount
        capped at ₦2,000

    Example:
        Invoice ₦50,000 → convenience fee ₦862 → parent pays ₦50,862
        Invoice ₦120,000 → convenience fee ₦2,000 (capped) → parent pays ₦122,000
    """
    amount = Decimal(str(invoice_amount))

    # Gross-up formula so school receives full amount
    grossed_up      = (amount + PAYSTACK_FLAT_FEE) / (1 - PAYSTACK_PERCENTAGE)
    raw_fee         = grossed_up - amount
    convenience_fee = min(raw_fee, PAYSTACK_FEE_CAP).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    total_charged   = amount + convenience_fee

    # What Paystack actually deducts from total_charged
    paystack_cut    = min(
        total_charged * PAYSTACK_PERCENTAGE + PAYSTACK_FLAT_FEE,
        PAYSTACK_FEE_CAP,
    ).quantize(Decimal("1"), rounding=ROUND_HALF_UP)

    return ConvenienceFee(
        original_amount=amount,
        convenience_fee=convenience_fee,
        total_charged=total_charged,
        paystack_deduction=paystack_cut,
        school_receives=total_charged - paystack_cut,
    )

def build_paystack_charge(invoice_amount: float) -> dict:
    """
    Wrapper around calculate_convenience_fee that returns a flat dict
    ready for use in the Paystack initialize endpoint.

    Usage:
        charge = build_paystack_charge(float(balance))
        paystack_payload["amount"] = charge["paystack_kobo"]
    """
    fee = calculate_convenience_fee(Decimal(str(invoice_amount)))
    return {
        "original_amount":    float(fee.original_amount),
        "convenience_fee":    float(fee.convenience_fee),
        "total_charged":      float(fee.total_charged),
        "paystack_kobo":      int(fee.total_charged * 100),
        "paystack_deduction": float(fee.paystack_deduction),
        "school_receives":    float(fee.school_receives),
    }

def calculate_late_penalty(overdue_amount: Decimal | float) -> PenaltyResult:
    """
    Apply 5% late payment penalty to an overdue subscription amount.
    Called by the subscription scheduler after grace period expires.
    """
    amount  = Decimal(str(overdue_amount))
    penalty = (amount * LATE_PENALTY_PCT).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    return PenaltyResult(
        original_amount=amount,
        penalty_amount=penalty,
        total_due=amount + penalty,
        penalty_pct=LATE_PENALTY_PCT * 100,
    )


def get_onboarding_fee(student_count: int) -> Decimal:
    """Return onboarding fee based on school size."""
    if student_count <= 200:
        return ONBOARDING_FEES["small"]
    elif student_count <= 500:
        return ONBOARDING_FEES["medium"]
    else:
        return ONBOARDING_FEES["large"]


def format_quote_summary(quote: SubscriptionQuote) -> dict:
    """
    Human-readable breakdown for super admin panel and school invoices.
    """
    lines = [
        {
            "description": f"Platform fee — {quote.tier_label} tier "
                           f"({quote.billable_students} students × ₦{quote.rate_per_student:,} "
                           f"× {quote.terms_covered} term{'s' if quote.terms_covered > 1 else ''})",
            "amount": float(quote.base_amount),
        }
    ]
    if quote.discount_amount > 0:
        lines.append({
            "description": f"Annual prepay discount (10%)",
            "amount": -float(quote.discount_amount),
        })
    if quote.includes_renewal_fee:
        lines.append({
            "description": "Annual platform renewal fee",
            "amount": float(quote.renewal_fee),
        })
    if quote.student_count < MINIMUM_BILLABLE_STUDENTS:
        lines.append({
            "description": f"Note: minimum billing floor applied "
                           f"({quote.student_count} enrolled → billed for {MINIMUM_BILLABLE_STUDENTS})",
            "amount": None,
        })
    return {
        "lines":        lines,
        "total":        float(quote.final_amount),
        "billing_cycle": quote.billing_cycle,
        "tier":         quote.tier_label,
    }