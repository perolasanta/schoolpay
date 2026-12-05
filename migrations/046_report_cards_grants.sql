-- 046_report_cards_grants.sql
-- Explicit privileges for the report-card tables created by migrations 042-045.
-- Additive and idempotent; no RLS policies are changed.

BEGIN;

GRANT USAGE ON SCHEMA schoolpay TO service_role;

GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE
    schoolpay.school_modules,
    schoolpay.subjects,
    schoolpay.class_subjects,
    schoolpay.subject_teacher_assignments,
    schoolpay.class_teacher_assignments,
    schoolpay.assessment_components,
    schoolpay.scores,
    schoolpay.grade_scales,
    schoolpay.grade_scale_bands,
    schoolpay.report_settings,
    schoolpay.student_remarks,
    schoolpay.report_cards,
    schoolpay.report_card_snapshots,
    schoolpay.report_card_events
TO service_role;

COMMIT;
