-- ============================================================
-- 040_optional_online_payments.sql
--
-- Make Paystack online payments optional per school.
--
--   schools.online_payments_enabled
--     false (default for new schools) -> parents can only pay by
--                                        bank transfer / cash recorded
--                                        by the school.
--     true                           -> Paystack online checkout is
--                                        available for that school.
--
-- Existing schools are backfilled from their current effective state:
-- a school that already had a verified bank account (or a Paystack
-- subaccount) keeps online payments enabled. Everyone else starts
-- disabled. The backfill only runs when the column is first added,
-- so re-running this file never overrides a platform-admin toggle.
--
--   school_bank_accounts.verification_status
--     'verified'   -> Paystack /bank/resolve succeeded, or a platform
--                     admin explicitly marked it verified.
--     'unverified' -> details saved without Paystack verification.
--
-- This migration is additive only. It does not delete or rewrite any
-- existing bank account, school, payment, or demo seed data.
-- ============================================================

BEGIN;

SET search_path TO schoolpay, public;

DO $do$
DECLARE
    v_added boolean := false;
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM information_schema.columns
        WHERE table_schema = 'schoolpay'
          AND table_name = 'schools'
          AND column_name = 'online_payments_enabled'
    ) THEN
        ALTER TABLE schoolpay.schools
            ADD COLUMN online_payments_enabled boolean NOT NULL DEFAULT false;
        v_added := true;
    END IF;

    -- Only backfill the first time the column is added. Re-running the
    -- migration must not re-enable a school that an admin disabled.
    IF v_added THEN
        EXECUTE $backfill$
            UPDATE schoolpay.schools s
            SET online_payments_enabled = true
            WHERE EXISTS (
                SELECT 1
                FROM schoolpay.school_bank_accounts b
                WHERE b.school_id = s.id
                  AND (
                      b.is_verified IS TRUE
                      OR b.paystack_subaccount_code IS NOT NULL
                  )
            )
        $backfill$;
    END IF;
END
$do$;

COMMENT ON COLUMN schoolpay.schools.online_payments_enabled IS
    'When false, Paystack online checkout is disabled for this school. Bank transfer and cash still work.';

ALTER TABLE schoolpay.school_bank_accounts
    ADD COLUMN IF NOT EXISTS verification_status text;

UPDATE schoolpay.school_bank_accounts
SET verification_status = CASE
    WHEN is_verified IS TRUE THEN 'verified'
    ELSE 'unverified'
END
WHERE verification_status IS NULL
   OR (is_verified IS TRUE AND verification_status IS DISTINCT FROM 'verified');

ALTER TABLE schoolpay.school_bank_accounts
    ALTER COLUMN verification_status SET DEFAULT 'unverified';

UPDATE schoolpay.school_bank_accounts
SET verification_status = 'unverified'
WHERE verification_status IS NULL;

ALTER TABLE schoolpay.school_bank_accounts
    ALTER COLUMN verification_status SET NOT NULL;

DO $do$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM pg_constraint
        WHERE conname = 'school_bank_accounts_verification_status_check'
          AND conrelid = 'schoolpay.school_bank_accounts'::regclass
    ) THEN
        ALTER TABLE schoolpay.school_bank_accounts
            ADD CONSTRAINT school_bank_accounts_verification_status_check
            CHECK (verification_status IN ('unverified', 'verified'));
    END IF;
END
$do$;

COMMENT ON COLUMN schoolpay.school_bank_accounts.verification_status IS
    'verified only after Paystack /bank/resolve success or an explicit platform-admin action; otherwise unverified.';

COMMIT;
