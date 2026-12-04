-- Rollback for 044_report_cards_grades_settings.sql
-- Drops only the objects created by migration 044.

BEGIN;

DROP TRIGGER IF EXISTS student_remarks_touch_updated_at ON schoolpay.student_remarks;
DROP TRIGGER IF EXISTS report_settings_touch_updated_at ON schoolpay.report_settings;
DROP FUNCTION IF EXISTS schoolpay.touch_student_remarks_updated_at();
DROP FUNCTION IF EXISTS schoolpay.touch_report_settings_updated_at();

DROP TABLE IF EXISTS schoolpay.student_remarks;
DROP TABLE IF EXISTS schoolpay.report_settings;
DROP TABLE IF EXISTS schoolpay.grade_scale_bands;
DROP TABLE IF EXISTS schoolpay.grade_scales;

COMMIT;
