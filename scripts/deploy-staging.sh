#!/usr/bin/env bash
# scripts/deploy-staging.sh
#
# Deploy a GHCR backend image tag to the isolated staging stack.
# Frontends are rebuilt from this checkout so their baked-in API URL is
# the staging API, never production.
#
# Usage:
#   ./scripts/deploy-staging.sh sha-abc1234
#
# Requirements:
#   - .env.staging exists (copy from .env.staging.template)
#   - Docker can pull ghcr.io/<GHCR_OWNER>/schoolpay-backend:<tag>

set -euo pipefail

TAG="${1:-}
if [ -z "$TAG" ]; then
  echo "Usage: $0 <sha-tag>" >&2
  exit 1
fi

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"

ENV_FILE="${STAGING_ENV_FILE:-.env.staging}
if [ ! -f "$ENV_FILE" ]; then
  echo "Missing $ENV_FILE. Copy .env.staging.template and fill in staging values." >&2
  exit 1
fi

COMPOSE=(docker compose -f docker-compose.staging.yml --env-file "$ENV_FILE")
export BACKEND_IMAGE_TAG="$TAG"

echo "── Pulling backend image tag: $TAG ──"
"${COMPOSE[@]}" pull backend

echo "── Recreating staging containers (frontends built with staging API URL) ──"
"${COMPOSE[@]}" up -d --build --remove-orphans

echo "── Waiting for staging backend health ──"
HEALTH_URL="${STAGING_HEALTH_URL:-http://127.0.0.1:8100/health}"
for attempt in $(seq 1 30); do
  if HEALTH="$(curl --fail --silent --show-error "$HEALTH_URL" 2>/dev/null)"; then
    echo "Backend healthy after ${attempt}s: $HEALTH"
    break
  fi
  if [ "$attempt" -eq 30 ]; then
    echo "Staging backend did not become healthy within 30 seconds" >&2
    "${COMPOSE[@]}" logs --tail=100 backend
    exit 1
  fi
  sleep 1
done

echo "── Checking staging frontends ──"
curl --fail --silent --show-error -o /dev/null http://127.0.0.1:3100/
curl --fail --silent --show-error -o /dev/null http://127.0.0.1:3102/

"${COMPOSE[@]}" ps
echo "✅ Staging deploy complete — $TAG ($(date))"