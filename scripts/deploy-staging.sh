#!/usr/bin/env bash
# scripts/deploy-staging.sh
#
# Pull and deploy the three prebuilt staging images from GHCR.
# The VPS does not check out or build application source.
#
# Usage:
#   ./deploy-staging.sh sha-abc1234
#
# Requirements:
#   - Docker Compose v2 and GHCR pull access
#   - docker-compose.staging.yml and .env.staging in this script's directory
#     or its parent directory

set -euo pipefail

TAG="${1:-}"
if [[ "$#" -ne 1 || ! "$TAG" =~ ^sha-[[:xdigit:]]{7}$ ]]; then
  echo "Usage: $0 sha-<7 hex>" >&2
  exit 1
fi

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"

find_staging_file() {
  local filename="$1"
  local directory
  for directory in "$SCRIPT_DIR" "$SCRIPT_DIR/.."; do
    if [[ -f "$directory/$filename" ]]; then
      printf '%s/%s\n' "$(cd -- "$directory" && pwd)" "$filename"
      return 0
    fi
  done
  return 1
}

if ! COMPOSE_FILE="$(find_staging_file docker-compose.staging.yml)"; then
  echo "Could not find docker-compose.staging.yml in $SCRIPT_DIR or its parent." >&2
  exit 1
fi

ENV_FILE="${STAGING_ENV_FILE:-.env.staging}"
if [[ "$ENV_FILE" != /* ]]; then
  if [[ -f "$SCRIPT_DIR/$ENV_FILE" ]]; then
    ENV_FILE="$SCRIPT_DIR/$ENV_FILE"
  elif [[ -f "$SCRIPT_DIR/../$ENV_FILE" ]]; then
    ENV_FILE="$SCRIPT_DIR/../$ENV_FILE"
  else
    echo "Could not find $ENV_FILE in $SCRIPT_DIR or its parent." >&2
    exit 1
  fi
fi
if [[ ! -f "$ENV_FILE" ]]; then
  echo "Missing staging env file: $ENV_FILE" >&2
  exit 1
fi

export IMAGE_TAG="$TAG"
COMPOSE=(docker compose -f "$COMPOSE_FILE" --env-file "$ENV_FILE")

echo "── Pulling staging images for tag: $TAG ──"
"${COMPOSE[@]}" pull backend frontend super-admin

echo "── Restarting staging containers ──"
"${COMPOSE[@]}" up -d --remove-orphans backend frontend super-admin

echo "── Waiting for staging backend health ──"
HEALTH_URL="${STAGING_HEALTH_URL:-http://127.0.0.1:8100/health}"
for attempt in $(seq 1 30); do
  if HEALTH="$(curl --fail --silent --show-error "$HEALTH_URL" 2>/dev/null)"; then
    echo "Backend healthy after ${attempt}s: $HEALTH"
    break
  fi
  if [[ "$attempt" -eq 30 ]]; then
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
echo "Staging deploy complete — $TAG ($(date))"
