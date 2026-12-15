# Runbook: migrating the persistent development database (`afm`) from revision 0003 to 0004

Status: **executed on `afm` on 2026-12-15 with the owner's approval (0003 -> 0004, see `PHASE_06_5_FINAL_CHECKPOINT.md`).** The text below is kept as the procedure; two Windows notes from the real run: with Git Bash set `MSYS_NO_PATHCONV=1` and pass `D:/...` (not `/d/...`) paths to `docker cp`.
Originally: prepared and rehearsed on disposable databases. Run it only after you have decided to (it needs your explicit go-ahead; the
API and worker you started on 2026-12-14 must be stopped by you, or by someone you ask).

Written for: the project owner, working on Windows with PowerShell and Docker Desktop.

## 0. What this is and what it is not

* `afm` (Docker container `afm_db`, host port 54329) is at Alembic revision **0003** (read-only check on
  2026-12-15: 1 workspace, 1 user, 1 event, 0 photos, 0 stored objects, 8 audit rows, 5 login
  sessions, 9.5 MB). The `storage/` folder is empty. **No photograph is at risk.**
* Revision **0004** (Phase 6) is *additive*: four new tables, new nullable or defaulted columns, two
  new CHECK constraints, one partial index, one foreign key. It renames, drops and rewrites nothing.
  It runs inside one transaction (PostgreSQL DDL is transactional), so a failure leaves 0003 intact.
* It does **not** move any file and does not need any cloud account. After it, new uploads still go to
  the local disk unless you configure another provider.
* Until `afm` is migrated, **do not start the API or the worker from the current source tree**: the
  models name columns that `afm` does not have yet, and every query on those tables would fail.
  The API (port 8000) and worker you already have running hold the *old* code in memory (no
  `--reload`); they keep working, but they cannot be restarted on the new code before the migration.

## 1. Before you start (checklist)

- [ ] You have decided to migrate `afm` now (not just rehearse).
- [ ] The new source is where you want it (reviewed and, if you wish, committed; the migration file is
      `backend/alembic/versions/0004_phase_6_storage_uploads_usage_migrations.py`).
- [ ] The database container is healthy: `docker ps --filter name=afm_db` shows `healthy`.
- [ ] You know the process ids of **your** API, worker and (if running) Vite, and you will stop them
      yourself. Nothing below stops processes for you.
- [ ] Disk space: the dump of `afm` is about 1 MB today (the rehearsal's 1,800-photo database was
      0.56 MB compressed). Keep backups **outside** the repository.

## 2. Stop the writers

Stop the API and the worker (by their process ids; for example `Stop-Process -Id <pid>`). Nothing may
write while the backup is taken and while the migration runs. The portal's dev server may keep running.

## 3. Back up, then prove the backup

```powershell
$bk = "D:\qa_learning\Event_Photo_Platform\backups"      # outside the repository
New-Item -ItemType Directory -Force $bk | Out-Null
$stamp = Get-Date -Format yyyyMMdd-HHmmss

# 3a. dump inside the container (custom format = compressed, restorable table by table)
docker exec afm_db pg_dump -U afm -Fc -d afm -f /tmp/afm_pre0004.dump
docker cp afm_db:/tmp/afm_pre0004.dump "$bk\afm_${stamp}_rev0003.dump"
docker exec afm_db rm /tmp/afm_pre0004.dump
Get-Item "$bk\afm_${stamp}_rev0003.dump" | Select-Object Name, Length      # must not be 0 bytes

# 3b. record what the database holds now (row counts of every table)
docker exec afm_db psql -U afm -d afm -At -c "select relname||'|'||n_live_tup from pg_stat_user_tables order by 1" > "$bk\afm_${stamp}_counts_before.txt"
docker exec afm_db psql -U afm -d afm -At -c "select version_num from alembic_version"     # expect 0003
```

`n_live_tup` is an estimate; for exact numbers use `select count(*)` per table (the database is tiny).

**Prove the backup restores** (restoring into a scratch database, never over `afm`):

```powershell
docker cp "$bk\afm_${stamp}_rev0003.dump" afm_db:/tmp/verify.dump
docker exec afm_db psql -U afm -d postgres -c "create database afm_verify"
docker exec afm_db pg_restore -U afm -d afm_verify --no-owner /tmp/verify.dump
docker exec afm_db psql -U afm -d afm_verify -At -c "select version_num from alembic_version" -c "select count(*) from app_user" -c "select count(*) from event" -c "select count(*) from media_asset"
# expect: 0003, 1, 1, 0  (the same as afm)
docker exec afm_db psql -U afm -d postgres -c "drop database afm_verify"
docker exec afm_db rm /tmp/verify.dump
```

Do not continue until the scratch restore shows the same revision and counts.

## 4. Migrate

```powershell
cd D:\qa_learning\Event_Photo_Platform\ai_face_matching\backend
.\.venv\Scripts\alembic current                 # expect: 0003
.\.venv\Scripts\alembic upgrade head            # expect: Running upgrade 0003 -> 0004, phase 6 ...
.\.venv\Scripts\alembic current                 # expect: 0004 (head)
.\.venv\Scripts\alembic check                   # expect: No new upgrade operations detected.
```

Expected duration: well under a second on this database (rehearsal: 0.2 s for 1,800 photos).

## 5. Verify

```powershell
docker exec afm_db psql -U afm -d afm -At -c "select count(*) from app_user" -c "select count(*) from event" -c "select count(*) from media_asset" -c "select count(*) from upload_session"
# expect: 1, 1, 0, 0
```

Then start the API and the worker from the new source, sign in, open the event, upload one photo, move
it to the trash and restore it (Photos tab, then Trash tab). The same flow was rehearsed on a
1,800-photo disposable database (`docs/phases/PHASE_06_5_DATABASE_MIGRATION_READINESS.md`).

## 6. Roll back (choose one)

**A. Downgrade the schema** (`alembic downgrade 0003`). Only sensible while nothing from Phase 6 has been
used. Since Phase 6.5 the downgrade **refuses** (before changing anything) when it would discard
Phase 6 data, and says what it found:

* trashed photos (the trash marker would be lost; the photos stay hidden from guests because trashing
  also hid them, but they would reappear in the ordinary photo list);
* objects stored on an S3 provider (they would lose their `bucket`, so the application could no longer
  find them);
* unfinished upload sessions (their staged objects become orphans).

Everything else Phase 6 created (finished upload sessions, the usage ledger, storage migrations,
quotas, camera metadata, processing timestamps) is **discarded by a downgrade**. If you are sure,
set `AFM_ALLOW_LOSSY_DOWNGRADE=1` for that one command, after a fresh backup:

```powershell
$env:AFM_ALLOW_LOSSY_DOWNGRADE = "1"; .\.venv\Scripts\alembic downgrade 0003; Remove-Item Env:AFM_ALLOW_LOSSY_DOWNGRADE
```

**B. Restore the backup** (loses everything written after the backup was taken):

```powershell
docker exec afm_db psql -U afm -d postgres -c "drop database afm with (force)"
docker exec afm_db psql -U afm -d postgres -c "create database afm"
docker cp "$bk\afm_${stamp}_rev0003.dump" afm_db:/tmp/restore.dump
docker exec afm_db pg_restore -U afm -d afm --no-owner /tmp/restore.dump
docker exec afm_db rm /tmp/restore.dump
```

(`create database afm` also needs the `vector` extension; the dump contains `CREATE EXTENSION`, which
`pg_restore` replays. If it complains, run `docker exec afm_db psql -U afm -d afm -c "create extension if not exists vector"` first.)

## 7. What this runbook does not cover

* A hosted database: not authorized and not rehearsed. The same steps apply, with the provider's
  backup mechanism, a maintenance window, and a restore test on a copy first.
* Moving existing photos to another provider (`afm storage migrate ...`): a separate, later decision.
* Old code on the new schema (running the **Phase 5** build against revision 0004): not tested,
  because the Phase 5 commit (`HEAD`) cannot start without the untracked `app/storage` package.
  Additive changes make it likely to work, but treat it as unverified.
