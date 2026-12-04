# SchoolPay — Database Migrations

## Stack
- Database: Supabase (PostgreSQL 15)
- Migration tool: Manual SQL files run in Supabase SQL editor
- No Alembic / no ORM schema management

## Why not Alembic?
Alembic works well when SQLAlchemy owns the schema. Our stack uses:
- Supabase Auth (owns the auth schema)
- Row Level Security policies managed via Supabase dashboard
- Raw SQL triggers and functions
- Supabase storage buckets

Alembic would conflict with all of the above. Plain SQL files are simpler,
more transparent, and work perfectly with Supabase.

## Convention

Files are numbered sequentially:
```
baseline_current_state.sql   ← full schema dump as of project baseline
005_termii_credentials.sql   ← always prefix with next number
006_billing_enhancements.sql
007_referral_system.sql
```

## Rollback scripts

Rollback SQL belongs under `migrations/rollback/` and is kept separate from the
numbered forward migrations. Files in `migrations/rollback/` are manual recovery
scripts and must never be applied in sequence or included in a migration batch.
Review the specific migration and database state before running any rollback.

## How to run a migration

1. Open Supabase dashboard → SQL Editor
2. Paste the migration file contents
3. Click Run
4. Verify no errors
5. Commit the file to git

## How to create a new migration

1. Create a new file: `NNN_description.sql`
2. Write idempotent SQL — use `IF NOT EXISTS`, `OR REPLACE`, `IF EXISTS`
3. Test in Supabase SQL editor on a dev project first
4. Commit alongside the backend code change that needs it

## Idempotency rules

Every migration must be safe to run twice:
```sql
-- Tables
CREATE TABLE IF NOT EXISTS ...

-- Columns
ALTER TABLE x ADD COLUMN IF NOT EXISTS ...

-- Indexes
CREATE INDEX IF NOT EXISTS ...

-- Functions / triggers
CREATE OR REPLACE FUNCTION ...
DROP TRIGGER IF EXISTS ... ; CREATE TRIGGER ...
```

## Baseline

`baseline_current_state.sql` was generated with:
```bash
pg_dump \
  --schema-only \
  --no-owner \
  --no-acl \
  --schema=public \
  -d "postgresql://postgres:[password]@db.xxxx.supabase.co:5432/postgres" \
  -f migrations/baseline_current_state.sql

```
OR with connection pooler:

petbell@petbell-SATELLITE-PRO-C50-A-1MX:~/Documents/Github/schoolpay/migrations$ pg_dump --schema-only --no-owner --no-acl --schema=schoolpay -d 'postgresql://postgres.rkzvvruzdifqssmmrclp:[YOUR-PASSWORD]@aws-1-eu-west-1.pooler.supabase.com:6543/postgres' -f migrations/baseline_current_state.sql

Run this command again at any time to get a fresh snapshot of the current schema.
Do NOT run the baseline file against an existing database — it will error on
duplicate tables. It exists for documentation and fresh environment setup only.


Clean up the dump
The raw dump will have noise. Open baseline_current_state.sql and remove:

-- These appear at the top — delete them
SET statement_timeout = 0;
SET lock_timeout = 0;
SET idle_in_transaction_session_timeout = 0;
SET client_encoding = 'UTF8';
-- etc.

-- Also remove any references to extensions Supabase already manages
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";   -- delete, Supabase owns this
CREATE EXTENSION IF NOT EXISTS "pgcrypto";    -- delete, Supabase owns this
```

Keep everything else — your tables, indexes, triggers, functions, views, RLS policies.

---

**Step 4 — Rename and restructure your migrations folder**
```
migrations/
├── baseline_current_state.sql    ← the dump — full schema as it exists today
├── 005_termii_credentials.sql    ← from this session
├── 006_billing_enhancements.sql  ← from this session
├── 007_referral_system.sql       ← from this session
└── README.md                     ← explains the migration convention
