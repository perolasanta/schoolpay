-- Add first-login password change flags
ALTER TABLE schoolpay.users
  ADD COLUMN IF NOT EXISTS must_change_password BOOLEAN DEFAULT true,
  ADD COLUMN IF NOT EXISTS password_changed_at TIMESTAMPTZ;

-- Existing users should not be forced to change password immediately
UPDATE schoolpay.users
SET must_change_password = false
WHERE must_change_password IS TRUE;
