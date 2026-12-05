-- Rollback for 046_report_cards_grants.sql.
-- Revokes only the privileges introduced by migration 046.

BEGIN;

REVOKE SELECT, INSERT, UPDATE, DELETE ON TABLE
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
FROM service_role;

REVOKE USAGE ON SCHEMA schoolpay FROM service_role;

COMMIT;
