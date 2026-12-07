-- Rollback for 047_report_class_positions.sql
-- Drops only the per-class positions override table and its policies/indexes.
BEGIN;

DROP TABLE IF EXISTS schoolpay.report_class_settings;

COMMIT;
