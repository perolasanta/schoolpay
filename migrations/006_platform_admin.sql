-- ============================================================
-- SCHOOLPAY — MIGRATION 006: Platform Admin Setup
--
-- The platform_users table was created in Migration 001 but
-- is missing a role column. This migration adds it and also
-- adds useful indexes on platform_subscriptions.
--
-- Run this ONCE in your Supabase SQL editor.
-- ============================================================

SET search_path TO schoolpay, public;

-- ── 1. Add role column to platform_users ─────────────────────
-- Defaults to 'super_admin' since this table is only for you
-- and your team. If you ever hire staff, you can add roles like
-- 'support', 'finance', etc.

ALTER TABLE platform_users
  ADD COLUMN IF NOT EXISTS role TEXT NOT NULL DEFAULT 'super_admin'
    CHECK (role IN ('super_admin', 'support', 'finance'));

-- ── 2. Add paid_at column to platform_subscriptions ──────────
-- The Session 7 mark-paid endpoint writes paid_at.
-- Migration 001 doesn't have this column.

ALTER TABLE platform_subscriptions
  ADD COLUMN IF NOT EXISTS paid_at TIMESTAMPTZ;

-- ── 3. Add missing indexes ────────────────────────────────────
CREATE INDEX IF NOT EXISTS idx_platform_users_email
  ON platform_users(email);

CREATE INDEX IF NOT EXISTS idx_platform_subs_paid_at
  ON platform_subscriptions(paid_at);

-- ── 4. Insert YOUR platform admin account ────────────────────
-- Replace the values below with your actual details.
-- The email MUST match exactly what you create in
-- Supabase Auth (Dashboard → Authentication → Users → Add User).

INSERT INTO platform_users (id, full_name, email, role, is_active)
VALUES (
  gen_random_uuid(),
  'Platform Admin',                -- ← Change to your name
  'admin@schoolpay.ng',            -- ← Change to your email (must match Supabase Auth)
  'super_admin',
  true
)
ON CONFLICT (email) DO NOTHING;   -- Safe to re-run

-- ── Verification ─────────────────────────────────────────────
DO $$
BEGIN
  RAISE NOTICE '✅ Migration 006 complete.';
  RAISE NOTICE '   platform_users.role column added.';
  RAISE NOTICE '   platform_subscriptions.paid_at column added.';
  RAISE NOTICE '   Remember to create your Supabase Auth user with the same email.';
END $$;
