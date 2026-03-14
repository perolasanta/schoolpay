# SchoolPay Context

## Overview
SchoolPay is a multi-tenant fee management and payment automation platform for Nigerian schools. The codebase includes a FastAPI backend, two React dashboards (school staff and platform admin), a public payment page for parents, and production infrastructure via Docker + NGINX with automation and monitoring add-ons.

## Architecture
- Backend: FastAPI app in `backend/` with Supabase as the database layer.
- Frontends: React (Vite) SPAs in `school-dashboard/` (school staff + parent pay page) and `super-admin/` (platform admin).
- Infrastructure: `docker-compose.yml` for backend, two frontends, n8n automation, and Uptime Kuma; reverse-proxied by `nginx/schoolpay.conf`.

## Core Product Capabilities
- School management: schools, users, roles, and platform admin workflows.
- Academic setup: terms, classes, fee structures, and invoice generation.
- Payments: cash, bank transfer, and Paystack online payments with receipts.
- Public pay page: tokenized parent payment page without login.
- Collections reporting: daily collection summaries and report PDFs.
- SMS notifications: debtor reminders and payment notifications.
- Subscriptions: platform billing and grace period logic.

## Backend (FastAPI)
- Entry point: `backend/app/main.py`.
- API prefix: `/api/v1`.
- Routers registered in `backend/app/api/v1/router.py`.
- Environment-driven config: `backend/app/core/config.py` (12-factor settings).

### Security and Auth
- Custom JWTs with school_id and role in `backend/app/core/security.py`.
- Role guards via `require_roles` and school-scoped queries.
- Brute-force protection on login endpoints in `backend/app/api/v1/router.py`.

### Database Access
- Supabase client usage in `backend/app/core/database.py`.
- `SchoolDB` wrapper forces school_id filters for school-level data.
- `supabase_admin` for platform-level/admin tasks and auth flows.

### Payments (Paystack + Bank Transfer)
- Paystack initialization and webhook handling in `backend/app/api/v1/endpoints/payments.py`.
- Webhook path: `/api/v1/payments/webhook/paystack` (HMAC verified).
- Bank transfer approvals and receipt generation tied into payments endpoints.
- Idempotency support for initialization and webhooks via `backend/app/utils/idempotency.py`.

### Messaging and Notifications
- Termii SMS integration via `backend/app/utils/sms.py` and services.
- Notification and subscription schedulers started at app lifespan in `backend/app/main.py`.

## Frontends

### School Dashboard + Parent Pay Page
- App: `school-dashboard/` (Vite + React).
- Routes are defined in `school-dashboard/src/App.jsx`.
- Public payment page lives at `/pay/:token` and uses tokenized access.
- Design system and setup guide in `school-dashboard/SETUP_GUIDE.md`.

### Super Admin Dashboard
- App: `super-admin/` (Vite + React).
- Role-aware navigation and routing in `super-admin/src/App.jsx`.
- Platform roles include `platform_admin` and `platform_support`.

## Infrastructure and Deployment

### Docker Compose
- Services: `backend`, `frontend` (school dashboard), `super-admin`, `n8n`, `uptime-kuma`.
- Local binding only (127.0.0.1); external traffic handled by NGINX.
- Config file: `docker-compose.yml`.

### NGINX Reverse Proxy
- Config: `nginx/schoolpay.conf`.
- Subdomains:
  - `app.schoolpay.com.ng` → school dashboard
  - `pay.schoolpay.com.ng` → parent pay page (same frontend)
  - `admin.schoolpay.com.ng` → super admin
  - `api.schoolpay.com.ng` → FastAPI API
  - `n8n.schoolpay.com.ng` → n8n automation
  - `status.schoolpay.com.ng` → Uptime Kuma

## Key Files and Folders
- `backend/`: FastAPI app, schemas, services, utils, and tests.
- `school-dashboard/`: school staff + public pay page SPA.
- `super-admin/`: platform admin SPA.
- `migrations/`: database migrations.
- `nginx/`: NGINX reverse proxy config.
- `scripts/`: VPS setup, cron, health checks, and monitoring helpers.
- `docker-compose.yml`: production runtime stack.
- `.env.template`: required environment variables.

## Environment Variables (Highlights)
- Supabase: `SUPABASE_URL`, `SUPABASE_ANON_KEY`, `SUPABASE_SERVICE_ROLE_KEY`.
- Paystack: `PAYSTACK_SECRET_KEY`, `PAYSTACK_PUBLIC_KEY`, `PAYSTACK_WEBHOOK_SECRET`.
- Termii: `TERMII_API_KEY`, `TERMII_SENDER_ID`.
- URLs: `FRONTEND_URL`, `PAYMENT_PAGE_URL`, `ALLOWED_ORIGINS`.
- n8n: `N8N_BASIC_AUTH_USER`, `N8N_BASIC_AUTH_PASSWORD`, `N8N_ENCRYPTION_KEY`.
- Scheduler: `OVERDUE_REMINDER_HOUR`, `OVERDUE_REMINDER_MINUTE`, `TIMEZONE`.

## Developer Workflow (Local)
- Backend runs on `http://localhost:8000`.
- School dashboard dev server runs on `http://localhost:3000`.
- Super admin dev server runs on `http://localhost:3002`.
- Use `school-dashboard/SETUP_GUIDE.md` for front-end setup steps.


## Folder Structure
tree -L 2 -I 'node_modules|venv|__pycache__|.git'~
.
├── 0
├── backend
│   ├── =3.1.2
│   ├── app
│   ├── Dockerfile
│   ├── fix_maybe_single.py
│   └── tests
├── CONTEXT.md
├── docker-compose.yml
├── migrations
│   ├── 005_school_bank_accounts.sql
│   ├── 005_storage.sql
│   ├── 006_platform_admin.sql
│   ├── 006_role_constraints.sql
│   ├── 007_platform_users_last_login.sql
│   ├── 008_arm_support.sql
│   ├── 009_notifications_and_workflow_errors.sql
│   ├── 010_platform_settings.sql
│   ├── 011_rls_missing_tables.sql
│   ├── 012_fix_rls_policies.sql
│   ├── baseline_current_state.sql
│   └── db migration README.md
├── n8n
│   ├── docker-compose.n8n.yml
│   ├── SETUP_GUIDE.md
│   ├── WORKFLOW_BUILD_MATRIX.md
│   └── workflows
├── nginx
│   └── schoolpay.conf
├── requirements.txt
├── school-dashboard
│   ├── dist
│   ├── Dockerfile
│   ├── index.html
│   ├── nginx-spa.conf
│   ├── package.json
│   ├── package-lock.json
│   ├── public
│   ├── SETUP_GUIDE.md
│   ├── src
│   └── vite.config.js
├── scripts
│   ├── check-schedulers.sh
│   ├── healthcheck.sh
│   ├── setup-cron.sh
│   ├── setup-uptime-kuma.sh
│   └── vps-setup.sh
├── snipps.py
├── super-admin
│   ├── Dockerfile
│   ├── index.html
│   ├── nginx-spa.conf
│   ├── package.json
│   ├── package-lock.json
│   ├── src
│   └── vite.config.js
├── test_bank_account.py
└── todo

15 directories, 44 files