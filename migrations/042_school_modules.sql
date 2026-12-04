-- ============================================================
-- 042_school_modules.sql
--
-- Generic per-school module gating.
--
-- One row per (school, module_key). A school starts a module in
-- trial mode; output stays watermarked and read-only once the
-- trial lapses until a platform admin activates the module after
-- payment. Suspending a module is reversible.
--
-- This migration only adds the gating infrastructure. It does
-- NOT add any report-card domain tables (subjects/scores/etc).
--
-- Adding a future module (e.g. lesson_notes) is a code change to
-- the ALLOWED_MODULE_KEYS list only: both keys are already
-- permitted by the database constraint below.
-- ============================================================

BEGIN;

CREATE TABLE IF NOT EXISTS schoolpay.school_modules (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    school_id uuid NOT NULL REFERENCES schoolpay.schools(id) ON DELETE CASCADE,
    module_key text NOT NULL,
    status text NOT NULL DEFAULT 'trial'
        CHECK (status IN ('trial', 'active', 'suspended')),
    trial_started_at timestamptz,
    trial_ends_at timestamptz,
    activated_at timestamptz,
    activated_by uuid REFERENCES schoolpay.platform_users(id) ON DELETE SET NULL,
    payment_reference text,
    amount_paid numeric(12, 2),
    note text,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT school_modules_module_key_check
        CHECK (module_key IN ('report_cards', 'lesson_notes')),
    CONSTRAINT school_modules_school_key_unique UNIQUE (school_id, module_key)
);

CREATE INDEX IF NOT EXISTS idx_school_modules_school_id
    ON schoolpay.school_modules (school_id);

COMMENT ON TABLE schoolpay.school_modules IS
    'Per-school module access state. No row means the module is locked for that school.';
COMMENT ON COLUMN schoolpay.school_modules.status IS
    'trial = writable but watermarked; active = full access; suspended = read-only and watermarked.';
COMMENT ON COLUMN schoolpay.school_modules.activated_by IS
    'platform_users.id of the admin who unlocked the module; NULL when set by the system.';

-- Keep updated_at honest on every write (including service-role writes).
CREATE OR REPLACE FUNCTION schoolpay.touch_school_modules_updated_at()
RETURNS trigger
LANGUAGE plpgsql
AS $fn$
BEGIN
    NEW.updated_at := now();
    RETURN NEW;
END
$fn$;

DROP TRIGGER IF EXISTS school_modules_touch_updated_at ON schoolpay.school_modules;
CREATE TRIGGER school_modules_touch_updated_at
    BEFORE UPDATE ON schoolpay.school_modules
    FOR EACH ROW EXECUTE FUNCTION schoolpay.touch_school_modules_updated_at();

-- ────────────────────────────────────────────────────────────
-- RLS. Pattern from 011/012: service_role bypass, school staff
-- read only their own school's rows, no school-side writes
-- (trial/activation/suspension all go through the backend).
-- ────────────────────────────────────────────────────────────

ALTER TABLE schoolpay.school_modules ENABLE ROW LEVEL SECURITY;
ALTER TABLE schoolpay.school_modules FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS service_role_bypass ON schoolpay.school_modules;
CREATE POLICY service_role_bypass ON schoolpay.school_modules
    FOR ALL
    TO service_role
    USING (true)
    WITH CHECK (true);

DROP POLICY IF EXISTS school_modules_read_own ON schoolpay.school_modules;
CREATE POLICY school_modules_read_own ON schoolpay.school_modules
    FOR SELECT
    TO public
    USING (
        school_id = schoolpay.auth_school_id()
        OR schoolpay.is_platform_admin()
    );

COMMIT;
