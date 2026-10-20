-- migrations/019_add_demo_viewer_role.sql
-- Extend school role constraints to include demo_viewer

BEGIN;

ALTER TABLE schoolpay.users
    DROP CONSTRAINT IF EXISTS users_role_check;

ALTER TABLE schoolpay.users
    ADD CONSTRAINT users_role_check
    CHECK (role IN ('school_admin', 'bursar', 'teacher', 'accountant', 'demo_viewer'));

COMMIT;
