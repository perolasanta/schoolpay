-- MIGRATION 012: Fix existing RLS policy issues
-- Schema: schoolpay
-- Run in Supabase SQL editor AFTER 011_rls_missing_tables.sql
--
-- Fixes three categories of issues in existing policies:
--
--   1. school_bank_accounts + school_config
--      Replace slow subquery pattern with auth_school_id() helper.
--      No behaviour change — just faster and consistent.
--
--   2. payments INSERT policy
--      Add WITH CHECK to prevent cross-school payment insertion.
--
--   3. activity_logs INSERT policy
--      Add WITH CHECK to prevent cross-school log insertion.
--
-- None of these changes affect legitimate app behaviour.
-- They close gaps that malicious authenticated users could exploit.


-- ════════════════════════════════════════════════════════════
-- 1. SCHOOL_BANK_ACCOUNTS
-- Replace subquery pattern with auth_school_id() helper.
-- ════════════════════════════════════════════════════════════

-- Drop and recreate — Supabase doesn't support ALTER POLICY well
DROP POLICY IF EXISTS school_admin_manage_bank_account ON schoolpay.school_bank_accounts;
DROP POLICY IF EXISTS school_staff_read_own_bank_account ON schoolpay.school_bank_accounts;

-- School admin: full management of their own bank account rows
CREATE POLICY school_admin_manage_bank_account ON schoolpay.school_bank_accounts
    FOR ALL
    TO public
    USING (
        school_id = schoolpay.auth_school_id()
        AND schoolpay.auth_user_role() = 'school_admin'
    )
    WITH CHECK (
        school_id = schoolpay.auth_school_id()
        AND schoolpay.auth_user_role() = 'school_admin'
    );

-- All school staff: read their school's bank account (bursars need to see it)
CREATE POLICY school_staff_read_bank_account ON schoolpay.school_bank_accounts
    FOR SELECT
    TO public
    USING (
        school_id = schoolpay.auth_school_id()
        OR schoolpay.is_platform_admin()
    );


-- ════════════════════════════════════════════════════════════
-- 2. SCHOOL_CONFIG
-- Replace subquery pattern with auth_school_id() helper.
-- ════════════════════════════════════════════════════════════

DROP POLICY IF EXISTS "School admin can update their config" ON schoolpay.school_config;
DROP POLICY IF EXISTS "School staff can read their config"   ON schoolpay.school_config;

CREATE POLICY school_admin_manage_config ON schoolpay.school_config
    FOR ALL
    TO public
    USING (
        school_id = schoolpay.auth_school_id()
        AND schoolpay.auth_user_role() = 'school_admin'
    )
    WITH CHECK (
        school_id = schoolpay.auth_school_id()
        AND schoolpay.auth_user_role() = 'school_admin'
    );

CREATE POLICY school_staff_read_config ON schoolpay.school_config
    FOR SELECT
    TO public
    USING (
        school_id = schoolpay.auth_school_id()
        OR schoolpay.is_platform_admin()
    );


-- ════════════════════════════════════════════════════════════
-- 3. PAYMENTS — tighten INSERT policy
-- Add WITH CHECK so a bursar cannot insert a payment
-- against another school's invoice.
-- ════════════════════════════════════════════════════════════

DROP POLICY IF EXISTS payments_write_by_admin_bursar ON schoolpay.payments;

CREATE POLICY payments_write_by_admin_bursar ON schoolpay.payments
    FOR INSERT
    TO public
    WITH CHECK (
        school_id = schoolpay.auth_school_id()
        AND schoolpay.auth_user_role() IN ('school_admin', 'bursar')
    );


-- ════════════════════════════════════════════════════════════
-- 4. ACTIVITY_LOGS — tighten INSERT policy
-- Add WITH CHECK so only the school's own logs can be inserted
-- via authenticated sessions.
-- service_role (backend) bypasses this via the existing bypass policy.
-- ════════════════════════════════════════════════════════════

DROP POLICY IF EXISTS activity_logs_insert ON schoolpay.activity_logs;

CREATE POLICY activity_logs_insert ON schoolpay.activity_logs
    FOR INSERT
    TO public
    WITH CHECK (
        school_id = schoolpay.auth_school_id()
    );


-- ════════════════════════════════════════════════════════════
-- VERIFY
-- Run this after applying to confirm policies look correct.
-- ════════════════════════════════════════════════════════════

-- SELECT tablename, policyname, cmd, qual, with_check
-- FROM pg_policies
-- WHERE schemaname = 'schoolpay'
-- AND tablename IN (
--     'school_bank_accounts', 'school_config',
--     'payments', 'activity_logs'
-- )
-- ORDER BY tablename, policyname;
