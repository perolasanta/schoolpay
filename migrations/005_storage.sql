-- ============================================================
-- 005_storage.sql
-- Supabase Storage bucket setup for bank transfer proofs
--
-- Run this in the Supabase SQL editor ONCE.
-- (Supabase Storage is managed via the API, not raw SQL,
--  but we document the bucket config here for reference)
--
-- SETUP STEPS (do these in the Supabase Dashboard):
-- 1. Go to Storage → Create a new bucket
-- 2. Name:    payment-proofs
-- 3. Public:  NO (private) — files are only accessible via signed URLs
-- 4. File size limit: 5MB
-- 5. Allowed MIME types: image/jpeg, image/png, image/webp, application/pdf
--
-- Then run the RLS policies below in the SQL editor.
-- ============================================================

-- Storage RLS Policies
-- ─────────────────────────────────────────────────────────────
-- Supabase Storage uses RLS on the storage.objects table.
-- Our backend uses the service_role key which bypasses RLS,
-- so these policies are a defence-in-depth layer if anyone
-- tries to access storage with a school staff JWT directly.

-- Allow school staff to view proofs in their school's folder
CREATE POLICY "school_staff_can_view_own_proofs"
ON storage.objects FOR SELECT
TO authenticated
USING (
    bucket_id = 'payment-proofs'
    AND (storage.foldername(name))[1] = (
        SELECT school_id::text
        FROM schoolpay.users
        WHERE auth_id = auth.uid()
        LIMIT 1
    )
);

-- Allow service role to do everything (backend uses this)
-- This is the default for service_role — documented here for clarity.
-- CREATE POLICY "service_role_full_access" ... (already exists by default)

-- ─────────────────────────────────────────────────────────────
-- BUCKET CORS CONFIGURATION (set in Supabase Dashboard)
-- Storage → payment-proofs → Configuration → CORS
--
-- Allowed origins: https://app.schoolpay.ng, https://pay.schoolpay.ng
-- Allowed methods: GET, POST, PUT
-- Allowed headers: Content-Type, Authorization
-- Max age: 3600
-- ─────────────────────────────────────────────────────────────

-- ─────────────────────────────────────────────────────────────
-- ADD address and phone columns to schools table
-- (needed for PDF receipt header — safe to add at any time)
-- ─────────────────────────────────────────────────────────────

ALTER TABLE schoolpay.schools
    ADD COLUMN IF NOT EXISTS address  TEXT,
    ADD COLUMN IF NOT EXISTS phone    TEXT;

COMMENT ON COLUMN schoolpay.schools.address IS 'School physical address — printed on PDF receipts';
COMMENT ON COLUMN schoolpay.schools.phone   IS 'School contact phone — printed on PDF receipts';
