#!/bin/bash
# scripts/healthcheck.sh
#
# Comprehensive health check for SchoolPay VPS.
# Runs every 5 minutes via cron.
# Sends Slack alert if anything is wrong.
# Sends a daily "all clear" at 08:05 WAT so you know it's working.
#
# Install:
#   chmod +x scripts/healthcheck.sh
#   Run: ./scripts/setup-cron.sh   (sets up all cron jobs automatically)
#
# Manual test:
#   SLACK_WEBHOOK=https://hooks.slack.com/... ./scripts/healthcheck.sh

set -euo pipefail

# ── Config ────────────────────────────────────────────────────
SLACK_WEBHOOK="${SLACK_WEBHOOK:-}"
DEPLOY_DIR="${DEPLOY_DIR:-/home/schoolpay/schoolpay}"
API_URL="${API_URL:-https://api.schoolpay.com.ng}"

# Thresholds
DISK_WARN_PCT=75
DISK_CRIT_PCT=90
MEM_WARN_PCT=80
MEM_CRIT_PCT=95

# State file — tracks which alerts have already been sent
# Prevents Slack spam: only alerts once per issue, then again when resolved
STATE_DIR="/tmp/schoolpay_monitor"
mkdir -p "$STATE_DIR"

# Daily heartbeat hour (WAT = UTC+1, so 07:05 UTC = 08:05 WAT)
HEARTBEAT_HOUR=7
HEARTBEAT_MINUTE=5

HOSTNAME=$(hostname)
TIMESTAMP=$(date '+%Y-%m-%d %H:%M:%S WAT')

# ── Slack helpers ─────────────────────────────────────────────

send_slack() {
  local COLOR="$1"    # good / warning / danger
  local TITLE="$2"
  local MESSAGE="$3"
  local EMOJI="$4"

  if [ -z "$SLACK_WEBHOOK" ]; then
    echo "[SLACK] $TITLE: $MESSAGE"
    return
  fi

  curl -s -X POST "$SLACK_WEBHOOK" \
    -H "Content-Type: application/json" \
    -d "{
      \"attachments\": [{
        \"color\": \"$COLOR\",
        \"title\": \"$EMOJI  $TITLE\",
        \"text\": \"$MESSAGE\",
        \"footer\": \"SchoolPay Monitor · $HOSTNAME · $TIMESTAMP\",
        \"ts\": $(date +%s)
      }]
    }" > /dev/null
}

alert_once() {
  # Only send an alert if we haven't already sent one for this issue.
  # Uses a state file. Clears when issue resolves.
  local KEY="$1"
  local COLOR="$2"
  local TITLE="$3"
  local MESSAGE="$4"
  local EMOJI="$5"
  local STATE_FILE="$STATE_DIR/$KEY"

  if [ ! -f "$STATE_FILE" ]; then
    send_slack "$COLOR" "$TITLE" "$MESSAGE" "$EMOJI"
    touch "$STATE_FILE"
  fi
}

resolve_alert() {
  # Send a resolved notification and clear state file.
  local KEY="$1"
  local TITLE="$2"
  local MESSAGE="$3"
  local STATE_FILE="$STATE_DIR/$KEY"

  if [ -f "$STATE_FILE" ]; then
    send_slack "good" "✅ Resolved: $TITLE" "$MESSAGE" "✅"
    rm -f "$STATE_FILE"
  fi
}

# ── Check: Docker containers ──────────────────────────────────

check_containers() {
  local CONTAINERS=("schoolpay_backend" "schoolpay_frontend" "schoolpay_super_admin" "schoolpay_n8n" "schoolpay_uptime_kuma")
  local FAILED=()

  for CONTAINER in "${CONTAINERS[@]}"; do
    STATUS=$(docker inspect --format='{{.State.Status}}' "$CONTAINER" 2>/dev/null || echo "missing")
    HEALTH=$(docker inspect --format='{{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}}' "$CONTAINER" 2>/dev/null || echo "missing")

    if [ "$STATUS" != "running" ]; then
      FAILED+=("$CONTAINER (status: $STATUS)")
    elif [ "$HEALTH" = "unhealthy" ]; then
      FAILED+=("$CONTAINER (unhealthy)")
    fi
  done

  if [ ${#FAILED[@]} -gt 0 ]; then
    local MSG="Container issues detected:\n"
    for F in "${FAILED[@]}"; do
      MSG+="• $F\n"
    done
    MSG+="\nRun: \`cd $DEPLOY_DIR && docker compose ps\`"
    alert_once "containers_down" "danger" "🚨 Container Down" "$MSG" "🚨"
  else
    resolve_alert "containers_down" "All Containers Running" "All Docker containers are healthy."
  fi
}

# ── Check: API health endpoint ────────────────────────────────

check_api() {
  local HTTP_CODE
  HTTP_CODE=$(curl -s -o /dev/null -w "%{http_code}" \
    --max-time 10 "$API_URL/health" 2>/dev/null || echo "000")

  if [ "$HTTP_CODE" != "200" ]; then
    alert_once "api_down" "danger" \
      "🚨 API Down" \
      "GET $API_URL/health returned HTTP $HTTP_CODE\n\nCheck: \`docker compose logs --tail=50 backend\`" \
      "🚨"
  else
    resolve_alert "api_down" "API Healthy" "$API_URL/health is responding normally."
  fi
}

# ── Check: Disk space ─────────────────────────────────────────

check_disk() {
  local DISK_PCT
  DISK_PCT=$(df / | awk 'NR==2 {print $5}' | tr -d '%')

  if [ "$DISK_PCT" -ge "$DISK_CRIT_PCT" ]; then
    alert_once "disk_critical" "danger" \
      "🚨 Disk Critical" \
      "Disk usage is at ${DISK_PCT}% (threshold: ${DISK_CRIT_PCT}%)\n\nClean up with:\n\`docker image prune -f\`\n\`docker volume prune -f\`" \
      "💾"
  elif [ "$DISK_PCT" -ge "$DISK_WARN_PCT" ]; then
    alert_once "disk_warning" "warning" \
      "⚠️ Disk Warning" \
      "Disk usage is at ${DISK_PCT}% (warning threshold: ${DISK_WARN_PCT}%)\nClean up soon to avoid service disruption." \
      "💾"
  else
    resolve_alert "disk_critical" "Disk Space OK" "Disk usage is now ${DISK_PCT}%."
    resolve_alert "disk_warning" "Disk Space OK" "Disk usage is now ${DISK_PCT}%."
  fi
}

# ── Check: Memory ─────────────────────────────────────────────

check_memory() {
  local MEM_TOTAL MEM_AVAIL MEM_PCT
  MEM_TOTAL=$(grep MemTotal /proc/meminfo | awk '{print $2}')
  MEM_AVAIL=$(grep MemAvailable /proc/meminfo | awk '{print $2}')
  MEM_PCT=$(( (MEM_TOTAL - MEM_AVAIL) * 100 / MEM_TOTAL ))

  if [ "$MEM_PCT" -ge "$MEM_CRIT_PCT" ]; then
    alert_once "mem_critical" "danger" \
      "🚨 Memory Critical" \
      "Memory usage at ${MEM_PCT}% (threshold: ${MEM_CRIT_PCT}%)\n\nTop consumers:\n\`docker stats --no-stream --format 'table {{.Name}}\t{{.MemUsage}}'\`" \
      "🧠"
  elif [ "$MEM_PCT" -ge "$MEM_WARN_PCT" ]; then
    alert_once "mem_warning" "warning" \
      "⚠️ Memory Warning" \
      "Memory usage at ${MEM_PCT}% (threshold: ${MEM_WARN_PCT}%)" \
      "🧠"
  else
    resolve_alert "mem_critical" "Memory OK" "Memory usage is now ${MEM_PCT}%."
    resolve_alert "mem_warning" "Memory OK" "Memory usage is now ${MEM_PCT}%."
  fi
}

# ── Check: SSL certificate expiry ────────────────────────────

check_ssl() {
  local DOMAINS=("app.schoolpay.com.ng" "admin.schoolpay.com.ng" "api.schoolpay.com.ng" "pay.schoolpay.com.ng")

  for DOMAIN in "${DOMAINS[@]}"; do
    local EXPIRY_DATE DAYS_LEFT
    EXPIRY_DATE=$(echo | openssl s_client -connect "$DOMAIN:443" -servername "$DOMAIN" 2>/dev/null \
      | openssl x509 -noout -enddate 2>/dev/null \
      | cut -d= -f2)

    if [ -z "$EXPIRY_DATE" ]; then
      alert_once "ssl_${DOMAIN//\./_}" "warning" \
        "⚠️ SSL Check Failed" \
        "Could not check SSL for $DOMAIN\nCertbot may need attention." \
        "🔒"
      continue
    fi

    DAYS_LEFT=$(( ( $(date -d "$EXPIRY_DATE" +%s) - $(date +%s) ) / 86400 ))

    if [ "$DAYS_LEFT" -le 7 ]; then
      alert_once "ssl_expiry_${DOMAIN//\./_}" "danger" \
        "🚨 SSL Expiring Soon" \
        "SSL for $DOMAIN expires in $DAYS_LEFT days!\n\nRenew: \`sudo certbot renew\`" \
        "🔒"
    elif [ "$DAYS_LEFT" -le 14 ]; then
      alert_once "ssl_warn_${DOMAIN//\./_}" "warning" \
        "⚠️ SSL Expiry Warning" \
        "SSL for $DOMAIN expires in $DAYS_LEFT days." \
        "🔒"
    else
      resolve_alert "ssl_expiry_${DOMAIN//\./_}" "SSL OK" "$DOMAIN cert valid for $DAYS_LEFT more days."
    fi
  done
}

# ── Daily heartbeat ───────────────────────────────────────────

send_heartbeat() {
  local CURRENT_HOUR CURRENT_MINUTE
  CURRENT_HOUR=$(date -u +%H)
  CURRENT_MINUTE=$(date -u +%M)

  # Send between 07:05–07:09 UTC (08:05–08:09 WAT)
  if [ "$CURRENT_HOUR" = "$(printf '%02d' $HEARTBEAT_HOUR)" ] && \
     [ "$CURRENT_MINUTE" -ge "$HEARTBEAT_MINUTE" ] && \
     [ "$CURRENT_MINUTE" -le "$((HEARTBEAT_MINUTE + 4))" ]; then

    local HEARTBEAT_FILE="$STATE_DIR/heartbeat_$(date -u +%Y%m%d)"
    if [ ! -f "$HEARTBEAT_FILE" ]; then
      local DISK_PCT MEM_PCT UPTIME_DAYS
      DISK_PCT=$(df / | awk 'NR==2 {print $5}' | tr -d '%')
      MEM_PCT=$(( ( $(grep MemTotal /proc/meminfo | awk '{print $2}') - \
                    $(grep MemAvailable /proc/meminfo | awk '{print $2}') ) \
                  * 100 / $(grep MemTotal /proc/meminfo | awk '{print $2}') ))
      UPTIME_DAYS=$(awk '{print int($1/86400)}' /proc/uptime)

      send_slack "good" \
        "✅ SchoolPay Daily Status" \
        "All systems operational.\n\n• Disk: ${DISK_PCT}%\n• Memory: ${MEM_PCT}%\n• VPS uptime: ${UPTIME_DAYS} days\n• Containers: $(docker compose -f $DEPLOY_DIR/docker-compose.yml ps --services --filter status=running 2>/dev/null | wc -l) running" \
        "🟢"

      touch "$HEARTBEAT_FILE"
      # Clean up yesterday's heartbeat file
      find "$STATE_DIR" -name "heartbeat_*" -mtime +1 -delete 2>/dev/null || true
    fi
  fi
}

# ── Run all checks ────────────────────────────────────────────

check_containers
check_api
check_disk
check_memory
check_ssl
send_heartbeat
