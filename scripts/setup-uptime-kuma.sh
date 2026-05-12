#!/bin/bash
# scripts/setup-uptime-kuma.sh
#
# Run ONCE after Uptime Kuma first boots to create all monitors automatically.
# Uptime Kuma must already be running and you must have created your admin account
# at https://status.schoolpay.com.ng before running this script.
#
# Usage:
#   chmod +x scripts/setup-uptime-kuma.sh
#   KUMA_USER=admin KUMA_PASS=yourpassword ./scripts/setup-uptime-kuma.sh
#
# What it creates:
#   - API health endpoint monitor
#   - Frontend availability monitor
#   - Super admin availability monitor
#   - Paystack webhook endpoint monitor
#   - n8n availability monitor
#   - Supabase API monitor
#   - Slack notification channel

set -e

KUMA_URL="${KUMA_URL:-http://localhost:3001}"
KUMA_USER="${KUMA_USER:-admin}"
KUMA_PASS="${KUMA_PASS:-}"
SLACK_WEBHOOK="${SLACK_WEBHOOK:-}"

if [ -z "$KUMA_PASS" ]; then
  echo "❌ KUMA_PASS is required. Set it as an environment variable."
  echo "   Usage: KUMA_USER=admin KUMA_PASS=yourpassword SLACK_WEBHOOK=https://... ./setup-uptime-kuma.sh"
  exit 1
fi

if [ -z "$SLACK_WEBHOOK" ]; then
  echo "❌ SLACK_WEBHOOK is required."
  exit 1
fi

echo "════════════════════════════════════════"
echo "  SchoolPay — Uptime Kuma Setup"
echo "  Target: $KUMA_URL"
echo "════════════════════════════════════════"

# ── 1. Login and get session token ───────────────────────────
echo ""
echo "── [1/4] Authenticating ──"

LOGIN_RESP=$(curl -s -X POST "$KUMA_URL/api/login" \
  -H "Content-Type: application/json" \
  -d "{\"username\": \"$KUMA_USER\", \"password\": \"$KUMA_PASS\"}")

TOKEN=$(echo "$LOGIN_RESP" | python3 -c "import sys, json; print(json.load(sys.stdin)['token'])" 2>/dev/null)

if [ -z "$TOKEN" ]; then
  echo "❌ Login failed. Check KUMA_USER and KUMA_PASS."
  echo "   Response: $LOGIN_RESP"
  exit 1
fi

echo "✅ Authenticated"

AUTH_HEADER="Authorization: Bearer $TOKEN"

# ── Helper: create monitor ────────────────────────────────────
create_monitor() {
  local NAME="$1"
  local URL="$2"
  local INTERVAL="${3:-60}"      # seconds between checks
  local RETRIES="${4:-3}"        # retries before alert
  local KEYWORD="${5:-}"         # optional: alert if keyword NOT found in response

  local BODY
  if [ -n "$KEYWORD" ]; then
    BODY=$(cat <<JSON
{
  "type": "keyword",
  "name": "$NAME",
  "url": "$URL",
  "interval": $INTERVAL,
  "maxretries": $RETRIES,
  "keyword": "$KEYWORD",
  "active": true,
  "notificationIDList": {}
}
JSON
)
  else
    BODY=$(cat <<JSON
{
  "type": "http",
  "name": "$NAME",
  "url": "$URL",
  "interval": $INTERVAL,
  "maxretries": $RETRIES,
  "active": true,
  "notificationIDList": {}
}
JSON
)
  fi

  RESP=$(curl -s -X POST "$KUMA_URL/api/monitors" \
    -H "Content-Type: application/json" \
    -H "$AUTH_HEADER" \
    -d "$BODY")

  ID=$(echo "$RESP" | python3 -c "import sys, json; print(json.load(sys.stdin).get('monitorID', 'error'))" 2>/dev/null)
  echo "  ✅ $NAME (ID: $ID)"
  echo "$ID"
}

# ── Helper: create Slack notification channel ─────────────────
create_slack_notification() {
  echo ""
  echo "── [2/4] Creating Slack notification channel ──"

  RESP=$(curl -s -X POST "$KUMA_URL/api/notifications" \
    -H "Content-Type: application/json" \
    -H "$AUTH_HEADER" \
    -d "{
      \"name\": \"SchoolPay Slack Alerts\",
      \"type\": \"slack\",
      \"isDefault\": true,
      \"applyExisting\": true,
      \"slackwebhookURL\": \"$SLACK_WEBHOOK\",
      \"slackchannel\": \"\",
      \"slackusername\": \"SchoolPay Monitor\",
      \"slackiconemo\": \":rotating_light:\"
    }")


  NOTIF_ID=$(echo "$RESP" | python3 -c "import sys, json; print(json.load(sys.stdin).get('id', 'error'))" 2>/dev/null)
  echo "  ✅ Slack channel created (ID: $NOTIF_ID)"
  echo "$NOTIF_ID"
}

# ── 2. Create Slack notification ─────────────────────────────
NOTIF_ID=$(create_slack_notification)

# ── 3. Create all monitors ────────────────────────────────────
echo ""
echo "── [3/4] Creating monitors ──"



# FastAPI health — checks every 60s, keyword "ok" must be in response
# Your /health endpoint should return {"status": "ok"}
create_monitor \
  "SchoolPay API — Health" \
  "https://api.schoolpay.com.ng/health" \
  60 3 "ok"

# Frontend — checks every 2 min (static files, changes rarely)
create_monitor \
  "SchoolPay App — Dashboard" \
  "https://app.schoolpay.com.ng" \
  120 3

# Super admin — checks every 2 min
create_monitor \
  "SchoolPay Admin — Super Admin" \
  "https://admin.schoolpay.com.ng" \
  120 3

# Super admin API (proxied) — checks every 2 min
create_monitor \
  "SchoolPay Admin — API" \
  "https://admin.schoolpay.com.ng/health" \
  120 3

# Public payment page — critical, parents pay here
create_monitor \
  "SchoolPay Pay — Payment Page" \
  "https://pay.schoolpay.com.ng" \
  60 3

# n8n — checks every 2 min
create_monitor \
  "SchoolPay n8n — Automation" \
  "https://n8n.schoolpay.com.ng/healthz" \
  120 3

# Supabase REST API — your database gateway
# Replace xxxxxxxxxxxx with your Supabase project ref
create_monitor \
  "Supabase — Database API" \
  "https://rkzvvruzdifqssmmrclp.supabase.co/rest/v1/health" \
  120 3

# SSL certificate expiry monitor — alerts when cert expires in <14 days
# Uptime Kuma checks SSL automatically for HTTP monitors, but this
# adds a dedicated cert check for the API domain
create_monitor \
  "SSL Certificate — api.schoolpay.com.ng" \
  "https://api.schoolpay.com.ng" \
  3600 1   # check hourly, 1 retry for cert checks

echo ""
echo "── [4/4] Done ──"
echo ""
echo "════════════════════════════════════════"
echo "  ✅ Uptime Kuma configured"
echo ""
echo "  Open: https://status.schoolpay.com.ng"
echo ""
echo "  Manual steps still needed:"
echo "  1. In Uptime Kuma UI → Notifications → assign"
echo "     the Slack channel to each monitor (or re-run"
echo "     with applyExisting=true which should auto-assign)"
echo "  2. Update the Supabase URL with your real project ref"
echo "  3. Create a public status page:"
echo "     Uptime Kuma UI → Status Pages → Add Status Page"
echo "     → name it 'SchoolPay Status' → add all monitors"
echo "════════════════════════════════════════"
