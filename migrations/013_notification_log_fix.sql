-- migrations/013_notification_logs_fix.sql
--
-- Fixes three issues in notification_logs:
--
-- 1. message_type is NOT NULL but nothing was inserting it
--    → add a default so existing rows and edge cases don't break,
--      then document the correct values in a comment
--
-- 2. status default is 'sent' which is wrong — a message is not
--    'sent' until Termii confirms it. Default should be 'pending'.
--
-- 3. message_body was never being populated.
--    → nullable is fine, but rename strategy clarified in comments.
--
-- Column meanings (canonical, for all future code):
--
--   channel           → delivery medium: 'sms' | 'whatsapp' | 'email'
--   message_type      → same as channel (legacy column — keep in sync with channel)
--   notification_type → business reason: 'payment_receipt' | 'payment_reminder'
--                        | 'debt_warning' | 'bulk_blast' | 'system_alert'
--   status            → delivery state: 'pending' | 'sent' | 'failed'
--
-- Run in Supabase SQL editor.
-- Idempotent — safe to run more than once.

-- ── 1. Give message_type a sensible default so old rows don't break ────
-- New code will always send it explicitly, but this prevents future
-- edge-case crashes if a call site is missed.
ALTER TABLE schoolpay.notification_logs
    ALTER COLUMN message_type SET DEFAULT 'sms';

-- ── 2. Fix status default — 'pending' until Termii confirms ───────────
ALTER TABLE schoolpay.notification_logs
    ALTER COLUMN status SET DEFAULT 'pending';

-- ── 3. Add missing index for school + date queries (scheduler + reports) ──
CREATE INDEX IF NOT EXISTS idx_notification_logs_school_sent_at
    ON schoolpay.notification_logs (school_id, sent_at DESC);

-- ── 4. Add missing index for payment-level notification lookup ─────────
CREATE INDEX IF NOT EXISTS idx_notification_logs_payment_id
    ON schoolpay.notification_logs (payment_id)
    WHERE payment_id IS NOT NULL;

-- ── Verify ─────────────────────────────────────────────────────────────
-- SELECT column_name, column_default, is_nullable
-- FROM information_schema.columns
-- WHERE table_schema = 'schoolpay'
--   AND table_name   = 'notification_logs'
-- ORDER BY ordinal_position;