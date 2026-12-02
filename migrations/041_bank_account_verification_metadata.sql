-- ============================================================
-- 041_bank_account_verification_metadata.sql
--
-- Track HOW a school's bank account was verified and which Paystack
-- key mode produced the verification.
--
--   verification_source
--     'paystack_resolve' -> Paystack /bank/resolve returned an account
--     'manual'           -> explicit platform-admin action
--     NULL               -> unverified / no verification yet
--
--   verification_key_mode
--     'test' | 'live'    -> derived from the key prefix used for resolve
--     NULL               -> no key-based verification
--
--   verification_reason
--     Human-readable reason an account was saved as unverified
--     (no key, timeout, rate limit, provider unreachable, ...).
--
-- Existing verified rows keep their current status and are backfilled
-- with source='paystack_resolve'. Re-running this file is safe: columns
-- and constraints are created only when missing, and the backfill only
-- fills rows whose source is still NULL.
-- ============================================================

BEGIN;

SET search_path TO schoolpay, public;

ALTER TABLE schoolpay.school_bank_accounts
    ADD COLUMN IF NOT EXISTS verification_source text;

ALTER TABLE schoolpay.school_bank_accounts
    ADD COLUMN IF NOT EXISTS verification_key_mode text;

ALTER TABLE schoolpay.school_bank_accounts
    ADD COLUMN IF NOT EXISTS verification_reason text;

DO $do$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM pg_constraint
        WHERE conname = 'school_bank_accounts_verification_source_check'
          AND conrelid = 'schoolpay.school_bank_accounts'::regclass
    ) THEN
        ALTER TABLE schoolpay.school_bank_accounts
            ADD CONSTRAINT school_bank_accounts_verification_source_check
            CHECK (
                verification_source IS NULL
                OR verification_source IN ('paystack_resolve', 'manual')
            );
    END IF;

    IF NOT EXISTS (
        SELECT 1
        FROM pg_constraint
        WHERE conname = 'school_bank_accounts_verification_key_mode_check'
          AND conrelid = 'schoolpay.school_bank_accounts'::regclass
    ) THEN
        ALTER TABLE schoolpay.school_bank_accounts
            ADD CONSTRAINT school_bank_accounts_verification_key_mode_check
            CHECK (
                verification_key_mode IS NULL
                OR verification_key_mode IN ('test', 'live')
            );
    END IF;
END
$do$;

-- Existing rows keep their current verification_status. Only the new
-- source column is backfilled, and only when it is still empty.
DO $do$
BEGIN
    IF EXISTS (
        SELECT 1
        FROM information_schema.columns
        WHERE table_schema = 'schoolpay'
          AND table_name = 'school_bank_accounts'
          AND column_name = 'verification_status'
    ) THEN
        UPDATE schoolpay.school_bank_accounts
        SET verification_source = 'paystack_resolve'
        WHERE verification_status = 'verified'
          AND verification_source IS NULL;
    END IF;
END
$do$;

COMMENT ON COLUMN schoolpay.school_bank_accounts.verification_source IS
    'paystack_resolve after a real /bank/resolve success, manual after an explicit platform-admin action, otherwise NULL.';

COMMENT ON COLUMN schoolpay.school_bank_accounts.verification_key_mode IS
    'Paystack key mode used for verification: test or live. NULL when not verified by a key.';

COMMENT ON COLUMN schoolpay.school_bank_accounts.verification_reason IS
    'Visible reason the account was saved unverified (no key, timeout, rate limit, provider unreachable).';

COMMIT;