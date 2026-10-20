-- ============================================================
-- 007_platform_users_last_login.sql
-- Add missing last_login column for platform team listing
-- ============================================================

BEGIN;

ALTER TABLE schoolpay.platform_users
    ADD COLUMN IF NOT EXISTS last_login TIMESTAMPTZ;

COMMIT;
