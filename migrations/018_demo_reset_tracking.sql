-- migrations/018_demo_reset_tracking.sql
-- Track demo school reset cadence

ALTER TABLE schoolpay.schools
    ADD COLUMN IF NOT EXISTS demo_last_reset_at TIMESTAMPTZ DEFAULT NULL;

CREATE INDEX IF NOT EXISTS idx_schools_demo_reset
    ON schoolpay.schools (mode, demo_last_reset_at)
    WHERE mode = 'demo';
