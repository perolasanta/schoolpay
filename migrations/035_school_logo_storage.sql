-- Migration 013: School Logo Storage
-- Adds logo_url to schools table and sets up a dedicated storage bucket
-- Mirrors the pattern already used for payment-proof uploads

-- 1. Add logo_url column (skip if already added in your Session 2/3 migration)
ALTER TABLE schools
  ADD COLUMN IF NOT EXISTS logo_url TEXT;

-- 2. Create the storage bucket
-- Public bucket: logos need to be readable without auth (they render on
-- public receipt PDFs and the public parent pay page)
INSERT INTO storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
VALUES (
  'school-logos',
  'school-logos',
  true,
  2097152, -- 2MB limit — logos should never need to be larger
  ARRAY['image/png', 'image/jpeg', 'image/webp']
)
ON CONFLICT (id) DO NOTHING;

-- 3. RLS policies on storage.objects for this bucket
-- Path convention: school-logos/{school_id}/logo.png

-- Public read (anyone can view a logo — needed for receipts + pay page)
CREATE POLICY "school_logos_public_read"
ON storage.objects FOR SELECT
USING (bucket_id = 'school-logos');

-- Authenticated school staff can upload/replace ONLY their own school's logo.
-- Assumes JWT contains school_id (per your existing auth pattern in
-- backend/app/core/security.py) and the app.school_id() helper you already
-- use elsewhere for RLS — adjust the function name if yours differs.
CREATE POLICY "school_logos_own_school_insert"
ON storage.objects FOR INSERT
WITH CHECK (
  bucket_id = 'school-logos'
  AND (storage.foldername(name))[1] = auth.jwt() ->> 'school_id'
);

CREATE POLICY "school_logos_own_school_update"
ON storage.objects FOR UPDATE
USING (
  bucket_id = 'school-logos'
  AND (storage.foldername(name))[1] = auth.jwt() ->> 'school_id'
);

CREATE POLICY "school_logos_own_school_delete"
ON storage.objects FOR DELETE
USING (
  bucket_id = 'school-logos'
  AND (storage.foldername(name))[1] = auth.jwt() ->> 'school_id'
);
