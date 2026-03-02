# SchoolPay n8n Workflow Build Matrix

This file is generated from the workflow JSONs in `n8n/workflows/` and maps each automation step to required backend/data components.

## Workflow Inventory

| Workflow | File | Purpose |
|---|---|---|
| Error Handler | `00_error_handler.json` | Dead-letter logging for failed n8n executions |
| Payment Success | `01_payment_success.json` | Parent receipt SMS + WhatsApp after successful payment |
| Bulk Fee Reminder | `02_fee_reminder_blast.json` | Bursar-triggered debtor broadcast |
| Daily Overdue Reminder | `03_daily_overdue_reminder.json` | Scheduled overdue reminders with urgency tiers |

## Required Components Matrix

| Capability | Requirement from workflows | Implementation status |
|---|---|---|
| Trigger payment notification | FastAPI must call `POST /webhook/payment-success` | Implemented in `app/utils/sms.py` via `notify_payment_to_n8n()` |
| Trigger fee blast | FastAPI must call `POST /webhook/fee-reminder` | Implemented in `app/utils/sms.py` via `notify_sms_blast_to_n8n()` |
| Get student contact payload | `GET /api/v1/internal/student-contact/{student_id}` | Implemented in `app/api/v1/endpoints/internal.py` |
| Get debtors payload | `GET /api/v1/internal/debtors` | Implemented in `app/api/v1/endpoints/internal.py` |
| Get overdue payload | `GET /api/v1/internal/overdue-invoices` | Implemented in `app/api/v1/endpoints/internal.py` |
| Write notification result | `POST /api/v1/internal/notification-log` | Implemented in `app/api/v1/endpoints/internal.py` |
| Write workflow failures | `POST /api/v1/internal/workflow-error` | Implemented in `app/api/v1/endpoints/internal.py` |
| Internal endpoint auth | `X-Internal-Key` header verification | Implemented with constant-time compare in `verify_internal_key()` |
| Delivery log storage | `notification_logs` table + indexes | Implemented in `migrations/009_notifications_and_workflow_errors.sql` |
| Error dead-letter storage | `workflow_error_logs` table + indexes | Implemented in `migrations/009_notifications_and_workflow_errors.sql` |
| n8n operational error handler | workflow named `SchoolPay — Error Handler` | Implemented as `n8n/workflows/00_error_handler.json` |

## Reliability and Performance Controls Implemented

1. n8n webhook dispatch has bounded retry logic and status-code validation (`app/utils/sms.py`).
2. Payment and blast endpoints queue n8n calls as background tasks to avoid user-facing latency (`app/api/v1/endpoints/payments.py`, `app/api/v1/endpoints/sms.py`).
3. Notification and workflow-error writes are best-effort and never block payment flow (`app/api/v1/endpoints/internal.py`).
4. Message logs are indexed for fast school-level history queries and operational debugging (`migrations/009_notifications_and_workflow_errors.sql`).

## Integration Contract (Input/Output)

### 1) `POST /webhook/payment-success` body

```json
{
  "payment_id": "uuid",
  "school_id": "uuid",
  "student_id": "uuid",
  "amount": 50000,
  "receipt_number": "RCP/2026/000001",
  "payment_method": "cash|bank_transfer|paystack"
}
```

### 2) `POST /webhook/fee-reminder` body

```json
{
  "school_id": "uuid",
  "term_id": "uuid",
  "message_template": "optional template with {name}, {balance}, {link}, {student}"
}
```

### 3) `POST /api/v1/internal/notification-log` body

```json
{
  "school_id": "uuid",
  "student_id": "uuid",
  "payment_id": "uuid",
  "phone": "2348012345678",
  "notification_type": "payment_receipt|fee_reminder_blast|overdue_reminder_auto",
  "sms_status": "ok|unknown|provider-code",
  "whatsapp_status": "ok|unknown|provider-code",
  "urgency_level": "gentle|firm|urgent",
  "days_overdue": 9,
  "message_preview": "first 100 chars"
}
```

### 4) `POST /api/v1/internal/workflow-error` body

```json
{
  "workflow_name": "SchoolPay — Bulk Debtor SMS Blast",
  "workflow_id": "abc123",
  "execution_id": "44556",
  "failed_node": "Send Bulk WhatsApp",
  "error_message": "Request failed with status code 429",
  "retry_of": null,
  "payload": {}
}
```

## Final Rollout Checklist

1. Run SQL migration `migrations/009_notifications_and_workflow_errors.sql`.
2. Ensure `INTERNAL_SECRET_KEY` in backend `.env` matches `SCHOOLPAY_INTERNAL_KEY` in `n8n/.env`.
3. Import and activate all four workflows (`00` to `03`).
4. Confirm webhook URLs point to active n8n host/network.
5. Execute one test payment and one blast; verify rows in `notification_logs`.
6. Force a test workflow failure; verify row in `workflow_error_logs`.
