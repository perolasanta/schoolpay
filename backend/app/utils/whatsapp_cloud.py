import httpx
import logging
from typing import Optional

from app.core.config import settings
from app.utils.notification_types import ChannelResult
from app.utils.notification_guard import guard_recipient

logger = logging.getLogger(__name__)


async def send_whatsapp_template(
    to: str,
    template_name: str,
    components: list[dict],
    language_code: str = "en",
) -> ChannelResult:
    """Send a WhatsApp template message via Meta WhatsApp Cloud API.

    Retries twice with timeouts 8s then 12s and a short backoff between attempts.
    """
    # Central staging/development allowlist guard. Must run before any
    # provider call so non-production can never message real people.
    blocked = guard_recipient(to, channel="whatsapp")
    if blocked is not None:
        return blocked

    access_token = settings.WHATSAPP_CLOUD_ACCESS_TOKEN or ""
    phone_number_id = settings.WHATSAPP_CLOUD_PHONE_NUMBER_ID or ""
    api_version = settings.WHATSAPP_CLOUD_API_VERSION or "v26.0"

    if not access_token or not phone_number_id:
        logger.warning("Meta WhatsApp send skipped — missing cloud credentials")
        return ChannelResult(channel="whatsapp", status="skipped:missing_key", raw=None)

    url = (
        f"https://graph.facebook.com/{api_version}/{phone_number_id}/messages"
    )
    headers = {"Authorization": f"Bearer {access_token}", "Content-Type": "application/json"}

    payload = {
        "messaging_product": "whatsapp",
        "to": to,
        "type": "template",
        "template": {
            "name": template_name,
            "language": {"code": language_code},
            "components": components,
        },
    }

    attempts = 2
    last_error = "unknown"
    for attempt in range(1, attempts + 1):
        timeout = 8.0 if attempt == 1 else 12.0
        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                logger.info("WhatsApp send URL: %s", url)
                resp = await client.post(url, json=payload, headers=headers)
                if 200 <= resp.status_code < 300:
                    try:
                        parsed = resp.json()
                    except ValueError:
                        parsed = resp.text[:1000]
                    # Attempt to read messages[0].id but leave full parsed raw for logs
                    return ChannelResult(channel="whatsapp", status="sent", raw=parsed)

                # Non-2xx — try to parse Graph API error
                try:
                    parsed = resp.json()
                except ValueError:
                    parsed = resp.text[:1000]
                code = None
                if isinstance(parsed, dict):
                    err = parsed.get("error") or {}
                    code = err.get("code") or err.get("error_subcode")
                    last_error = f"graph_{resp.status_code}:{code or 'no_code'}"
                else:
                    last_error = f"http_{resp.status_code}"
                logger.warning(
                    "Meta WhatsApp send failed attempt=%s to=%s status=%s body=%s",
                    attempt, to, resp.status_code, resp.text[:500],
                )
        except Exception as exc:
            last_error = str(exc)
            logger.warning("Meta WhatsApp exception attempt=%s to=%s err=%s", attempt, to, exc)
        if attempt < attempts:
            await _short_backoff(attempt)

    return ChannelResult(channel="whatsapp", status=f"failed:{last_error}", raw=None)


async def _short_backoff(attempt: int) -> None:
    import asyncio

    await asyncio.sleep(0.5 * attempt)


def extract_wamid(result: ChannelResult) -> Optional[str]:
    """Extract the provider wamid (messages[0].id) from a send result if present."""
    raw = result.raw
    if isinstance(raw, dict):
        # Graph API successful response shape: {"messages": [{"id": "wamid..."}]}
        msgs = raw.get("messages") or []
        if msgs and isinstance(msgs, list):
            first = msgs[0]
            if isinstance(first, dict):
                return first.get("id")
    return None
