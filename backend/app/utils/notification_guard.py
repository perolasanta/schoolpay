# app/utils/notification_guard.py
#
# Central safety guard for ALL outbound SMS and WhatsApp messages.
#
# Production behaviour is unchanged. In every non-production environment
# (staging, development, or an accidentally misspelled ENVIRONMENT) a
# message may only be sent to a phone number explicitly listed in
# NOTIFY_ALLOWLIST. An empty allowlist therefore means "send to nobody".
#
# The guard lives at the lowest-level senders (_send_termii and
# send_whatsapp_template) so no current or future flow can bypass it.

from __future__ import annotations

import logging

from app.core.config import settings
from app.utils.notification_types import ChannelResult
from app.utils.phone import normalize_phone

logger = logging.getLogger(__name__)

STAGING_ALLOWLIST_STATUS = "skipped:staging_allowlist"


def allowed_recipients() -> set[str]:
    """Return normalized phone numbers from NOTIFY_ALLOWLIST."""
    raw = settings.NOTIFY_ALLOWLIST or ""
    return {
        normalized
        for normalized in (normalize_phone(part) for part in raw.split(","))
        if normalized
    }


def is_recipient_allowed(phone: str | None) -> bool:
    """True when this recipient may receive an outbound message.

    Production always returns True. Non-production requires an exact
    normalized match in NOTIFY_ALLOWLIST.
    """
    if settings.ENVIRONMENT == "production":
        return True

    normalized = normalize_phone(phone)
    if not normalized:
        return False
    return normalized in allowed_recipients()


def guard_recipient(phone: str | None, *, channel: str) -> ChannelResult | None:
    """Return a skipped ChannelResult when the recipient is not allowed.

    Returns None when sending may proceed. Callers must return the
    ChannelResult immediately, before any provider API call is made.
    """
    if is_recipient_allowed(phone):
        return None

    logger.info(
        "Notification blocked by staging allowlist channel=%s phone=%s",
        channel,
        phone,
    )
    return ChannelResult(
        channel=channel,
        status=STAGING_ALLOWLIST_STATUS,
        raw=None,
    )