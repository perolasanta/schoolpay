#!/bin/bash
# scripts/check-schedulers.sh
#
# Verifies that SchoolPay's Python background schedulers ran successfully.
# Checks both:
#   1. subscription_scheduler_loop  — penalty + suspension checks
#   2. overdue_reminder_loop        — daily SMS reminders to debtors
#
# Strategy: schedulers log a heartbeat line to stdout each time they run.
# This script checks the backend container logs for that line today.
# If the log line is missing after the expected run time, Slack alert fires.
#
# Run at 09:00 WAT daily (08:00 WAT is when schedulers run).
# Cron: 0 8 * * * — set up by setup-cron.sh

set -euo pipefail

SLACK_WEBHOOK="${SLACK_WEBHOOK:-}"
DEPLOY_DIR="${DEPLOY_DIR:-/home/schoolpay/schoolpay}"
STATE_DIR="/tmp/schoolpay_monitor"
mkdir -p "$STATE_DIR"

TODAY=$(date '+%Y-%m-%d')
TIMESTAMP=$(date '+%Y-%m-%d %H:%M:%S WAT')

send_slack() {
  local COLOR="$1" TITLE="$2" MESSAGE="$3"
  if [ -z "$SLACK_WEBHOOK" ]; then
    echo "[SLACK $COLOR] $TITLE: $MESSAGE"
    return
  fi
  curl -s -X POST "$SLACK_WEBHOOK" \
    -H "Content-Type: application/json" \
    -d "{
      \"attachments\": [{
        \"color\": \"$COLOR\",
        \"title\": \"$TITLE\",
        \"text\": \"$MESSAGE\",
        \"footer\": \"SchoolPay Scheduler Monitor · $TIMESTAMP\"
      }]
    }" > /dev/null
}

# ── Fetch today's backend logs ────────────────────────────────
# --since: last 4 hours catches a scheduler that ran at 08:00
LOGS=$(docker logs schoolpay_backend --since="4h" 2>&1 || echo "")

if [ -z "$LOGS" ]; then
  send_slack "warning" \
    "⚠️ Scheduler Check Failed" \
    "Could not read backend container logs.\nContainer may be stopped.\nRun: \`docker compose ps\`"
  exit 1
fi

# ── Check subscription scheduler ─────────────────────────────
# Your subscription_scheduler_loop should log something like:
#   "subscription_scheduler: cycle complete"
# Adjust the grep pattern to match your actual log output.

SUBSCRIPTION_PATTERN="subscription_scheduler"
OVERDUE_PATTERN="overdue_reminder"

check_scheduler() {
  local NAME="$1"
  local PATTERN="$2"
  local STATE_KEY="scheduler_${NAME}_${TODAY}"
  local STATE_FILE="$STATE_DIR/$STATE_KEY"

  if echo "$LOGS" | grep -qi "$PATTERN"; then
    # Found — scheduler ran successfully
    if [ -f "$STATE_FILE" ]; then
      send_slack "good" \
        "✅ Scheduler Recovered: $NAME" \
        "$NAME ran successfully today after previously being missing."
      rm -f "$STATE_DIR/scheduler_${NAME}_"*
    fi
  else
    # Not found in logs — scheduler may have missed its run
    if [ ! -f "$STATE_FILE" ]; then
      send_slack "warning" \
        "⚠️ Scheduler May Have Missed Run: $NAME" \
        "No log output found for *$NAME* in the last 4 hours.\n\nExpected pattern: \`$PATTERN\`\n\nCheck manually:\n\`docker logs schoolpay_backend --since=6h 2>&1 | grep $PATTERN\`\n\nIf this is the first run of the day and it's before 09:00 WAT, this alert may be a false positive."
      touch "$STATE_FILE"
    fi
  fi
}

check_scheduler "subscription_scheduler" "$SUBSCRIPTION_PATTERN"
check_scheduler "overdue_reminder" "$OVERDUE_PATTERN"

# ── Check scheduler log format in your backend ────────────────
# Make sure your subscription_service.py logs these patterns.
# In subscription_scheduler_loop():
#
#   import logging
#   logger = logging.getLogger(__name__)
#
#   async def subscription_scheduler_loop(stop_event):
#       while not stop_event.is_set():
#           await asyncio.sleep(until_next_run())
#           try:
#               await apply_late_penalties()
#               await suspend_overdue_schools()
#               logger.info("subscription_scheduler: cycle complete")   # ← THIS LINE
#           except Exception as e:
#               logger.error(f"subscription_scheduler: error — {e}")
#
#   async def overdue_reminder_loop(stop_event):
#       while not stop_event.is_set():
#           await asyncio.sleep(until_next_run())
#           try:
#               await send_overdue_reminders()
#               logger.info("overdue_reminder: cycle complete")          # ← THIS LINE
#           except Exception as e:
#               logger.error(f"overdue_reminder: error — {e}")
