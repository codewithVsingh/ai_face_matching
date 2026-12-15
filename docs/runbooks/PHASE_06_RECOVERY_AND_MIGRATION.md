# Phase 6 runbook - recovery, migration and portability

Audience: the owner/operator. Every command here is a **dry run unless it says `--apply`**, and none of them is
scheduled: Phase 6 deletes nothing automatically (decision R1: retention is manual-only).

Commands run from `backend/` with the virtual environment active and the database/provider settings of the
environment you are operating on. Run them first against a disposable copy.

```
cd backend
.venv\Scripts\python.exe -m app.cli <command>
```

## 0. Two backups, not one

A database dump alone cannot restore photos, and a bucket alone cannot restore who owns them.

| What | Holds | Lost if you only have the other |
|---|---|---|
| PostgreSQL dump | users, events, albums, ownership, quota/usage ledger, **which object key belongs to which photo, the SHA-256 and size of each** | the bytes of every photo |
| Object store (versioned or copied) | original + derivative bytes under opaque keys | the mapping from key to event/album/owner and the integrity record |
| `afm storage manifest` export | private inventory: event, asset, kind, provider, bucket, key, version id, bytes, SHA-256, trashed flag - **no URLs, no credentials** | n/a - a convenience copy of the mapping |

Restoring both is what `phase6_restore_rehearsal.py` rehearses (section 5).

## 1. Accidental deletion

| Situation | What happens / what to do |
|---|---|
| Photo moved to trash (`POST /api/assets/{id}/trash` - **API only in Phase 6; the portal has no trash or restore screen**, backlog P6-B04) | It is hidden from guests and exports at once; the bytes are still stored. Restore it with `POST /api/assets/{id}/restore`. |
| Photo purged (the portal's **"Delete permanently"** button, `DELETE /api/assets/{id}`, or `afm storage purge-trash --apply`) | Row, derivatives and stored objects are gone, and a deletion tombstone prevents a late worker from re-creating them. **No undelete.** Recovery is only from your own DB/bucket backups. Note that the portal's only photo-delete control is this permanent one (existing behaviour, confirmed by a dialog). |
| Whole event deleted | Same as purge for each photo; recover from backups. |
| Bucket-side delete by someone with provider access | If the bucket is versioned, a delete leaves old versions (B2 always; IDrive e2 if enabled). Restore the version in the provider console, then run `afm storage cleanup` dry run to confirm nothing is flagged. The database still points at the key, so the photo reappears when the key does. |

`afm storage purge-trash --days N` is **dry run by default** and only ever acts when a human runs it with `--apply`.

## 2. Provider outage or credentials lost

Symptoms: `503 storage_unavailable` on uploads, `503` on a photo's file route, `provider_unavailable` in worker logs.
Behaviour (tested with a disabled/unconfigured provider): the system **fails closed** - an object recorded on a provider that is
disabled, unconfigured or whose configured bucket differs from the recorded bucket is *never* read from or written to another store.

1. Check `AFM_STORAGE_DISABLED_PROVIDERS` and the five provider variables. A bucket name different from what the object rows record is refused on purpose.
2. New uploads go to `AFM_STORAGE_DEFAULT_PROVIDER`. Changing that default affects **new** photos only; old photos keep reading from the provider
   they were written to (tested). So during an outage of the default provider, switch the default to a healthy one to keep accepting uploads.
3. Photos stay `processing`/`failed` with a retryable failure code while the store is down; the worker retries with backoff, and a photo can be
   re-queued with `POST /api/assets/{id}/retry`.
4. After recovery: `queue stats` (failures by code) and `usage reconcile` (ledger vs live rows).

## 3. Lost or damaged database

1. Restore the latest `pg_dump` into a new database (never over the damaged one).
2. Point a *staging* copy of the app at it and run `python -m app.cli usage reconcile` and `storage cleanup --provider P --org ID` (dry run).
3. **Orphans after restoring an old dump:** objects uploaded after the dump exist in the bucket but have no row. `cleanup` reports them as orphans
   (never deletes inside the grace period, and only under the managed `v1/` prefix). Do not `--apply` until you have decided you do not want those photos:
   they are the only copy of anything uploaded after the dump. A future tool to re-adopt them is not part of Phase 6 (backlog P6-B21).
4. Rows pointing at keys that no longer exist show up as read failures; `storage manifest` + a read-back (the restore rehearsal script) lists them.

## 4. Provider-to-provider migration (copy, verify, cut over, roll back)

The migration never deletes the source and the source is only ever read. Each object is read through this process, hashed while read
(must equal the recorded SHA-256 and size, so a corrupt source is never propagated), written to the destination under the **same key**, then
**read back from the destination and hashed again**.

```
python -m app.cli storage manifest --org <ORG_ID> --out manifest-before.json          # private; keep it out of git
python -m app.cli storage migrate plan --org <ORG_ID> --source local_s3 --dest b2    # creates the plan, copies nothing; prints the id
python -m app.cli storage migrate run --migration <ID> --batch 100                    # repeat until "remaining": 0 ; safe to interrupt/resume
python -m app.cli storage migrate status --migration <ID>
python -m app.cli storage migrate cutover --migration <ID>                            # only when every item is verified
python -m app.cli storage migrate rollback --migration <ID>                           # undo the cutover (needs the source objects)
```

States: `planned → running → verified → cutover` (or `failed`, `rolled_back`). Item states: `pending, verified, failed, switched, skipped, rolled_back`.

- **Interrupted:** each object is committed individually. Running again continues; an object already written by the interrupted run is not an error
  - the read-back decides. After 3 failed attempts an item stays `failed` and the migration becomes `failed`: read `status`, fix the cause, re-plan.
- **Wrong digest:** a source whose bytes no longer match the recorded SHA-256 fails that item with `source_digest_mismatch`; a destination that returns
  different bytes fails it with `destination_digest_mismatch`. Nothing is switched for a failed item and the migration cannot cut over.
- **Cutover** is a compare-and-set per object (`backend`, `key` must still be what was planned). An object that changed since planning (for example a
  regenerated derivative with a new key) is left alone and marked `skipped: changed_before_cutover`; run a new plan for it.
- **Rollback** points the rows back to the source and refuses if any source object is gone.
- **Do not run `storage cleanup` on the SOURCE provider after cutover until you are sure you will never roll back.** After cutover the source copies are
  unreferenced, so cleanup will (correctly) report them as orphans and, with `--apply`, delete them - which ends the ability to roll back.
- A photo purged between cutover and rollback was deleted from the destination only; its source copy becomes an orphan and a later cleanup removes it.
- Cost: the migration reads every byte from the source and writes it to the destination (egress + requests). Estimate first with the cost worksheet.
- Tested (automated, `tests/uploads/test_ops.py`, group `u22`): legacy local disk -> local S3 substitute, with interrupt/resume from checkpoints, a corrupt source,
  a bad destination copy, a different object already at the destination key, an object changed after planning, cutover, rollback, rollback refused once the source is gone,
  and unchanged reads before and after. Not tested: S3 -> S3 between two real providers. **Never run against IDrive e2 or B2** (NOT RUN - OWNER AUTHORIZATION REQUIRED).

## 5. Restore rehearsal (what was measured, and what it does not prove)

```
python scripts/phase6_restore_rehearsal.py --source-db <disposable_db_name> [--sample N] [--keep]
```

It dumps the source DB inside the `afm_db` container, restores it into `<source>_restore`, compares row counts, reads every recorded object
back from the store and compares size + SHA-256, and prints the durations. It refuses the default database unless `--allow-default-db`.

Result of the one rehearsal run (2026-12-15, this machine, local Docker PostgreSQL + local S3 substitute, DB produced by the benchmark runs):

| Measure | Value |
|---|---|
| Database dump | 0.96 s, 1,136,620 bytes |
| Database restore | 1.81 s |
| Row counts source = restored | organization 8, event 6, media_asset 1329, storage_object 3987, upload_session 1231, usage_ledger 2462 |
| Objects read back and verified (size + SHA-256) | 3987 of 3987, 735,938,937 bytes in 55.01 s, 0 missing, 0 mismatched |

This is a **rehearsal on one machine with synthetic photos**, useful as a ratio (about 56 s for roughly 0.7 GB of stored objects, dominated by reading
the objects back) and as a proof that the procedure works. It is **not** an RTO/RPO claim for production: network, region, provider throttling and real
data volume will differ, and no cloud store was involved. RPO is whatever interval you choose between dumps; nothing in Phase 6 schedules them.

## 6. Portability checklist

- Keys are provider-independent (`v1/<org>/<event>/<asset>/<kind>/<token>`) and the original file bytes are stored unmodified, so any S3-compatible store
  can hold the same keys. The manifest gives the inventory and checksums to verify a copy made with any other tool.
- Derivatives can be rebuilt from the originals: `storage regenerate --org <ID> [--stale-recipe] --apply` queues the work (dry run otherwise).
- Download of a whole event as a ZIP uses the existing export feature (unchanged by Phase 6).
- Not covered: provider lifecycle/retention rules, provider-side backups, cross-region replication (all owner/provider configuration), and a tool to re-adopt
  orphan objects (P6-B21).

## 7. Cleaning up after tests (disposable environments)

```
python -m app.cli storage cleanup --provider local_s3 --org <ORG_ID> --grace-hours 0            # look first
python -m app.cli storage cleanup --provider local_s3 --org <ORG_ID> --grace-hours 0 --apply    # then remove only that workspace's orphans
docker compose --profile s3 stop afm_s3                                                          # stop the local store (data volume kept)
```
