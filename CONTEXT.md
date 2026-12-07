# SchoolPay Codebase Context

## Product and architecture

SchoolPay is a multi-tenant fee management and payment platform for Nigerian schools. It has a FastAPI backend, a React school dashboard that also serves the public parent payment page, a separate platform administration SPA, Supabase/Postgres storage, and Docker/NGINX deployment configuration.

- Backend entry point: `backend/app/main.py`; API routers are mounted under `/api/v1` by `backend/app/api/v1/router.py`.
- Database access: `backend/app/core/database.py`. School-scoped routes use `SchoolDB`; backend-only and cross-school operations use `supabase_admin` and must preserve explicit school scoping where applicable.
- Authentication and authorization: custom JWTs in `backend/app/core/security.py`; role checks use `require_roles`. Login rate limiting is currently in-memory in `router.py`.
- Configuration: Pydantic settings in `backend/app/core/config.py`, loaded from the repository-root `.env` or process environment. `.env.template` documents the expected variables.
- School frontend: `school-dashboard/` (Vite + React Router), including the unauthenticated `/pay/:token` parent flow.
- Platform frontend: `super-admin/` (Vite + React Router), intended for platform-level staff.
- Database SQL: ordered migration files and `baseline_current_state.sql` in `migrations/`. Apply migrations through the project's Supabase/database workflow; the baseline is a schema snapshot, not a sequential migration.
- Automation: `n8n/workflows/` contains payment, bulk reminder, overdue reminder, and error-handler workflow exports. `n8n/SETUP_GUIDE.md` and `WORKFLOW_BUILD_MATRIX.md` describe that integration; some descriptions predate the backend's current direct notification path, so check the implementation before relying on them.
- Deployment: `docker-compose.yml` is the production image stack (backend, school frontend, super-admin, Uptime Kuma); `docker-compose-local.yml`, `docker-compose-dev.yml`, and `docker-compose.vps.yml` provide other configurations. NGINX configuration is in `nginx/schoolpay.conf`; operational helpers are in `scripts/`.

## Main product areas

- School setup, profile, logo, terms acceptance, users, roles, and platform onboarding/administration.
- Academic sessions, terms, classes, class arms, student enrollment, bulk import, and promotion.
- Fee structures and invoices, including public payment tokens.
- Payments by cash, bank transfer (including proof and approval), and Paystack, with receipts and webhook processing.
- Parent payment pages for Paystack and bank transfer, plus receipt viewing.
- Daily collection and term/class financial reports, including PDF exports and debtor contact sheets.
- SMS and WhatsApp notifications for receipts and fee reminders; a weekday overdue reminder scheduler.
- Subscription billing, platform revenue/admin tools, demo-school setup/reset, and referral support.

## Report cards

### Module gating and trial mode

- Per-school module access lives in `schoolpay.school_modules` (`migrations/042_school_modules.sql`), keyed by `(school_id, module_key)`. The only exposed key is `report_cards`; `lesson_notes` is permitted by the DB check but not yet exposed by `ALLOWED_MODULE_KEYS` in `app/core/constants.py`.
- `backend/app/services/module_service.py` computes `{state, watermark, can_write}` (`locked`, `trial`, `trial_expired`, `active`, `suspended`) and platform actions (`activate`, `suspend`, `extend_trial`) write activity logs. Trial length is `MODULE_TRIAL_DAYS` (default 30); no row means locked. `start_trial` is idempotent and never downgrades an existing row.
- `backend/app/core/module_guard.py` provides `require_module(key, write=False)`; 403 detail codes are `module_locked` and `module_read_only`. All report-card endpoints and service writes pass through this guard.
- School endpoints: `GET /modules`, `POST /modules/{key}/start-trial` (school admin). Platform endpoints: `GET/POST /platform/schools/{id}/modules[...]` (`platform_admin` writes, `platform_admin` + `platform_support` reads). UI: `Modules` page in school dashboard, `ModulesPanel` in the super-admin school detail modal. The `Modules` page shows "Start free trial" when there is no row, starts the trial via `POST /modules/{key}/start-trial`, re-fetches after the call so the page refreshes to the trial state, and shows a visible toast error on failure. Demo-mode schools are not restricted from starting a trial (only `school_admin` + a valid module key are checked).
- `backend/app/utils/pdf_watermark.py` exposes `draw_watermark(canvas, doc, text=...)` for ReportLab `onPage` callbacks; trial output must be watermarked server-side.

### Academic core

- `migrations/043_report_cards_academic_core.sql` adds `subjects`, `class_subjects`, `subject_teacher_assignments`, `class_teacher_assignments`, `assessment_components` and `scores` in schema `schoolpay`, all RLS-protected with school-scoped reads and service-role writes.
- Arms are the free-text `arm varchar(10)` column on `student_enrollments` (from `008_arm_support.sql`); there is no `class_arms` table. Assignments link `(subject, class, arm, session)`. `terms.session_id` links a term to `student_enrollments.session_id`.
- `backend/app/services/report_academic_service.py` enforces score access: `school_admin` may all; for a (class, arm, session, subject) the assigned subject teacher is the scorer, and when no subject teacher is assigned the class teacher of that arm is the default scorer — so an assigned subject is NOT writable by the class teacher, while an unassigned subject IS writable by the class teacher (a teacher who is both gets both). Other roles are denied. Score writes validate enrollment, active subject/component, and `0 <= score <= component.max_score`; a DB trigger backstops the max. Bulk upserts are all-or-nothing and return per-row errors; assignment changes and score writes log activity summaries only.
- Endpoints under `/api/v1/report-cards/`: subjects, class-subjects, assignments, components and scores (`scores/grid`, `scores/bulk`, `scores/my-assignments?term_id=...`). `GET scores/my-assignments` returns a `scorable` list of every (class, arm, subject) combination the caller may score for the term's session: assigned subject-teacher items (`scorer: assigned`), unassigned active class_subjects of the caller's class-teacher arms (`scorer: class_teacher_default`), and all active class_subjects for `school_admin` (`scorer: admin`). Inactive subjects and subjects not mapped in `class_subjects` are excluded. `ScoreEntry.jsx` drives all three dropdowns from this list, so class teachers can select and load the grid for unassigned subjects. School dashboard pages: `ReportCardsSetup.jsx` (admin) and `ScoreEntry.jsx` (admin/any scoring teacher).

### Grade scales, settings and remarks

- `migrations/044_report_cards_grades_settings.sql` adds `grade_scales` (one default per school via partial unique index), `grade_scale_bands` (percent ranges), `report_settings` (one row per school: template key, motto, headteacher, display toggles, decimals 0–2, next term date, accent hex) and `student_remarks` (one row per student/term). No default scale or settings row is seeded by the migration.
- Grade bands are percent-based so they work with any component maximums. Validation requires full 0–100 coverage in 0.01 steps with no gaps/overlaps and unique grade letters. A school may opt into a Nigerian default scale (A 70–100 … F 0–39.99) through a service action; it remains editable. Changing a scale never rewrites stored scores — results are always computed from the current scale.
- `backend/app/services/grade_scale_service.py` owns band validation (`grade_bands_invalid` 400s), CRUD/default actions, the explicit "Use Nigerian default scale" action, and `default_bands_for_school()` for calculation. When a school has no saved default scale, calculation uses the built-in Nigerian bands; nothing is written automatically.
- `backend/app/services/report_calc_service.py` has pure calculation functions plus `load_arm_data()`. It computes subject totals/percent from current active components, ties-aware competition positions, class subject stats, overall arm positions and an incomplete list naming the exact missing subject/component. Missing scores are never zero: incomplete students keep their entered results but get no percent/position and are excluded from rankings. Only active enrollments with active student status count. Decimal ROUND_HALF_UP is applied only to displayed numbers (per-school `decimals`, 0–2).
- `backend/app/utils/report_templates.py` registers `classic` (full termly card with component columns, grading key and remarks) and `compact` (single-page smaller layout). Templates only consume calculation output via `build_card()`; they never query the DB.
- `backend/app/utils/report_pdf.py` renders one card per page with ReportLab. It wraps long names/subjects, shrinks fonts within limits tolerates a missing logo, and calls `draw_watermark()` on every page when the module guard reports `watermark=true`; active modules produce no watermark.
- `backend/app/services/report_results_service.py` applies role rules: config endpoints are `school_admin`; remarks are admin or the class teacher of the student's arm (subject teachers are read-only and class teachers cannot write the principal remark). Remark editing is locked from Submitted onward for class teachers, but `school_admin` may edit BOTH remark fields while a card is Submitted or Reviewed without returning it to Draft; Approved and Released cards still require Reopen. Every remark edit writes a `report_card_events` row (action `remark_edit`, actor, role, student, term) and an activity log entry. Results are admin/class-teacher for the whole arm, and subject teachers see only assigned subjects without overall positions. `GET /results` returns the calculated table, incomplete list and positions; `GET /pdf/student` and `GET /pdf/class` return `application/pdf` with a per-user rate limit (10/minute) and a class-run cap.
- New endpoints under `/api/v1/report-cards/`: `grade-scales` (CRUD, `set-default`, `use-nigerian-default`), `settings` (GET/PUT), `remarks` (GET/PUT), `results`, `pdf/student`, `pdf/class`. The dashboard pages `ReportSettings.jsx` and `GradeScale.jsx` are admin-only; `ReportRemarks.jsx` and `ClassResults.jsx` are available to admins and class teachers. Class results includes the incomplete-student panel and PDF preview/download actions, with tables contained for phone layouts. Authenticated PDFs for approved and released cards use the immutable snapshot; draft/submitted previews use live calculation. Trial/expired module state controls watermarking at view time. Workflow actions, fee holds, public parent links and locking are implemented in `report_workflow_service.py` and the report-card router.

## WhatsApp and notifications

### Current architecture

WhatsApp sending is implemented in `backend/app/services/notification_service.py`. The same notification flows generally send SMS through Termii and then attempt WhatsApp; notification log rows keep channel-specific statuses. WhatsApp is globally gated by `WHATSAPP_ENABLED` (default `false`). There is no school-dashboard setting for enabling it: enablement/provider credentials are backend environment configuration.

The provider is selected by `WHATSAPP_PROVIDER`:

- `termii` (default): send plain-text WhatsApp through the existing Termii send API (`channel="whatsapp"`), using the school's Termii key when configured, otherwise the platform fallback key.
- `meta_cloud`: send an approved WhatsApp template through Meta WhatsApp Cloud API. The message body is not arbitrary text: the selected notification key must exist in `backend/app/utils/whatsapp_templates.py`, and template name, language, parameter order, and URL button must match the template approved/configured in Meta.
- An unknown provider logs a warning and falls back to Termii. Meta sends are skipped with `skipped:missing_key` if access token or phone-number ID is missing. Sending uses bounded retry/backoff in `backend/app/utils/whatsapp_cloud.py`.

The supported Meta template keys are:

| Notification key | Meta template | Ordered body values | Dynamic URL button value |
|---|---|---|---|
| `payment_receipt` | `payments_receipt` | guardian first name, amount, student, school, payment method, receipt number, balance text | `receipt_token` |
| `fee_reminder` | `fee_reminder` | guardian first name, student, balance, term, school | `payment_token` |
| `overdue_reminder` | `overdue_reminder` | guardian first name, student, school, days overdue, balance | `payment_token` |

`build_components()` in `whatsapp_templates.py` creates the Graph API body parameters and optional URL button parameter. These definitions need to stay in sync with the approved Meta templates. The sender in `whatsapp_cloud.py` uses the configured Graph API version and phone-number ID; `WHATSAPP_CLOUD_BUSINESS_ACCOUNT_ID` is configured but is not used by the send call.

### Notification flows

- **Payment receipt:** successful payment handling invokes `send_payment_success_notifications()` in `notification_service.py`. It loads student/school/payment context, normalizes/routes the guardian phone, sends Termii SMS plus configured WhatsApp provider, and logs statuses. Payment token enables a parent receipt link. A missing phone is logged as skipped/failed; demo SMS limits can suppress the send flow.
- **Manual debtor blast:** `POST /api/v1/sms/blast` is initiated from `school-dashboard/src/pages/Debtors.jsx`. The route validates the term and queues `trigger_fee_reminder_blast()` as a FastAPI background task. It directly gathers debtors and dispatches SMS plus WhatsApp (bounded concurrency), then writes `notification_logs`. The endpoint's module comments still describe the older n8n dispatch design; the current route code shown here queues the in-process notification service.
- **Automated overdue reminders:** `overdue_scheduler_loop()` in `notification_service.py` runs on weekdays at the configured local time (default 08:00 Africa/Lagos). It groups reminders by school, applies a weekly duplicate check and demo SMS limits, and sends urgency-specific SMS plus the `overdue_reminder` WhatsApp template.
- **Subscription reminders:** the subscription scheduler in `subscription_service.py` sends staged platform subscription reminders using platform Termii credentials; this is not one of the three Meta WhatsApp templates.
- **Other WhatsApp references:** referral sharing and PDF debtor contact sheets create user-opened WhatsApp links; they do not send provider API messages.

### Delivery status webhook and logs

- Meta webhook routes are in `backend/app/api/v1/endpoints/webhooks.py`, mounted as `GET/POST /api/v1/webhooks/whatsapp`.
- GET validates Meta's `hub.mode`, verify token, and returns the challenge. POST requires `WHATSAPP_CLOUD_APP_SECRET`, validates `X-Hub-Signature-256` as an HMAC-SHA256 signature over the raw body, then updates `notification_logs.whatsapp_status` using the message `wamid` stored as `provider_ref`.
- The webhook can update statuses such as `sent`, `delivered`, `read`, or `failed`. The Meta message ID is preferred as `provider_ref` when a Cloud send succeeds.
- `notification_logs` stores business notification type, recipient, overall/SMS/WhatsApp statuses, provider reference and provider name, message preview/body, and reminder metadata. Schema changes for this area include `migrations/009_notifications_and_workflow_errors.sql`, `013_notification_log_fix.sql`, `014_notification_logs_constraints.sql`, and `037_whatsapp_cloud_provider.sql`.

### WhatsApp configuration

Relevant backend settings (see `.env.template` and `backend/app/core/config.py`):

```dotenv
WHATSAPP_ENABLED=false
WHATSAPP_PROVIDER=termii            # termii | meta_cloud
TERMII_API_KEY=
TERMII_SENDER_ID=SchoolPay
WHATSAPP_CLOUD_ACCESS_TOKEN=
WHATSAPP_CLOUD_PHONE_NUMBER_ID=
WHATSAPP_CLOUD_BUSINESS_ACCOUNT_ID=
WHATSAPP_CLOUD_APP_SECRET=
WHATSAPP_CLOUD_WEBHOOK_VERIFY_TOKEN=
WHATSAPP_CLOUD_API_VERSION=v26.0
```

Configure the Meta webhook callback as `https://<API-host>/api/v1/webhooks/whatsapp`, subscribe to message status events, and set the verify token and app secret to the matching backend values. Keep provider secrets backend-only. Termii credentials may be per-school (`schools.termii_api_key` / `termii_sender_id`) with platform fallback; Meta Cloud credentials are currently global backend settings.

## API and UI map

All backend routes below are under `/api/v1` unless stated otherwise. Route definitions are the source of truth; this is a feature map, not a complete endpoint catalog.

| Feature | Main UI / implementation | API or backend path |
|---|---|---|
| School authentication and password flows | `school-dashboard/src/pages/{Login,ForgotPassword,ResetPassword,ChangePassword}.jsx` | `/auth/*` |
| Platform authentication | `super-admin/src/pages/Login.jsx` | `/platform/auth/*` |
| Students, enrollment, import, promotion | `school-dashboard/src/pages/Students.jsx`, `Promote.jsx` | `/students/*` |
| Sessions, terms, classes | `Setup.jsx`, `Invoices.jsx`, `FeeStructure.jsx` | `/academic/*` |
| Fee structures and invoices | `FeeStructure.jsx`, `Invoices.jsx` | `/fees/*` |
| Payments, transfer approvals, receipts | `Payments.jsx`, `Approvals.jsx` | `/payments/*`, `/uploads/*` |
| Parent payment | `school-dashboard/src/pages/PayPage.jsx` | `/pay/{token}/*`; payment public routes in `payments.py` |
| Debtors, SMS/WhatsApp blast, SMS balance | `Debtors.jsx`, `SmsBalanceWidget.jsx` | `/sms/blast`, `/sms/balance` |
| School profile/settings and logo | `Settings.jsx`, `Setup.jsx` | `/schools/*`, `/bank-account/*` |
| Daily collection and reports | `DailyCollection.jsx`, `Reports.jsx` | `/reports/daily`, `/reports/pdf/*` |
| Subscription view | `Subscriptions.jsx` | `/subscriptions/*` |
| Platform dashboard, schools, revenue, team, settings | `super-admin/src/pages/*` | `/platform/*` |
| n8n internal integration | `backend/app/api/v1/endpoints/internal.py` | `/internal/*`, guarded by shared internal key |
| Paystack callbacks/webhook | Backend payment endpoints | `/payments/webhook/paystack`, `/payments/callback` |
| Meta WhatsApp status webhook | `backend/app/api/v1/endpoints/webhooks.py` | `/webhooks/whatsapp` |

School dashboard routes are defined in `school-dashboard/src/App.jsx`; public routes include login recovery, `/pay/:token`, terms, and privacy. The super-admin routes are defined in `super-admin/src/App.jsx`.

The school-dashboard sidebar (`src/components/layout/AppLayout.jsx`, order driven by `src/lib/permissions.js`) is rendered as collapsible groups, most-used first and configuration last, with no page or route removed and no `can:` permission changed:
- `school_admin`: Daily (Dashboard, Students, Record Payment, Approvals), Fees (Invoices, Debtors, Daily Collection, Reports), Report Cards (Class Results, Report Remarks, Score Entry), Setup (Report Cards Setup, Grade Scale, Report Settings, Modules, Fee Structure, Academic Setup, Subscriptions, Promote Class, Manage Staff, Settings). The admin keeps Score Entry and, like any scorer, sees every active class_subject in `my-assignments`.
- `teacher`: Report Cards (Score Entry, Report Remarks, Class Results).
- `bursar` / `demo_viewer`: Daily (Dashboard, Students, Record Payment, Approvals), Fees (Invoices, Debtors, Daily Collection, Reports), then Modules.
- `accountant`: Daily (Dashboard), Fees (Invoices, Debtors, Daily Collection, Reports), then Modules.

The group containing the current route auto-expands on navigation, and the Report Cards group is always expanded for teachers; nothing else in the sidebar changes.

## Backend modules

- `backend/app/api/v1/endpoints/`: API route handlers by domain (auth, students, academic, fees, payments, pay page, uploads, reports, SMS, school settings, platform administration, internal integrations, and webhooks).
- `backend/app/services/`: domain operations including auth/student/invoice/subscription management, notification scheduling, demo-school lifecycle, referrals, activity logs, and school-mode behavior.
- `backend/app/utils/`: provider integrations and shared helpers including Termii, Meta WhatsApp Cloud, WhatsApp templates, phone normalization, receipts/PDFs, file uploads, idempotency, and datetime handling.
- `backend/app/schemas/`: Pydantic API request/response models.
- `backend/tests/`: backend tests for payment notifications, security tokens, and idempotency (plus shared fixtures).

## Data, security, and operational behavior

- Supabase schema is `schoolpay`; service-role credentials bypass row-level security and must stay in the backend.
- School routes should scope reads/writes to the authenticated `school_id`; platform operations intentionally use privileged access.
- Every new table must include an explicit `GRANT` to `service_role` in its migration or a later additive migration; do not rely on inherited/default privileges.
- Paystack webhooks validate signatures; payment initialization and webhook processing use the idempotency helper.
- Internal n8n endpoints use `INTERNAL_SECRET_KEY` and are distinct from the public Meta callback.
- App lifespan starts overdue-reminder, subscription, and demo-reset schedulers. Scheduler coordination uses a database lock RPC; scheduler-related settings are in `config.py`.
- `GET /health` is a database-free liveness check; `GET /health/db` checks database reachability with a bounded timeout. Production API docs are disabled by configuration.
- The login guard is process-local in-memory, so it is not a shared distributed rate limiter across workers.
- New views are created with WITH (security_invoker = true).
- New tables get ENABLE ROW LEVEL SECURITY in the same migration, even for backend-only tables.

## Local development and deployment references

- Backend: run from `backend/` with `uvicorn app.main:app --reload` (default API port 8000); configuration is read from the repository-root `.env` as defined in `config.py`.
- School dashboard: `cd school-dashboard && npm install && npm run dev` (Vite port 3000; proxies `/api` to `localhost:8000`).
- Super-admin dashboard: `cd super-admin && npm install && npm run dev` (Vite port 3001; proxies `/api` to `localhost:8000`). Production Compose maps the school UI to host port 3000, super-admin to 3002, backend to 8000, and Uptime Kuma to 3001.
- n8n has a separate setup/configuration under `n8n/`; don't assume it is part of the current production `docker-compose.yml` service list.
- Main references: `school-dashboard/SETUP_GUIDE.md`, `n8n/SETUP_GUIDE.md`, `migrations/db migration README.md`, `.env.template`, `docker-compose*.yml`, and `nginx/schoolpay.conf`.

## Staging

- `docs/STAGING.md` is the runbook for the isolated staging environment.
- `docker-compose.staging.yml` is an image-only `schoolpay-staging` project: backend on `127.0.0.1:8100`, school dashboard on `127.0.0.1:3100`, and super-admin on `127.0.0.1:3102`, with unique `schoolpay_staging_` containers/network and its own volume.
- Staging uses a separate Supabase project and `.env.staging`. Compose forces `ENVIRONMENT=staging` and `SCHEDULERS_ENABLED=false`; `NOTIFY_ALLOWLIST` is the non-production SMS/WhatsApp allowlist and is empty by default (send to nobody).
- The dispatch-only `.github/workflows/staging-images.yml` builds the selected `github.sha` and pushes backend, school-dashboard and super-admin images to GHCR with only `sha-<7-hex>` tags. Frontends use `https://staging-api.schoolpay.com.ng`; no production frontend secrets or `latest` tag are used.
- The VPS contains no application source and performs no builds. `docker-compose.staging.yml`, `scripts/deploy-staging.sh` (as `deploy-staging.sh`) and `scripts/seed_staging.py` (as `seed_staging.py`) are copied by hand to its staging folder next to `.env.staging`. Run the workflow, then deploy manually with `deploy-staging.sh sha-<7-hex>` or choose its optional deploy input.
- The deploy script pulls all three images and health-checks staging; the seeder runs inside the backend container with Compose-injected environment variables: `docker compose -f docker-compose.staging.yml --env-file .env.staging exec backend python /seed/seed_staging.py`. It refuses non-staging environments and URLs matching `PROD_SUPABASE_REF`.
- `scripts/reset-staging-db-notes` documents the staging-only reset procedure. `nginx/staging.conf` serves `staging-app`, `staging-pay`, `staging-admin` and `staging-api`; app/admin use `/etc/nginx/.htpasswd_staging`. Staging TLS uses a separate certificate issued with Certbot's webroot flow for the four staging names; never expand the production certificate. All staging responses are `noindex, nofollow`.

## Context maintenance

When changing a feature, update this file if architecture, configuration, routes, UI mapping, provider behavior, or deployment instructions change. Prefer current source over older session notes in comments and guides; flag mismatches when they affect how a developer should run or operate the code.

## Report card workflow

Migration `045_report_card_workflow.sql` adds school-scoped `report_cards`, append-only `report_card_snapshots`, and append-only `report_card_events`, plus the idempotent `report_settings.hold_until_fees_cleared` setting. Its rollback is `migrations/rollback/045_report_card_workflow_rollback.sql`; migrations are not applied by this change.

The workflow service is `backend/app/services/report_workflow_service.py`. Authenticated workflow routes are under `/api/v1/report-cards/workflow`: status, per-student action, and school-admin event history. The supported sequence is draft → submitted → reviewed → approved → released, with admin-only return/reopen paths; teachers may submit only for their assigned arm. Approved cards snapshot the template-ready report data. Submitted and later cards reject score and remark edits with HTTP 409 until returned to draft.

When report settings enable fee holds, release uses `invoice_service.outstanding_balance_for()` — the same invoices (`status IN ('unpaid','partial')`) and `total_amount - amount_paid` computation as the Debtors page, so partial payments hold and pending transfers (which never change `amount_paid`) do not count. A positive balance keeps the card Approved with a plain-sentence `hold_reason`; no invoice for the term still releases but records the notice "No invoice for this term, fee status unknown" on the card, in `next_action.notes`, in the release dialog and in bulk outcomes. Holds are not automatic and do not change results; `recheck_holds` releases once the balance clears. Settings are saved per school by `ReportSettings.jsx` via `PUT /report-cards/settings` and read per school on release. Public links and public PDFs only serve `status='released'` cards, so held cards remain unreachable. Regression tests: `backend/tests/test_fee_hold.py`. Public links are served without authentication at `/api/v1/public/report-card/{token}` and `/pdf`, expose only school/student/term/session/released-at summary data, render the stored snapshot, return generic 404s for invalid/revoked/unreleased links, and send `Cache-Control: no-store` and `X-Robots-Tag: noindex`. The school dashboard route is `/report/:token`.

The staging bulk-release crash was caused by `report_workflow_service.py` putting `fee_status_notice` in an `UPDATE` on `report_cards`; that column has never existed in migration 045, so PostgREST raised PGRST204 and the request became a 500 (with CORS hiding the body from the browser). Release now writes only real columns: the no-invoice notice is returned in the transition result and bulk outcome, recorded in `report_card_events.reason` and shown in `next_action.notes`. `bulk_transition` returns one outcome per student (`released`, `held` with reason, `released` with the notice, or `error` with a plain sentence) and isolates unexpected failures instead of aborting the batch; the bulk endpoint also converts an unexpected service failure into per-student errors rather than a 500. `ClassResults.jsx` normalises outcomes via `src/lib/reportOutcomes.js`, keeps the outcomes panel after the status reload, shows real names, and logs the API response to the console. `friendlyError` also accepts an error body's `message` field. Regression tests: `backend/tests/test_release_no_invoice.py`, `school-dashboard/tests/report-outcomes.test.mjs`.

Migration `042_school_modules.sql` now has the matching `migrations/rollback/042_school_modules_rollback.sql`, which drops only `school_modules` and its timestamp trigger. Migration `045` remains the workflow migration and has its own rollback.

Migration `046_report_cards_grants.sql` grants `service_role` schema usage and explicit read/write privileges on every table created by migrations 042–045. Its rollback is `migrations/rollback/046_report_cards_grants_rollback.sql`; migrations are not applied by this change.

The staging Class Results crash (`ReferenceError: handleKey is not defined`) came from the school-dashboard shared `Modal`: its scroll-lock cleanup called `removeEventListener('keydown', handleKey)` although `handleKey` was scoped to the Escape effect, so closing any modal threw. That stray call is removed. All six report-card routes are wrapped in `ReportCardErrorBoundary.jsx`, which logs the real error with `console.error` and shows a plain friendly message plus a Reload button. `ClassResults.jsx` now defaults missing `flow`, `counts`, `students`, `next_action.student_ids` and `skipped` arrays. Static guards are in `school-dashboard/tests/reportcard-error.test.mjs`.

Report-card table layout: report-card cards use `auto-fit minmax(min(100%,480px),1fr)` (two cards at 1366px, one at 1024px and on phones); the five-column Setup tables (Class ⇄ subjects, Subject teachers, Class teachers) span the full row. `.card` has `overflow:visible`; `.table-wrap` is only a last-resort horizontal-scroll fallback, and phone widths (`<=639px`) use fixed layout for ordinary report-card tables but retain contained horizontal scrolling for `report-card-table-wide` tables when their content cannot fit; row-action buttons wrap instead of clipping. Report-card tables use `overflow-wrap:normal; word-break:normal`, min-widths on columns, `nowrap` for codes/sessions/dates/scores/status, and one fixed 130px actions cell (`122px` inner `.row-actions`) with Edit/Deactivate buttons; Class Results expands actions into a full-width row instead of an absolutely positioned menu. The shared `Button` has `flexShrink:0`. Static layout guards are in `school-dashboard/tests/layout.test.mjs`. Visual checks used representative static harnesses built with the shipped CSS (not a full React-app render) at 1366x768, 1024x768 and 390x844. The latest Chromium run verified two columns at 1366, one at 1024/390, no page-level horizontal overflow, and an internal scroll fallback for wide tables at 390; that fallback avoids the header collisions found in an earlier phone screenshot. No browser or test dependencies were added.

Viewport layout: in both apps `#root` is a flex column with `min-height:100dvh` and `overflow-x:hidden`; the staging banner is a normal flow sibling above the shell, and `.app-shell`/`.platform-shell` is `flex:1 1 auto; min-height:0; height:auto` rather than a fixed `100vh`. The sidebar and main column form a flex row with `min-height:0`; only `.app-main-content`/`.platform-main-content` has `overflow-y:auto`, so no page clips at the bottom and there is no horizontal page scroll. `ReportCardsSetup.jsx` wraps table cells and uses an `auto-fit minmax(min(100%,320px),1fr)` card grid. The shared `Button` uses inline design-system styles (its Tailwind-like class names have no CSS definitions), so table-row Edit/Deactivate buttons are visible. Static layout source checks live in `school-dashboard/tests/layout.test.mjs` (run with `node --test tests/*.test.mjs`); real browser render tests were not run because no DOM testing library is installed.

Both apps use one shared `Modal` (`school-dashboard/src/components/ui/index.jsx`, `super-admin/src/components/ui/index.jsx`): a fixed viewport overlay, a flex-column panel capped at ~90vh/dvh, a non-scrolling header and optional `footer` (action buttons), and a body with `overflow-y:auto; min-height:0` so only the body scrolls. The page behind cannot scroll while open; Escape and overlay click dismiss non-destructive dialogs (`dismissible={false}` on destructive confirmations). Long-form modals (Students, FeeStructure, Setup, Invoices, Subscriptions, Users, Team, Schools) and the Class Results confirmation/reason dialogs put their buttons in the footer. The platform Modules panel sits inside the school-detail Modal.

User-facing errors are centralised: `school-dashboard/src/lib/friendlyError.js` and `super-admin/src/lib/friendlyError.js` (identical) map machine codes and HTTP statuses to plain sentences and never show a snake_case code or a function name (unknown errors show "Something went wrong. Please try again." and are logged to the console only). Report-card, module, workflow and other API-error toasts/banners in both apps use this helper. Backend rejections in `report_cards.py`, `report_workflow_service.py`, `report_academic_service.py`, `report_results_service.py` and `grade_scale_service.py` now carry a plain sentence after a machine-code prefix (e.g. `invalid_transition: This report card has already moved to another stage. Refresh the page.`), with status codes unchanged. Regression assertions live in `backend/tests/test_friendly_messages.py`.

Teacher scope is enforced on the backend: `GET /report-cards/my-arms?term_id=...` returns only the term-session class/arm combinations the caller may open — class-teacher and subject-teacher arms for a teacher, every armed class for `school_admin` — with a `scope` marker. `ReportRemarks.jsx` offers only class-teacher arms to teachers; `ClassResults.jsx` builds its class/arm pickers from the same endpoint. `get_remarks` now denies subject teachers (`class_teacher_only`), while `get_results` still gives subject-only teachers their own subjects with no overall positions. Direct requests to unassigned arms/subjects are denied by the existing `_teacher_scope`/`_check_score_access` guards. Regression tests: `backend/tests/test_teacher_scope.py`.

Flow wording and actions: the UI labels are In progress (draft), Submitted, Under review (reviewed), Approved, Released and Held for unpaid fees. Administrators now have only two primary buttons, "Approve class" and "Release approved cards"; the `approve_class` backend action turns each Submitted card into Approved in one step, writing both `review` and `approve` events and activity logs with the same actor and taking exactly one snapshot. "Return to draft" is labelled "Send back to teacher"; "Reopen" is "Undo approval"/"Undo release". Class Results includes a collapsible "How this works" panel and a four-stage flow strip with a plain sentence about the next step. Regression tests: `backend/tests/test_approve_class.py`.

Positions mode: `effective_show_position(school_id, class_id)` in `report_position_service.py` returns the class override from `report_class_settings` or falls back to the school-wide `report_settings.show_position` default. Migration `047_report_class_positions.sql` adds the RLS-protected, indexed class override table with explicit `service_role` grants; rollback is in `migrations/rollback/047_report_class_positions_rollback.sql`. The school-admin `GET/PUT /report-cards/settings/classes` endpoints list effective values and set/clear multiple overrides; `ReportSettings.jsx` exposes the default switch and class table. When positions are on for a class, Submit class requires every active student complete, Approve class waits until no student remains in progress, and Release waits until every student is approved; these checks also apply to individual transition requests. The workflow status response carries the selected class's `positions_on` and `blocked_message`, and Class Results explains the per-class mode; undoing an approved/released card warns that other students' positions used the old scores. When positions are off, students proceed independently, incomplete ones are skipped and listed, and `compute_arm_results()` clears all student/subject positions so snapshots store none. Regression tests: `backend/tests/test_class_positions.py`.

The school-dashboard `ClassResults.jsx` page drives the class-level workflow, and all stage rules are now server-driven. `GET /api/v1/report-cards/workflow/status` returns per-student `allowed_actions` (computed from role, status, class-teacher/scope, module write state and hold settings) plus class-level `counts`, `flow`, `current_stage`, `next_action` (exact affected `student_ids`, count, skipped list with reasons and a plain sentence) and `message`. The roster is merged with lazily-created cards so Draft students without a card still count; the admin never needs a class-teacher assignment. The UI renders buttons only from `next_action` and `allowed_actions`: admin primary buttons Review class / Approve class / Release approved cards, class teacher Submit class, everyone else a read-only flow strip. It keeps one confirmation dialog with affected/skipped counts, per-student outcomes after bulk actions, and exception actions (checkbox, Return to draft, Reopen, Copy link, Revoke link, Select students mode). Bulk transitions isolate per-student failures — one failure never rolls back the others. Regression tests: `backend/tests/test_workflow_status.py`.

The workflow regression suite is in `backend/tests/test_report_workflow.py`; it covers transition tables, roles, token properties, bulk failure isolation, migration invariants, locked states, and link-management authorization. Database trigger execution and true multi-statement transaction behavior require a live Postgres/Supabase environment and are represented by migration-level assertions in the local suite.

Verification (fresh run on branch `feat/modules-trial-mode`): full backend suite passes 261 tests (Step 0 baseline: 256); both `school-dashboard` and `super-admin` Vite production builds succeed, with the existing duplicate `maxHeight` key and chunk-size warnings. The school-dashboard static regression suite passes 18 tests. Chromium screenshots at 1366x768, 1024x768 and 390x844 used representative harnesses with the shipped CSS, not a full React-app render.

The mixed fee-release regression models all three students (no invoice, partial payment and fully paid) as an approved roster when positions are enabled, so the whole-arm release guard is exercised without a database connection: `backend/tests/test_release_no_invoice.py`. The fee-hold tests also provide a complete roster to satisfy that same guard without reaching the live database: `backend/tests/test_fee_hold.py`.


### Effective settings summary and fictional sample preview

`backend/app/services/report_preview_service.py` powers the school-admin `GET /api/v1/report-cards/settings/summary?class_id=...` and `GET /api/v1/report-cards/preview/sample?class_id=...&template_key=...` routes. It derives the school only from the authenticated JWT, scopes every configuration read to that school, and reads school identity, report settings, class position overrides, the default grade scale/bands, active assessment components, and the selected class's active subjects. The PDF generator never queries students, enrollments, scores or remarks: it synthesizes deterministic marks for the fictional “Sample Student”, uses the shared `build_card()`/`render_report_pdf()` path, places `SAMPLE - NOT A REAL REPORT CARD` visibly on the page, and applies the normal report-module watermark from the read guard. The endpoint shares the existing per-user 10-PDF-previews-per-minute limit. Regression coverage is in `backend/tests/test_report_preview.py` (saved values, school isolation, admin denial, PDF validity, real class subjects, fictional-only student data and trial watermark).

`ReportSettings.jsx` displays the effective summary beside the form, overlays unsaved form values without resetting them when the selected class changes, marks unsaved changes, recomputes class-default effective values live, and reloads the summary after default or class-override writes. The sample PDF uses saved settings plus the selected template; the page states this explicitly. `ClassResults.jsx` shows server-returned settings in effect, an admin-only link to settings, and the approved-card freeze note. Dashboard source regressions are in `school-dashboard/tests/layout.test.mjs`.
