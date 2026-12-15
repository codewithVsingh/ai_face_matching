# Phase 6.5 - Test report

Date: 2026-12-15. Written for the project owner. Every number below was produced by a command run during Phase 6.5; where a result comes from a simulation, a local substitute, or covers only part of the surface, that is said next to the number. **Nothing here is a live-cloud result, and nothing here is a real-phone result.**

## 1. Summary

| Suite | Where run | Result |
|---|---|---|
| Backend, full, with the local S3-compatible substitute up | working tree | **553 passed, 0 skipped, 0 failed** (about 660 s; Phase 6 closed at 526) |
| Backend, full, **without** any S3 service | isolated copy of the proposed commit tree | **379 passed, 174 skipped, 0 failed** (319 s) |
| Portal `vitest` | working tree (quiet machine) | **141 / 141 passed**, 12 files |
| Portal `vitest` | isolated copy | **141 / 141 passed** |
| `tsc -b`, `pnpm build` | working tree and isolated copy | clean |
| `oxlint` | working tree | warnings only (React fast-refresh in `session.tsx` etc.; same kind as the baseline), no errors |
| `ruff check app tests scripts` | working tree | clean |
| `ruff format --check` | working tree | one file: `app/config.py` (pre-existing, owner file, P6-B22, left alone) |
| Browser end-to-end (Chromium 158, 1280 px and 390 px) | disposable stack | see section 5 |

The 174 skips in the isolated copy are the tests that need an S3-compatible service; 379 + 174 = 553. I inferred this from the arithmetic, not from skip messages. **A clean clone without a local S3 therefore exercises about 69 % of the backend tests.** That is a property of the test set, not a defect, but it is the honest reading of "the tests pass on a fresh checkout".

An earlier full portal run during the profiling matrix showed 3 failures (routing, sharing, trash) while the CPU was saturated; they did not reproduce on a quiet machine (141/141 twice). I treat that as a load-sensitivity of those tests, not as fixed: a slower machine could show it again.

## 2. What was added in Phase 6.5

| File | Tests | What it proves |
|---|---|---|
| `backend/tests/test_trash_flow.py` | 6 | trash/restore for owner and photographer, permanent delete owner-only, hidden from guests while trashed, event photo count excludes trashed, duplicate of a trashed file is reported, deletion record and storage cleanup |
| `backend/tests/uploads/test_key_compat.py` + `test_recovery_and_replay.py` | 13 | legacy and managed keys coexist (read, serve, export, purge), replay of a signed PUT, cancel, abandoned session cleanup, orphan detection and adoption, cleanup is not retention |
| `backend/tests/uploads/test_process_interruption.py` | 2 | **real** uvicorn and worker processes are killed mid-flight; recovery completes without duplicate or lost photos |
| `backend/tests/uploads/test_quota.py` (4 added, 16 total) | 4 | racing classic uploads cannot exceed quota, the workspace lock is free during the object write, a loser leaves nothing behind, physical-usage report |
| `portal/src/test/trash.test.tsx` | 7 | Trash tab, restore, owner-only permanent delete, typed confirmation |
| `portal/src/test/uploadManager.test.ts` | 2 added | identical in-flight files are skipped and counted |
| `backend/tests/test_migration_0004.py` | updated | downgrade guard |

## 3. Mutation checks (do the tests actually notice the bug?)

| Behaviour | Mutation | Result |
|---|---|---|
| Permanent delete is owner-only | `delete_asset` allowed photographers | `test_a_photographer_can_trash_and_restore_but_not_destroy` **failed**; code restored byte-for-byte (`cmp`) |
| Queue skips an identical in-flight file | skip disabled | dedupe test **failed**; restored |
| Classic upload does not hold the lock during the write | lock held across the PUT (2 variants) | quota tests **failed** both times; restored |
| Worker takes over an expired lease | takeover disabled | process-interruption test **failed**; restored |
| Adopted orphans land in the trash, hidden | adopt into the live list | recovery test **failed**; restored |

A test that did not fail under its mutation was changed until it did (the first dedupe test ignored the abort signal and passed for the wrong reason).

## 4. Migration and recovery tests

* **Migration `0004` rehearsal** (`scripts/phase65_migration_rehearsal.py`, disposable database): a database at 0003 with 1,800 photographs, upgraded in 0.22 s, 17 of 17 checks pass (row counts, defaults, constraints, backfill, `alembic check` clean). Evidence `docs/phases/evidence/phase65_migration_rehearsal.json`.
* **Runbook rehearsed literally** on a disposable database: dump (232,569 bytes), restore into a scratch database with equal counts, upgrade, `alembic check` clean, restore-as-rollback with identical per-table counts. Evidence `evidence/phase65/runbook_command_rehearsal.md`.
* **Downgrade guard:** a downgrade refuses to discard trashed photos, cloud-routed objects or unfinished uploads unless `AFM_ALLOW_LOSSY_DOWNGRADE=1`. Tested. The 1,800-photo rehearsal database held no trash, S3 objects or unfinished uploads, so the guard did not fire there; that is expected and the guard is covered by its own tests instead.
* **Recovery rehearsal** (`scripts/phase65_recovery_rehearsal.py`, own database and two buckets): see `PHASE_06_5_RECOVERY_REPORT.md`. Backup of 24 objects verified by byte readback; three disaster scenarios (database lost, bucket lost, both lost) with byte-level comparison. **This is a simulation on a local S3 substitute, not a provider restore.**
* **The persistent `afm` database was not migrated.** Read-only inspection and re-check at the end: revision 0003, 21 tables, 8 audit events, 5 sessions, unchanged.

## 5. Browser testing (Chromium only)

Environment: a disposable stack (own database `afm_p65_e2e`, bucket with CORS, API on 8032, portal on 5174), local S3-compatible substitute, direct-upload path, **synthetic images only**, Playwright-driven Chromium 158. All of it stopped and deleted afterwards.

| Check | Result |
|---|---|
| JPEG, PNG and WebP uploaded from the browser | all reached `ready` |
| Same file selected twice | one row, "1 file is already in the queue" note |
| Reload while uploads are held | page-leave warning shown; re-adding the files resumed the existing sessions: 7 photos, no duplicates, reservation back to 0 |
| Photos page | "Move to trash" with a plain (non-danger) confirmation; no "Delete" there |
| Trash tab, restore by keyboard only | works |
| Permanent delete by keyboard only | needs the typed word DELETE; Escape closes; lower-case keeps the button disabled; files, tombstone and audit event confirmed afterwards |
| Duplicate of a trashed photo | "already in this event's trash. Restore it..." |
| Automated accessibility (axe-core 4.14.1, WCAG 2.0/2.1 A and AA) | **0 violations** on Photos, Photos with selection, Trash (empty / with photos / with selection), the permanent-delete dialog, the upload panel with rows, and Photos and Trash at 390 px (no horizontal overflow) |
| Browser decodes WebP and AVIF probes | yes (Chromium) |

Not covered, said plainly:

* axe reported "incomplete" items (colour contrast, label-content-name-mismatch) that need a person to judge; **I did not do that manual review**. Automated checks do not prove accessibility.
* **Firefox and Safari were not run.** 390 px Chromium is emulation, **not a phone**. The **real-phone test (D6 / P6-B15) is PENDING.**
* The disposable API in this run was started before the event-header count fix; that fix is covered by a unit test, not by the browser.

## 6. Performance measurements (what they are)

Harness `scripts/phase65_profile_upload.py`, local S3 substitute, one noisy machine (the same scenario varied 2-3x between runs; one 24 MP classic run stalled for 348 s for an unexplained cause, kept in the evidence and flagged P65-09). Full numbers and interpretation: `PHASE_06_5_PERFORMANCE_REPORT.md`. `evidence/phase65/summary.md` comes from the **first, noisier matrix**; the report's tables use the later "quiet" runs.

## 7. Lifecycle tests: what is real and what is simulated

| Item | How tested | Status |
|---|---|---|
| Replay of a signed PUT (P6-B08) | real S3 substitute, real API | tested locally; **live provider behaviour not verified** |
| Cancel / abandoned sessions / orphan cleanup | real DB and substitute | tested |
| Managed keys and legacy keys (P6-B19) | both forms read, served, exported, purged | tested |
| Re-adoption of orphans (P6-B21) | restore simulation | tested; result lands hidden in the trash |
| Cleanup versus retention (R1) | cleanup touches only temporary upload debris; nothing expires a photo | tested |
| Process interruption | real processes killed with signals | tested (two scenarios) |
| Queue recovery after worker death | lease expiry + fencing token | tested |
| Destructive commands | dry run is the default | tested |

## 8. Near miss, disclosed

My first run of the recovery rehearsal imported the application before pointing it at the disposable database, so one registration request tried to write to the persistent `afm` database. It failed (column missing at revision 0003) and rolled back; I verified `afm` unchanged. The script now sets its environment before any import and refuses to start otherwise. Details: `PHASE_06_5_SECURITY_REVIEW.md`, decision B6.5-17.

## 9. Not tested

Live IDrive e2 / Backblaze B2; any real phone; Firefox and Safari; HEIC/RAW; runs above 100 files in the profiling harness (the migration rehearsal used 1,800 rows, not 1,800 uploads); face-search accuracy (D1); browser memory; real network latency. No claim in these reports depends on those.
