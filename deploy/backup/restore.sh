#!/bin/sh
# Restore a backup into a NEW database (never over the live one). After checking it, point the stack at it
# or rename databases while the API and worker are stopped. See deploy/README.md "Restoring".
#   restore.sh /backups/afm_YYYYMMDD_HHMMSS.dump afm_restored
set -eu
dump="${1:?usage: restore.sh <dump file> <new database name>}"
target="${2:?usage: restore.sh <dump file> <new database name>}"
case "$target" in *[!a-zA-Z0-9_]*) echo "the database name may contain letters, digits and _ only" >&2; exit 2;; esac
(cd "$(dirname "$dump")" && sha256sum -c "$(basename "$dump").sha256") || { echo "checksum mismatch: refusing" >&2; exit 1; }
if [ "$(psql -d postgres -qAt -c "SELECT 1 FROM pg_database WHERE datname='$target'")" = "1" ]; then
  echo "database $target already exists: refusing to overwrite it" >&2; exit 1
fi
psql -d postgres -qAt -c "CREATE DATABASE \"$target\""
psql -d "$target" -qAt -c "CREATE EXTENSION IF NOT EXISTS vector"
pg_restore --no-owner --exit-on-error -d "$target" "$dump"
echo "restored into $target (migration version: $(psql -d "$target" -qAt -c 'SELECT version_num FROM alembic_version'))"
