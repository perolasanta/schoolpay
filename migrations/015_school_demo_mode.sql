-- migrations/015_school_demo_mode.sql

ALTER TABLE schoolpay.schools
    ADD COLUMN IF NOT EXISTS mode TEXT NOT NULL DEFAULT 'live'
    CHECK (mode IN ('live', 'demo'));

ALTER TABLE schoolpay.schools
    ADD COLUMN IF NOT EXISTS demo_expires_at TIMESTAMPTZ DEFAULT NULL;

-- Index for scheduler that auto-expires demos
CREATE INDEX IF NOT EXISTS idx_schools_mode_expires
    ON schoolpay.schools (mode, demo_expires_at)
    WHERE mode = 'demo';

-- Mark your existing seed/test school as demo immediately
-- UPDATE schoolpay.schools SET mode = 'demo' WHERE name = 'Demo School';