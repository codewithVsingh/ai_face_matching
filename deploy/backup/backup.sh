#!/bin/sh
# One backup: a custom-format dump of the whole database, checked to be readable, plus the deletion register.
# Environment: PG* (connection), BACKUP_DIR (/backups), STATUS_DIR (/status), BACKUP_RETENTION_DAYS (30).
set -eu
DIR="${BACKUP_DIR:-/backups}"
STATUS="${STATUS_DIR:-/status}"
KEEP_DAYS="${BACKUP_RETENTION_DAYS:-30}"
MIN_KEEP=7   # whatever the age, the newest seven dumps are never pruned
REGISTER="${REGISTER_DIR:-/register}"
mkdir -p "$DIR" "$STATUS"

ts=$(date -u +%Y%m%d_%H%M%S)
final="$DIR/afm_${ts}.dump"
part="$DIR/.afm_${ts}.dump.partial"
trap 'rm -f "$part"' EXIT

pg_dump --format=custom --compress=6 --no-owner --file="$part"
# a dump that cannot be listed is not a backup
pg_restore --list "$part" > /dev/null
test "$(wc -c < "$part")" -gt 1024
mv "$part" "$final"
(cd "$DIR" && sha256sum "afm_${ts}.dump" > "afm_${ts}.dump.sha256")

# the deletion register is a separate, small folder: it lets a restore re-apply deletions made after the dump
if [ -d "$REGISTER" ] && [ -n "$(ls -A "$REGISTER" 2>/dev/null)" ]; then
  tar -C "$REGISTER" -czf "$DIR/register_${ts}.tar.gz" .
fi

# retention: delete what is older than KEEP_DAYS, but never the newest MIN_KEEP dumps
n=0
for f in $(ls -1t "$DIR"/afm_*.dump 2>/dev/null); do
  n=$((n + 1))
  [ "$n" -le "$MIN_KEEP" ] && continue
  if [ -n "$(find "$f" -mtime +"$KEEP_DAYS" -print)" ]; then
    base="${f%.dump}"; stamp="${base##*afm_}"
    rm -f "$f" "$f.sha256" "$DIR/register_${stamp}.tar.gz"
  fi
done

date -u +%s > "$STATUS/last_ok"
rm -f "$STATUS/last_fail"
echo "backup ok: afm_${ts}.dump ($(wc -c < "$final") bytes)"
echo "$final"
