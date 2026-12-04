-- ============================================================
-- 041_bank_account_verification_metadata.sql
--
-- Track HOW a school's bank account was verified and which Paystack
-- key mode produced the verification.
--
--   verification_source
--     'paystack_resolve' -> Paystack /bank/resolve returned an account
--     'manual'           -> explicit platform-admin action
--     NULL               -> legacy, unverified, or unknown source
--
--   verification_key_mode
--     'test' | 'live'    -> derived from the key prefix used for resolve
--     NULL               -> no known key-based verification
--
--   verification_reason
--     Human-readable reason an account was saved as unverified.
--
-- These columns remain nullable so this migration can be applied before
-- deploying code that reads or writes them. Existing verification records
-- are intentionally not backfilled: the legacy schema cannot distinguish
-- Paystack verification from platform-admin manual verification.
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

COMMENT ON COLUMN schoolpay.school_bank_accounts.verification_source IS
    'paystack_resolve after a real /bank/resolve success, manual after an explicit platform-admin action; NULL for legacy/unknown or unverified rows.';

COMMENT ON COLUMN schoolpay.school_bank_accounts.verification_key_mode IS
    'Paystack key mode used for verification: test or live. NULL when unknown or not verified by a key.';

COMMENT ON COLUMN schoolpay.school_bank_accounts.verification_reason IS
    'Visible reason the account was saved unverified (no key, timeout, rate limit, provider unreachable).';

COMMIT;
