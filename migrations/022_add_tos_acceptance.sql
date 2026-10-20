-- Record Terms of Service acceptance per school
ALTER TABLE schoolpay.schools
  ADD COLUMN IF NOT EXISTS tos_accepted_at TIMESTAMPTZ,
  ADD COLUMN IF NOT EXISTS tos_version TEXT;
