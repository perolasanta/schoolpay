-- ============================================================
-- 009_notifications_and_workflow_errors.sql
-- Durable messaging logs + n8n workflow error dead-letter table.
--
-- Safe to re-run:
-- - CREATE TABLE/INDEX IF NOT EXISTS
-- - No destructive operations
-- ============================================================

BEGIN;

-- Per-message delivery attempts/results written by /api/v1/internal/notification-log
CREATE TABLE IF NOT EXISTS schoolpay.notification_logs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    school_id UUID NOT NULL REFERENCES schoolpay.schools(id) ON DELETE CASCADE,
    student_id UUID REFERENCES schoolpay.students(id) ON DELETE SET NULL,
    payment_id UUID REFERENCES schoolpay.payments(id) ON DELETE SET NULL,
    phone VARCHAR(32),
    notification_type VARCHAR(64) NOT NULL,
    sms_status VARCHAR(64),
    whatsapp_status VARCHAR(64),
    urgency_level VARCHAR(16),
    days_overdue INTEGER,
    message_preview VARCHAR(200) DEFAULT '',
    provider VARCHAR(32) NOT NULL DEFAULT 'termii',
    provider_payload JSONB,
    sent_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT notification_logs_days_overdue_non_negative
        CHECK (days_overdue IS NULL OR days_overdue >= 0)
);

CREATE INDEX IF NOT EXISTS idx_notification_logs_school_sent_at
    ON schoolpay.notification_logs (school_id, sent_at DESC);

CREATE INDEX IF NOT EXISTS idx_notification_logs_student_sent_at
    ON schoolpay.notification_logs (student_id, sent_at DESC);

CREATE INDEX IF NOT EXISTS idx_notification_logs_type_sent_at
    ON schoolpay.notification_logs (notification_type, sent_at DESC);

CREATE INDEX IF NOT EXISTS idx_notification_logs_payment
    ON schoolpay.notification_logs (payment_id)
    WHERE payment_id IS NOT NULL;

-- Dead-letter style table for n8n workflow execution failures.
-- Populated by "SchoolPay — Error Handler" workflow through
-- /api/v1/internal/workflow-error
CREATE TABLE IF NOT EXISTS schoolpay.workflow_error_logs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    workflow_name VARCHAR(128),
    workflow_id VARCHAR(64),
    execution_id VARCHAR(64),
    error_message TEXT NOT NULL,
    failed_node VARCHAR(128),
    retry_of VARCHAR(64),
    raw_payload JSONB,
    occurred_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_workflow_error_logs_occurred_at
    ON schoolpay.workflow_error_logs (occurred_at DESC);

CREATE INDEX IF NOT EXISTS idx_workflow_error_logs_workflow
    ON schoolpay.workflow_error_logs (workflow_name, occurred_at DESC);

GRANT SELECT, INSERT ON schoolpay.notification_logs TO authenticated, service_role;
GRANT SELECT, INSERT ON schoolpay.workflow_error_logs TO authenticated, service_role;

COMMIT;
