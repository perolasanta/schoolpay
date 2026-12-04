# SchoolPay documentation index

- [Staging runbook](STAGING.md) — staging deployment, test accounts, schema order, and environment safety.
- [Database migration guide](../migrations/db%20migration%20README.md) — migration naming, manual application, and idempotency rules.

## Migration 041: bank-account verification metadata

- Forward migration: `migrations/041_bank_account_verification_metadata.sql`
- Rollback script: `migrations/rollback/041_bank_account_verification_metadata_rollback.sql`

The rollback script is retained for manual recovery only. Files under `migrations/rollback/` are not forward migrations and must never be applied as part of the numbered migration sequence. Review the target database state before running a rollback.
