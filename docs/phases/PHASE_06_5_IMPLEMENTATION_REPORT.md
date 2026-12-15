# Phase 6.5 - Implementation report: local closure, stabilization and readiness audit

Date: 2026-12-15. Written for the project owner. Phase 6.5 only; no Phase 7 work was started. **Nothing is staged, committed, pushed, merged or deployed.** `HEAD` is still `de6fbb3`.

## 1. Verdicts (separate, as requested)

| Area | Verdict | One-line reason |
|---|---|---|
| Local engineering | **PASS WITH CONDITIONS** | 553 backend and 141 portal tests pass locally; conditions are the open items below (nothing is committed, no real phone, no cloud). |
| Repository reproducibility | **PROVEN FOR THE PROPOSED TREE, NOT YET FOR A COMMIT** | An isolated copy of the proposed 460-file tree set up from scratch and passed (379 passed / 174 skipped without S3; portal 141/141). `HEAD` itself still cannot run because committed code imports uncommitted modules. |
| Persistent database migration | **PREPARED - NOT RUN** | `afm` is still at 0003 and unchanged. Runbook rehearsed literally on disposable data. Needs your approval. |
| Performance | **UNDERSTOOD LOCALLY - NOT A CLOUD RESULT** | Per-stage numbers, one low-risk fix, no async verification built on evidence. |
| Recovery | **PROVEN LOCALLY WITH TWO PRIVACY FINDINGS** | Backup and three disaster scenarios verified byte by byte on a local substitute; restores resurrect deleted rows and backups keep deleted photos. |
| Security | **SELF-REVIEW: NO NEW VULNERABILITY** in changed code; not independent; cloud security not assessed. | |
| Cloud certification | **NOT VERIFIED** | No live IDrive e2 / Backblaze B2 call was made (not allowed in this phase). |
| Production readiness | **NOT READY** | See section 8. |

## 2. What Phase 6.5 did, by section of the task

1. **Baseline.** Starting state recorded (HEAD, website hash, lists of owner pre-existing changes). Owner changes preserved; no file of theirs reverted.
2. **Repository reproducibility.** `.gitignore` fixed (`/data/`, `/backend/data/`). Isolated-copy rehearsal done. Commit manifest written with proposed commits: `PHASE_06_5_GIT_CHANGE_MANIFEST.md`.
3. **Persistent database readiness.** Read-only inspection of `afm`; migration `0004` reviewed; downgrade guard added; 1,800-photo rehearsal; runbook `docs/runbooks/PHASE_06_5_PERSISTENT_DATABASE_MIGRATION.md`; report `PHASE_06_5_DATABASE_MIGRATION_READINESS.md`. Not executed.
4. **Safe deletion.** The portal's delete now moves to the trash; a Trash tab restores or permanently deletes (owner only, typed `DELETE`). The API endpoint for permanent deletion became owner-only. Header counts exclude trashed photos. No redesign.
5. **Upload performance.** Opt-in profiling; classic versus direct measured; one fix (classic upload no longer holds the workspace lock during the object write). Report `PHASE_06_5_PERFORMANCE_REPORT.md`.
6. **Storage optimization.** JPEG versus WebP/AVIF measured on synthetic images; derivatives are about 6 % of stored bytes; **not adopted**; recipe unchanged; `afm usage physical` separates physical usage from the quota.
7. **Lifecycle and recovery.** P6-B08/B19/B21 handled; `afm storage adopt-orphans` (dry run default); disposable recovery rehearsal with an independent object backup; `PHASE_06_5_RECOVERY_REPORT.md`.
8. **Additional testing.** Process interruption with real processes, queue recovery, duplicate UI rows, PNG/WebP browser uploads, keyboard-only flows, automated accessibility, Trash UI, key compatibility, migration/restore, full regression suites. `PHASE_06_5_TEST_REPORT.md`.
9. **Documentation consistency.** API contracts (signed-URL bucket/key visibility corrected), storage architecture, platform architecture, database schema note, roadmap, progress log, open decisions, notices, README updated. Previous Phase 6 reports kept unchanged.
10. **Deliverables.** All nine files exist in `docs/phases/` (section 10).

## 3. Changes to product code

| Area | Change | Risk handled |
|---|---|---|
| `DELETE /api/assets/{id}` | owner only | mutation-tested |
| Trash UI (`EventTrash.tsx`, tab, badge, route) | new | 7 tests + browser run |
| Event photo count | excludes trashed | test |
| Classic upload quota | lock-free pre-check, authoritative check under the lock, loser deletes its object | 4 tests, 2 mutations |
| Classic upload keys | managed `v1/` keys on object storage (disk keeps its layout) | key-compat tests |
| Upload queue | refuses an identical in-flight file | tests + browser |
| Migration `0004` downgrade | refuses data loss unless explicitly allowed | test |
| CLI | `afm storage adopt-orphans`, `afm usage physical` | tests |
| `app/profiling.py` | optional measurement hooks, off by default | full suite passes both ways |

Nothing changed in: the derivative recipe, the biometric pipeline (YuNet + SFace only), consent, selfie handling, authorization for guests, immutable originals, crash recovery, or the quota model.

## 4. Decisions I made without explicit owner guidance

All 17 are in `PHASE_06_5_OWNER_DECISION_REGISTER.md` (B6.5-01 to B6.5-17), each with a reason and how to undo it. The ones most worth your eye:

* **B6.5-01** permanent photo deletion is owner-only (a photographer who tries gets 404).
* **B6.5-05** I edited migration `0004` (it has never run on a persistent database) to add the downgrade guard.
* **B6.5-06** orphans recovered after a restore return *hidden and in the trash*, never straight to guests.
* **B6.5-12** the quota lock is no longer held across the object write.
* **B6.5-10** things deliberately *not* built on evidence: asynchronous verification, server-side copy, WebP/AVIF.
* **B6.5-11** I restarted the local S3 substitute container (`afm_s3`) and used a second portal dev server on port 5174 with `--bypass-lock`; both are stopped at the end (container stopped, not removed).
* **B6.5-17** the near miss (section 6).

## 5. Pending items

`PHASE_06_5_PENDING_ITEMS.md` gives every earlier ID (P6-B01 to P6-B29) a status, evidence, dependency, owner action and phase, plus P65-01 to P65-13. Summary: DONE: B08, B19, B20, B21, P65-01, 02, 07, 08, 11. PARTIAL: B04 (trash UI done; directory drag-and-drop not), B17, B23. PREPARED, needs you: B14 (migration), B28 (commit). PENDING: B15 (real phone), P65-05. Unchanged and waiting on provider or owner: B01, B02, B03, B05, B06, B07, B09, B10 (measured), B11, B12, B13, B16, B22, B24, B26, B27, B29.

## 6. Incidents and surprises you should know about

1. **Near miss.** My first recovery-rehearsal run imported the application before switching to its disposable database, so one registration request tried to write to your persistent `afm`. It failed on a missing column and rolled back; `afm` was verified unchanged (revision 0003, 8 audit events, 5 sessions, 1 user). The script now sets its environment first and refuses to run otherwise.
2. **Your dev API (port 8000) and worker were not running** when I checked at the end. I did not stop them on purpose, I did not start them, and I cannot establish when they stopped (the machine had not rebooted). Your Vite dev server on 5173 was left running throughout. Nothing was restarted. (P65-12.)
3. A classic 24 MP upload stalled for 348 s once; unexplained, kept in the evidence, flagged (P65-09).

## 7. Findings that need your decision (new in this phase)

* **Restores resurrect deleted photos.** A database restore from an older dump brings back rows of photos deleted later and forgets the deletion record; object backups keep deleted photos until the backups expire. This matters for the privacy notice (O6.5-12 / D8).
* **Upload default** (O6.5-04): classic upload is about 3.5x faster than direct on one machine at concurrency 2 (7.0 s versus 25.4 s for 20 x 12 MP), but direct upload keeps bytes off the API and can resume. Nothing changed; cloud numbers may differ.

## 8. Remaining blockers

**Before anything is committed:** your review (O6.5-01, O6.5-13); group B files need hunk-by-hunk review because your edits and mine are interleaved.

**Before running the new code on `afm`:** your approval to migrate (O6.5-02), taking a backup first.

**Before any claim about the cloud:** live IDrive e2 / Backblaze B2 certification (O6.5-03: bucket, scoped key, budget, cleanup); provider choice and costs (P6-B27); signed-URL early revocation (B07); encryption at rest (B09); least-privilege keys and CORS (B05).

**Before real guests or real photographs:** retention and backup policy and consent text (D3, O6.5-10, O6.5-12); face-matching accuracy test (D1); malware scanning (B11); real-phone and non-Chromium browser testing (D6, P65-05); manual accessibility review; HEIC/RAW decision (B03); fairness caps and load testing (B13, B23).

**Production readiness: NOT READY.** Not a surprise at Phase 6.5; listed so it is not mistaken for ready.

## 9. Restrictions check

| Restriction | Held? |
|---|---|
| `website/` frozen | yes: hash re-checked at the end equals the baseline `44236a66...f1819`; `git status website` empty |
| No production/hosted DB changes | yes (none exist) |
| No live IDrive e2 / Backblaze B2 calls | yes |
| No paid infrastructure; no Redis or external queue; no new framework | yes (only optional measurement tools: psutil, axe-core, Playwright, noted in THIRD_PARTY_NOTICES) |
| No persistent migration; no restart of owner's API/worker | yes (see 6.2 for what I found) |
| No biometric expansion | yes |
| No staging, commit, push, merge, deployment; no destructive Git | yes: staged 0, stash 0, HEAD unchanged |
| Owner's photographs and personal data untouched; synthetic images only | yes |
| Phase 7 | not started |

## 10. Deliverables

All in `docs/phases/`: `PHASE_06_5_IMPLEMENTATION_REPORT.md` (this file), `PHASE_06_5_TEST_REPORT.md`, `PHASE_06_5_SECURITY_REVIEW.md`, `PHASE_06_5_PERFORMANCE_REPORT.md`, `PHASE_06_5_DATABASE_MIGRATION_READINESS.md`, `PHASE_06_5_RECOVERY_REPORT.md`, `PHASE_06_5_GIT_CHANGE_MANIFEST.md`, `PHASE_06_5_PENDING_ITEMS.md`, `PHASE_06_5_OWNER_DECISION_REGISTER.md`. Also: `docs/runbooks/PHASE_06_5_PERSISTENT_DATABASE_MIGRATION.md`, evidence in `docs/phases/evidence/phase65/`, scripts `backend/scripts/phase65_*.py`.

## 11. Reminders of open decisions

D1 (accuracy test with consenting volunteers), D3 (consent and privacy text), D5 (tus), D6 (phone camera and upload test), D8 (backups versus deletion), D9 (persistent migration), R1 (retention stays manual).

STOP - WAITING FOR OWNER REVIEW.
