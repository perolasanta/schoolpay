-- ============================================================
-- Seed a demo bank account for the SchoolPay demo school.
--
-- The parent pay page has no "Bank transfer" details to show
-- because school_bank_accounts has no row for the demo tenant
-- (UNIQUE(school_id) means it's simply missing, not empty).
--
-- This inserts directly rather than going through
-- POST /schools/bank-account, because that endpoint calls live
-- Paystack /bank/resolve + creates a real Paystack subaccount —
-- not appropriate for a fake demo account. is_verified is set
-- to true manually here, and paystack_subaccount_code/_id are
-- left NULL (fine — they're only needed for Paystack split
-- payments on Flow 1 online checkout, not for the manual bank
-- transfer details shown on the pay page for Flow 2).
--
-- Safe to re-run: ON CONFLICT (school_id) keeps it idempotent,
-- matching the pattern used in your demo reseed script.
-- ============================================================

SET search_path TO schoolpay;

INSERT INTO school_bank_accounts (
    school_id,
    bank_name,
    bank_code,
    account_number,
    account_name,
    paystack_subaccount_code,
    paystack_subaccount_id,
    is_verified
)
SELECT
    id,
    'Guaranty Trust Bank',
    '058',
    '0123456789',
    'SchoolPay Demo School',
    NULL,
    NULL,
    true
FROM schools
WHERE mode = 'demo'
ON CONFLICT (school_id) DO UPDATE SET
    bank_name      = EXCLUDED.bank_name,
    bank_code      = EXCLUDED.bank_code,
    account_number = EXCLUDED.account_number,
    account_name   = EXCLUDED.account_name,
    is_verified    = EXCLUDED.is_verified,
    updated_at     = NOW();
