# SchoolPay Staging Environment

## Purpose

Staging is a production-like environment for testing code, migrations and
integrations without risking production data or messaging real people.

### Demo-mode behavior reviewed

| Area | Observed behavior |
|---|---|
| Bank account create/PATCH and resolve | The school bank-account create/PATCH paths call the Paystack resolver when `PAYSTACK_ENABLED` is on. The resolver uses the configured `PAYSTACK_SECRET_KEY` without checking `schools.mode`; a successful resolve supplies the saved account name and the route attempts subaccount creation/update, while provider unavailability saves the account unverified. Demo mode does not hide or block these routes. |
| Super-admin Schools and manual verification | `GET /platform/schools` includes demo and live schools. Opening a school's details exposes **Mark verified** whenever a bank account exists; it is disabled only when already verified. The verify API has no demo-mode exclusion, so both modes are eligible. |
| Platform Subscriptions | The platform list returns subscription rows without filtering by school mode. Subscription generation skips demo schools, but any existing demo subscription row would still be listed. |
| Payments | Checkout selects `PAYSTACK_TEST_SECRET_KEY` (falling back to `PAYSTACK_SECRET_KEY`) for demo schools and `PAYSTACK_SECRET_KEY` for live-mode schools. Demo checkout also omits the school subaccount. The optional `--with-test-school` path exercises the live-mode branch while staging must still use test-only provider credentials. |
| Notifications and SMS cap | Demo notifications route both SMS and WhatsApp to `demo_notification_phone`. The configurable `demo_sms_cap` defaults to 20; when the cap is reached, receipt/reminder flows return before sending either SMS or WhatsApp. Live schools use the guardian phone and do not consume the demo cap. |

The SchoolPay list and manual verification action already support both demo and
non-demo schools, so no UI/API change was needed. The optional
`Staging Test School` is provided because demo mode changes the payment
credential/subaccount behavior; use it to exercise the non-demo branch with
staging-only test keys.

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
6. **The VPS runs images only.** It has no application source and never builds
   images. GitHub Actions builds and pushes staging images to GHCR.

Before deploying code that needs a schema change, apply the migration to the
target Supabase project first, then run `notify pgrst, 'reload schema';` in
that same project, and only then deploy the code.

## What is isolated

| Resource | Production | Staging |
|---|---|---|
| Compose project | `schoolpay` (default) | `schoolpay-staging` |
| Backend | `127.0.0.1:8000` | `127.0.0.1:8100` |
| School dashboard | `127.0.0.1:3000` | `127.0.0.1:3100` |
| Super admin | `127.0.0.1:3002` | `127.0.0.1:3102` |
| Env file | `.env` | `.env.staging` |
| Database | production Supabase | separate staging Supabase project |
| Containers/network/volume | `schoolpay_*` | `schoolpay_staging_*` |
| Schedulers | enabled | disabled |
| SMS/WhatsApp | normal | allowlist only |
| Logging | production default | `LOG_LEVEL=INFO`; HTTP client/protocol loggers stay at `WARNING` |

`docker-compose.staging.yml` has no `build:` sections. It pulls these three
images using the same `IMAGE_TAG`:

- `ghcr.io/<owner>/schoolpay-backend:sha-<7-hex>`
- `ghcr.io/<owner>/schoolpay-frontend-staging:sha-<7-hex>`
- `ghcr.io/<owner>/schoolpay-super-admin-staging:sha-<7-hex>`

The frontend images are built by GitHub Actions with
`VITE_API_URL=https://staging-api.schoolpay.com.ng`, so the staging browsers
call the staging API. The workflow pushes only immutable `sha-<7-hex>` tags;
it does not push `latest`.

## 1. Create a separate Supabase project

1. In the Supabase dashboard, create a new project, for example
   `schoolpay-staging`. Staging must use this separate project, never the
   production project.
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

Create `.env.staging` from the placeholder template and fill in staging-only
values. Keep it private and never commit it:

```bash
cp .env.staging.template .env.staging
```

Configure at least:

- `SUPABASE_*` from the separate staging project.
- `PROD_SUPABASE_REF` with the production project ref for the seed guard.
- `JWT_SECRET_KEY` and `INTERNAL_SECRET_KEY` generated independently
  (`openssl rand -hex 32`). Never reuse production secrets.
- Paystack **test** keys (`sk_test_...`, `pk_test_...`) and test webhook
  secret.
- Paystack test-mode bank resolution permits 3 live bank resolves per day;
  test bank code `001` never counts toward that limit.
- `FRONTEND_URL`, `PAYMENT_PAGE_URL` and `ALLOWED_ORIGINS` using the
  `staging-*` subdomains.
- `GHCR_OWNER` set to the GitHub owner that publishes the images.
- `NOTIFY_ALLOWLIST` with only your own test numbers, comma-separated.
  Leave it empty to send to nobody.

`.env.staging` is gitignored. The `deploy-staging.sh` helper exports the
selected `IMAGE_TAG` at deployment time; a mutable `latest` tag is not used
for staging deployment.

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

Create the staging basic-auth file (it is not committed):

```bash
sudo apt-get install apache2-utils
sudo htpasswd -c /etc/nginx/.htpasswd_staging staginguser
# Add more users without -c:
sudo htpasswd /etc/nginx/.htpasswd_staging anotheruser
```

Issue a **separate staging certificate** covering only the four staging
hostnames. The active HTTP server must serve
`/.well-known/acme-challenge/` from `/var/www/html` before redirecting other
requests to HTTPS. If the final TLS site is not active yet, use a temporary
HTTP-only vhost for the four names while obtaining the certificate.

```bash
sudo mkdir -p /var/www/html/.well-known/acme-challenge
sudo certbot certonly --webroot -w /var/www/html \
  -d staging-app.schoolpay.com.ng \
  -d staging-pay.schoolpay.com.ng \
  -d staging-admin.schoolpay.com.ng \
  -d staging-api.schoolpay.com.ng
```

This creates the staging certificate under
`/etc/letsencrypt/live/staging-app.schoolpay.com.ng/`, which is the path used
by `nginx/staging.conf`. **Never use `--expand` on the production certificate**
to add staging hostnames.

After the certificate exists, install the final nginx site configuration and
reload nginx:

```bash
sudo cp nginx/staging.conf /etc/nginx/sites-available/schoolpay-staging
sudo ln -s /etc/nginx/sites-available/schoolpay-staging \
  /etc/nginx/sites-enabled/schoolpay-staging
sudo nginx -t && sudo systemctl reload nginx
```

Notes:

- `staging-app` and `staging-admin` require basic auth.
- Their `/api/` proxy locations explicitly use `auth_basic off;` because the
  browser apps send Bearer authorization headers. Basic auth remains enabled
  for their other locations (including the app/admin pages themselves).
- `staging-pay` stays public so parent payment pages can be tested.
- `staging-api` has **no** basic auth. The browser apps call it
  cross-origin and Paystack must reach
  `/api/v1/payments/webhook/paystack`.
- Every staging response includes `X-Robots-Tag: noindex, nofollow`.

## 5. Install staging deployment files and deploy images

The VPS staging folder contains only deployment configuration, scripts and
`.env` files—not application source. These four files are copied by hand to
the VPS folder next to `.env.staging`:

- `docker-compose.staging.yml`
- `scripts/deploy-staging.sh` (place it in the folder as `deploy-staging.sh`)
- `scripts/seed_staging.py` (place it in the folder as `seed_staging.py`)
- `scripts/staging_users.py` (place it in the folder as `staging_users.py`)

Keep `.env.staging` in that same folder. The Compose file mounts both seeder
scripts read-only into the backend container. The workflow does not copy any files to
the VPS, check out source there, or build on the VPS.

### Build images in GitHub Actions

1. Open **Actions → Build Staging Images → Run workflow**.
2. Choose the branch/ref to test in the **Run workflow** dropdown. The three
   images are built from that selected commit (`github.sha`).
3. Leave the `deploy` input off to build and publish only, or turn it on to
   run the optional SSH deploy after all three builds succeed.

The workflow uses GHCR and publishes the backend, school dashboard and
super-admin images with the same `sha-<7-hex>` tag. No `latest` tag is pushed.
The two frontends use the staging API URL and empty Sentry DSNs; production
build secrets are not used.

### Deploy from the VPS folder

For a manual deploy, authenticate Docker to GHCR with an account/token that
can pull the packages, then run the tag produced by the workflow:

```bash
printf '%s' "$GHCR_TOKEN" | docker login ghcr.io \
  -u "$GHCR_USER" --password-stdin
./deploy-staging.sh sha-abc1234
```

The helper accepts only `sha-` followed by seven hexadecimal characters,
works from any current directory, pulls all three images, starts the staging
services with `docker compose up -d --remove-orphans`, and checks backend and
frontend health. It does not build images. The `deploy` workflow input performs
the same operation over SSH using `VPS_HOST`, `VPS_USER`, `VPS_SSH_KEY` and
`VPS_DEPLOY_PATH`; it does not copy files or touch production containers.

Validate Compose configuration without starting containers:

```bash
IMAGE_TAG=sha-abc1234 docker compose \
  -f docker-compose.staging.yml --env-file .env.staging config
```

## 6. Staging login accounts

The account provisioner creates or updates these five staging users. All five
passwords are set to the value supplied through the `STG_PW` process
environment variable when the script runs; the password is not stored in a
file or passed as a command-line argument.

| Sign-in page | Email | Role | Scope |
|---|---|---|---|
| `https://staging-app.schoolpay.com.ng` | `staging.admin@schoolpay.com.ng` | `school_admin` | Demo school (`subdomain=demo`) |
| `https://staging-app.schoolpay.com.ng` | `staging.bursar@schoolpay.com.ng` | `bursar` | Demo school (`subdomain=demo`) |
| `https://staging-app.schoolpay.com.ng` | `staging.teacher@schoolpay.com.ng` | `teacher` | Demo school (`subdomain=demo`) |
| `https://staging-admin.schoolpay.com.ng` | `staging.platform@schoolpay.com.ng` | `platform_admin` | Platform |
| `https://staging-admin.schoolpay.com.ng` | `staging.support@schoolpay.com.ng` | `platform_support` | Platform |

Run it from the VPS staging folder after confirming that `.env.staging` points
to the separate staging project and contains `PROD_SUPABASE_REF`:

```bash
read -rsp 'Staging account password: ' STG_PW
printf '\n'
export STG_PW
docker compose -f docker-compose.staging.yml --env-file .env.staging \
  exec -e STG_PW backend python /seed/staging_users.py
unset STG_PW
```

To additionally create/update the opt-in **Staging Test School** (`mode=live`)
and `staging.testadmin@schoolpay.com.ng`, append `--with-test-school` to the
Python command. Use staging-only Paystack test keys. The script refuses to run
unless `ENVIRONMENT=staging` and the Supabase URL does not match
`PROD_SUPABASE_REF`; it extends the demo school's expiry to at least 365 days
from the run date and prints a result table. Copy both seeder scripts to the
VPS folder; Compose mounts them read-only at `/seed/`.

## 7. Seed fake data

Run the command from the VPS folder. Compose's `env_file` supplies the staging
environment directly to the backend; the script does not need a `.env.staging`
file inside the container:

```bash
docker compose -f docker-compose.staging.yml --env-file .env.staging \
  exec backend python /seed/seed_staging.py
```

The script:

- Refuses to run unless `ENVIRONMENT=staging`.
- Refuses if `SUPABASE_URL` contains any value from `PROD_SUPABASE_REF`.
- Creates two fake schools with fake staff, classes, students, terms, fee
  structures, invoices and payments. Names contain `FAKE`, emails use
  `example.invalid`, and phone numbers are dummy values.
- Never reads production data.

## 8. Notification safety

All outbound SMS and WhatsApp sends pass through
`backend/app/utils/notification_guard.py`:

- `ENVIRONMENT=production`: guard is bypassed; behaviour is unchanged.
- Any other environment: the recipient must normalize (using
  `normalize_phone`) to a number in `NOTIFY_ALLOWLIST`.
- Empty allowlist: send to nobody.
- Blocked sends return `skipped:staging_allowlist`; existing notification
  flows record it in `notification_logs.sms_status` or
  `notification_logs.whatsapp_status` without calling Termii or Meta.

## 9. Reset staging

See `scripts/reset-staging-db-notes` for the full database procedure. In
short:

1. Confirm the Supabase project ref is staging.
2. Drop/recreate the `schoolpay` schema in the **staging** SQL editor.
3. Re-apply the baseline and numbered migrations in order.
4. Run the container-based seed command in section 7.

To recreate containers without deleting the staging volume, run the image
deploy helper with the selected SHA tag:

```bash
./deploy-staging.sh sha-abc1234
```

## 10. Rollback

- **Code:** redeploy the previous image tag:
  ```bash
  ./deploy-staging.sh sha-1a2b3c4
  ```
- **Database:** there are no destructive down migrations. Fix forward with
  a new additive migration. If a bad migration was applied to staging,
  restore the staging Supabase backup or reset staging using the notes above.
- **Production:** take a Supabase backup before applying the same migration
  to production, and only after staging has passed.

## 11. Verification checklist

```bash
# Compose syntax (use a valid example image tag)
IMAGE_TAG=sha-abc1234 docker compose \
  -f docker-compose.staging.yml --env-file .env.staging config >/dev/null

# Deploy helper syntax
bash -n deploy-staging.sh

# Staging health, from the VPS or an authorized client
curl http://127.0.0.1:8100/health
# {"status":"ok","environment":"staging"}
```

- Open `https://staging-app.schoolpay.com.ng` and
  `https://staging-admin.schoolpay.com.ng`: basic auth prompt, then the red
  STAGING banner.
- Confirm production shows no STAGING banner.
- Confirm production `docker-compose.yml` and `nginx/schoolpay.conf` were not
  changed.
