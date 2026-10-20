-- ============================================================
-- 006_role_constraints.sql
-- Long-term role model hardening (no runtime fallbacks).
--
-- This migration:
-- 1) Normalizes legacy role values in schoolpay.users and schoolpay.platform_users
-- 2) Rebuilds strict CHECK constraints for canonical roles
-- 3) Ensures platform_users has auth_id/created_by columns expected by backend
-- ============================================================

BEGIN;

-- ─────────────────────────────────────────────────────────────
-- schoolpay.users: normalize to canonical school roles
-- canonical: school_admin | bursar | teacher | accountant
-- ─────────────────────────────────────────────────────────────
ALTER TABLE schoolpay.users
    DROP CONSTRAINT IF EXISTS users_role_check;

UPDATE schoolpay.users SET role = 'school_admin' WHERE role IN ('admin');
UPDATE schoolpay.users SET role = 'teacher'      WHERE role IN ('staff');

-- Drop legacy/unknown rows to least-privilege supported role only if needed.
-- (You can replace this with manual cleanup if preferred.)
UPDATE schoolpay.users
SET role = 'teacher'
WHERE role NOT IN ('school_admin', 'bursar', 'teacher', 'accountant');

ALTER TABLE schoolpay.users
    ADD CONSTRAINT users_role_check
    CHECK (role IN ('school_admin', 'bursar', 'teacher', 'accountant'));


-- ─────────────────────────────────────────────────────────────
-- schoolpay.platform_users: enforce canonical platform roles
-- canonical: platform_admin | platform_support
-- ─────────────────────────────────────────────────────────────
ALTER TABLE schoolpay.platform_users
    DROP CONSTRAINT IF EXISTS platform_users_role_check;

UPDATE schoolpay.platform_users SET role = 'platform_admin'
WHERE role IN ('admin', 'super_admin', 'owner', 'platform_owner');

UPDATE schoolpay.platform_users SET role = 'platform_support'
WHERE role IN ('support', 'support_staff');

UPDATE schoolpay.platform_users
SET role = 'platform_support'
WHERE role NOT IN ('platform_admin', 'platform_support');

ALTER TABLE schoolpay.platform_users
    ADD CONSTRAINT platform_users_role_check
    CHECK (role IN ('platform_admin', 'platform_support'));

-- Backend expects these columns for linking auth accounts and auditing creators.
ALTER TABLE schoolpay.platform_users
    ADD COLUMN IF NOT EXISTS auth_id UUID,
    ADD COLUMN IF NOT EXISTS created_by UUID;

-- Keep auth link unique when present.
CREATE UNIQUE INDEX IF NOT EXISTS platform_users_auth_id_unique
    ON schoolpay.platform_users(auth_id)
    WHERE auth_id IS NOT NULL;

COMMIT;
