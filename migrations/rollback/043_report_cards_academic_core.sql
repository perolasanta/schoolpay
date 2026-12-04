-- ============================================================
-- Rollback for 043_report_cards_academic_core.sql
-- Run in Supabase SQL editor only when rolling back this feature.
-- Drops only the objects created by migration 043.
-- ============================================================

BEGIN;

DROP TRIGGER IF EXISTS scores_validate_report_card_score ON schoolpay.scores;
DROP TRIGGER IF EXISTS scores_touch_updated_at ON schoolpay.scores;
DROP FUNCTION IF EXISTS schoolpay.validate_report_card_score();
DROP FUNCTION IF EXISTS schoolpay.touch_scores_updated_at();

DROP TABLE IF EXISTS schoolpay.scores;
DROP TABLE IF EXISTS schoolpay.assessment_components;
DROP TABLE IF EXISTS schoolpay.class_teacher_assignments;
DROP TABLE IF EXISTS schoolpay.subject_teacher_assignments;
DROP TABLE IF EXISTS schoolpay.class_subjects;
DROP TABLE IF EXISTS schoolpay.subjects;

COMMIT;
