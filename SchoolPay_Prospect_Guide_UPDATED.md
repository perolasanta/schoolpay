SchoolPay Prospect Guide — Updated (Generated from codebase)

Summary
- This document updates role names and access levels to match the current codebase.

School Roles and Access Levels

Overview
The following school-level roles are supported by SchoolPay. These values are enforced server-side (see backend `VALID_SCHOOL_ROLES`) and are the canonical source of truth for UI and API behavior.

Valid school roles: `school_admin`, `bursar`, `teacher`, `accountant`, `demo_viewer`

- school_admin (Administrator): Full access to the school's SchoolPay instance.
  - Manage staff (`users`), invite and deactivate staff
  - Manage fee structures and academic setup
  - Generate invoices and reports
  - View and export revenue and activity logs
  - Record payments (cash/transfer) and perform destructive actions (voids)
  - Approve transfers
  - Access all navigation areas including `settings`, `users`, `fee-structure`, `reports`

- bursar (Bursar): Operational finance role focused on payments.
  - View financial dashboards and student lists
  - Record cash and bank transfer payments
  - Approve transfers
  - Send SMS blasts
  - Cannot manage staff, fee structures, or subscription settings

- accountant (Accountant): Read-only financial reporting role.
  - View invoicing, debtors, daily collections, and reports
  - Cannot record/approve payments or modify system settings

- teacher (Teacher): View-only academic role.
  - Access student lists and limited student details
  - No financial data visible (invoices, payments, revenue)
  - Teachers typically land on `/students` rather than `/dashboard`

- demo_viewer (Demo Viewer): Demo/testing role.
  - Mirrors bursar navigation and most bursar view permissions
  - Intended for demo/training environments with restricted destructive actions

Platform Roles

The platform (super-admin) roles are separate from school roles and are used in the platform admin interface.

- platform_admin (Platform Admin): Full platform access.
  - Activate/suspend schools, manage subscriptions, view platform-wide revenue
  - Manage platform team and impersonate schools for troubleshooting

- platform_support (Support Staff): Support-only platform role.
  - View schools and help with issues
  - Cannot take financial or subscription management actions

Server-side Enforcement Notes
- Role checks are enforced in `app/core/security.py` and endpoint-level dependencies such as `require_roles()` and `require_platform_admin()`.
- The users API validates roles against `VALID_SCHOOL_ROLES` in `app/api/v1/endpoints/users.py`.
- UI permission helpers (single source of truth) are implemented in `school-dashboard/src/lib/permissions.js` and `super-admin/src/lib/permissions.js`.

Subscription & Access
- Financial endpoints additionally require an active subscription. The `require_active_subscription` dependency blocks access when a school's `subscription_status` is `suspended` or `cancelled`.
- Schools in `trial` or `active` statuses are allowed; a grace period may be applied based on `trial_ends_at` or configured dates.

User Management
- Only `school_admin` may create, update, or delete staff accounts (`/users` endpoints). Teachers may list users to see who else is in the system but cannot modify them.
- The system prevents an admin from deactivating or deleting their own account.

Developer Notes / References
- Canonical role list: [backend/app/api/v1/endpoints/users.py](backend/app/api/v1/endpoints/users.py#L1-L10)
- Role enforcement and token payload: [backend/app/core/security.py](backend/app/core/security.py#L1-L80)
- UI permissions mapping: [school-dashboard/src/lib/permissions.js](school-dashboard/src/lib/permissions.js#L1-L40)
- Platform permissions: [school-dashboard/src/lib/permissions.js](school-dashboard/src/lib/permissions.js#L60-L120)

Other Relevant Updates
- Login and JWT creation include `role`, `school_id`, and `is_platform_admin` flags. See `app/services/auth_service.py` for exact payload.
- Password recovery, forced password-change flags, and last-login updates are handled by the auth service.

Next Steps
- If you want the official ODT updated in-place, I can:
  - Convert this Markdown to ODT and replace the provided `SchoolPay_Prospect_Guide.odt`, or
  - Extract and patch the ODT `content.xml` to update the roles section directly.

If you'd like, I can proceed and create an updated ODT file now.
