-- Rollback for 045_report_card_workflow.sql
BEGIN;
DROP TABLE IF EXISTS schoolpay.report_card_events;
DROP TABLE IF EXISTS schoolpay.report_card_snapshots;
DROP TABLE IF EXISTS schoolpay.report_cards;
ALTER TABLE schoolpay.report_settings DROP COLUMN IF EXISTS hold_until_fees_cleared;
DROP FUNCTION IF EXISTS schoolpay.reject_report_card_append_only();
COMMIT;
