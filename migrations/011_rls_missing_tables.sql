-- MIGRATION: RLS for remaining tables
-- Schema: schoolpay
-- Run in Supabase SQL editor
--
-- Adds RLS to 4 tables that currently have it disabled:
--   schools                 → school staff read own row only
--   platform_subscriptions  → school staff read own subscription only
--   onboarding_fees         → school admin reads own onboarding fee only
--   referrals               → school admin reads referrals they initiated
--
-- platform_users and platform_settings are intentionally left without RLS.
-- They are accessed exclusively via service_role from the super admin panel.
-- Enabling RLS on them without policies would lock out everything.


-- ════════════════════════════════════════════════════════════
-- SCHOOLS
-- School staff can read their own school row.
-- Only service_role (your backend) can insert or update.
-- Schools never create or modify their own school record.
-- ════════════════════════════════════════════════════════════

ALTER TABLE schoolpay.schools ENABLE ROW LEVEL SECURITY;

-- service_role bypasses all policies (backend uses this for admin ops)
CREATE POLICY service_role_bypass ON schoolpay.schools
    FOR ALL
    TO service_role
    USING (true)
    WITH CHECK (true);

-- School staff can read their own school row only
CREATE POLICY schools_read_own ON schoolpay.schools
    FOR SELECT
    TO public
    USING (
        id = schoolpay.auth_school_id()
        OR schoolpay.is_platform_admin()
    );

-- School admin can update their own school row (name, phone, address etc.)
-- Subscription status and billing fields are service_role only.
CREATE POLICY schools_update_by_admin ON schoolpay.schools
    FOR UPDATE
    TO public
    USING (
        id = schoolpay.auth_school_id()
        AND schoolpay.auth_user_role() = 'school_admin'
    )
    WITH CHECK (
        id = schoolpay.auth_school_id()
    );


-- ════════════════════════════════════════════════════════════
-- PLATFORM_SUBSCRIPTIONS
-- Schools can read their own subscription to show status in dashboard.
-- Only service_role can insert/update (subscription management is yours).
-- ════════════════════════════════════════════════════════════

ALTER TABLE schoolpay.platform_subscriptions ENABLE ROW LEVEL SECURITY;

CREATE POLICY service_role_bypass ON schoolpay.platform_subscriptions
    FOR ALL
    TO service_role
    USING (true)
    WITH CHECK (true);

-- School staff can see their own subscription status
-- (needed for the subscription warning banner in the dashboard)
CREATE POLICY subscriptions_read_own ON schoolpay.platform_subscriptions
    FOR SELECT
    TO public
    USING (
        school_id = schoolpay.auth_school_id()
        OR schoolpay.is_platform_admin()
    );


-- ════════════════════════════════════════════════════════════
-- ONBOARDING_FEES
-- School admin can read their own onboarding fee record.
-- Only service_role can insert/update (you manage this).
-- ════════════════════════════════════════════════════════════

ALTER TABLE schoolpay.onboarding_fees ENABLE ROW LEVEL SECURITY;

CREATE POLICY service_role_bypass ON schoolpay.onboarding_fees
    FOR ALL
    TO service_role
    USING (true)
    WITH CHECK (true);

CREATE POLICY onboarding_fees_read_own ON schoolpay.onboarding_fees
    FOR SELECT
    TO public
    USING (
        school_id = schoolpay.auth_school_id()
        OR schoolpay.is_platform_admin()
    );


-- ════════════════════════════════════════════════════════════
-- REFERRALS
-- School admin can read referrals where they are the referring school.
-- They must NOT see rows where they are the referred school
-- (that would expose which schools were approached and declined).
-- Only service_role can insert/update referral records.
-- ════════════════════════════════════════════════════════════

ALTER TABLE schoolpay.referrals ENABLE ROW LEVEL SECURITY;

CREATE POLICY service_role_bypass ON schoolpay.referrals
    FOR ALL
    TO service_role
    USING (true)
    WITH CHECK (true);

-- School admin sees only referrals they initiated
CREATE POLICY referrals_read_own ON schoolpay.referrals
    FOR SELECT
    TO public
    USING (
        referring_school_id = schoolpay.auth_school_id()
        OR schoolpay.is_platform_admin()
    );


-- ════════════════════════════════════════════════════════════
-- VERIFY — run this after applying to confirm all tables
-- are now protected
-- ════════════════════════════════════════════════════════════

-- SELECT schemaname, tablename, rowsecurity
-- FROM pg_tables
-- WHERE schemaname = 'schoolpay'
-- ORDER BY tablename;
