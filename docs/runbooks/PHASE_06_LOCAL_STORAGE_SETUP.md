# Runbook: local storage setup (Phase 6)

Goal: run the platform on your machine with either the legacy local-disk storage (default, nothing to
set up) or a **disposable local S3-compatible store** so signed-URL and multipart uploads can be
exercised end to end. Nothing here touches a cloud account.

## 0. Rules

* This is a **substitute**, not MinIO and not a cloud provider. Passing here proves the application
  logic, not IDrive e2 or Backblaze B2 behaviour.
* Use a **disposable database** for experiments. Never run migrations or tests against the database
  that holds your real local data (`afm`) unless you mean to. The test suite creates and drops its own
  `afm_test` database.
* Secrets live in `.env.local` (git-ignored). Never paste them into chats, issues or reports.

## 1. Default mode (no S3)

Nothing to do. `AFM_STORAGE_DEFAULT_PROVIDER=local` (the default) keeps the Phase 2-5 behaviour:
files under `storage/`, uploads through the classic multipart form endpoint. The portal detects that
direct upload is unavailable (`404/405/direct_upload_unavailable`) and falls back automatically.

## 1b. Before you restart your normal dev API or worker on this code

Even in default mode the new code needs migration `0004` (the models name new columns). Your persistent
database `afm` was **left at revision 0003** by Phase 6, and the API/worker processes started before
Phase 6 run without `--reload`, so they have the old code loaded (treat them as stale: a module they
import for the first time later would come from the new files). Restart both when you switch:

```bash
docker exec afm_db pg_dump -U afm -Fc afm > afm-before-0004.dump     # keep this file out of git
cd backend && .venv\Scripts\python.exe -m alembic upgrade head          # 0003 -> 0004 (additive)
# then restart the API and the worker
```

`alembic downgrade 0003` undoes it (tested with data in `tests/test_migration_0004.py`). Existing photos
stay on the `local` provider and keep working. Do this only when you decide to; Phase 6 itself never ran
a migration against `afm`.

## 2. Start the local S3-compatible store

```bash
docker compose --profile s3 up -d afm_s3        # binds 127.0.0.1:19000 only
docker compose --profile s3 ps                    # healthy?
```

The service uses the image pinned in `docker-compose.yml` (a MinIO-compatible fork; see
`docs/THIRD_PARTY_NOTICES.md`). Its root credentials come from `.env.local`:

```
AFM_STORAGE_LOCAL_S3_ENDPOINT=http://127.0.0.1:19000
AFM_STORAGE_LOCAL_S3_REGION=us-east-1
AFM_STORAGE_LOCAL_S3_BUCKET=<your disposable bucket>
AFM_STORAGE_LOCAL_S3_ACCESS_KEY_ID=<random, local only>
AFM_STORAGE_LOCAL_S3_SECRET_ACCESS_KEY=<random, local only>
AFM_STORAGE_LOCAL_S3_ADDRESSING=path
```

Create the bucket once (private, no anonymous policy):

```bash
backend/.venv/Scripts/python.exe -c "from app.storage.providers import build_registry as b; s=b().for_backend('local_s3'); import boto3; s._c.create_bucket(Bucket=s.bucket)"
```

CORS for the browser (needed so a page on the portal origin can PUT and read the `ETag`): set the
server-wide CORS variables of the container to your portal origin(s) and expose `ETag`; see the
`afm_s3` service in `docker-compose.yml`. Check it with the certification script (below), which
inspects a real cross-origin PUT response.

## 3. Choose where new uploads go

```bash
# .env.local
AFM_STORAGE_DEFAULT_PROVIDER=local_s3      # new objects go to the local S3 store
# AFM_STORAGE_DEFAULT_PROVIDER=local       # back to the legacy disk store
```

Existing photos keep working whichever you choose: each object remembers the provider that holds it.
If you disable a provider (`AFM_STORAGE_DISABLED_PROVIDERS=local_s3`) its photos become unavailable
(they fail closed with 503) until you enable it again; nothing silently reads from another place.

## 4. Verify the store and the app

```bash
cd backend
.venv/Scripts/python.exe scripts/phase6_cloud_cert.py --provider local_s3 --run     # 11 checks, ~15 s
.venv/Scripts/python.exe -m pytest tests/storage tests/uploads -q                   # contract + upload suites
```

The certification script writes only under random `v1/<uuid>/...` keys, deletes everything it
created (all versions) and proves the prefix is empty before exiting.

## 5. Seed data and benchmarks (synthetic only)

```bash
cd backend
.venv/Scripts/python.exe scripts/phase6_seed.py --out D:/scratch/bench100 --count 100 --multipart-mb 40
.venv/Scripts/python.exe scripts/phase6_benchmark.py --api http://127.0.0.1:8011 \
      --images D:/scratch/bench100 --count 100 --concurrency 4 --mode direct \
      --multipart D:/scratch/bench100/synthetic_multipart_40mb.jpg --label direct-100 --json-out bench.json
```

* `phase6_seed.py` refuses an output folder inside a git working tree unless it is git-ignored, so
  fixtures cannot be committed by accident. Images are generated gradients/shapes/noise - never real
  photographs, never faces, never screenshots.
* `phase6_benchmark.py` refuses any API host that is not loopback/private, registers a throw-away
  account, and prints **measured** numbers only. Run it against your own throw-away API/database
  (own port, own `AFM_DATABASE_URL`), not against your everyday dev server.

## 5b. Running a second, disposable stack next to your dev stack

```bash
# database
docker exec afm_db psql -U afm -d postgres -c "CREATE DATABASE afm_phase6_e2e"
# schema
set AFM_DATABASE_URL=postgresql+psycopg://afm:<password>@127.0.0.1:54329/afm_phase6_e2e
backend/.venv/Scripts/alembic -c backend/alembic.ini upgrade head
# api + worker on their own port
set AFM_STORAGE_DEFAULT_PROVIDER=local_s3
backend/.venv/Scripts/python.exe -m uvicorn app.main:app --port 8011
backend/.venv/Scripts/python.exe -m app.worker
# portal against that api
set AFM_API_URL=http://127.0.0.1:8011 && pnpm --dir portal dev --port 5180
```

Stop only the processes you started; drop the database when done.

## 6. Housekeeping commands

```bash
afm storage cleanup                 # dry run: lists orphaned staging/unreferenced objects, deletes nothing
afm storage cleanup --apply         # deletes, only under v1/, after the grace period, re-checking each key
afm storage purge-trash             # dry run; --apply purges trashed photos (manual, R1)
afm storage regenerate              # rebuild missing/stale derivatives
afm usage reconcile                 # ledger vs live rows
afm queue stats                     # job counts, oldest queued age, p50/p95, failures by code
```

These use the application database from your environment. Point `AFM_DATABASE_URL` at the database
you mean before running them, and read the dry-run output first.

## 7. Stop and clean up

```bash
docker compose --profile s3 stop afm_s3         # keeps data
docker compose --profile s3 rm -f afm_s3        # removes the container
docker volume ls | findstr afm                  # remove the s3 volume only if the data is disposable
```
