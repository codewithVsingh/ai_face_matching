# Phase 6.5 - Recovery and lifecycle report

Date: 2026-12-15. **Verdict: recovery is PROVEN LOCALLY on disposable data, with measured limits; it is NOT proven against a cloud provider.** Everything used disposable databases and buckets on the local S3-compatible substitute (not MinIO verification, not IDrive/B2 verification). No owner photograph, database or file was read, moved or deleted.

## 1. What was rehearsed

`backend/scripts/phase65_recovery_rehearsal.py` (evidence `docs/phases/evidence/phase65/recovery_rehearsal.json`). It builds a database and a bucket, uploads 8 synthetic photographs (6 standard, 2 direct, all processed, one in the trash), then:

* **T0 backup:** `pg_dump -Fc` of the database (83,312 bytes, 0.43 s) and an **independent object backup** into a second bucket (24 objects, 0.95 s), SHA-256 recorded while copying and then **verified by reading the backup back** (0 mismatches).
* **T1 (after the backup):** 3 more photographs; one T0 photograph **deleted for good**; another trashed.

| Scenario | Action | Measured result |
|---|---|---|
| **A. database lost, bucket intact** | restore the dump (1.66 s) into a new database; read every object it names from the bucket and compare SHA-256 | 24 objects named: **21 byte-identical, 3 missing, 0 wrong bytes**. The 3 missing are the files of the photo that was deleted for good after the dump: its **row came back, its files did not** (see 3). Then `adopt-orphans`: dry run found 3 candidates and changed nothing; `--apply` adopted **3** post-dump photographs, each **in the trash and hidden**, 27 objects checked, 24 identical |
| **B. bucket lost, database intact** | delete all 30 objects; copy back from the backup bucket (1.3 s); verify against the *current* database | **21 identical, 9 missing (= the 3 photographs uploaded after the backup, 3 files each), 0 wrong bytes.** Also restored: 3 files that no database row names (the deleted photograph's bytes, see 3) |
| **C. both lost** | restore dump and objects from the backup | **24 of 24 byte-identical.** State is exactly T0; nothing after T0 exists |

So: with a database dump **and** an independent object backup taken together, the system is rebuilt byte for byte as of the backup time. Anything written after the backup is lost unless the primary bucket survives (scenario A recovers uploaded photographs but not database-only changes such as album membership, hides, names, link settings or the trash state made after the dump).

Measured durations (this machine, tiny dataset): dump 0.43 s, restore 1.7-2.0 s, object copy 24 objects in 0.95 s. These are not a statement about RTO at scale.

## 2. Tools and defaults reviewed

* **`afm storage cleanup`** - dry run unless `--apply`; touches only the managed `v1/` prefix; only objects no row refers to (storage object, active upload session, download job, pending deletion); grace period (default 24 h); each deletion re-checks references. Legacy-layout objects are report-only. Tests: `test_recovery_and_replay.py`, `test_key_compat.py` (a referenced object of either key style is never deleted, however old).
* **`afm storage adopt-orphans`** (new, P6-B21) - dry run by default; examines only managed `.../original/` keys older than the grace period; skips objects named by a pending deletion record, duplicates of a photo already in the event, unknown or foreign events, unreadable or non-image bytes; recreates the photograph **in the trash and hidden** as `recovered-<id>.<ext>`, with checksum source `adopt_stream_sha256`; idempotent; never deletes. Mutation-checked: removing the trash/hide made a test fail.
* **Operational cleanup is not retention.** Cleanup of abandoned uploads (expired sessions, orphan staging objects) is a housekeeping job; a photograph, trashed or not, is never touched by it (tested with "everything is very old"). Retention (R1) remains **manual**: trash is emptied only by a person (single photograph, owner only) or `afm storage purge-trash`, a dry run unless `--apply`.
* **Managed keys for object-storage uploads (P6-B19).** Classic uploads on an object-storage provider now use `v1/<org>/<event>/<asset>/original/<token>`; legacy keys keep working (test uploads one of each in one event: serving, trash/restore, ZIP export byte-identical, cleanup, permanent deletion).

## 3. Findings the owner should know (privacy-relevant)

1. **A restore from an older dump resurrects rows for photographs deleted after it** (scenario A): the row returns, the files are gone, so the portal would list a photograph that cannot be opened. The deletion record (tombstone) is in the same database and was also rolled back, so nothing in the restored system remembers that the photograph was deleted. Mitigation needed before real use: a deletion log kept **outside** the database (or re-applying deletions after a restore). Not built; owner decision O6.5-12.
2. **An object backup keeps deleted photographs.** In scenarios B and C the deleted photograph's bytes came back from the backup. If a guest or client requests deletion, backups must expire or be purged on a schedule that the privacy notice states. This is a retention decision (D3/R1), not something the code can settle.
3. **Adopted photographs are hidden on purpose.** Without that, a photograph deleted deliberately after the dump could reappear for guests when its orphan is adopted.
4. Each of these was found by running the rehearsal, not assumed.

## 4. Interruptions, replay, cancellation (real processes)

`tests/uploads/test_process_interruption.py` starts the API (`python -m uvicorn`) and the worker (`python -m app.worker`) as separate processes against the test database and the local store and **kills them**:

* **Worker killed while holding a job lease** (4 photographs queued; the job is observed `leased` in the database, then the process tree is killed): a replacement worker takes the expired lease and finishes all four exactly once (job states `{succeeded: 4}`, one original, thumbnail and preview each, cleanup finds nothing extra). Mutation-checked: disabling takeover of expired leases made the test fail.
* **API killed during a multipart finalize** (state `finalizing`/`verified`): the stale-lease wait is simulated by moving `updated_at` back ten minutes (the real lease is five minutes - this is the only simulated element); a restarted API completes the same upload: **one** photograph, ledger `reserve = 1` and `commit = 1`, reservation 0, orphans cleaned.
* **Replay and cancellation** (`test_recovery_and_replay.py`): a finished upload URL used again cannot change the stored original (the orphan it leaves is reported, then removed by cleanup); a replay over staged bytes before completion is rejected; cancel removes the staging object and releases the reservation; an abandoned session expires and releases its reservation.
* **Browser** (disposable stack, real Chromium): a reload during two held uploads - the browser's "leave this page" guard appeared; after the reload the server still held the sessions; adding the files again resumed them: 7 photographs, no duplicates, reservation back to 0.

## 5. Not done / not claimed

No live-provider recovery; no versioned-bucket or Object Lock restore; no point-in-time recovery (WAL archiving) - the database backup is a logical dump; no automated backup schedule; no restore of a *real* owner database (the persistent `afm` was never dumped or restored in this phase; the runbook's commands were run against a disposable database).
