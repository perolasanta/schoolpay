-- 1. School logo — add to schools table
ALTER TABLE schools
  ADD COLUMN logo_url TEXT;

-- 2. Pilot/trial state — extend subscription_status
-- If subscription_status is currently an enum/check constraint, add 'pilot':
ALTER TABLE schools
  DROP CONSTRAINT IF EXISTS schools_subscription_status_check;

ALTER TABLE schools
  ADD CONSTRAINT schools_subscription_status_check
  CHECK (subscription_status IN ('pilot', 'trial', 'active', 'grace_period', 'suspended', 'cancelled'));

-- Optional but recommended: track when the pilot term ends,
-- so your subscription middleware knows when to start billing
ALTER TABLE schools
  ADD COLUMN pilot_ends_at DATE;