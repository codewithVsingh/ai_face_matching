# Phase 6.5 — Git Change Manifest

**Status: PROPOSAL ONLY. Nothing has been staged, committed, pushed, merged or stashed.** `HEAD` is still `de6fbb3`; the working tree holds every change below as uncommitted edits. This document is the plan the owner can approve, change or reject.

Generated at the end of Phase 6.5. Counts exclude `website/` (frozen — see §6).

**Update (after owner review request, 2026-12-15):** the owner asked to commit only what is relevant and to keep the rest out of Git. Bulky evidence (182 files, about 17 MB: the owner's earlier UI capture folders, Phase 6/6.5 screenshots, per-run logs, the noisy first profiling matrix) was moved to the git-ignored `local-archive/` folder (same relative paths; see `docs/phases/evidence/README.md`). The rest was committed in four commits by area (`.gitignore`; backend; portal; docs) instead of the eight proposed below, so the Phase 6 / Phase 6.5 / owner split is **not** preserved in history. Nothing was pushed. The groups and commit plan below describe the original proposal and the file lists include the moved files.

## 1. What is in the working tree

| Group | Meaning | Files |
|---|---|---:|
| **A** | Owner-created untracked work from before Phase 6 (portal UI refresh, media/dropdowns write-ups, account API, delivery benchmark…) | 149 |
| **B** | Tracked files the owner had already modified before Phase 6 **and** Phase 6/6.5 then edited again | 33 |
| **C** | Phase 6 work (new or modified), including Phase 6 files edited again in 6.5 | 76 |
| **D** | Created in Phase 6.5 (tests, scripts, profiling, Trash UI, reports, evidence, runbook) | 74 |
| | Total changed (tracked-modified + untracked) | 332 |

**How the split was derived, and its limit.** No file hashes were taken at the start of Phase 6, so A/B versus C is derived from the lists saved before Phase 6 began (33 modified + 149 untracked files). Group A is exact (those paths were untracked and owner-made). **Group B is the weak spot:** for these 33 files the owner's own earlier edits and my Phase 6/6.5 edits are interleaved in the same file, and nothing in Git can separate them. They must be committed with `git add -p` (or in one combined commit), and the owner should review each diff hunk. Group C vs D is exact (D = files created, or listed as touched, during 6.5).

## 2. `.gitignore` — commit first

`.gitignore` gained `/data/` and `/backend/data/` (local disk-store output was showing up as untracked). This is a small, independent, safe change and must land **before** anything else so `git status` stops listing generated data. Without it, a clean clone running the legacy disk store would pollute the tree. Nothing under `data/` is proposed for commit.

## 3. Proposed commit sequence (not executed)

Each commit should leave the tree buildable and the test suites green. Messages are suggestions; if committed by me they would end with the Claude co-author trailer (none made).

1. **chore: ignore local storage output** — `.gitignore` only.
2. **Portal media/dropdown/UI refresh (owner work)** — group A portal files + group B portal files that are only the owner's. *Needs owner review of B.*
3. **Account API and media-delivery tests (owner work)** — `backend/app/api/account.py`, `backend/tests/test_account.py`, `backend/tests/test_media_delivery.py`, `backend/scripts/benchmark_delivery.py`, plus the owner's edits in B under `backend/app/` (`auth.py`, `config.py`, `main.py`, `media.py`, `watermark.py`, `worker.py`).
4. **Phase 6: provider-independent storage, direct uploads, quotas, trash** — group C backend (`app/storage/`, `uploads.py`, `usage.py`, `storageops.py`, `imagepolicy.py`, models, migration `0004`, API modules, CLI) with its tests.
5. **Phase 6: portal upload manager and storage UI** — group C portal files.
6. **Phase 6: docs, runbooks, evidence** — group C docs.
7. **Phase 6.5: trash UI, upload de-duplication, quota lock narrowing, orphan re-adoption, profiling** — group D code + tests + the 6.5 edits inside C files (`assets.py`, `events.py`, `deps.py`, `storageops.py`, `usage.py`, `cli.py`, `uploadManager.ts`, `UploadPanel.tsx`, `EventPhotos.tsx`, `EventLayout.tsx`, `App.tsx`, `photographer.ts`, `queries.ts`). Because these files are also in commit 4/5, either squash 6.5 into the Phase 6 commits or use `git add -p` to split — **owner's choice** (see decision register O6.5-13).
8. **Phase 6.5: reports, runbooks and evidence** — group D docs; evidence is 1.5 MB and contains logs and screenshots (all synthetic data, no secrets). Owner may prefer to omit `docs/phases/evidence/phase65/logs/` and keep only the summaries.

The largest group by size is **A**: ~15 MB of PNG evidence from the owner's earlier UI work. It is not mine to judge; it is flagged so it is a conscious decision.

## 4. Things that must NOT be committed

- `.env`, `.env.local` (git-ignored; hold the local S3 substitute credentials) — verified ignored.
- `backend/.venv`, `portal/node_modules`, `backend/data/`, `data/`, `.playwright-mcp/` — ignored.
- Anything produced by the rehearsals under the scratchpad or `%TEMP%` (outside the repo).

## 5. Isolated-copy reproducibility rehearsal

See §7.

## 6. Website freeze

`website/` untouched. Hash over its 77 files (excluding `node_modules`, `dist`, `.astro`): baseline `44236a664d6c26240e86af9cabf923296f34a05152daed0e36f460db8d4f1819`. Final re-check result is in §8.

## 7. Rehearsal result

The proposed commit tree (everything the commits above would contain, 460 files, `website/` excluded) was exported into a clean directory outside the repository, and the project was set up from nothing there:

| Step | Result |
|---|---|
| Python 3.12 venv + `pip install -e .[dev]` | OK |
| Fresh disposable database, `alembic upgrade head` | 0001 → 0002 → 0003 → 0004, ends at `0004 (head)` |
| `alembic check` | "No new upgrade operations detected" |
| `afm models download` (YuNet + SFace, checksum + licence check) | both OK (MIT / Apache-2.0) |
| Backend `pytest` (no `.env.local`, so **no local S3 substitute available**) | **379 passed, 174 skipped, 0 failed** (319 s) |
| Portal `pnpm install --frozen-lockfile`, `tsc -b`, `pnpm build` | all OK |
| Portal `vitest run` | **141 / 141 passed** (12 files) |

Reading this honestly:

- The 174 skips are the tests that need an S3-compatible service. In the working tree, with the local S3 substitute running, the same suite is 553 passed / 0 skipped; 379 + 174 = 553. **A clean clone without S3 therefore exercises only about 69 % of the backend tests**; the S3 paths (direct upload, key compatibility, recovery) are *not* exercised there. I inferred the skip reason from the count equality; the log does not print skip reasons.
- The rehearsal checked the tree contents byte-for-byte against the working tree afterwards: 460 files compared, 452 identical; the 8 that differ are docs I kept editing after the export (README, PROGRESS, OPEN_DECISIONS, roadmap, two architecture docs, notices, decision register). No source file differs.
- It proves the tree is *self-contained*: nothing needed from untracked-but-ignored files. It does not prove a clean clone of the final commits, because nothing is committed.
- The disposable databases (`afm_p65_repro`, `afm_p65_repro_test`) and the copy were deleted afterwards.

**Secret scan before proposing evidence for commit:** the two secret values in `.env.local` were searched for across `docs/`, `backend/scripts`, `backend/tests`, `portal/src` and `README.md` — no hits; no `X-Amz-Signature` / `X-Amz-Credential` string appears in any document or evidence file (only code that *asserts* a signature is present).

## 8. Final checks

- `website/`: re-hashed at the very end → `44236a664d6c26240e86af9cabf923296f34a05152daed0e36f460db8d4f1819` (identical to baseline); `git status website` is empty.
- `HEAD` = `de6fbb3`; staged files = 0; stashes = 0; no branch created.
- Persistent `afm` database: still revision `0003`, 21 tables, 8 audit events, 5 sessions — unchanged.
- Local S3 substitute container `afm_s3` stopped (not removed). Owner's Vite on :5173 untouched.

## Appendix — file lists

### Group A — owner work, untracked (149 files, 15.0 MB)
- `backend/app/api/account.py`
- `backend/scripts/benchmark_delivery.py`
- `backend/tests/test_account.py`
- `backend/tests/test_media_delivery.py`
- `docs/portal-media-and-dropdowns/README.md`
- `docs/portal-ui-refresh/README.md`
- `portal/scripts/portal-ui-qa.mjs`
- `portal/scripts/review-board.mjs`
- `portal/src/components/ui/Icon.tsx`
- `portal/src/components/ui/SelectField.tsx`
- `portal/src/features/sharing/ShareLinkDialogs.tsx`
- `portal/src/lib/account.ts`
- `portal/src/pages/app/Account.tsx`
- `portal/src/pages/app/Storage.tsx`
- `portal/src/test/account.test.tsx`
- `portal/src/test/select.test.tsx`
- `portal/src/workspace.css`
- `docs/portal-media-and-dropdowns/evidence/…` — 86 files, 10.7 MB
- `docs/portal-ui-refresh/evidence/…` — 46 files, 4.2 MB

### Group B — owner-modified tracked files that Phase 6/6.5 also edited (33 files) — **needs `git add -p`**
- `.env.example`
- `backend/app/api/auth.py`
- `backend/app/config.py`
- `backend/app/main.py`
- `backend/app/media.py`
- `backend/app/watermark.py`
- `backend/app/worker.py`
- `docs/OPEN_DECISIONS.md`
- `docs/PROGRESS.md`
- `portal/src/App.tsx`
- `portal/src/api/photographer.ts`
- `portal/src/api/types.ts`
- `portal/src/components/layout/AppLayout.tsx`
- `portal/src/components/layout/AuthLayout.tsx`
- `portal/src/components/ui/Bits.tsx`
- `portal/src/components/ui/Button.tsx`
- `portal/src/components/ui/Dialog.tsx`
- `portal/src/components/ui/Field.tsx`
- `portal/src/components/ui/index.ts`
- `portal/src/features/upload/UploadPanel.tsx`
- `portal/src/features/upload/uploadManager.ts`
- `portal/src/index.css`
- `portal/src/lib/format.ts`
- `portal/src/pages/Auth.tsx`
- `portal/src/pages/app/Activity.tsx`
- `portal/src/pages/app/EventAlbums.tsx`
- `portal/src/pages/app/EventLayout.tsx`
- `portal/src/pages/app/EventPhotos.tsx`
- `portal/src/pages/app/EventSettings.tsx`
- `portal/src/pages/app/EventSharing.tsx`
- `portal/src/pages/app/Events.tsx`
- `portal/src/test/phase5.test.tsx`
- `portal/src/test/uploadManager.test.ts`

### Group C — Phase 6 (76 files; includes Phase 6 files edited again in 6.5)
- `.gitignore`
- `README.md`
- `backend/alembic/versions/0004_phase_6_storage_uploads_usage_migrations.py`
- `backend/app/api/assets.py`
- `backend/app/api/event_exports.py`
- `backend/app/api/events.py`
- `backend/app/api/export_common.py`
- `backend/app/api/guest.py`
- `backend/app/api/people.py`
- `backend/app/api/uploads.py`
- `backend/app/cli.py`
- `backend/app/deps.py`
- `backend/app/exports.py`
- `backend/app/faces/imaging.py`
- `backend/app/guest_deps.py`
- `backend/app/imagepolicy.py`
- `backend/app/jobs.py`
- `backend/app/models.py`
- `backend/app/storage/__init__.py`
- `backend/app/storage/base.py`
- `backend/app/storage/local.py`
- `backend/app/storage/providers.py`
- `backend/app/storage/registry.py`
- `backend/app/storage/s3.py`
- `backend/app/storageops.py`
- `backend/app/tombstones.py`
- `backend/app/uploads.py`
- `backend/app/usage.py`
- `backend/pyproject.toml`
- `backend/scripts/phase6_benchmark.py`
- `backend/scripts/phase6_cloud_cert.py`
- `backend/scripts/phase6_cost_worksheet.py`
- `backend/scripts/phase6_restore_rehearsal.py`
- `backend/scripts/phase6_seed.py`
- `backend/tests/conftest.py`
- `backend/tests/storage/__init__.py`
- `backend/tests/storage/conftest.py`
- `backend/tests/storage/test_contract.py`
- `backend/tests/storage/test_registry_and_config.py`
- `backend/tests/test_migration_0004.py`
- `backend/tests/uploads/__init__.py`
- `backend/tests/uploads/conftest.py`
- `backend/tests/uploads/helpers.py`
- `backend/tests/uploads/test_direct_upload.py`
- `backend/tests/uploads/test_lifecycle.py`
- `backend/tests/uploads/test_ops.py`
- `backend/tests/uploads/test_quota.py`
- `backend/tests/uploads/test_scenario_gaps.py`
- `docker-compose.yml`
- `docs/THIRD_PARTY_NOTICES.md`
- `docs/architecture/API_CONTRACTS.md`
- `docs/architecture/DATABASE_SCHEMA.md`
- `docs/architecture/PLATFORM_ARCHITECTURE.md`
- `docs/architecture/STORAGE_ARCHITECTURE.md`
- `docs/architecture/provider_pricing_inputs.template.json`
- `docs/phases/PHASE_06_BASELINE_AUDIT.md`
- `docs/phases/PHASE_06_IMPLEMENTATION_REPORT.md`
- `docs/phases/PHASE_06_PENDING_ITEMS.md`
- `docs/phases/PHASE_06_SECURITY_REVIEW.md`
- `docs/phases/PHASE_06_TEST_REPORT.md`
- `docs/references/COMPETITOR_REFERENCE_MAPPING.md`
- `docs/references/UI_UX_DESIGN_GUIDELINES.md`
- `docs/roadmap/MASTER_IMPLEMENTATION_ROADMAP.md`
- `docs/runbooks/PHASE_06_CLOUD_PROVIDER_VALIDATION.md`
- `docs/runbooks/PHASE_06_LOCAL_STORAGE_SETUP.md`
- `docs/runbooks/PHASE_06_RECOVERY_AND_MIGRATION.md`
- `portal/src/features/upload/directUpload.ts`
- `portal/src/pages/app/queries.ts`
- `portal/src/test/directUpload.test.ts`
- `docs/phases/evidence/…` — 7 files, 0.6 MB

### Group D — created in Phase 6.5 (74 files)
- `backend/app/profiling.py`
- `backend/scripts/phase65_e2e_stack.py`
- `backend/scripts/phase65_format_benchmark.py`
- `backend/scripts/phase65_migration_rehearsal.py`
- `backend/scripts/phase65_profile_upload.py`
- `backend/scripts/phase65_recovery_rehearsal.py`
- `backend/tests/test_trash_flow.py`
- `backend/tests/uploads/test_key_compat.py`
- `backend/tests/uploads/test_process_interruption.py`
- `backend/tests/uploads/test_recovery_and_replay.py`
- `docs/phases/PHASE_06_5_DATABASE_MIGRATION_READINESS.md`
- `docs/phases/PHASE_06_5_OWNER_DECISION_REGISTER.md`
- `docs/phases/PHASE_06_5_PENDING_ITEMS.md`
- `docs/phases/PHASE_06_5_PERFORMANCE_REPORT.md`
- `docs/phases/PHASE_06_5_RECOVERY_REPORT.md`
- `docs/phases/PHASE_06_5_SECURITY_REVIEW.md`
- `docs/runbooks/PHASE_06_5_PERSISTENT_DATABASE_MIGRATION.md`
- `portal/src/pages/app/EventTrash.tsx`
- `portal/src/test/trash.test.tsx`
- `docs/phases/evidence/phase65*` — 55 files, 1.6 MB (profile JSON, per-run API/worker logs, screenshots, benchmark/recovery/migration rehearsal results)
