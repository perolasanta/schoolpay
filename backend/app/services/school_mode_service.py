# app/services/school_mode_service.py
#
# Single source of truth for school mode resolution.
# All payment, SMS, and billing code calls these helpers.
# Never check school mode inline — always use these functions.

from __future__ import annotations
import logging
from app.core.config import settings
from app.core.database import supabase_admin
from app.utils.phone import normalize_phone

logger = logging.getLogger(__name__)


def get_school_mode(school_id: str) -> str:
    """
    Returns 'live' or 'demo'.
    Defaults to 'live' on any error — fail safe, never accidentally demo a live school.
    """
    try:
        result = (
            supabase_admin.table("schools")
            .select("mode")
            .eq("id", school_id)
            .limit(1)
            .execute()
        )
        row = (result.data or [{}])[0]
        mode = row.get("mode", "live")

        return mode
    except Exception as exc:
        logger.error("Could not resolve school mode school=%s err=%s", school_id, exc)
        return "live"  # fail safe


def is_demo(school_id: str) -> bool:
    return get_school_mode(school_id) == "demo"


ONLINE_PAYMENTS_DISABLED_DETAIL = (
    "Online payments are not enabled for this school. Please use bank transfer instead."
)


def online_payments_enabled(
    school_id: str | None,
    *,
    bank_account_is_verified: bool = False,
) -> bool:
    """
    True only when the platform switch, school flag, and verified bank are on.

    ``bank_account_is_verified`` is used only while saving a freshly resolved
    bank account, before that verified state has been persisted. All checkout
    callers use the default and must find a verified saved bank account.
    Fails closed if any required row cannot be read.
    """
    if not settings.PAYSTACK_ENABLED or not school_id:
        return False
    try:
        result = (
            supabase_admin.table("schools")
            .select("online_payments_enabled")
            .eq("id", str(school_id))
            .limit(1)
            .execute()
        )
        row = (result.data or [{}])[0]
        if not row.get("online_payments_enabled"):
            return False
        if bank_account_is_verified:
            return True

        bank_result = (
            supabase_admin.table("school_bank_accounts")
            .select("is_verified, verification_status")
            .eq("school_id", str(school_id))
            .limit(1)
            .execute()
        )
        bank = (bank_result.data or [{}])[0]
        return bool(bank.get("is_verified")) and bank.get("verification_status") in (
            None,
            "verified",
        )
    except Exception as exc:
        logger.error(
            "Could not resolve online payment setting school=%s err=%s",
            school_id,
            exc,
        )
        return False


def resolve_paystack_credentials(school_id: str) -> tuple[str, str]:
    """
    Returns (secret_key, public_key) based on school mode.
    Demo → test keys. Live → live keys.
    """
    mode = get_school_mode(school_id)
    if mode == "demo":
        secret = settings.PAYSTACK_TEST_SECRET_KEY or settings.PAYSTACK_SECRET_KEY
        public = settings.PAYSTACK_TEST_PUBLIC_KEY or settings.PAYSTACK_PUBLIC_KEY
        logger.debug("Using TEST Paystack keys for demo school=%s", school_id)
        return secret, public

    return settings.PAYSTACK_SECRET_KEY, settings.PAYSTACK_PUBLIC_KEY


def sms_allowed(school_id: str, *, consume: bool = False) -> bool:
    """
    Demo schools are allowed to send SMS only within a cap.
    When consume=True, we increment the demo counter for an allowed send.
    """
    if not is_demo(school_id):
        return True
    if not consume:
        return True
    try:
        result = (
            supabase_admin.table("schools")
            .select("demo_sms_count, demo_sms_cap")
            .eq("id", school_id)
            .limit(1)
            .execute()
        )
        row = (result.data or [{}])[0]
        count = int(row.get("demo_sms_count") or 0)
        cap = int(row.get("demo_sms_cap") or 20)
        if count >= cap:
            return False
        supabase_admin.table("schools").update({
            "demo_sms_count": count + 1
        }).eq("id", school_id).execute()
        return True
    except Exception as exc:
        logger.warning("Could not apply demo SMS cap school=%s err=%s", school_id, exc)
        return False


def resolve_notification_phone(
    school_id: str,
    real_phone: str | None,
) -> str | None:
    """
    In demo mode: route all SMS to the demo phone number.
    In live mode: use the real guardian phone.
    This means during demos, YOU receive all SMS on your phone.
    """
    try:
        result = (
            supabase_admin.table("schools")
            .select("demo_notification_phone, mode")
            .eq("id", school_id)
            .limit(1)
            .execute()
        )
        row = (result.data or [{}])[0]
        demo_phone = row.get("demo_notification_phone")
        if row.get("mode") == "demo":
            return normalize_phone(demo_phone) if demo_phone else None
    except Exception as exc:
        logger.warning("Could not resolve demo phone school=%s err=%s", school_id, exc)

    if real_phone:
        return normalize_phone(real_phone)

    return None
