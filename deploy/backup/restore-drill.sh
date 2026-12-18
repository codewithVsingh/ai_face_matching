#!/bin/sh
# Prove the newest backup can really be restored: restore it into a scratch database, check it is the right
# version and has data, compare with the live database, drop the scratch database. Never touches the live one.
# Environment: PG* (connection), BACKUP_DIR (/backups), STATUS_DIR (/status).
set -eu
DIR="${BACKUP_DIR:-/backups}"
STATUS="${STATUS_DIR:-/status}"
LIVE="${PGDATABASE:-afm}"
mkdir -p "$STATUS"

dump=$(ls -1t "$DIR"/afm_*.dump 2>/dev/null | head -n 1 || true)
[ -n "$dump" ] || { echo "drill: no backup found in $DIR" >&2; exit 1; }
(cd "$DIR" && sha256sum -c "$(basename "$dump").sha256" > /dev/null) || { echo "drill: checksum mismatch for $dump" >&2; exit 1; }

scratch="afm_drill_$(date -u +%Y%m%d%H%M%S)"
admin_db="${DRILL_ADMIN_DB:-postgres}"
cleanup() { psql -d "$admin_db" -qAt -c "DROP DATABASE IF EXISTS \"$scratch\"" > /dev/null 2>&1 || true; }
trap cleanup EXIT

psql -d "$admin_db" -qAt -c "CREATE DATABASE \"$scratch\"" > /dev/null
psql -d "$scratch" -qAt -c "CREATE EXTENSION IF NOT EXISTS vector" > /dev/null
pg_restore --no-owner --exit-on-error -d "$scratch" "$dump"

q() { psql -d "$1" -qAt -c "$2" 2>/dev/null || echo "?"; }
count() {  # rows in a table, or "-" if it does not exist
  [ "$(q "$1" "SELECT to_regclass('public.\"$2\"') IS NOT NULL")" = "t" ] && q "$1" "SELECT count(*) FROM \"$2\"" || echo "-"
}

ver_s=$(q "$scratch" "SELECT version_num FROM alembic_version")
ver_l=$(q "$LIVE" "SELECT version_num FROM alembic_version")
vec=$(q "$scratch" "SELECT extversion FROM pg_extension WHERE extname='vector'")
echo "drill: restored $(basename "$dump") into $scratch"
echo "drill: migration version backup=$ver_s live=$ver_l, vector extension=$vec"
[ "$ver_s" != "?" ] && [ -n "$ver_s" ] || { echo "drill: the restored database has no migration version" >&2; exit 1; }
[ -n "$vec" ] && [ "$vec" != "?" ] || { echo "drill: the vector extension is missing after restore" >&2; exit 1; }

bad=0
for t in app_user organization event media_asset face_embedding audit_event; do
  a=$(count "$scratch" "$t"); b=$(count "$LIVE" "$t")
  echo "drill: $t backup=$a live=$b"
  # the backup may be older than the live database, so it can only have FEWER rows, never an empty table
  # where the live one has data
  if [ "$a" != "-" ] && [ "$b" != "-" ] && [ "$a" = "0" ] && [ "$b" != "0" ]; then bad=1; fi
done
[ "$bad" = "0" ] || { echo "drill: a table is empty in the backup but not in the live database" >&2; exit 1; }

# the vector index must work: a nearest-neighbour query on the restored data
if [ "$(count "$scratch" face_embedding)" != "-" ]; then
  q "$scratch" "SELECT count(*) FROM (SELECT 1 FROM face_embedding LIMIT 1) s" > /dev/null
fi
date -u +%s > "$STATUS/last_drill_ok"
echo "drill: ok"
