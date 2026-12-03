-- Rollback for 041_bank_account_verification_metadata.sql.
-- Removes only the constraints and metadata columns introduced by migration 041.

BEGIN;

ALTER TABLE schoolpay.school_bank_accounts
    DROP CONSTRAINT IF EXISTS school_bank_accounts_verification_source_check;

ALTER TABLE schoolpay.school_bank_accounts
    DROP CONSTRAINT IF EXISTS school_bank_accounts_verification_key_mode_check;

ALTER TABLE schoolpay.school_bank_accounts
    DROP COLUMN IF EXISTS verification_source,
    DROP COLUMN IF EXISTS verification_key_mode,
    DROP COLUMN IF EXISTS verification_reason;

COMMIT;
