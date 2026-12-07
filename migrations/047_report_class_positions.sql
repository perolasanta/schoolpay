-- 047_report_class_positions.sql
-- Per-class positions overrides for report cards. Additive and idempotent.
-- The school-wide report_settings.show_position value remains the default.
BEGIN;

CREATE TABLE IF NOT EXISTS schoolpay.report_class_settings (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    school_id uuid NOT NULL REFERENCES schoolpay.schools(id) ON DELETE CASCADE,
    class_id uuid NOT NULL REFERENCES schoolpay.classes(id) ON DELETE CASCADE,
    show_position boolean NOT NULL,
    updated_by uuid,
    updated_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (school_id, class_id)
);

CREATE INDEX IF NOT EXISTS idx_report_class_settings_school_class
    ON schoolpay.report_class_settings(school_id, class_id);
CREATE INDEX IF NOT EXISTS idx_report_class_settings_school
    ON schoolpay.report_class_settings(school_id);

ALTER TABLE schoolpay.report_class_settings ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS service_role_bypass ON schoolpay.report_class_settings;
CREATE POLICY service_role_bypass ON schoolpay.report_class_settings
    FOR ALL TO service_role USING (true) WITH CHECK (true);

DROP POLICY IF EXISTS report_class_settings_read_own ON schoolpay.report_class_settings;
CREATE POLICY report_class_settings_read_own ON schoolpay.report_class_settings
    FOR SELECT TO public USING (
        school_id = schoolpay.auth_school_id() OR schoolpay.is_platform_admin()
    );

GRANT USAGE ON SCHEMA schoolpay TO service_role;
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE schoolpay.report_class_settings TO service_role;

COMMENT ON TABLE schoolpay.report_class_settings IS
    'Per-class show_position overrides; absent row means use report_settings.show_position.';

COMMIT;
