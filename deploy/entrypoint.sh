#!/bin/sh
# One image, several jobs:  api | worker | migrate | monitor | <any afm command>
set -eu
cd /app/backend
case "${1:-api}" in
  api)
    # a few processes: the sync endpoints run in threads, and the shared limits live in the database
    exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers "${AFM_API_WORKERS:-2}" \
      --no-server-header --no-access-log
    ;;
  worker)
    exec python -m app.worker
    ;;
  migrate)
    exec alembic upgrade head
    ;;
  monitor)
    exec afm ops watch --every "${AFM_MONITOR_SECONDS:-300}"
    ;;
  *)
    exec afm "$@"
    ;;
esac
