-- Historical placeholder.
--
-- This migration slot used to carry an earlier product-name schema rename.
-- The application schema is now schoolpay, so this file intentionally does
-- nothing for fresh installs. Existing databases that still need an in-place
-- schema move should run migration 031.

BEGIN;

CREATE SCHEMA IF NOT EXISTS schoolpay;
ALTER DATABASE postgres SET search_path TO schoolpay, public;

COMMIT;
