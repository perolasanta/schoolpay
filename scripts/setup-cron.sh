#!/bin/bash
# scripts/setup-cron.sh
#
# Installs all SchoolPay monitoring cron jobs.
# Run ONCE on the VPS after deployment.
#
# Usage:
#   chmod +x scripts/setup-cron.sh
#   MONITOR_ENV=/home/schoolpay/schoolpay/.env.monitoring \
#   ./scripts/setup-cron.sh

set -e

MONITOR_ENV="${MONITOR_ENV:-/home/schoolpay/schoolpay/.env.monitoring}"

if [ -f "$MONITOR_ENV" ]; then
  set -a
  # shellcheck disable=SC1090
  source "$MONITOR_ENV"
  set +a
fi

SLACK_WEBHOOK="${SLACK_WEBHOOK:-}"
DEPLOY_DIR="${DEPLOY_DIR:-/home/schoolpay/schoolpay}"
API_URL="${API_URL:-https://api.schoolpay.com.ng}"
SCRIPTS_DIR="$DEPLOY_DIR/scripts"

if [ -z "$SLACK_WEBHOOK" ]; then
  echo "❌ SLACK_WEBHOOK is required."
  echo "   Create $MONITOR_ENV with SLACK_WEBHOOK, DEPLOY_DIR, API_URL."
  exit 1
fi

echo "════════════════════════════════════════"
echo "  SchoolPay Cron Setup"
echo "  Scripts dir: $SCRIPTS_DIR"
echo "════════════════════════════════════════"

# ── Make scripts executable ───────────────────────────────────
chmod +x "$SCRIPTS_DIR/healthcheck.sh"
chmod +x "$SCRIPTS_DIR/check-schedulers.sh"

# ── Build crontab ─────────────────────────────────────────────
# All times in UTC. Nigeria is UTC+1.
# Cron format: min hour day month weekday command

CRON_ENV="SLACK_WEBHOOK=$SLACK_WEBHOOK DEPLOY_DIR=$DEPLOY_DIR API_URL=$API_URL"
LOG_DIR="/var/log/schoolpay"
mkdir -p "$LOG_DIR"

# Read existing crontab (if any) excluding our entries
EXISTING_CRON=$(crontab -l 2>/dev/null | grep -v "schoolpay" | grep -v "healthcheck" | grep -v "check-scheduler" || true)

# Build new crontab
NEW_CRON=$(cat << EOF
$EXISTING_CRON

# ── SchoolPay Monitoring ──────────────────────────────────────
# healthcheck.sh: every 5 minutes
*/5 * * * * $CRON_ENV $SCRIPTS_DIR/healthcheck.sh >> $LOG_DIR/healthcheck.log 2>&1

# check-schedulers.sh: daily at 09:00 WAT (08:00 UTC)
# Runs 1 hour after schedulers fire (08:00 WAT) to verify they ran
0 8 * * * $CRON_ENV $SCRIPTS_DIR/check-schedulers.sh >> $LOG_DIR/scheduler-check.log 2>&1

# Log rotation: keep last 7 days of logs (runs daily at 02:00 UTC)
0 2 * * * find $LOG_DIR -name "*.log" -mtime +7 -delete 2>/dev/null
EOF
)

echo "$NEW_CRON" | crontab -

echo ""
echo "✅ Cron jobs installed:"
echo ""
crontab -l | grep -A1 "SchoolPay" || crontab -l | tail -10
echo ""
echo "════════════════════════════════════════"
echo "  Verify cron is running:"
echo "  crontab -l"
echo ""
echo "  Watch live logs:"
echo "  tail -f $LOG_DIR/healthcheck.log"
echo "  tail -f $LOG_DIR/scheduler-check.log"
echo ""
echo "  Test healthcheck manually:"
echo "  SLACK_WEBHOOK=$SLACK_WEBHOOK \\"
echo "  DEPLOY_DIR=$DEPLOY_DIR \\"
echo "  API_URL=$API_URL \\"
echo "  $SCRIPTS_DIR/healthcheck.sh"
echo "════════════════════════════════════════"
