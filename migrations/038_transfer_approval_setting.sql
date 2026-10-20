-- ============================================================
-- 038_transfer_approval_setting.sql
--
-- Per-school switch for staff-recorded bank transfers.
--   false (default) -> a bursar/admin who ticks "I have confirmed this
--                      payment in the school's bank account" records the
--                      transfer as confirmed immediately (receipt issued).
--   true            -> every transfer, including staff-recorded ones,
--                      waits in Pending Approvals, and the person who
--                      recorded it cannot approve it.
--
-- Parent-submitted transfers (via the pay link) are ALWAYS pending,
-- regardless of this flag.
--
-- Match the schema qualification used by the other migrations
-- (baseline_current_state.sql uses schema "schoolpay").
-- ============================================================

ALTER TABLE schoolpay.schools
    ADD COLUMN IF NOT EXISTS require_transfer_approval boolean NOT NULL DEFAULT false;

COMMENT ON COLUMN schoolpay.schools.require_transfer_approval IS
    'When true, staff-recorded bank transfers also require approval by a different user.';