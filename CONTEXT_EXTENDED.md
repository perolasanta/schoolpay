# SchoolPay Context (Extended)

## Purpose of This File
This companion file expands on `CONTEXT.md` with:
- Onboarding-oriented setup flow
- Feature → UI → API mapping
- A lightweight build timeline

## Onboarding Quickstart

### Backend (FastAPI)
1. Confirm required env vars in `.env` (see `.env.template`).
2. Run the backend (local dev or Docker):
   - Local: `uvicorn app.main:app --reload` inside `backend/`
   - Docker: `docker compose up -d backend`
3. Health check: `GET http://localhost:8000/health`

### School Dashboard (React, Vite)
1. `cd school-dashboard`
2. `npm install`
3. `npm run dev` → `http://localhost:3000`

### Super Admin Dashboard (React, Vite)
1. `cd super-admin`
2. `npm install`
3. `npm run dev` → `http://localhost:3002`

### Reverse Proxy (Production)
- `nginx/schoolpay.conf` maps subdomains to docker services.
- All containers bind to `127.0.0.1`; NGINX terminates SSL and proxies.

## Feature Map (UI → API)

### Authentication
- UI:
  - School: `school-dashboard/src/pages/Login.jsx`
  - Platform: `super-admin/src/pages/Login.jsx`
- API:
  - `POST /api/v1/auth/login`
  - `POST /api/v1/auth/refresh`
  - `POST /api/v1/platform/auth/login`
  - `POST /api/v1/platform/auth/refresh`

### Students
- UI: `school-dashboard/src/pages/Students.jsx`
- API: `GET /api/v1/students`, `POST /api/v1/students`, `PATCH /api/v1/students/{id}`

### Academic (Terms + Classes)
- UI: `school-dashboard/src/pages/Invoices.jsx`, `school-dashboard/src/pages/FeeStructure.jsx`
- API: `GET /api/v1/academic/terms`, `GET /api/v1/academic/classes`

### Fees + Invoices
- UI: `school-dashboard/src/pages/Invoices.jsx`
- API:
  - `GET /api/v1/fees/invoices`
  - `POST /api/v1/fees/generate-invoices`
  - `GET /api/v1/fees/invoices/summary`

### Payments (Cash + Bank Transfer)
- UI:
  - `school-dashboard/src/pages/Payments.jsx`
  - `school-dashboard/src/pages/Approvals.jsx`
- API:
  - `POST /api/v1/payments/cash`
  - `POST /api/v1/payments/transfer`
  - `GET /api/v1/payments/transfer/pending`
  - `POST /api/v1/payments/transfer/approve`
  - `POST /api/v1/payments/void`

### Online Payments (Paystack)
- UI:
  - Public Pay Page: `school-dashboard/src/pages/PayPage.jsx`
- API:
  - `POST /api/v1/payments/initialize`
  - `POST /api/v1/payments/webhook/paystack`
  - `GET /api/v1/pay/{token}`
  - `POST /api/v1/pay/{token}/paystack`

### Bank Transfer Proof Upload
- UI:
  - Staff: `school-dashboard/src/pages/Payments.jsx`
  - Parent: `school-dashboard/src/pages/PayPage.jsx`
- API:
  - `POST /api/v1/uploads/payment-proof-staff/{id}`
  - `POST /api/v1/uploads/payment-proof/{id}`
  - `GET /api/v1/uploads/payment-proof/{id}/signed-url`

### Debtors + SMS Blast
- UI:
  - `school-dashboard/src/pages/Debtors.jsx`
- API:
  - `POST /api/v1/sms/blast`
  - `GET /api/v1/sms/balance`

### Reports
- UI:
  - `school-dashboard/src/pages/DailyCollection.jsx`
  - `school-dashboard/src/pages/Reports.jsx`
- API:
  - `GET /api/v1/reports/daily-collection`
  - `GET /api/v1/reports/pdf/*`

### Subscriptions (School View)
- UI: `school-dashboard/src/pages/Subscriptions.jsx`
- API: `GET /api/v1/subscriptions/*`

### Platform Admin (Super Admin)
- UI:
  - `super-admin/src/pages/Dashboard.jsx`
  - `super-admin/src/pages/Schools.jsx`
  - `super-admin/src/pages/Subscriptions.jsx`
  - `super-admin/src/pages/Revenue.jsx`
  - `super-admin/src/pages/Team.jsx`
- API:
  - `GET /api/v1/platform/dashboard`
  - `GET /api/v1/platform/schools`
  - `POST /api/v1/platform/schools/{id}/activate`
  - `POST /api/v1/platform/schools/{id}/suspend`
  - `GET /api/v1/platform/subscriptions`
  - `POST /api/v1/platform/subscriptions/{id}/mark-paid`
  - `GET /api/v1/platform/revenue`

## Build Timeline (High-Level)
- Session 3: Internal endpoints + platform operations scaffold
- Session 4: Public pay page + upload flows
- Session 5: SMS blast features + Termii integration
- Session 6: React school dashboard built and documented
- Session 8: Docker + NGINX production deployment setup

## Notes on SMS Balances
- Platform Termii key lives in `.env` and acts as a fallback for schools that do not yet have their own Termii credentials.
- Schools with configured `termii_api_key` use their own wallet balance; otherwise the platform wallet balance is shown.
