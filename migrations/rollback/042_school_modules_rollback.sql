-- Rollback for 042_school_modules.sql. No other migration objects are touched.
BEGIN;
DROP TABLE IF EXISTS schoolpay.school_modules;
DROP FUNCTION IF EXISTS schoolpay.touch_school_modules_updated_at();
COMMIT;
