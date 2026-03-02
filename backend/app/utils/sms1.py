diff --git a//home/petbell/Documents/Github/schoolpay/backend/app/utils/sms.py b//home/petbell/Documents/Github/schoolpay/backend/app/utils/sms.py
--- a//home/petbell/Documents/Github/schoolpay/backend/app/utils/sms.py
+++ b//home/petbell/Documents/Github/schoolpay/backend/app/utils/sms.py
@@ -1,108 +1,15 @@
-# app/utils/sms.py
-#
-# FastAPI does NOT send SMS directly.
-# It posts to n8n, which handles the Termii API call.
-# This keeps messaging logic out of the backend.
-
-import httpx
-import logging
-import asyncio
-from app.core.config import settings
-
-logger = logging.getLogger(__name__)
-
-
-async def _post_to_n8n(webhook_name: str, payload: dict, context_id: str) -> bool:
-    """
-    Best-effort webhook delivery with short retry and bounded timeout.
-    Returns True if n8n accepted the request (2xx), False otherwise.
-    """
-    webhook_url = f"{settings.N8N_WEBHOOK_BASE_URL}/{webhook_name}"
-    attempts = 2
-    last_error = None
-
-    for attempt in range(1, attempts + 1):
-        timeout = 3.0 if attempt == 1 else 5.0
-        try:
-            async with httpx.AsyncClient(timeout=timeout) as client:
-                response = await client.post(webhook_url, json=payload)
-            if 200 <= response.status_code < 300:
-                return True
-            body_preview = (response.text or "")[:200]
-            last_error = (
-                f"status={response.status_code} body={body_preview!r}"
-            )
-            logger.warning(
-                "n8n webhook rejected request (%s) for %s via %s attempt=%s",
-                last_error,
-                context_id,
-                webhook_name,
-                attempt,
-            )
-        except Exception as e:
-            last_error = str(e)
-            logger.warning(
-                "n8n webhook call failed for %s via %s attempt=%s err=%s",
-                context_id,
-                webhook_name,
-                attempt,
-                e,
-            )
-
-        if attempt < attempts:
-            await asyncio.sleep(0.35 * attempt)
-
-    logger.error(
-        "n8n webhook permanently failed for %s via %s: %s",
-        context_id,
-        webhook_name,
-        last_error,
-    )
-    return False
-
+from app.services.notification_service import (
+    send_payment_success_notifications,
+    trigger_fee_reminder_blast,
+    count_debtors_for_term,
+    run_daily_overdue_reminders,
+    overdue_scheduler_loop,
+)
 
-async def notify_payment_to_n8n(
-    payment_id: str,
-    school_id: str,
-    student_id: str,
-    amount: float,
-    receipt_number: str,
-    payment_method: str,
-):
-    """
-    Fires a webhook to n8n after a successful payment.
-    n8n then fetches the student's phone number and sends SMS + WhatsApp.
-
-    If n8n is unreachable (e.g. starting up), we log and continue.
-    SMS failure must NEVER block a payment confirmation.
-    """
-    payload = {
-        "payment_id": payment_id,
-        "school_id": school_id,
-        "student_id": student_id,
-        "amount": amount,
-        "receipt_number": receipt_number,
-        "payment_method": payment_method,
-    }
-    await _post_to_n8n(
-        settings.N8N_PAYMENT_SUCCESS_WEBHOOK,
-        payload,
-        context_id=f"payment:{payment_id}",
-    )
-
-
-async def notify_sms_blast_to_n8n(
-    school_id: str,
-    term_id: str,
-    message_template: str | None,
-):
-    """Trigger n8n bulk debtor SMS blast workflow."""
-    await _post_to_n8n(
-        settings.N8N_FEE_REMINDER_WEBHOOK,
-        {
-            "school_id": school_id,
-            "term_id": term_id,
-            "message_template": message_template,
-        },
-        context_id=f"sms_blast:{school_id}:{term_id}",
-    )
+__all__ = [
+    "send_payment_success_notifications",
+    "trigger_fee_reminder_blast",
+    "count_debtors_for_term",
+    "run_daily_overdue_reminders",
+    "overdue_scheduler_loop",
+]
