-- migrations/014_notification_logs_constraints.sql
--
-- Fix check constraints to match actual usage:
--   channel: add no constraint on 'both' OR log sms/whatsapp separately
--   status:  add 'pending' and 'disabled' as valid values

-- Drop and recreate channel constraint — remove 'both' ambiguity
-- by expanding to a clear set
ALTER TABLE schoolpay.notification_logs
    DROP CONSTRAINT IF EXISTS notification_logs_channel_check;

ALTER TABLE schoolpay.notification_logs
    ADD CONSTRAINT notification_logs_channel_check
    CHECK (channel IN ('sms', 'whatsapp', 'email', 'both'));

-- Drop and recreate status constraint — add pending and disabled
ALTER TABLE schoolpay.notification_logs
    DROP CONSTRAINT IF EXISTS notification_logs_status_check;

ALTER TABLE schoolpay.notification_logs
    ADD CONSTRAINT notification_logs_status_check
    CHECK (status IN ('pending', 'sent', 'delivered', 'failed', 'disabled', 'skipped'));

-- Fix the default we set in 013 — 'pending' is now valid
ALTER TABLE schoolpay.notification_logs
    ALTER COLUMN status SET DEFAULT 'pending';