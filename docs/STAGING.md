# SchoolPay Staging Environment

## Purpose

Staging is a production-like environment for testing code, migrations and
integrations without risking production data or messaging real people.

### Non-negotiable rules

1. **Never copy production data into staging.** No production database rows,
   auth users, storage objects, backups or `.env` secrets.
2. **Migrations go to staging first.** After staging passes, take a Supabase
   backup, then apply the same migration to production.
3. **Additive migrations only.** Add columns/tables/indexes with idempotent
   SQL. Do not drop or rename production objects in the same release that
   stops using them; split destructive cleanup into a later change.
4. **Feature flags default off.** `SCHEDULERS_ENABLED=false`,
   `WHATSAPP_ENABLED=false`, and an empty `NOTIFY_ALLOWLIST` are the safe
   staging defaults.
5. **Staging must never send to real people.** Outside production the
   notification guard only allows recipients in `NOTIFY_ALLOWLIST`.

## What is isolated

| Resource | Production | Staging |
|---|---|---|
| Compose project | `schoolpay` (default) | `schoolpay-staging` |
| Backend | `127.0.0.1:8000` | `127.0.0.1:8100` |
| School dashboard | `127.0.0.1:3000` | `127.0.0.1:3100` |
| Super admin | `127.0.0.1:3002` | `127.0.0.1:3102` |
| Env file | `.env` | `.env.staging` |
| Database | production Supabase | separate staging Supabase |
| Containers/network/volume | `schoolpay_*` | `schoolpay_staging_*` |
| Schedulers | enabled | disabled |
| SMS/WhatsApp | normal | allowlist only |

`docker-compose.staging.yml` uses the GHCR **backend** image selected by
`BACKEND_IMAGE_TAG`. The two frontends are built from this checkout because
`VITE_API_URL` is baked into the JavaScript at build time. Reusing the
production GHCR frontend images would make staging browsers call the
production API.

## 1. Create a separate Supabase project

1. In the Supabase dashboard, create a new project, for example
   `schoolpay-staging`. Do not reuse the production project.
2. Save its project ref, URL, anon key and service-role key.
3. In `.env.staging`, set:
   - `SUPABASE_URL=https://<staging-ref>.supabase.co`
   - `SUPABASE_ANON_KEY=<staging anon key>`
   - `SUPABASE_SERVICE_KEY=<staging service-role key>`
   - `PROD_SUPABASE_REF=<production project ref>` (used by the seed guard)
4. Apply the schema in the **staging** project's SQL editor:
   1. Run `migrations/baseline_current_state.sql` once on the empty database.
   2. Run every numbered migration in order:
      `005`, `006`, `007`, … through the latest file. A sorted list is:
      ```bash
      ls migrations/[0-9][0-9][0-9]_*.sql | sort
      ```
   3. Stop on the first error. Do not skip a failed migration.
5. Verify the `schoolpay` schema, RLS policies and storage buckets exist.
   Never upload production files into staging buckets.

The baseline is a schema snapshot for fresh environments only. Do not run it
against an existing database.

## 2. Configure staging secrets

```bash
cp .env.staging.template .env.staging
```

Fill in **staging-only** values:

- `SUPABASE_*` from the staging project.
- `JWT_SECRET_KEY` and `INTERNAL_SECRET_KEY` generated independently
  (`openssl rand -hex 32`). Never reuse production secrets.
- Paystack **test** keys (`sk_test_...`, `pk_test_...`) and test webhook
  secret.
- `FRONTEND_URL`, `PAYMENT_PAGE_URL` and `ALLOWED_ORIGINS` using the
  `staging-*` subdomains.
- `GHCR_OWNER` and `BACKEND_IMAGE_TAG`.
- `NOTIFY_ALLOWLIST` with only your own test numbers, comma-separated.
  Leave it empty to send to nobody.

`.env.staging` is gitignored. Never commit it.

## 3. DNS and Cloudflare

Create DNS records for:

- `staging-app.schoolpay.com.ng`
- `staging-pay.schoolpay.com.ng`
- `staging-admin.schoolpay.com.ng`
- `staging-api.schoolpay.com.ng`

Point them at the VPS (A/AAAA records) or at a staging-only load balancer.

If Cloudflare is in front:

- Use **Full (strict)** SSL with a valid origin certificate.
- For the initial Let's Encrypt HTTP challenge, set the records to
  **DNS only** (grey cloud), or use Certbot's DNS challenge.
- Do not create a wildcard record that could route staging traffic to
  production.
- Cloudflare Access can add another gate, but it does not replace the
  required nginx basic auth on `staging-app` and `staging-admin`.

## 4. TLS, nginx and basic auth

Create the basic-auth file (the path is referenced by
`nginx/staging.conf`; the file itself is never committed):

```bash
sudo apt-get install apache2-utils
sudo htpasswd -c /etc/nginx/.htpasswd-staging staginguser
# Add more users without -c:
sudo htpasswd /etc/nginx/.htpasswd-staging anotheruser
```

Install the site and expand the certificate so it covers the staging
subdomains:

```bash
sudo cp nginx/staging.conf /etc/nginx/sites-available/schoolpay-staging
sudo ln -s /etc/nginx/sites-available/schoolpay-staging \
  /etc/nginx/sites-enabled/schoolpay-staging

sudo certbot --nginx --expand \
  -d schoolpay.com.ng -d www.schoolpay.com.ng \
  -d app.schoolpay.com.ng -d api.schoolpay.com.ng \
  -d admin.schoolpay.com.ng -d pay.schoolpay.com.ng \
  -d status.schoolpay.com.ng \
  -d staging-app.schoolpay.com.ng -d staging-pay.schoolpay.com.ng \
  -d staging-admin.schoolpay.com.ng -d staging-api.schoolpay.com.ng

sudo nginx -t && sudo systemctl reload nginx
```

Notes:

- `staging-app` and `staging-admin` require basic auth.
- `staging-pay` stays public so parent payment pages can be tested.
- `staging-api` has **no** basic auth. The browser apps call it
  cross-origin and Paystack must reach
  `/api/v1/payments/webhook/paystack`.
- Every staging response includes `X-Robots-Tag: noindex, nofollow`.

## 5. Deploy a backend image

CI publishes backend images as `ghcr.io/<owner>/schoolpay-backend:sha-<short>`.
To deploy one:

```bash
# Check out the commit you want to test first: the frontends are built
# from this checkout so they match the backend image.
git checkout <commit-or-branch>

./scripts/deploy-staging.sh sha-abc1234
```

The script:

1. Pulls `schoolpay-backend:<tag>`.
2. Builds the school dashboard and super-admin with
   `VITE_API_URL=https://staging-api.schoolpay.com.ng`.
3. Recreates only the `schoolpay-staging` Compose project.
4. Polls `http://127.0.0.1:8100/health` and checks both frontends.

Manual equivalent:

```bash
BACKEND_IMAGE_TAG=sha-abc1234 docker compose \
  -f docker-compose.staging.yml --env-file .env.staging \
  up -d --build
```

Validate the Compose file without starting anything:

```bash
docker compose -f docker-compose.staging.yml config
```

## 6. Seed fake data

```bash
backend/venv/bin/python scripts/seed_staging.py
```

The script loads `.env.staging` (override with `STAGING_ENV_FILE`) and:

- Refuses to run unless `ENVIRONMENT=staging`.
- Refuses if `SUPABASE_URL` contains any value from `PROD_SUPABASE_REF`.
- Creates two fake schools with fake staff, classes, students, terms, fee
  structures, invoices and payments. Names contain `FAKE`, emails use
  `example.invalid`, and phone numbers are dummy values.
- Never reads production data.

## 7. Notification safety

All outbound SMS and WhatsApp sends pass through
`backend/app/utils/notification_guard.py`:

- `ENVIRONMENT=production`: guard is bypassed; behaviour is unchanged.
- Any other environment: the recipient must normalize (using
  `normalize_phone`) to a number in `NOTIFY_ALLOWLIST`.
- Empty allowlist: send to nobody.
- Blocked sends return `skipped:staging_allowlist`; existing notification
  flows record it in `notification_logs.sms_status` or
  `notification_logs.whatsapp_status` without calling Termii or Meta.

Run the tests:

```bash
cd backend && venv/bin/python -m pytest -q
```

## 8. Reset staging

See `scripts/reset-staging-db-notes` for the full procedure. In short:

1. Confirm the Supabase project ref is staging.
2. Drop/recreate the `schoolpay` schema in the **staging** SQL editor.
3. Re-apply the baseline and numbered migrations in order.
4. Re-run `scripts/seed_staging.py`.

To recreate containers without deleting the staging volume:

```bash
docker compose -f docker-compose.staging.yml --env-file .env.staging \
  up -d --build --force-recreate
```

## 9. Rollback

- **Code:** redeploy the previous image tag:
  ```bash
  ./scripts/deploy-staging.sh sha-previous
  ```
- **Database:** there are no destructive down migrations. Fix forward with
  a new additive migration. If a bad migration was applied to staging,
  restore the staging Supabase backup or reset staging using the notes
  above.
- **Production:** take a Supabase backup before applying the same
  migration to production, and only after staging has passed.

## 10. Verification checklist

```bash
# Compose syntax
docker compose -f docker-compose.staging.yml config >/dev/null

# Backend tests
cd backend && venv/bin/python -m pytest -q

# Health (staging)
curl http://127.0.0.1:8100/health
# {"status":"ok","environment":"staging"}
```

- Open `https://staging-app.schoolpay.com.ng` and
  `https://staging-admin.schoolpay.com.ng`: basic auth prompt, then the red
  STAGING banner.
- Confirm production shows no STAGING banner.
- Confirm production `docker-compose.yml` and `nginx/schoolpay.conf` were
  not changed.