-- Snapshot billing for platform subscriptions
ALTER TABLE schoolpay.platform_subscriptions
  ADD COLUMN IF NOT EXISTS billable_student_count INTEGER,
  ADD COLUMN IF NOT EXISTS billing_locked_at TIMESTAMPTZ;
