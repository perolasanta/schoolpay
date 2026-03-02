diff --git a//home/petbell/Documents/Github/schoolpay/backend/app/services/notification_service.py b//home/petbell/Documents/Github/schoolpay/backend/app/services/notification_service.py
new file mode 100644
--- /dev/null
+++ b//home/petbell/Documents/Github/schoolpay/backend/app/services/notification_service.py
@@ -0,0 +1,484 @@
+from __future__ import annotations
+
+import asyncio
+import logging
+from dataclasses import dataclass
+from datetime import datetime, timedelta, timezone
+from decimal import Decimal
+from zoneinfo import ZoneInfo
+
+import httpx
+
+from app.core.config import settings
+from app.core.database import supabase_admin
+
+logger = logging.getLogger(__name__)
+
+
+@dataclass
+class ChannelResult:
+    channel: str
+    status: str
+    raw: dict | str | None = None
+
+
+def _format_amount(value: float | Decimal) -> str:
+    return "N" + f"{float(value):,.2f}"
+
+
+def normalize_phone(raw_phone: str | None) -> str | None:
+    if not raw_phone:
+        return None
+    digits = "".join(ch for ch in str(raw_phone) if ch.isdigit())
+    if not digits:
+        return None
+    if digits.startswith("234") and len(digits) >= 13:
+        return digits
+    if digits.startswith("0") and len(digits) >= 11:
+        return "234" + digits[1:]
+    return digits
+
+
+async def _send_termii(channel: str, phone: str, message: str) -> ChannelResult:
+    payload = {
+        "to": phone,
+        "from": settings.TERMII_SENDER_ID,
+        "sms": message,
+        "type": "plain",
+        "channel": channel,
+        "api_key": settings.TERMII_API_KEY,
+    }
+    url = f"{settings.TERMII_BASE_URL}/sms/send"
+    attempts = 2
+    last_error = "unknown"
+
+    for attempt in range(1, attempts + 1):
+        timeout = 8.0 if attempt == 1 else 12.0
+        try:
+            async with httpx.AsyncClient(timeout=timeout) as client:
+                resp = await client.post(url, json=payload)
+            parsed: dict | str
+            try:
+                parsed = resp.json()
+            except Exception:
+                parsed = resp.text[:500]
+            if 200 <= resp.status_code < 300:
+                status = str(parsed.get("code", "ok")) if isinstance(parsed, dict) else "ok"
+                return ChannelResult(channel=channel, status=status, raw=parsed)
+            last_error = f"http_{resp.status_code}"
+            logger.warning(
+                "Termii %s send failed attempt=%s phone=%s status=%s",
+                channel,
+                attempt,
+                phone,
+                resp.status_code,
+            )
+        except Exception as exc:
+            last_error = str(exc)
+            logger.warning("Termii %s exception attempt=%s phone=%s err=%s", channel, attempt, phone, exc)
+
+        if attempt < attempts:
+            await asyncio.sleep(0.5 * attempt)
+
+    return ChannelResult(channel=channel, status=f"failed:{last_error}", raw=None)
+
+
+def _extract_school_name(school_row: dict | None) -> str:
+    if not school_row:
+        return "Your School"
+    return school_row.get("name") or "Your School"
+
+
+def _render_template(template: str, values: dict[str, str]) -> str:
+    result = template
+    for key, value in values.items():
+        result = result.replace("{" + key + "}", value)
+    return result
+
+
+async def _log_notification(
+    *,
+    school_id: str,
+    student_id: str | None,
+    payment_id: str | None,
+    phone: str | None,
+    notification_type: str,
+    sms_status: str | None,
+    whatsapp_status: str | None,
+    message_preview: str,
+    urgency_level: str | None = None,
+    days_overdue: int | None = None,
+) -> None:
+    try:
+        supabase_admin.table("notification_logs").insert(
+            {
+                "school_id": school_id,
+                "student_id": student_id,
+                "payment_id": payment_id,
+                "phone": phone,
+                "notification_type": notification_type,
+                "sms_status": sms_status,
+                "whatsapp_status": whatsapp_status,
+                "urgency_level": urgency_level,
+                "days_overdue": days_overdue,
+                "message_preview": (message_preview or "")[:200],
+                "sent_at": datetime.now(timezone.utc).isoformat(),
+            }
+        ).execute()
+    except Exception as exc:
+        logger.error("Notification log write failed: %s", exc)
+
+
+async def send_payment_success_notifications(
+    *,
+    payment_id: str,
+    school_id: str,
+    student_id: str,
+    amount: float,
+    receipt_number: str,
+    payment_method: str,
+) -> None:
+    student = (
+        supabase_admin.table("students")
+        .select("id, first_name, last_name, guardian_phone")
+        .eq("id", student_id)
+        .eq("school_id", school_id)
+        .maybe_single()
+        .execute()
+    )
+    if not student.data:
+        logger.warning("Payment notification skipped. student=%s school=%s not found", student_id, school_id)
+        return
+
+    school = (
+        supabase_admin.table("schools")
+        .select("name")
+        .eq("id", school_id)
+        .maybe_single()
+        .execute()
+    )
+    school_name = _extract_school_name(school.data)
+
+    invoices = (
+        supabase_admin.table("invoices")
+        .select("total_amount, amount_paid, status")
+        .eq("student_id", student_id)
+        .eq("school_id", school_id)
+        .neq("status", "void")
+        .execute()
+    )
+    outstanding = Decimal("0")
+    for inv in invoices.data or []:
+        if inv.get("status") != "paid":
+            bal = Decimal(str(inv["total_amount"])) - Decimal(str(inv["amount_paid"]))
+            outstanding += max(bal, Decimal("0"))
+
+    raw_phone = student.data.get("guardian_phone")
+    phone = normalize_phone(raw_phone)
+    student_name = f"{student.data.get('first_name', '').strip()} {student.data.get('last_name', '').strip()}".strip()
+    first_name = (student_name.split(" ")[0] if student_name else "Parent").strip()
+    if not phone:
+        await _log_notification(
+            school_id=school_id,
+            student_id=student_id,
+            payment_id=payment_id,
+            phone=None,
+            notification_type="payment_receipt",
+            sms_status="skipped:no_phone",
+            whatsapp_status="skipped:no_phone",
+            message_preview=f"Missing phone for {student_name}",
+        )
+        return
+
+    method_label = {
+        "cash": "Cash",
+        "bank_transfer": "Bank Transfer",
+        "paystack": "Online Payment",
+    }.get(payment_method, payment_method)
+
+    balance_text = (
+        f"Outstanding balance: {_format_amount(outstanding)}."
+        if outstanding > 0
+        else "Account is fully paid. Thank you."
+    )
+    sms_text = (
+        f"Dear {first_name}, payment of {_format_amount(amount)} received via {method_label} "
+        f"for {student_name} at {school_name}. Receipt: {receipt_number}. {balance_text} - SchoolPay"
+    )
+    whatsapp_text = (
+        f"Payment Confirmed\n\nDear {first_name},\n\nWe received payment for {student_name} at {school_name}.\n"
+        f"Amount: {_format_amount(amount)}\nReceipt: {receipt_number}\nMethod: {method_label}\n\n"
+        + (
+            f"Outstanding Balance: {_format_amount(outstanding)}"
+            if outstanding > 0
+            else "Account fully paid for this term."
+        )
+        + "\n\nThis is an automated receipt from SchoolPay."
+    )
+
+    sms_res, wa_res = await asyncio.gather(
+        _send_termii("generic", phone, sms_text),
+        _send_termii("whatsapp", phone, whatsapp_text),
+    )
+    await _log_notification(
+        school_id=school_id,
+        student_id=student_id,
+        payment_id=payment_id,
+        phone=phone,
+        notification_type="payment_receipt",
+        sms_status=sms_res.status,
+        whatsapp_status=wa_res.status,
+        message_preview=sms_text,
+    )
+
+
+def _collect_debtors(*, school_id: str, term_id: str) -> list[dict]:
+    result = (
+        supabase_admin.table("invoices")
+        .select(
+            "id, student_id, total_amount, amount_paid, payment_token, "
+            "students(first_name, last_name, guardian_phone), "
+            "schools(name), terms(name)"
+        )
+        .eq("school_id", school_id)
+        .eq("term_id", term_id)
+        .in_("status", ["unpaid", "partial"])
+        .execute()
+    )
+    debtors: list[dict] = []
+    for inv in result.data or []:
+        s = inv.get("students") or {}
+        phone = normalize_phone(s.get("guardian_phone"))
+        if not phone:
+            continue
+        outstanding = float(Decimal(str(inv["total_amount"])) - Decimal(str(inv["amount_paid"])))
+        if outstanding <= 0:
+            continue
+        student_name = f"{s.get('first_name', '').strip()} {s.get('last_name', '').strip()}".strip()
+        debtors.append(
+            {
+                "invoice_id": inv["id"],
+                "student_id": inv["student_id"],
+                "student_name": student_name,
+                "first_name": (student_name.split(" ")[0] if student_name else "Parent"),
+                "phone": phone,
+                "balance": outstanding,
+                "payment_token": inv.get("payment_token"),
+                "school_name": _extract_school_name(inv.get("schools")),
+                "term_name": (inv.get("terms") or {}).get("name") or "this term",
+            }
+        )
+    return debtors
+
+
+def count_debtors_for_term(*, school_id: str, term_id: str) -> int:
+    return len(_collect_debtors(school_id=school_id, term_id=term_id))
+
+
+async def trigger_fee_reminder_blast(*, school_id: str, term_id: str, message_template: str | None) -> int:
+    debtors = _collect_debtors(school_id=school_id, term_id=term_id)
+    if not debtors:
+        return 0
+
+    if not message_template:
+        message_template = (
+            "Dear {name}, your ward {student} has an outstanding fee balance of {balance}. "
+            "Pay now: {link} - SchoolPay"
+        )
+
+    sem = asyncio.Semaphore(8)
+
+    async def _send_one(debtor: dict) -> None:
+        async with sem:
+            pay_link = f"{settings.PAYMENT_PAGE_URL}/pay/{debtor['payment_token']}"
+            values = {
+                "name": debtor["first_name"],
+                "student": debtor["student_name"],
+                "student_name": debtor["student_name"],
+                "balance": _format_amount(debtor["balance"]),
+                "link": pay_link,
+                "payment_link": pay_link,
+                "term_name": debtor["term_name"],
+                "guardian_name": debtor["first_name"],
+                "school_name": debtor["school_name"],
+            }
+            sms_text = _render_template(message_template or "", values)
+            whatsapp_text = (
+                f"Fee Payment Reminder\n\nDear {debtor['first_name']},\n\nYour ward {debtor['student_name']} has an "
+                f"outstanding balance of {_format_amount(debtor['balance'])} for {debtor['term_name']}.\n"
+                f"Pay securely: {pay_link}\n\n- SchoolPay"
+            )
+            sms_res, wa_res = await asyncio.gather(
+                _send_termii("generic", debtor["phone"], sms_text),
+                _send_termii("whatsapp", debtor["phone"], whatsapp_text),
+            )
+            await _log_notification(
+                school_id=school_id,
+                student_id=debtor["student_id"],
+                payment_id=None,
+                phone=debtor["phone"],
+                notification_type="fee_reminder_blast",
+                sms_status=sms_res.status,
+                whatsapp_status=wa_res.status,
+                message_preview=sms_text,
+            )
+
+    await asyncio.gather(*[_send_one(d) for d in debtors])
+    return len(debtors)
+
+
+def _get_overdue_rows(days_overdue_min: int = 3, days_overdue_max: int = 60) -> list[dict]:
+    now = datetime.now(timezone.utc)
+    min_due_date = (now - timedelta(days=days_overdue_max)).isoformat()
+    max_due_date = (now - timedelta(days=days_overdue_min)).isoformat()
+
+    schools_result = (
+        supabase_admin.table("schools")
+        .select("id")
+        .eq("subscription_status", "active")
+        .execute()
+    )
+    active_school_ids = [row["id"] for row in (schools_result.data or [])]
+    if not active_school_ids:
+        return []
+
+    result = (
+        supabase_admin.table("invoices")
+        .select(
+            "id, school_id, student_id, total_amount, amount_paid, due_date, payment_token, "
+            "students(first_name, last_name, guardian_phone), schools(name)"
+        )
+        .in_("status", ["unpaid", "partial"])
+        .in_("school_id", active_school_ids)
+        .lt("due_date", max_due_date)
+        .gt("due_date", min_due_date)
+        .execute()
+    )
+    return result.data or []
+
+
+def _already_sent_overdue_today(*, school_id: str, student_id: str) -> bool:
+    now = datetime.now(timezone.utc)
+    start = datetime(now.year, now.month, now.day, tzinfo=timezone.utc).isoformat()
+    end = (datetime(now.year, now.month, now.day, tzinfo=timezone.utc) + timedelta(days=1)).isoformat()
+    existing = (
+        supabase_admin.table("notification_logs")
+        .select("id")
+        .eq("school_id", school_id)
+        .eq("student_id", student_id)
+        .eq("notification_type", "overdue_reminder_auto")
+        .gte("sent_at", start)
+        .lt("sent_at", end)
+        .limit(1)
+        .execute()
+    )
+    return bool(existing.data)
+
+
+async def run_daily_overdue_reminders() -> int:
+    rows = _get_overdue_rows()
+    if not rows:
+        logger.info("Overdue scheduler: no rows to process")
+        return 0
+
+    sem = asyncio.Semaphore(8)
+
+    async def _send_one(inv: dict) -> int:
+        async with sem:
+            s = inv.get("students") or {}
+            phone = normalize_phone(s.get("guardian_phone"))
+            if not phone:
+                return 0
+            if _already_sent_overdue_today(school_id=inv["school_id"], student_id=inv["student_id"]):
+                return 0
+
+            student_name = f"{s.get('first_name', '').strip()} {s.get('last_name', '').strip()}".strip()
+            first_name = (student_name.split(" ")[0] if student_name else "Parent")
+            school_name = _extract_school_name(inv.get("schools"))
+            balance = float(Decimal(str(inv["total_amount"])) - Decimal(str(inv["amount_paid"])))
+            if balance <= 0:
+                return 0
+            due_date = datetime.fromisoformat(inv["due_date"].replace("Z", "+00:00"))
+            days_overdue = (datetime.now(timezone.utc) - due_date).days
+            pay_link = f"{settings.PAYMENT_PAGE_URL}/pay/{inv['payment_token']}"
+
+            if days_overdue <= 7:
+                urgency = "gentle"
+                sms_text = (
+                    f"Dear {first_name}, reminder: {student_name} has outstanding fees of "
+                    f"{_format_amount(balance)} at {school_name}. Pay: {pay_link} - SchoolPay"
+                )
+            elif days_overdue <= 21:
+                urgency = "firm"
+                sms_text = (
+                    f"Dear {first_name}, fees for {student_name} at {school_name} remain unpaid "
+                    f"({_format_amount(balance)}, {days_overdue} days overdue). Pay: {pay_link} - SchoolPay"
+                )
+            else:
+                urgency = "urgent"
+                sms_text = (
+                    f"URGENT: {student_name}'s fees at {school_name} ({_format_amount(balance)}) are "
+                    f"{days_overdue} days overdue. Immediate payment required: {pay_link} - SchoolPay"
+                )
+
+            wa_text = (
+                f"Fee Reminder\n\nDear {first_name},\n{student_name} has outstanding fees of "
+                f"{_format_amount(balance)} at {school_name}.\nOverdue: {days_overdue} days\nPay now: {pay_link}"
+            )
+            sms_res, wa_res = await asyncio.gather(
+                _send_termii("generic", phone, sms_text),
+                _send_termii("whatsapp", phone, wa_text),
+            )
+            await _log_notification(
+                school_id=inv["school_id"],
+                student_id=inv["student_id"],
+                payment_id=None,
+                phone=phone,
+                notification_type="overdue_reminder_auto",
+                urgency_level=urgency,
+                days_overdue=days_overdue,
+                sms_status=sms_res.status,
+                whatsapp_status=wa_res.status,
+                message_preview=sms_text,
+            )
+            return 1
+
+    counts = await asyncio.gather(*[_send_one(row) for row in rows])
+    sent = sum(counts)
+    logger.info("Overdue scheduler sent %s reminders", sent)
+    return sent
+
+
+def _seconds_until_next_weekday_run(hour: int, minute: int, tz_name: str) -> float:
+    tz = ZoneInfo(tz_name)
+    now_local = datetime.now(tz)
+    run_today = now_local.replace(hour=hour, minute=minute, second=0, microsecond=0)
+
+    if now_local <= run_today and now_local.weekday() < 5:
+        target = run_today
+    else:
+        target = run_today + timedelta(days=1)
+        while target.weekday() >= 5:
+            target += timedelta(days=1)
+    return max((target - now_local).total_seconds(), 1.0)
+
+
+async def overdue_scheduler_loop(stop_event: asyncio.Event) -> None:
+    hour = settings.OVERDUE_REMINDER_HOUR
+    minute = settings.OVERDUE_REMINDER_MINUTE
+    tz_name = settings.TIMEZONE
+    logger.info("Overdue scheduler started at %02d:%02d (%s) weekdays", hour, minute, tz_name)
+    while not stop_event.is_set():
+        sleep_for = _seconds_until_next_weekday_run(hour, minute, tz_name)
+        try:
+            await asyncio.wait_for(stop_event.wait(), timeout=sleep_for)
+            break
+        except asyncio.TimeoutError:
+            pass
+        if stop_event.is_set():
+            break
+        try:
+            await run_daily_overdue_reminders()
+        except Exception as exc:
+            logger.error("Overdue scheduler run failed: %s", exc, exc_info=True)
+
