#!/bin/sh
# Runs forever: one backup a day at BACKUP_HOUR_UTC:30, a restore drill after the Sunday backup, an off-site
# copy when it is configured. A failed backup is retried every 15 minutes and logged loudly; the monitor
# (`afm ops watch`) turns a stale "last_ok" into an alert.
set -u
HOUR="${BACKUP_HOUR_UTC:-21}"
STATUS="${STATUS_DIR:-/status}"
mkdir -p "$STATUS"

next_wait() {  # seconds until the next HOUR:30 UTC
  now=$(date -u +%s)
  today=$(date -u -d "$(date -u +%F) $HOUR:30:00" +%s)
  [ "$today" -gt "$now" ] && echo $((today - now)) || echo $((today + 86400 - now))
}

once() {
  out=$(/usr/local/bin/backup.sh 2>&1) || { echo "BACKUP FAILED: $out" >&2; date -u +%s > "$STATUS/last_fail"; return 1; }
  echo "$out" | head -n -1
  dump=$(echo "$out" | tail -n 1)
  if [ -n "${BACKUP_S3_ENDPOINT:-}" ] && [ -n "${BACKUP_S3_BUCKET:-}" ]; then
    if python3 /usr/local/bin/offsite.py "$dump"; then date -u +%s > "$STATUS/last_offsite_ok"; else echo "OFF-SITE COPY FAILED" >&2; return 1; fi
  fi
  # a drill after the Sunday backup, and right after the very first backup so a new installation proves it early
  if [ "$(date -u +%u)" = "7" ] || [ ! -f "$STATUS/last_drill_ok" ]; then
    /usr/local/bin/restore-drill.sh || { echo "RESTORE DRILL FAILED" >&2; return 1; }
  fi
  return 0
}

# first start: take one right away so a new installation is never without a backup
while true; do
  if once; then
    sleep "$(next_wait)"
  else
    sleep 900
  fi
done
