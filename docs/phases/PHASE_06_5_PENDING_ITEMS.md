# Phase 6.5 - Pending items

Date: 2026-12-15. This file updates **every** item of `PHASE_06_PENDING_ITEMS.md` (that report is kept unchanged as history) and adds the items Phase 6.5 found. Same split as before: **(A) waiting for the owner** are not defects; **(B) engineering follow-ups**. "Evidence" names a file in the repository; paths are relative to the repository root. A status is one of: **DONE** (built and tested), **PARTIAL**, **MEASURED** (evidence collected, no change), **PREPARED** (material ready, owner step outstanding), **PENDING** (not done; reason given), **UNCHANGED**.

## A. Waiting for the owner

| ID | Item | Status in 6.5 | Evidence | Depends on | Owner action | Phase |
|---|---|---|---|---|---|---|
| P6-B01 | Live IDrive e2 certification | UNCHANGED - **not run** (no live call is allowed in 6.5) | `scripts/phase6_cloud_cert.py`, `docs/runbooks/PHASE_06_CLOUD_PROVIDER_VALIDATION.md` | disposable bucket, scoped key, budget | authorise in writing | before 23 |
| P6-B02 | Live Backblaze B2 certification | UNCHANGED - not run | same | same | same | before 23 |
| P6-B27 | Provider choice, region, retention/Object Lock policy, cost inputs | UNCHANGED | cost worksheet script | B01/B02 results | decide after live runs | 22/23 |
| P6-B28 | Review and commit the untracked source | **PREPARED**: `PHASE_06_5_GIT_CHANGE_MANIFEST.md` lists every file, groups it into proposed commits and shows the isolated-copy rehearsal. Nothing staged or committed. | manifest; repository rehearsal in the test report | your review | review, then commit (push only when you say so) | now |
| P6-B14 | Apply migration `0004` to the persistent `afm` database | **PREPARED, NOT EXECUTED.** `afm` is still at revision 0003 (read-only check: 1 workspace, 1 user, 1 event, 0 photographs). Runbook written, its commands run literally on a disposable database, backup/restore and 1,800-photo rehearsal pass. Also found: the owner's dev API and worker were **not running** at the end of Phase 6.5 (see P65-12). | `docs/runbooks/PHASE_06_5_PERSISTENT_DATABASE_MIGRATION.md`, `PHASE_06_5_DATABASE_MIGRATION_READINESS.md`, `docs/phases/evidence/phase65/runbook_command_rehearsal.md` | owner approval | approve; follow the runbook | now |
| P6-B03 | HEIC / camera RAW intake | UNCHANGED | - | decoder and licence review | decide | 10+ |
| P6-B06 | tus resumable uploads (D5) | UNCHANGED. Browser test in 6.5 confirmed that re-adding files after a reload resumes the existing server session (no duplicate photo, reservation back to 0). | browser notes in the test report | D5 | decide | after review |
| P6-B09 | Encryption at rest / SSE / key management | UNCHANGED | - | provider choice | decide | 7 / 23 |
| P6-B16 | Quota policy (plans, soft limits, whether trash counts) | UNCHANGED. 6.5 adds a **physical** usage report kept apart from the quota (`afm usage physical`), which makes the policy easier to decide. | `usage.physical`, test `test_the_physical_usage_report...` | product/billing | decide | 22 |
| P6-B15 | Real-phone upload and camera test (D6) | **PENDING.** No physical phone was available or authorised. Only desktop Chromium (1280 px and 390 px emulation) was used; this is not a mobile result. | - | your phone + localhost/HTTPS origin | perform or authorise | before real guests |
| P6-B24 | Silo (AGPL MinIO fork) as the local S3 substitute | UNCHANGED. A stall of unexplained cause was seen once (P65-10). | profile logs | licence preference | keep or replace | any |
| P6-B26 | Retention / expiry scheduling (R1 manual-only) | UNCHANGED, R1 respected: nothing in 6.5 deletes or expires a photo by itself. Operational cleanup of leftover *uploads* is separated from retention (tested). | `test_operational_cleanup_of_temporary_uploads_is_not_event_retention` | D3 | decide | with D3 |
| D1, D3, D5, D6 | Existing open decisions | UNCHANGED | `docs/OPEN_DECISIONS.md` | - | see that file | - |

## B. Engineering follow-ups from Phase 6

| ID | Item | Status in 6.5 | Evidence / what changed | Remaining | Phase |
|---|---|---|---|---|---|
| P6-B04 | Portal trash/restore; drag-and-drop of directories | **PARTIAL.** Trash tab (grid, select, restore, owner-only delete-forever with typed confirmation) and "Move to trash" replacing the portal's permanent delete are DONE and browser-verified. Drag-and-drop of whole directories is not done (the folder picker works). | `EventTrash.tsx`, `trash.test.tsx` (7), `test_trash_flow.py` (6), browser run | directory drop; trash preview/dates (Phase 10) | 10 |
| P6-B05 | Least-privilege provider keys, bucket policy, CORS | UNCHANGED (needs a real provider). The browser test used a bucket CORS rule equal to the one the runbook prescribes. | e2e stack script | live run | 7 / 23 |
| P6-B07 | Early revocation of signed download links | UNCHANGED | - | gateway design | 7 |
| P6-B08 | Replayed signed PUT leaves an orphan staging object; cleanup is manual | **DONE and tested** as far as local tests can: a replay over a finished upload cannot change the stored original; a replay over staged bytes before completion is rejected; an orphan staging object is reported by a dry run and removed only with `--apply`. Cleanup stays manual (R1). | `test_recovery_and_replay.py` | live-provider behaviour of signed URLs | 7 |
| P6-B10 | WebP/AVIF derivatives | **MEASURED, not adopted.** On synthetic images WebP at equal SSIM was larger than JPEG for previews; AVIF 17-24 % smaller but 1.8-2.5x slower to encode. Derivatives are about 6 % of stored bytes, so the saving is about 1 % of storage. | `docs/phases/evidence/phase65/format_benchmark.json`, performance report | real-photo run, owner decision | later |
| P6-B11 | Malware scanning | UNCHANGED | - | scanner choice | 7 |
| P6-B12 | Provider-side composite checksums | UNCHANGED | - | provider support | later |
| P6-B13 | Fairness cap between workspaces off by default | UNCHANGED | - | real load | 23 |
| P6-B17 | Egress / operation / CPU / memory / scratch / DB instrumentation | **MEASURED locally** (opt-in profiler): per request S3 operations and bytes, DB statements, CPU seconds per photo, peak memory, peak scratch space, per stage times. Real egress and provider billing are NOT measured (no cloud). | performance report, `profile_*.json` | cloud run | 23 |
| P6-B18 | Direct upload slower than classic on one machine | **INVESTIGATED**, see the performance report. One low-risk fix made for the classic path (P65-02); async verification **not built** (evidence says it moves work, does not remove it). | performance report | cloud run | 7 / 23 |
| P6-B19 | Classic upload to S3 used legacy keys | **DONE**: managed `v1/` keys; legacy keys still read, served, exported, purged. | `test_key_compat.py` | none | - |
| P6-B20 | Two UI rows for the same file share one session | **DONE**: a file already waiting/uploading/paused is not queued again (counted and announced); finished or cancelled files can be added again. Browser-verified. | `uploadManager.ts`, `uploadManager.test.ts` (2 new), browser run | - | - |
| P6-B21 | No tool to re-adopt orphans after restoring an older dump | **DONE**: `afm storage adopt-orphans` (dry run by default; photos return hidden, in the trash). | `test_recovery_and_replay.py`, recovery report | live provider run | - |
| P6-B22 | `ruff format` would reformat `app/config.py` | UNCHANGED (not touched; owner file) | - | - | any |
| P6-B23 | Measurement gaps (>1000 files, browser memory, latency, face search) | **PARTIAL**: 24 MP files, concurrency 4, face search on were added; still one machine, loopback store, no browser memory, no run above 100 files in 6.5. | performance report | cloud run | 23 |
| P6-B29 | Backfill of legacy keys | UNCHANGED (tool exists; nothing migrated) | - | schedule | 23 |

## C. New in Phase 6.5

| ID | Item | Status | Evidence | Remaining / owner action | Phase |
|---|---|---|---|---|---|
| P65-01 | The event header and list counted trashed photos | **FIXED** (events show live photos only; the deletion record still counts everything erased) | `test_trash_flow.py` | - | - |
| P65-02 | Classic upload held the workspace row lock across the object-store write, serialising a workspace's uploads behind the slowest write | **FIXED**: pre-check without a lock, write, then authoritative check + commit under the lock; losers delete their object. Mutation-checked. Throughput on loopback was unchanged (7.1 s vs 7.7 s for 20 files, within noise); lock wait fell from 593 ms to 14 ms mean. Benefit with real network latency is expected, not measured. | `test_quota.py` (3 new), `profile_classic-s3-12mp-c4-*.json` | confirm in the cloud run | 23 |
| P65-03 | Asynchronous verification (worker verifies instead of the API) | **NOT BUILT** by decision | performance report | revisit if a cloud run shows the API is the bottleneck | 23 |
| P65-04 | Promotion of staged bytes by S3 server-side copy (3 byte movements become 1) | **NOT BUILT**: behaviour unverified on IDrive/B2 | performance report | verify in the live certification | 23 |
| P65-05 | Browsers other than Chromium and any real phone | **PENDING** | - | owner/real devices | before launch |
| P65-06 | Automated accessibility checks (axe 4.14, WCAG 2.0/2.1 A and AA) found 0 violations on Photos, Photos with selection, Trash (empty, with photos, with selection), permanent-delete dialog, upload panel with rows, 390 px; "incomplete" items (colour contrast, label-in-name) need a person | **MEASURED** | test report | manual review | 10 |
| P65-07 | Physical usage report separate from quota (`afm usage physical`) | **DONE** | `usage.physical`, test | - | - |
| P65-08 | Downgrade guard in migration `0004` | **DONE** | `test_migration_0004.py` | owner to know a downgrade after Phase 6 use discards data | - |
| P65-09 | The profiling harness shows large run-to-run variance (the same classic upload scenario took 5.9 s, 16.4 s and 7.1 s on three runs; one 24 MP run stalled for 348 s) | **OPEN, unexplained** (suspected local S3 substitute or host load); the stalled run is kept and flagged, a clean rerun replaces it in the report | `profile_classic-s3-24mp-c2*.json` | repeat measurements before using any number for a decision | 23 |
| P65-10 | The stall in P65-09 | see above | - | - | - |
| P65-11 | Axe/Playwright/psutil are measurement tools only; none ships | **DONE** (notices) | `docs/THIRD_PARTY_NOTICES.md` | - | - |
| P65-12 | The owner's dev API (port 8000) and worker were **not running** at the end of Phase 6.5. I did not stop them on purpose and cannot establish when they stopped. I did not start them (not authorised). | **OPEN, informational** | `get_netstat`-style check in the test report | start them yourself after the migration | now |
| P65-13 | Directory drag-and-drop, trash previews/dates/search | not built (Phase 10) | - | - | 10 |
