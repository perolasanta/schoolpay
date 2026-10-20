-- ============================================================
-- Migration 005 — School Bank Accounts
-- ============================================================

SET search_path TO schoolpay;

-- Ensure the trigger function exists (defined in migration 001,
-- but redeclared here as CREATE OR REPLACE so this file is safe
-- to run standalone or in a fresh schema).
CREATE OR REPLACE FUNCTION update_updated_at_column()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TABLE IF NOT EXISTS school_bank_accounts (
    id                       UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    school_id                UUID NOT NULL REFERENCES schools(id) ON DELETE CASCADE,

    -- Nigerian bank details
    bank_name                TEXT NOT NULL,
    bank_code                TEXT NOT NULL,        -- 3-digit CBN bank code e.g. "058" for GTBank
    account_number           TEXT NOT NULL,        -- 10-digit NUBAN
    account_name             TEXT NOT NULL,        -- returned by Paystack /bank/resolve

    -- Paystack subaccount (populated after subaccount creation)
    paystack_subaccount_code TEXT,                 -- e.g. "ACCT_xxxxxxxxxx"
    paystack_subaccount_id   BIGINT,               -- numeric ID from Paystack response

    -- Status
    is_verified              BOOLEAN NOT NULL DEFAULT FALSE,

    created_at               TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at               TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT uq_school_bank_account UNIQUE (school_id)
);

CREATE INDEX IF NOT EXISTS idx_school_bank_accounts_school_id
    ON school_bank_accounts (school_id);

CREATE OR REPLACE TRIGGER trg_school_bank_accounts_updated_at
    BEFORE UPDATE ON school_bank_accounts
    FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();

-- ── RLS Policies ─────────────────────────────────────────────
ALTER TABLE school_bank_accounts ENABLE ROW LEVEL SECURITY;

CREATE POLICY "school_staff_read_own_bank_account"
    ON school_bank_accounts FOR SELECT
    USING (
        school_id IN (
            SELECT school_id FROM users
            WHERE auth_id = auth.uid()
        )
    );

CREATE POLICY "school_admin_manage_bank_account"
    ON school_bank_accounts FOR ALL
    USING (
        school_id IN (
            SELECT school_id FROM users
            WHERE auth_id = auth.uid()
            AND role = 'school_admin'
        )
    );
