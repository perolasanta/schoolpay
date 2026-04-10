from __future__ import annotations

import asyncio
import logging
import os
import socket
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

import httpx

from app.core.config import settings
from app.core.database import supabase_admin
from app.utils.datetime_utils import parse_iso_datetime
from app.services.school_mode_service import sms_allowed, resolve_notification_phone
from app.utils.phone import normalize_phone

logger = logging.getLogger(__name__)


def _scheduler_owner() -> str:
    return f"{socket.gethostname()}:{os.getpid()}"


def _try_acquire_scheduler_lock(lock_name: str) -> bool:
    """
    Acquire a short-lived DB lock to ensure only one worker runs a scheduler.
    Uses a TTL-based lock row so it's safe across process restarts.
    """
    try:
        result = supabase_admin.rpc(
            "acquire_scheduler_lock",
            {
                "p_lock_name": lock_name,
                "p_ttl_seconds": settings.SCHEDULER_LOCK_TTL_SECONDS,
                "p_owner": _scheduler_owner(),
            },
        ).execute()
        return bool(result.data)
    except Exception as exc:
        logger.error(
            "Scheduler lock acquisition failed lock=%s err=%s", lock_name, exc
        )
        return False


def _payment_base_url() -> str:
    base = settings.PAYMENT_PAGE_URL.rstrip("/")
    if base.endswith("/pay"):
        base = base[:-4]
    return base

from enum import StrEnum

class NotifChannel(StrEnum):
    SMS      = "sms"
    WHATSAPP = "whatsapp"
    BOTH     = "both"

class NotifType(StrEnum):
    PAYMENT_RECEIPT          = "payment_receipt"
    PAYMENT_REMINDER         = "payment_reminder"
    DEBT_WARNING             = "debt_warning"
    BULK_BLAST               = "fee_reminder_blast"
    SYSTEM_ALERT             = "system_alert"
    SUBSCRIPTION_ALERT       = "subscription_alert"
    SUBSCRIPTION_REMINDER    = "subscription_reminder_auto"
    REFERRAL_NUDGE           = "referral_nudge"
    OVERDUE_REMINDER_AUTO    = "overdue_reminder_auto"

class NotifStatus(StrEnum):
    PENDING = "pending"
    SENT    = "sent"
    FAILED  = "failed"


# ── Canonical notification_type values ────────────────────────────────────
# Use these constants everywhere — never raw strings
NOTIF_PAYMENT_RECEIPT   = NotifType.PAYMENT_RECEIPT
NOTIF_PAYMENT_REMINDER  = NotifType.PAYMENT_REMINDER
NOTIF_DEBT_WARNING      = NotifType.DEBT_WARNING
NOTIF_BULK_BLAST        = NotifType.BULK_BLAST
NOTIF_SYSTEM_ALERT      = NotifType.SYSTEM_ALERT
NOTIF_SUBSCRIPTION      = NotifType.SUBSCRIPTION_ALERT
NOTIF_REFERRAL_NUDGE    = NotifType.REFERRAL_NUDGE
NOTIF_OVERDUE_REMINDER  = NotifType.OVERDUE_REMINDER_AUTO  
NOTIF_SUBSCRIPTION_REMINDER = NotifType.SUBSCRIPTION_REMINDER

_http_client: httpx.AsyncClient | None = None

def get_http_client() -> httpx.AsyncClient:
    global _http_client
    if _http_client is None or _http_client.is_closed:
        _http_client = httpx.AsyncClient(timeout=10.0)
    return _http_client


def _termii_api_url(path: str) -> str:
    base = (settings.TERMII_BASE_URL or "").rstrip("/")
    if not base.endswith("/api"):
        base = f"{base}/api"
    return f"{base}/{path.lstrip('/')}"


@dataclass
class ChannelResult:
    channel: str
    status: str
    raw: dict | str | None = None


# Utility to map Termii's various status codes to our clean 'sent' | 'skipped' | 'failed' for DB storage.
def _resolve_status(sms_result: ChannelResult) -> str:
    """Map raw Termii result to a clean DB status value."""
    if sms_result.status in ("ok", "sent", "disabled"):
        return "sent"
    if sms_result.status.startswith("skipped"):
        return "skipped"
    return "failed"
# ── Per-school Termii key resolver ────────────────────────────
#
# Priority:
#   1. School's own termii_api_key + termii_sender_id  (paid onboarding)
#   2. Platform fallback: settings.TERMII_API_KEY       (pilot schools / not yet configured)
#
# This means pilot schools get SMS from day one using your platform key.
# Once a school completes onboarding and you paste their key, it switches
# automatically. No code change, no restart needed.

@dataclass
class TermiiCredentials:
    api_key: str
    sender_id: str
    is_school_key: bool   # True = school's own account, False = platform fallback


def _resolve_termii_credentials(school_id: str) -> TermiiCredentials:
    """
    Fetch school's Termii credentials from DB.
    Falls back to platform key if school hasn't set up their own account.
    """
    try:
        result = (
            supabase_admin.table("schools")
            .select("termii_api_key, termii_sender_id")
            .eq("id", school_id)
            .limit(1)
            .execute()
        )
        row = (result.data or [{}])[0]
        api_key   = row.get("termii_api_key")
        sender_id = row.get("termii_sender_id")

        if api_key and api_key.strip():
            return TermiiCredentials(
                api_key=api_key.strip(),
                sender_id=(sender_id or "Bursara").strip(),
                is_school_key=True,
            )
    except Exception as exc:
        logger.warning("Could not fetch school Termii credentials school=%s err=%s", school_id, exc)

    # Fallback to platform key
    return TermiiCredentials(
        api_key=settings.TERMII_API_KEY,
        sender_id=settings.TERMII_SENDER_ID,
        is_school_key=False,
    )


def _platform_termii_credentials() -> TermiiCredentials:
    return TermiiCredentials(
        api_key=settings.TERMII_API_KEY,
        sender_id=settings.TERMII_SENDER_ID,
        is_school_key=False,
    )


def _format_amount(value: float | Decimal) -> str:
    return "N" + f"{float(value):,.2f}"




# ── Core Termii sender — accepts credentials explicitly ───────
#
# No longer reads settings.TERMII_* directly.
# Caller passes in the resolved TermiiCredentials.

async def _send_termii(
    channel: str,
    phone: str,
    message: str,
    credentials: TermiiCredentials,
) -> ChannelResult:
    if not (credentials.api_key or "").strip():
        logger.warning("Termii %s skipped — missing API key", channel)
        return ChannelResult(channel=channel, status="skipped:missing_key", raw=None)
    payload = {
        "to":      phone,
        "from":    credentials.sender_id,
        "sms":     message,
        "type":    "plain",
        "channel": channel,
        "api_key": credentials.api_key,
    }
    url = _termii_api_url("/sms/send")
    attempts = 2
    last_error = "unknown"

    for attempt in range(1, attempts + 1):
        timeout = 8.0 if attempt == 1 else 12.0
        try:
            client = get_http_client()
            resp = await client.post(url, json=payload, timeout=timeout)
            parsed: dict | str
            try:
                parsed = resp.json()
            except Exception:
                parsed = resp.text[:500]
            if 200 <= resp.status_code < 300:
                status = str(parsed.get("code", "ok")) if isinstance(parsed, dict) else "ok"
                return ChannelResult(channel=channel, status=status, raw=parsed)
            last_error = f"http_{resp.status_code}"
            logger.warning(
                "Termii %s send failed attempt=%s phone=%s status=%s key_type=%s",
                channel, attempt, phone, resp.status_code,
                "school" if credentials.is_school_key else "platform",
            )
        except Exception as exc:
            last_error = str(exc)
            logger.warning(
                "Termii %s exception attempt=%s phone=%s err=%s",
                channel, attempt, phone, exc,
            )
        if attempt < attempts:
            await asyncio.sleep(0.5 * attempt)

    return ChannelResult(channel=channel, status=f"failed:{last_error}", raw=None)


DEFAULT_FEE_REMINDER_TEMPLATE = (
    "Dear {name}, your ward {student} has an outstanding fee balance of {balance}. "
    "Pay now: {link} - Bursara"
)


def _extract_school_name(school_row: dict | None) -> str:
    if not school_row:
        return "Your School"
    return school_row.get("name") or "Your School"


def _render_template(template: str, values: dict[str, str]) -> str:
    result = template
    for key, value in values.items():
        result = result.replace("{" + key + "}", value)
    return result


def _extract_provider_ref(result: ChannelResult) -> str | None:
    """
    Extract provider message reference from Termii response when available.
    Safe no-op if response is missing or non-dict.
    """
    raw = result.raw
    if isinstance(raw, dict):
        return raw.get("message_id") or raw.get("messageId") or raw.get("id")
    return None

async def _log_notification(
    *,
    school_id: str,
    student_id: str | None,
    payment_id: str | None,
    phone: str | None,
    channel: NotifChannel | StrEnum,           # 'sms' | 'whatsapp'
    notification_type: NotifType | StrEnum,    # use NOTIF_* constants above
    status: NotifStatus | StrEnum,             # 'sent' | 'failed' | 'pending'
    provider_ref: str | None = None, # Termii message_id from response
    message_body: str = "",          # full message text
    message_preview: str = "",       # truncated for log display
    sms_status: str | None = None,
    whatsapp_status: str | None = None,
    urgency_level: str | None = None,
    days_overdue: int | None = None,
) -> None:
    """
    Write one row to notification_logs.
 
    Never raises — notification logging must not break payment flows.
    All exceptions are caught and logged.
    """
    try:
        supabase_admin.table("notification_logs").insert(
            {
                "school_id":         school_id,
                "student_id":        student_id,
                "payment_id":        payment_id,
 
                # Recipient fields
                "recipient":         phone,
                "phone":             phone,
 
                # Channel — message_type mirrors channel (legacy column)
                "channel":           channel,
                "message_type":      channel,           # ← THE FIX: was missing
 
                # Business context
                "notification_type": notification_type,
 
                # Delivery result — 'pending' at log time, update after send
                "status":            status,
 
                # Provider reference from Termii response
                "provider_ref":      provider_ref,
 
                # Message content
                "message_body":      (message_body or "")[:2000],
                "message_preview":   (message_preview or message_body or "")[:200],
 
                # Channel-specific statuses
                "sms_status":        sms_status,
                "whatsapp_status":   whatsapp_status,
 
                # Overdue context (for reminder messages)
                "urgency_level":     urgency_level,
                "days_overdue":      days_overdue,
 
                "sent_at":           datetime.now(timezone.utc).isoformat(),
            }
        ).execute()
 
    except Exception as exc:
        # Log the failure but never raise — notification logging
        # must not break the payment flow that triggered it
        logger.error(
            "Notification log write failed",
            extra={
                "school_id":         school_id,
                "notification_type": notification_type,
                "channel":           channel,
                "error":             str(exc),
            },
        )
 

def _get_subscription_reminder_stage(due_date_str: str, grace_ends_str: str) -> str | None:
    """
    Returns which reminder stage this subscription is in,
    or None if no reminder should be sent today.
    
    Stages fire once each — checked against notification_logs.
    """
    now = datetime.now(timezone.utc)
    due = parse_iso_datetime(due_date_str)
    grace = parse_iso_datetime(grace_ends_str)
    if not due or not grace:
        return None
    
    days_overdue     = (now - due).days
    days_to_grace    = (grace - now).days

    if days_overdue == 3:
        return "notice"          # Day 3 — polite notice
    if days_overdue == 10:
        return "firm"            # Day 10 — firm reminder
    if days_to_grace == 5:
        return "urgent"          # 5 days before grace ends
    if days_to_grace == 1:
        return "final_warning"   # 1 day before grace ends
    return None                  # no reminder today


def _already_sent_subscription_stage(
    *, school_id: str, stage: str, subscription_id: str
) -> bool:
    result = (
        supabase_admin.table("notification_logs")
        .select("id")
        .eq("school_id", school_id)
        .eq("notification_type", f"subscription_reminder_{stage}")
        .eq("payment_id", subscription_id)  # scoped to this subscription
        .limit(1)
        .execute()
    )
    return bool(result.data)

async def send_subscription_overdue_reminders() -> int:
    """Find all subscriptions that are overdue 
    but still in grace period, and send reminders based on 
    how long overdue they are and how close to grace period end"""
    now = datetime.now(timezone.utc).isoformat()
    rows = (
        supabase_admin.table("platform_subscriptions")
        .select("id, school_id, amount_due, due_date, grace_period_ends, "
                "term_label, schools(name, phone)")
        .in_("status", ["pending", "overdue"])
        .lt("due_date", now)
        .gt("grace_period_ends", now)
        .execute()
    )
    subs = rows.data or []
    if not subs:
        return 0

    creds = _platform_termii_credentials()
    sent = 0

    for sub in subs:
        school    = sub.get("schools") or {}
        school_id = sub.get("school_id")
        if not school_id:
            continue

        stage = _get_subscription_reminder_stage(
            sub["due_date"], sub["grace_period_ends"]
        )
        if not stage:
            continue   # not a reminder day for this subscription

        subscription_id = sub.get("id")

        if _already_sent_subscription_stage(school_id=school_id, stage=stage, 
                                            subscription_id=subscription_id):
            continue   # already sent this stage

        phone = normalize_phone(school.get("phone"))
        if not phone:
            continue

        school_name = _extract_school_name(school)
        amount      = sub.get("amount_due") or 0
        grace_ends  = sub.get("grace_period_ends", "")[:10]
        term_label  = sub.get("term_label") or "this term"

        messages = {
            "notice": (
                f"Bursara: {school_name}, your subscription for {term_label} "
                f"is due ({_format_amount(amount)}). "
                f"Please pay to avoid disruption. - Bursara"
            ),
            "firm": (
                f"Bursara: {school_name}, subscription for {term_label} "
                f"({_format_amount(amount)}) is overdue. "
                f"Grace period ends {grace_ends}. Pay now to avoid penalty. - Bursara"
            ),
            "urgent": (
                f"URGENT — Bursara: {school_name}, grace period ends in 5 days ({grace_ends}). "
                f"Outstanding: {_format_amount(amount)}. "
                f"A 5% penalty applies after this date. - Bursara"
            ),
            "final_warning": (
                f"FINAL NOTICE — Bursara: {school_name}, grace period ends TOMORROW. "
                f"Pay {_format_amount(amount)} today to avoid penalty and suspension. - Bursara"
            ),
        }

        msg = messages.get(stage, messages["firm"])
        sms_res = await _send_termii("generic", phone, msg, creds)

        await _log_notification(
            school_id=school_id,
            student_id=None,
            payment_id=None,
            phone=phone,
            channel="sms",
            notification_type=f"subscription_reminder_{stage}",
            status=_resolve_status(sms_res),
            provider_ref=_extract_provider_ref(sms_res),
            sms_status=sms_res.status,
            whatsapp_status=None,
            message_preview=msg,
        )
        sent += 1

    logger.info("Subscription reminders sent=%s", sent)
    return sent

# ═════════════════════════════════════════════════════════════
# Payment receipt — fires after every successful payment
# ═════════════════════════════════════════════════════════════

async def send_payment_success_notifications(
    *,
    payment_id: str,
    school_id: str,
    student_id: str,
    amount: float,
    receipt_number: str,
    payment_method: str,
    payment_token: str | None = None,
) -> None:
    # Resolve credentials once for this school
    creds = _resolve_termii_credentials(school_id)

    student = (
        supabase_admin.table("students")
        .select("id, first_name, last_name, guardian_name, guardian_phone")
        .eq("id", student_id)
        .eq("school_id", school_id)
        .limit(1)
        .execute()
    )
    if not student.data:
        logger.warning(
            "Payment notification skipped. student=%s school=%s not found",
            student_id, school_id,
        )
        return

    school = (
        supabase_admin.table("schools")
        .select("name")
        .eq("id", school_id)
        .limit(1)
        .execute()
    )
    school_name = _extract_school_name(school.data[0] if school.data else None)

    invoices = (
        supabase_admin.table("invoices")
        .select("total_amount, amount_paid, status")
        .eq("student_id", student_id)
        .eq("school_id", school_id)
        .neq("status", "void")
        .execute()
    )
    outstanding = Decimal("0")
    for inv in invoices.data or []:
        if inv.get("status") != "paid":
            bal = Decimal(str(inv["total_amount"])) - Decimal(str(inv["amount_paid"]))
            outstanding += max(bal, Decimal("0"))

    raw_phone = student.data[0].get("guardian_phone")
    phone = resolve_notification_phone(
        school_id,
        normalize_phone(raw_phone)
    )


    student_row = student.data[0]
    guardian_name = (student_row.get("guardian_name") or "Parent").strip()
    # Use first word only for SMS brevity — "Mr. Charles Okafor" → "Mr. Charles"
    # But for WhatsApp we can use the full name
    parts = guardian_name.split()
    # If second word looks like an initial (e.g. "O." or "O"), grab 3 words
    if len(parts) >= 3 and len(parts[1].rstrip('.')) == 1:
        guardian_first = " ".join(parts[:3])   # "Mr. O. Saleh"
    else:
        guardian_first = " ".join(parts[:2])   # "Mr. Charles" / "Ola Saleh"
        

    student_name = (
        f"{student.data[0].get('first_name', '').strip()} "
        f"{student.data[0].get('last_name', '').strip()}"
    ).strip()
    first_name = (student_name.split(" ")[0] if student_name else "Parent").strip()

    if not phone:
        await _log_notification(
            school_id=school_id,
            student_id=student_id,
            payment_id=payment_id,
            phone=None,
            channel="both",
            notification_type="payment_receipt",
            status="failed",
            sms_status="skipped:no_phone",
            whatsapp_status="skipped:no_phone",
            message_preview=f"Missing phone for {student_name}",
        )
        return

    if not sms_allowed(school_id, consume=True):
        logger.info("SMS skipped — demo cap reached school=%s", school_id)
        return

    logger.info(
        "Sending SMS receipt school=%s phone=%s key_type=%s",
        school_id,
        phone,
        "school" if creds.is_school_key else "platform",
    )

    method_label = {
        "cash":          "Cash",
        "bank_transfer": "Bank Transfer",
        "paystack":      "Online Payment",
    }.get(payment_method, payment_method)

    receipt_url = (
        f"{_payment_base_url()}/api/v1/pay/{payment_token}/receipt"
        if payment_token else None
    )
    logger.info("Receipt URL for SMS: %s", receipt_url)

    balance_text = (
        f"Outstanding: {_format_amount(outstanding)}."
        if outstanding > 0
        else "Account fully paid. Thank you."
    )
    sms_text = (
        f"Dear {guardian_first}, payment of {_format_amount(amount)} received via {method_label} "
        f"for {student_name} at {school_name}. Receipt: {receipt_number}. "
        f"Download receipt: {receipt_url} {balance_text} - Bursara"
    )
    wa_text = (
        f"*Payment Confirmed* ✅\n\n"
        f"Dear {guardian_name},\n\n"
        f"We received payment for *{student_name}* at {school_name}.\n"
        f"Amount: *{_format_amount(amount)}*\n"
        f"Receipt No: {receipt_number}\n"
        f"Method: {method_label}\n\n"
        + (
            f"Outstanding Balance: *{_format_amount(outstanding)}*"
            if outstanding > 0
            else "*Account fully paid for this term.*"
        )
        + f"\n\n📄 Download receipt: {receipt_url}"
        + f"\n\n_This is an automated receipt powered by Bursara._"
    )

    sms_res = await _send_termii("generic", phone, sms_text, creds)
    logger.info(
        "SMS receipt result school=%s phone=%s status=%s",
        school_id,
        phone,
        sms_res.status,
    )
    wa_res = (
        await _send_termii("whatsapp", phone, wa_text, creds)
        if settings.WHATSAPP_ENABLED
        else ChannelResult(channel="whatsapp", status="disabled")
    )
    await _log_notification(
        school_id=school_id,
        student_id=student_id,
        payment_id=payment_id,
        phone=phone,
        channel="both",
        notification_type="payment_receipt",
        status=_resolve_status(sms_res),
        sms_status=sms_res.status,
        whatsapp_status=wa_res.status,
        message_preview=sms_text,
    )


# ═════════════════════════════════════════════════════════════
# SMS blast — bulk debtor reminder triggered from Debtors page
# ═════════════════════════════════════════════════════════════

def _collect_debtors(*, school_id: str, term_id: str, class_id: str | None = None) -> list[dict]:
    if class_id:
        term_res = (
            supabase_admin.table("terms")
            .select("session_id")
            .eq("id", term_id)
            .eq("school_id", school_id)
            .limit(1)
            .execute()
        )
        if not term_res.data:
            return []
        session_id = term_res.data[0].get("session_id")
        enrollments = (
            supabase_admin.table("student_enrollments")
            .select("student_id")
            .eq("school_id", school_id)
            .eq("session_id", session_id)
            .eq("class_id", class_id)
            .eq("is_active", True)
            .execute()
        )
        student_ids = [r["student_id"] for r in (enrollments.data or [])]
        if not student_ids:
            return []

    query = (
        supabase_admin.table("invoices")
        .select(
            "id, student_id, total_amount, amount_paid, payment_token, "
            "students(first_name, last_name, guardian_name, guardian_phone), "
            "schools(name), terms(name)"
        )
        .eq("school_id", school_id)
        .eq("term_id", term_id)
        .in_("status", ["unpaid", "partial"])
    )
    if class_id:
        query = query.in_("student_id", student_ids)

    result = query.execute()
    debtors: list[dict] = []
    for inv in result.data or []:
        s = inv.get("students") or {}
        phone = resolve_notification_phone(
            school_id,
            normalize_phone(s.get("guardian_phone"))
        )
        if not phone:
            continue
        outstanding = float(
            Decimal(str(inv["total_amount"])) - Decimal(str(inv["amount_paid"]))
        )
        if outstanding <= 0:
            continue
        student_name = (
            f"{s.get('first_name', '').strip()} {s.get('last_name', '').strip()}"
        ).strip()
        debtors.append({
            "invoice_id":    inv["id"],
            "student_id":    inv["student_id"],
            "student_name":  student_name,
            "first_name":    (student_name.split(" ")[0] if student_name else "Parent"),
            "guardian_name": (s.get("guardian_name") or "Parent").strip(),
            "phone":         phone,
            "balance":       outstanding,
            "payment_token": inv.get("payment_token"),
            "school_name":   _extract_school_name(inv.get("schools")),
            "term_name":     (inv.get("terms") or {}).get("name") or "this term",
        })
    return debtors


def count_debtors_for_term(*, school_id: str, term_id: str, class_id: str | None = None) -> int:
    return len(_collect_debtors(school_id=school_id, term_id=term_id, class_id=class_id))


async def trigger_fee_reminder_blast(
    *, school_id: str, term_id: str, message_template: str | None, class_id: str | None = None
) -> int:
    debtors = _collect_debtors(school_id=school_id, term_id=term_id, class_id=class_id)
    if not debtors:
        return 0

    # Resolve credentials once for the whole blast — one DB call regardless of debtor count
    creds = _resolve_termii_credentials(school_id)

    if not message_template:
        message_template = DEFAULT_FEE_REMINDER_TEMPLATE

    sem = asyncio.Semaphore(8)
    cap_reached = False

    async def _send_one(debtor: dict) -> None:
        nonlocal cap_reached
        async with sem:
            pay_link = f"{_payment_base_url()}/pay/{debtor['payment_token']}"

            # Use guardian_name with initial-aware shortening
            guardian_name = debtor["guardian_name"]
            parts = guardian_name.split()
            if len(parts) >= 3 and len(parts[1].rstrip('.')) == 1:
                guardian_first = " ".join(parts[:3])   # "Mr. O. Saleh"
            else:
                guardian_first = " ".join(parts[:2])   # "Mr. Charles" / "Ola Saleh"

            values = {
                "name":          guardian_first,
                "guardian_name": guardian_first,
                "student":       debtor["student_name"],
                "student_name":  debtor["student_name"],
                "balance":       _format_amount(debtor["balance"]),
                "link":          pay_link,
                "payment_link":  pay_link,
                "term_name":     debtor["term_name"],
                "school_name":   debtor["school_name"],
            }
            sms_text = _render_template(message_template or "", values)
            wa_text = (
                f"Fee Payment Reminder\n\n"
                f"Dear {guardian_name},\n\n"
                f"Your ward {debtor['student_name']} has an outstanding balance of "
                f"{_format_amount(debtor['balance'])} for {debtor['term_name']}.\n"
                f"Pay securely: {pay_link}\n\n"
                f"_This is an automated reminder powered by Bursara._"
            )
            if not sms_allowed(school_id, consume=True):
                if not cap_reached:
                    logger.info("SMS blast skipped — demo cap reached school=%s", school_id)
                    cap_reached = True
                return
            sms_res = await _send_termii("generic",   debtor["phone"], sms_text, creds)
            wa_res = (
                await _send_termii("whatsapp", debtor["phone"], wa_text, creds)
                if settings.WHATSAPP_ENABLED
                else ChannelResult(channel="whatsapp", status="disabled")
            )
            await _log_notification(
                school_id=school_id,
                student_id=debtor["student_id"],
                payment_id=None,
                phone=debtor["phone"],
                channel="both",
                notification_type=NotifType.BULK_BLAST,
                status=_resolve_status(sms_res),
                provider_ref=_extract_provider_ref(sms_res),
                sms_status=sms_res.status,
                whatsapp_status=wa_res.status,
                message_preview=sms_text,
            )

    await asyncio.gather(*[_send_one(d) for d in debtors])
    return len(debtors)


# ═════════════════════════════════════════════════════════════
# Automated overdue reminders — runs daily on weekdays
# ═════════════════════════════════════════════════════════════

def _get_overdue_rows(days_overdue_min: int = 3, days_overdue_max: int = 60) -> list[dict]:
    now = datetime.now(timezone.utc)
    min_due_date = (now - timedelta(days=days_overdue_max)).isoformat()
    max_due_date = (now - timedelta(days=days_overdue_min)).isoformat()

    schools_result = (
        supabase_admin.table("schools")
        .select("id")
        .eq("subscription_status", "active")
        .execute()
    )
    active_school_ids = [row["id"] for row in (schools_result.data or [])]
    if not active_school_ids:
        return []

    result = (
        supabase_admin.table("invoices")
        .select(
            "id, school_id, student_id, total_amount, amount_paid, due_date, payment_token, "
            "students(first_name, last_name, guardian_phone), schools(name)"
        )
        .in_("status", ["unpaid", "partial"])
        .in_("school_id", active_school_ids)
        .lt("due_date", max_due_date)
        .gt("due_date", min_due_date)
        .execute()
    )
    return result.data or []


def _already_sent_overdue_this_week(*, school_id: str, student_id: str) -> bool:
    """Check if we already sent an overdue reminder this calendar week."""
    now = datetime.now(timezone.utc)
    # Start of current week (Monday)
    week_start = (now - timedelta(days=now.weekday())).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    existing = (
        supabase_admin.table("notification_logs")
        .select("id")
        .eq("school_id", school_id)
        .eq("student_id", student_id)
        .eq("notification_type", "overdue_reminder_auto")
        .gte("sent_at", week_start.isoformat())
        .limit(1)
        .execute()
    )
    return bool(existing.data)

async def run_daily_overdue_reminders() -> int:
    rows = _get_overdue_rows()
    if not rows:
        logger.info("Overdue scheduler: no rows to process")
        return 0

    # Group by school so we resolve credentials once per school, not once per student
    from collections import defaultdict
    by_school: dict[str, list[dict]] = defaultdict(list)
    for row in rows:
        by_school[row["school_id"]].append(row)

    sem = asyncio.Semaphore(8)
    total_sent = 0

    for school_id, invoices in by_school.items():
        # One DB call per school for credentials
        creds = _resolve_termii_credentials(school_id)

        async def _send_one(inv: dict, creds: TermiiCredentials = creds) -> int:
            async with sem:
                s = inv.get("students") or {}
                phone = resolve_notification_phone(
                    inv["school_id"],
                    normalize_phone(s.get("guardian_phone"))
                )
                if not phone:
                    return 0
                if _already_sent_overdue_this_week(
                    school_id=inv["school_id"], student_id=inv["student_id"]
                ):
                    return 0
                if not sms_allowed(school_id, consume=True):
                    logger.info("Overdue SMS skipped — demo cap reached school=%s", school_id)
                    return 0

                student_name = (
                    f"{s.get('first_name', '').strip()} {s.get('last_name', '').strip()}"
                ).strip()
                first_name   = (student_name.split(" ")[0] if student_name else "Parent")
                school_name  = _extract_school_name(inv.get("schools"))
                balance      = float(
                    Decimal(str(inv["total_amount"])) - Decimal(str(inv["amount_paid"]))
                )
                if balance <= 0:
                    return 0

                due_date = parse_iso_datetime(inv.get("due_date"))
                if not due_date:
                    return 0
                days_overdue = (datetime.now(timezone.utc) - due_date).days
                pay_link    = f"{_payment_base_url()}/pay/{inv['payment_token']}"

                if days_overdue <= 7:
                    urgency  = "gentle"
                    sms_text = (
                        f"Dear {first_name}, reminder: {student_name} has outstanding fees of "
                        f"{_format_amount(balance)} at {school_name}. Pay: {pay_link} - Bursara"
                    )
                elif days_overdue <= 21:
                    urgency  = "firm"
                    sms_text = (
                        f"Dear {first_name}, fees for {student_name} at {school_name} remain unpaid "
                        f"({_format_amount(balance)}, {days_overdue} days overdue). "
                        f"Pay: {pay_link} - Bursara"
                    )
                else:
                    urgency  = "urgent"
                    sms_text = (
                        f"URGENT: {student_name}'s fees at {school_name} ({_format_amount(balance)}) "
                        f"are {days_overdue} days overdue. Immediate payment required: {pay_link} - Bursara"
                    )

                wa_text = (
                    f"Fee Reminder\n\nDear {first_name},\n"
                    f"{student_name} has outstanding fees of {_format_amount(balance)} "
                    f"at {school_name}.\nOverdue: {days_overdue} days\nPay now: {pay_link}"
                )
                sms_res = await _send_termii("generic", phone, sms_text, creds)
                wa_res = (
                    await _send_termii("whatsapp", phone, wa_text, creds)
                    if settings.WHATSAPP_ENABLED
                    else ChannelResult(channel="whatsapp", status="disabled")
                )
                await _log_notification(
                    school_id=inv["school_id"],
                    student_id=inv["student_id"],
                    payment_id=None,
                    phone=phone,
                    channel="both",
                    urgency_level=urgency,
                    days_overdue=days_overdue,
                    notification_type="overdue_reminder_auto",
                    status=_resolve_status(sms_res),
                    sms_status=sms_res.status,
                    whatsapp_status=wa_res.status,
                    message_preview=sms_text,
                )
                return 1

        counts = await asyncio.gather(*[_send_one(inv) for inv in invoices])
        total_sent += sum(counts)

    logger.info("Overdue scheduler sent %s reminders", total_sent)
    return total_sent


def _seconds_until_next_weekday_run(hour: int, minute: int, tz_name: str) -> float:
    tz = ZoneInfo(tz_name)
    now_local = datetime.now(tz)
    run_today = now_local.replace(hour=hour, minute=minute, second=0, microsecond=0)

    if now_local <= run_today and now_local.weekday() < 5:
        target = run_today
    else:
        target = run_today + timedelta(days=1)
        while target.weekday() >= 5:
            target += timedelta(days=1)
    return max((target - now_local).total_seconds(), 1.0)


async def overdue_scheduler_loop(stop_event: asyncio.Event) -> None:
    hour    = settings.OVERDUE_REMINDER_HOUR
    minute  = settings.OVERDUE_REMINDER_MINUTE
    tz_name = settings.TIMEZONE
    logger.info(
        "Overdue scheduler started at %02d:%02d (%s) weekdays", hour, minute, tz_name
    )
    while not stop_event.is_set():
        sleep_for = _seconds_until_next_weekday_run(hour, minute, tz_name)
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=sleep_for)
            break
        except asyncio.TimeoutError:
            pass
        if stop_event.is_set():
            break
        try:
            if not _try_acquire_scheduler_lock("overdue_reminder_scheduler"):
                logger.info("overdue_reminder: skipped (lock not acquired)")
                continue
            await run_daily_overdue_reminders()
            logger.info("overdue_reminder: cycle complete")
        except Exception as exc:
            logger.error("overdue_reminder: error — %s", exc)
            logger.error("Overdue scheduler run failed: %s", exc, exc_info=True)
