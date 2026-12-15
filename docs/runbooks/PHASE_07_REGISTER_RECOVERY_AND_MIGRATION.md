# Deletion register (D8), restore procedure, S3 credential rotation, migration 0005

## 1. The deletion / revocation register

* Location: `AFM_REGISTER_DIR` (default `<repo>/register`, git-ignored). **Put it on a different volume
  from the database and the object store and back it up on its own, tighter schedule.** Production:
  append-only / object-lock storage.
* Key: `AFM_REGISTER_KEY` (>= 32 chars; required outside `dev`; in dev a key is generated in
  `<register dir>/.register_key`). Keep it out of the database and out of the register backups' reach.
  Rotating the key invalidates old records, so only rotate after `afm register verify` is clean and the
  database has applied everything (then re-run `afm register backfill`).
* Each fact is one HMAC-signed JSON file of identifiers only. Kinds: `asset_deleted`, `event_deleted`,
  `grant_revoked`, `consent_withdrawn`, `guest_session_ended`, `user_sessions_revoked`.
* **Fail closed:** an unreadable register, a record with a bad MAC, a record not yet reconciled, or a
  record the database had applied that is now missing -> every guest request returns `503
  {"code":"reconciliation_pending"}`. Staff are not blocked. Deleting content when the register cannot be
  written returns `503 register_unavailable` and deletes nothing; revocations and withdrawals still
  proceed (privacy actions are never blocked) and are healed by `afm register backfill`.

### Commands (run from `backend/`, against the intended database)

```
afm register status            # open/closed, pending, missing, invalid
afm register verify            # read-only integrity check of every record
afm register reconcile         # apply pending records (idempotent; the worker also does it every 30 s)
afm register backfill          # re-write records for facts the DB knows but the register lacks
afm register ack-missing --yes # operator accepts that records were lost (after investigation)
```

### Checkpoint additions (Phase 08 checkpoint, 2026-12-15)

* **Spool** (`AFM_REGISTER_SPOOL_DIR`, default `<repo>/register_spool`, git-ignored; put it on a different volume): when the register
  cannot be written, the signed record is kept in the spool instead. Spooled records count as register records (a restored older
  database is therefore *pending*, not silently valid), reconciliation applies them, and the worker moves them into the register once it
  is back (`register.flush_spool`). Only if the register **and** the spool are both unwritable is a revocation/withdrawal not recorded
  (logged as an error; `afm register backfill` repairs it as long as the live database still has the fact).
* **Staff sessions during a restore:** `current_user` refuses any staff session that a recorded password change ended, even before
  reconciliation, while staff are *not* locked out (new sign-ins work; the session that changed the password survives). If the register
  itself is unreadable this one check is skipped (logged) rather than locking everyone out.
* **Dev origins:** with `AFM_ENV=dev`, `localhost` and `127.0.0.1` count as the same origin for the CSRF check.

## 2. Restoring an older backup (procedure)

1. Stop the API and worker. 2. Restore the database dump and the object backup. 3. **Do not** restore an
older register over the live one (the live register is the newer truth). 4. Start the API: guests get
`503 reconciliation_pending`. 5. Start the worker (or run `afm register reconcile`): deleted photos'
rows and every object (originals, thumbnails, previews, watermarked, ZIPs, face data, matches) are
removed again, revoked links/withdrawn consents/ended sessions are re-applied, orphans resurrected by an
object restore are not adopted (`afm storage adopt-orphans` skips registered deletions; the rest stay
hidden in Trash). 6. `afm register status` shows `open`; guests are let in. If reconciliation keeps
failing the gate stays closed - fix the cause (storage unreachable, bad record) rather than bypassing.

Evidence of the full drill (real `pg_dump`/`pg_restore`, object-directory restore, hard kill during
reconcile, register offline): `docs/phases/evidence/phase07_d8_recovery.json`; script
`backend/scripts/phase07_d8_recovery.py` (uses disposable database `afm_p7_d8` and temp dirs; refuses
any other target).

## 3. Rotating the local S3 development credentials

Done once in Phase 7 (2026-12-15). Procedure (never paste the values anywhere):
1. Generate a new random key id + secret into a temporary env file outside the repo.
2. `docker compose --env-file <that file> --profile s3 up -d --force-recreate s3` (same named volume,
   objects preserved).
3. Put the same values in the git-ignored `.env.local` (`AFM_STORAGE_LOCAL_S3_*`), delete the temp file.
4. Verify the old credentials are rejected and the new ones list the bucket; restart API/worker so they
   pick up the new values.
For a cloud provider: create a second key, switch the app to it, verify, then delete the old key in the
provider console (see `PHASE_06_CLOUD_PROVIDER_VALIDATION.md`).

## 4. Migration 0005 (`rate_limit_counter`, `register_applied`) - NOT applied to `afm`

Additive only: two new tables. The new application code **requires** it (login, guest access and the
guest gate read these tables), so apply it **before** starting the new code on `afm`. The old running
API/worker (pre-Phase 7 code) keep working against 0004 until then.

```
# 1. stop API and worker (owner's processes)
# 2. backup
docker exec afm_db pg_dump -U <user> -Fc afm > <backup dir outside repo>/afm_<date>_rev0004.dump
# 3. upgrade
cd backend && .venv/Scripts/alembic upgrade head      # 0004 -> 0005
# 4. start new API + worker, then run `afm register backfill` ONCE: it seeds the register with the
#    revocations, withdrawals, ended sessions and permanent deletions (from the deletion records) that
#    were made before Phase 7, so a later restore cannot bring those back either.
```
Rollback: `alembic downgrade 0004` (drops the two tables; no data in them is needed by 0004), or restore
the dump. Tested on disposable databases only (`tests/test_migration_0004.py::test_0005_...`, and as the
first step of the D8 drill). **Needs the owner's explicit approval before it touches `afm`.**
