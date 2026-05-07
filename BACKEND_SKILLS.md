# SchoolPay Backend Skills Framework
# Version: 2.0
# Audience: AI coding agents (Claude, Codex, Cline) and senior backend/devops engineers
# Stack: FastAPI · Supabase/PostgreSQL · Paystack · Termii · Docker · NGINX
# Last updated: Session 8
#
# ⚠️  READ THIS FIRST — SCHOOLPAY-SPECIFIC RULES OVERRIDE GENERIC FASTAPI PATTERNS
# If a generic pattern conflicts with a SchoolPay-specific rule, the SchoolPay rule wins.

---

# 1. Architecture Principles

## 1.1 Actual Folder Structure

This is the REAL structure. Do not create folders that don't exist.

```
backend/app/
  api/
    v1/
      endpoints/        ← route handlers (thin — no SQL, no business logic)
      router.py         ← registers all routers with api_router.include_router(...)
  core/
    config.py           ← pydantic_settings, reads from .env (12-factor)
    database.py         ← SchoolDB wrapper + supabase_admin client
    dependencies.py     ← get_current_school_user, require_roles
    security.py         ← JWT creation and verification
    sentry.py           ← Sentry init, set_sentry_school_context, capture_payment_error
  schemas/
    common.py           ← APIResponse[T], PaginatedResponse[T], PaginationParams
    auth.py
    students.py
    academic.py
    fees.py
    payments.py
    reports.py
    bank_account.py
  services/             ← all business logic lives here
    auth_service.py
    student_service.py
    invoice_service.py
    notification_service.py   ← Termii SMS + WhatsApp, per-school keys
    report_service.py
    pricing_service.py        ← SINGLE SOURCE OF TRUTH for all billing calculations
    subscription_service.py   ← penalty/suspension schedulers
    referral_service.py
  utils/
    idempotency.py      ← payment initialization and webhook replay protection
    sms.py              ← low-level Termii HTTP calls
  main.py               ← app factory, lifespan, scheduler registration
```

## 1.2 Layer Rules

```
Routes (endpoints/):
  ✅ Validate request via Pydantic schema
  ✅ Authenticate via Depends(get_current_school_user)
  ✅ Extract school_id from JWT — NEVER from request body
  ✅ Call one service function
  ✅ Return APIResponse[T] or PaginatedResponse[T]
  ❌ No SQL
  ❌ No business logic
  ❌ No direct Supabase calls

Services (services/):
  ✅ All business logic
  ✅ Call SchoolDB or supabase_admin for data
  ✅ Coordinate notification_service for SMS
  ❌ No HTTP request/response objects
  ❌ No HTTPException — raise domain exceptions, let routes catch them

Schemas (schemas/):
  ✅ Strict Pydantic models
  ✅ No dict inputs, no Any types
  ✅ Use enums for all status fields
  ❌ Not database tables — they are the API contract only
```

## 1.3 Response Contract

Every endpoint must return one of these three shapes — no exceptions:

```python
# Single object response
return APIResponse(success=True, message="Student created", data=StudentResponse(**data))

# List / paginated response
return PaginatedResponse(success=True, data=students, total=total, page=page,
                         page_size=page_size, total_pages=total_pages)

# File download (CSV or PDF only — no APIResponse wrapper)
return StreamingResponse(iter([output.getvalue()]), media_type="text/csv",
                         headers={"Content-Disposition": f"attachment; filename={filename}"})
```

---

# 2. Database Access — Critical SchoolPay Rules

## 2.1 Two Clients — Know When to Use Each

```python
# ── School-scoped queries ────────────────────────────────────────────────
# Use for ALL school data. Enforces school_id isolation via RLS.
from app.core.database import SchoolDB

db = SchoolDB(school_id)
result = db.raw().from_("invoices").select("*").eq("term_id", term_id).execute()
rows = result.data or []

# ── Platform-level queries ───────────────────────────────────────────────
# Use ONLY for: schools table, platform_subscriptions, platform_users,
# platform_settings, onboarding_fees, referrals.
# This bypasses RLS — use with extreme care.
from app.core.database import supabase_admin

result = supabase_admin.table("schools").select("*").eq("id", school_id).execute()
```

Rules:
- `SchoolDB` is the ONLY way to query school-scoped data.
- `supabase_admin` is ONLY for platform-level operations.
- Never use `supabase_admin` inside a school-scoped endpoint.
- Never run a raw `SELECT * FROM table` without a `school_id` filter.

## 2.2 Schema — This is Non-Negotiable

```
ALL tables live in the schoolpay schema, NOT public.

Every raw SQL query must reference: schoolpay.table_name
Or ensure search_path = schoolpay is set on the connection.

WRONG: SELECT * FROM invoices WHERE ...
RIGHT: SELECT * FROM schoolpay.invoices WHERE ...
```

## 2.3 Row Level Security

RLS is active on all tables except `platform_users` and `platform_settings`.
Those two are accessed exclusively via `supabase_admin`.

Helper functions available in the `schoolpay` schema:
- `auth_school_id()` — returns school_id from JWT
- `auth_user_role()` — returns role from JWT
- `is_platform_admin()` — returns true for platform admin users

All RLS policies use `auth_school_id()` — never the subquery pattern.

## 2.4 Transaction Atomicity — Trigger-Based, Not Application-Level

SchoolPay uses Postgres triggers for atomic payment operations.
The Supabase Python client does NOT support multi-statement transactions.

```
CRITICAL: Do NOT manually update invoice status after recording a payment.
The Postgres trigger fn_update_invoice_on_payment fires automatically on
every INSERT into payments and:
  - Recalculates invoice.amount_paid
  - Recalculates invoice.balance
  - Updates invoice.status to unpaid/partial/paid

If you manually update invoice status, you create a race condition with the trigger.
```

Payment recording is always a single INSERT into payments — nothing else.

## 2.5 Invoice Status Values

```python
# invoices.status — these are the ONLY valid values
'unpaid'    # no payments recorded
'partial'   # some payments, balance > 0
'paid'      # fully paid
'waived'    # school admin waived the fee
'cancelled' # invoice cancelled

# ⚠️  There is NO is_void field on invoices.
# payments.is_voided is a boolean — payments are never deleted, only voided.
```

---

# 3. Security Hardening

## 3.1 Authentication

All protected endpoints use:

```python
from app.core.dependencies import get_current_school_user

@router.get("/students")
async def list_students(current_user: dict = Depends(get_current_school_user)):
    school_id = current_user["school_id"]   # ALWAYS from JWT
    role = current_user["role"]             # school_admin | bursar | staff | teacher
```

Rules:
- `school_id` is ALWAYS extracted from the JWT — never from the request body or query params.
- Admin endpoints verify `platform_admin` role via `supabase_admin`.
- Platform endpoints use a separate auth flow from school endpoints.

## 3.2 Role Hierarchy

```
school_admin    → full access to all school data and operations
bursar          → record payments, approve transfers, view reports, send SMS
staff           → view students, view invoices — no financial writes
teacher         → view student list ONLY — zero financial data visibility
platform_admin  → cross-school access via supabase_admin only
```

Never expose financial data to `teacher` role. Check role at the service layer,
not just the route layer, for financial operations.

## 3.3 Brute Force Protection

Login rate limiting is implemented in `router.py` using in-memory buckets:
- Per IP: 20 attempts per 5 minutes
- Per email: 10 attempts per 5 minutes

Both `/api/v1/auth/login` and `/api/v1/platform/auth/login` are protected.
Do not remove or bypass this guard.

## 3.4 Input Validation

All request bodies must use strict Pydantic schemas:

```python
# ✅ Correct
class PaymentInitializeRequest(BaseModel):
    student_id: UUID
    amount: Annotated[int, Field(gt=0)]
    payment_method: Literal["paystack", "cash", "bank_transfer"]

# ❌ Wrong — never do this
async def record_payment(data: dict):
    ...
```

Rules:
- No `dict` inputs in route handlers
- No `Any` types
- Use `Literal` or `Enum` for all status/type fields
- Validate amounts are positive integers (kobo for Paystack, naira for cash)

---

# 4. Payment System Integrity

## 4.1 Three Payment Flows

SchoolPay supports exactly three payment flows. Every payment must go through one.

```
Flow 1 — Online (Paystack):
  Parent opens pay.schoolpay.com.ng/{token} (no login)
  → FastAPI validates token + initializes Paystack
  → Parent pays on Paystack checkout
  → Paystack sends webhook to /api/v1/payments/webhook/paystack
  → FastAPI verifies HMAC + amount → inserts payment row
  → Trigger updates invoice → notification_service sends SMS receipt

Flow 2 — Bank Transfer:
  Parent transfers manually → uploads proof screenshot on payment page
  → FastAPI creates payment record (status='pending', approval_status='pending_approval')
  → Bursar sees queue in dashboard → approves or rejects
  → On approval: trigger updates invoice → SMS sent
  → On rejection: invoice unchanged → SMS sent

Flow 3 — Cash:
  Bursar records at counter
  → POST /api/v1/payments/cash
  → FastAPI inserts payment (status='success')
  → Trigger updates invoice → SMS receipt sent immediately
```

## 4.2 Paystack Webhook Security

```python
# HMAC verification is MANDATORY before any DB write
# Webhook path: POST /api/v1/payments/webhook/paystack

# NGINX must have proxy_request_buffering off for this route
# Raw body must reach FastAPI unmodified for HMAC to work

# Verification steps in order:
# 1. Verify x-paystack-signature header (HMAC-SHA512)
# 2. Reject if signature invalid — return 400
# 3. Verify event type is 'charge.success'
# 4. Verify amount matches invoice total
# 5. Check idempotency — reject if reference already processed
# 6. Insert payment row
# 7. Send SMS receipt via notification_service

# ⚠️  NEVER trust the frontend redirect callback from Paystack.
# The frontend redirect CAN be faked. Only the server webhook is trustworthy.
```

## 4.3 Idempotency

```python
# Implemented in utils/idempotency.py
# Uses a local SQLite store at IDEMPOTENCY_DB_PATH
# TTL: IDEMPOTENCY_TTL_SECONDS (default 600)

# Payment initialization: generates payment_reference, stores before calling Paystack
# Webhook handling: checks reference before inserting — duplicate returns 200 silently
# Duplicate webhooks must never double-credit an invoice
```

## 4.4 Paystack Subaccounts and Fees

```python
# Each school has a Paystack subaccount (created during onboarding)
# bearer = "account" — your platform account bears Paystack's fee
# Convenience fee from parent covers this cost

# All fee calculations go through pricing_service.build_paystack_charge()
# NEVER hardcode Paystack fee percentages anywhere else

# Paystack fees (NGN): 1.5% + ₦100, capped at ₦2,000
# School always receives clean invoice amount in their subaccount
```

---

# 5. Multi-Tenant SaaS Safety

SchoolPay is a multi-tenant SaaS. A school must NEVER see another school's data.

```
The school_id filter is your last line of defence after RLS.
Always filter explicitly even though RLS should catch it.
Belt and braces.
```

Every school-scoped query must include `school_id`:

```python
# In service layer
db = SchoolDB(school_id)  # school_id enforced at client level

# In raw queries
.eq("school_id", school_id)  # explicit filter as well
```

Audit log every financial write:

```python
# activity_logs table — append only, never delete
{
    "school_id": school_id,
    "user_id": current_user["id"],
    "action": "payment_recorded",
    "entity_type": "payment",
    "entity_id": payment_id,
    "metadata": {"amount": amount, "method": method},
    "created_at": datetime.utcnow()
}
```

---

# 6. Notifications — FastAPI Owns All Messaging

## 6.1 Architecture

```
❌ n8n is NOT used. It is removed from the system.
✅ FastAPI handles ALL notifications directly via notification_service.py
✅ Termii is the ONLY SMS/WhatsApp provider
```

Every payment event triggers a notification. The notification service is called
from within the payment endpoint after successful DB write — never before.

## 6.2 Per-School Termii Credentials

```python
# notification_service.py resolves credentials automatically
# Resolution order:
# 1. Check schools.termii_api_key — use if not null
# 2. Fall back to settings.TERMII_API_KEY (platform key)

# Each school funds their own Termii wallet (set up during onboarding)
# Schools get their own sender ID for recognition

# SMS failures must NEVER break payment flows
# Wrap all notification calls in try/except
# Log failures to notification_logs table with status='failed'
try:
    await notification_service.send_payment_receipt(...)
except Exception as e:
    logger.error(f"SMS failed: {e}", extra={"school_id": school_id})
    # Payment is already recorded — do not raise
```

## 6.3 Notification Logs

Every SMS/WhatsApp attempt must be logged to `notification_logs`:

```python
{
    "school_id": school_id,
    "recipient_phone": guardian_phone,  # store hashed or masked in future
    "message_type": "payment_receipt",
    "channel": "sms",                   # sms | whatsapp
    "status": "sent",                   # sent | failed | pending
    "termii_message_id": response_id,
    "created_at": datetime.utcnow()
}
```

## 6.4 Scheduled Notifications

Two scheduler loops run in the FastAPI lifespan (main.py):

```python
# subscription_scheduler_loop — daily at 08:00 WAT
# Runs: apply_late_penalties() + suspend_overdue_schools()
# Logs: logger.info("subscription_scheduler: cycle complete")

# overdue_reminder_loop — daily at 08:00 WAT
# Runs: send overdue SMS reminders to all debtors per active school
# Logs: logger.info("overdue_reminder: cycle complete")

# The log lines above are monitored by scripts/check-schedulers.sh
# Do NOT change the log format without updating the cron script
```

---

# 7. Pricing and Billing

## 7.1 Pricing Tiers

```
ALL billing calculations must go through pricing_service.py exclusively.
Never hardcode fee amounts anywhere else in the codebase.
```

Current tiers:

| Band       | Students   | Rate per Term |
|------------|------------|---------------|
| Starter    | 1–200      | ₦1,000        |
| Growth     | 201–500    | ₦900          |
| Scale      | 501–1,000  | ₦800          |
| Enterprise | 1,000+     | Negotiated    |

Billing rules:
- Minimum billable floor: 100 students (protects revenue from tiny schools)
- Annual prepay discount: 10%
- Late penalty: 5% applied once after grace_period_ends
- Suspension: 7 days after penalty is applied

Onboarding fees (one-time per school):
- ≤200 students: ₦75,000
- 201–500 students: ₦100,000
- 500+ students: ₦150,000

## 7.2 Revenue Separation

```
Parent fees → Paystack → school's Paystack subaccount (school money)
Platform subscription → separate invoice to school (your money)

NEVER mix these two flows.
Platform subscription billing is handled entirely in subscription_service.py.
```

---

# 8. Referral System

## 8.1 Code Format

```
Referral code format: [3 letters from school name]-[4 digits]
Example: GRN-2847

Generated by fn_generate_referral_code() Postgres function.
Stored in schools.referral_code (UNIQUE constraint).

❌ WRONG format: SCH-ABJ-4F2
✅ CORRECT format: GRN-2847
```

## 8.2 Dual Qualification Gates

A referral reward NEVER fires on signup alone.
Both gates must pass before the DB trigger awards credit:

```
Gate 1: Referred school pays onboarding fee
        → calls mark_onboarding_paid(referred_school_id)
        → sets referrals.onboarding_paid = true

Gate 2: Referred school pays first subscription invoice
        → calls mark_first_subscription_paid(referred_school_id, subscription_id)
        → sets referrals.first_subscription_paid = true

DB trigger fn_qualify_referral fires ONLY when both are true.
Status transitions: pending → qualified → rewarded
```

## 8.3 Reward Tiers

```
Every referral:     +15 student credit (₦15,000 off next invoice)
Every 3rd referral: +1 free term (capped at ₦200,000)
Every 5th referral: +2 free terms (capped at ₦400,000)

Credits expire: 8 months after award date (not "two terms" — months are precise)
Credits are consumed in subscription_service.apply_referral_credits()
Called BEFORE generating the subscription invoice row
```

---

# 9. Reporting Engine

## 9.1 Available Reports

```
GET /api/v1/reports/collection-summary   → term KPI cards
GET /api/v1/reports/defaulters           → paginated list, balance > 0
GET /api/v1/reports/defaulters/export    → CSV StreamingResponse (no APIResponse wrapper)
GET /api/v1/reports/daily-collection     → daily breakdown by payment method
```

## 9.2 Rules

```
All report queries go through report_service.py.
No raw SQL in report endpoints.

Defaulters sorted: highest balance first (most urgent at top).
Daily collection grouped: by date + payment_method in Python after fetch.

Large exports (CSV/PDF) use StreamingResponse — NOT APIResponse wrapper.
Date range for daily collection: max 366 days.

SQL views available for complex aggregations:
- v_student_fee_status      → defaulters + fee status per student
- v_class_collection_summary → class-level revenue
- v_school_term_dashboard    → top-level KPIs
- v_daily_collection         → daily totals
- v_platform_overview        → cross-school analytics (supabase_admin only)
```

---

# 10. File Uploads

Bank transfer proof uploads:

```
Storage: Supabase Storage bucket — STORAGE_PROOF_BUCKET env var
Format:  jpg | png | pdf
Max size: 5MB (MAX_FILE_SIZE_MB in config)
Access:  Signed URLs only — never public URLs for payment proofs

Student enrolment template:
Storage: Supabase Storage bucket 'templates' (public bucket)
Endpoint: GET /api/v1/students/import/template
Returns: StreamingResponse with explicit Content-Type header
         application/vnd.openxmlformats-officedocument.spreadsheetml.sheet
Do NOT use RedirectResponse for this — it causes content-type issues in browsers.
```

---

# 11. Performance

## 11.1 Query Efficiency

Avoid N+1 queries. Never loop and fetch:

```python
# ❌ Wrong
for student in students:
    payments = fetch_payments(student.id)

# ✅ Correct
all_payments = fetch_payments_for_students(student_ids)
```

Critical indexes already in place (do not duplicate):
- `idx_invoices_school_term_void` — (school_id, term_id, is_void)
- `idx_invoices_defaulters` — partial index, balance > 0
- `idx_payments_school_date_status` — (school_id, payment_date, status)
- `idx_invoices_payment_token` — unique, for parent payment page lookup

## 11.2 Async Rules

All external calls must be async:

```python
await httpx_client.get(paystack_url)
await notification_service.send_sms(...)
await supabase_client.table(...).execute()
```

Never use `requests` (sync) in the FastAPI app. Use `httpx` only.

## 11.3 Non-Blocking Operations

```python
# SMS sending after payment — use BackgroundTasks for non-critical notifications
# ONLY for notifications that do not affect data integrity
# For payment receipts (critical): await directly, handle exceptions explicitly

# ✅ Appropriate for BackgroundTasks
background_tasks.add_task(send_bulk_debtor_reminders, school_id, term_id)

# ❌ NOT appropriate for BackgroundTasks
# Payment receipt after cash recording must be awaited and logged
await notification_service.send_payment_receipt(...)
```

---

# 12. Logging and Observability

## 12.1 Structured Logging

```python
import logging
logger = logging.getLogger(__name__)

# Include context — never log PII
logger.info("Payment recorded", extra={
    "school_id": str(school_id),
    "invoice_id": str(invoice_id),
    "amount": amount,
    "method": payment_method,
})

logger.error("Paystack webhook failed", extra={
    "school_id": str(school_id),
    "reference": reference,
    "error": str(e),
})
```

Never log:
- Guardian phone numbers
- Full JWT tokens or API keys
- Student names (PII)
- Payment card details

## 12.2 Sentry Integration

Sentry is active in production. Three integrations:

```python
# Initialised in app/core/sentry.py
# Called once in main.py BEFORE app = FastAPI(...)
init_sentry()

# Attach school context in auth dependency (after JWT validation)
from app.core.sentry import set_sentry_school_context
set_sentry_school_context(school_id, school_name, role)

# Capture payment errors with context
from app.core.sentry import capture_payment_error
capture_payment_error(error, "paystack_webhook", school_id, invoice_id)

# Health check endpoint events are filtered out (not sent to Sentry)
```

---

# 13. DevOps and Infrastructure

## 13.1 Domain Map

```
app.schoolpay.com.ng     → React school dashboard   (container port 3000)
pay.schoolpay.com.ng     → Parent payment page       (same container as app)
admin.schoolpay.com.ng   → Super admin React app     (container port 3002)
api.schoolpay.com.ng     → FastAPI backend           (container port 8000)
status.schoolpay.com.ng  → Uptime Kuma monitoring    (container port 3001)
```

n8n is NOT deployed. Its subdomain does not exist.

## 13.2 Docker Compose Services

```yaml
# Services in docker-compose.yml:
# backend      — FastAPI gunicorn + 4 uvicorn workers
# frontend     — school-dashboard React (nginx:alpine)
# super-admin  — super-admin React (nginx:alpine)
# uptime-kuma  — monitoring dashboard

# All ports bound to 127.0.0.1 only
# NGINX handles all external traffic
```

## 13.3 NGINX Critical Rules

```nginx
# Paystack webhook MUST have proxy_request_buffering off
# Raw body must reach FastAPI unchanged for HMAC verification
location /api/v1/payments/webhook/paystack {
    proxy_request_buffering off;
    ...
}

# Client max body size for proof uploads
client_max_body_size 10M;
```

## 13.4 Production Server Mode

```
NEVER run uvicorn directly in production.
Always use gunicorn with uvicorn workers:

CMD ["gunicorn", "app.main:app",
     "--worker-class", "uvicorn.workers.UvicornWorker",
     "--workers", "4",
     "--bind", "0.0.0.0:8000",
     "--preload"]
```

## 13.5 Health Check

```
GET /api/v1/health
Returns: {"status": "ok", "environment": "production", "version": "1.0.0"}
Used by: Docker healthcheck, Uptime Kuma monitor
Sentry filters this endpoint — health check noise is not sent to Sentry
```

---

# 14. Database Migrations

```
No Alembic. Raw SQL files only. Never auto-run on deploy.

Location: migrations/ (project root, not inside backend/)
Naming:   NNN_description.sql  (sequential, zero-padded)
Run:      Manually in Supabase SQL editor

All SQL must be idempotent:
  CREATE TABLE IF NOT EXISTS ...
  ALTER TABLE x ADD COLUMN IF NOT EXISTS ...
  CREATE INDEX IF NOT EXISTS ...
  CREATE OR REPLACE FUNCTION ...
  DROP TRIGGER IF EXISTS ... ; CREATE TRIGGER ...

Schema prefix required on all raw SQL: schoolpay.table_name

Current migrations:
  001–004   foundation, views, RLS, seed data
  005       school_bank_accounts + storage
  006       platform_admin
  007       platform_users last login
  008       ARM support
  009       notifications and workflow errors
  010       platform settings
  011       RLS missing tables (schools, platform_subscriptions, onboarding_fees, referrals)
  012       fix RLS policies (bank accounts, config, payments INSERT, activity_logs INSERT)

Next migration number: 013
```

---

# 15. Production Readiness Checklist

Before any deployment:

```
Database
  ✔ All migrations applied in order, no errors
  ✔ All 21 tables exist in schoolpay schema
  ✔ RLS enabled on all tables except platform_users + platform_settings
  ✔ auth_school_id(), auth_user_role(), is_platform_admin() functions exist
  ✔ Payment trigger verified — invoice updates on payment insert
  ✔ Supabase daily backup enabled

Backend
  ✔ Running in gunicorn + uvicorn mode (not dev mode)
  ✔ JWT contains school_id and role claims
  ✔ school_id extracted from JWT only — never from request body
  ✔ Paystack webhook HMAC verified before any DB write
  ✔ Duplicate webhook reference safely rejected
  ✔ Subscription middleware blocks suspended schools
  ✔ /health endpoint returns 200

Payments
  ✔ All 3 flows tested end-to-end
  ✔ Paystack in LIVE mode (sk_live_ key)
  ✔ Convenience fee calculated correctly
  ✔ SMS receipt sent after every successful payment

Security
  ✔ HTTPS only — HTTP redirects to HTTPS
  ✔ All container ports bound to 127.0.0.1
  ✔ SUPABASE_SERVICE_KEY never in frontend bundle
  ✔ Activity log entry on every financial write
  ✔ No secrets in any log output

Monitoring
  ✔ Sentry DSN configured for backend
  ✔ Uptime Kuma monitoring /health endpoint
  ✔ Cron healthcheck.sh installed and running
  ✔ Cron check-schedulers.sh installed and running
  ✔ Slack webhook configured for alerts
```

---

# 16. What NOT to Build

```
Nigerian market realities — do not assume or add:

❌ n8n — removed from the system. FastAPI handles all automation.
❌ Result management / report cards — not what sells the system
❌ CBT examination module — separate product
❌ Payroll management — HR software, out of scope
❌ Inventory management — unrelated to fees
❌ Mobile app (native) — web works on mobile
❌ Parent portal with login — payment token links via SMS are better
❌ Multi-currency — NGN only until international schools are onboarded
❌ Timetable management — no revenue impact
❌ AI performance analytics — solve basics first
❌ Alembic — never, raw SQL migrations only
❌ Synchronous HTTP calls — httpx async only
❌ localStorage for auth tokens — never
❌ Auto-invoice generation — admin-triggered only
❌ Deleting payments — is_voided only

Do not build any of the above until 10 paying schools are live.
```

---

# 17. AI Agent Operating Rules

When modifying the SchoolPay backend, these rules are absolute:

```
1. Never break tenant isolation
   → Every school-scoped query must use SchoolDB(school_id)
   → Never use supabase_admin for school data

2. Never remove payment idempotency
   → utils/idempotency.py must be called on every payment initialization
   → Duplicate webhook references must be silently rejected (return 200)

3. Never manually update invoice status
   → The Postgres trigger handles this
   → Manual updates create race conditions

4. Never expose secrets in logs
   → No phone numbers, tokens, keys, or passwords in any log

5. Always maintain strict Pydantic validation
   → No dict inputs, no Any types in route handlers

6. Never add n8n or any external automation platform
   → FastAPI and its schedulers handle all automation

7. school_id always from JWT
   → current_user["school_id"] — never from request body or query params

8. Never skip the HMAC check on Paystack webhooks
   → Reject with 400 if signature invalid — no exceptions

9. All billing calculations through pricing_service.py
   → Never hardcode fee amounts anywhere else

10. Never auto-run migrations
    → Migrations are manual, run in Supabase SQL editor
```

If unsure about any of the above:

**Do NOT implement guess logic. Ask for clarification.**

---