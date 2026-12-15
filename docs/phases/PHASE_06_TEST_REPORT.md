# Phase 6 - Test report

Date: 2026-12-15. Machine: Windows 11, Intel i5-13450HX, 31.7 GB RAM, Docker Desktop, PostgreSQL 17 + pgvector in Docker, Python 3.12, Node/pnpm for the portal.
Every number below comes from a command run in this session; "simulated" and "not run" are stated where they apply.

## 1. Summary

| Suite | Command (from `backend/` or `portal/`) | Baseline (before Phase 6) | Final |
|---|---|---|---|
| Backend, incl. real-model face tests | `.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider -rs` | 316 + 33 = 349 passed | **526 passed** in 7 min 44 s (final run, after the lint/format fixes and the five scenario-gap tests; an earlier full run of the same tree, before the gap tests were added, gave 521 passed) |
| Of which new in Phase 6 | `pytest --collect-only -q` per file | - | **177** = 59 storage (26 contract + 33 registry/config) + 117 uploads (44 direct, 34 lifecycle, 22 ops, 12 quota, 5 scenario gaps) + 1 migration replay. 349 baseline + 177 = 526. |
| Portal unit tests | `pnpm exec vitest run` | 102 passed (10 files) | **132 passed (11 files)** |
| Portal types / lint | `pnpm exec tsc -b` / `pnpm exec oxlint` | exit 0 / warnings only | **exit 0 / warnings only** (react-refresh `only-export-components`, as at baseline) |
| Backend lint | `ruff check app tests scripts` | clean (the storage package was invisible to ruff, see baseline audit F1) | **All checks passed** after fixing 7 findings that became visible. `ruff format --check`: only `app/config.py` differs and it was already unformatted at `HEAD`. |
| Migration replay | `tests/test_migration_0004.py` | n/a | upgrade `0003`->`0004` with Phase 5 data, `alembic check` clean, constraints bite, downgrade, re-upgrade: **passed** |
| Website unchanged | hash of 77 files + `git status` | baseline `44236a66...f1819` | **identical** (`cmp` of the two hashes; `git status --short website` empty; `git ls-tree` prefix `9d0ce01c79a7de64` unchanged) |

No test was skipped (`-rs` printed none) and no test was edited to make it pass: the single failure during development (a cleanup test polluted by objects left by earlier tests in the
shared bucket) was fixed by giving the production `cleanup` function a per-workspace scope, and a test for that scope was added. Where a mutation survived a test (M5) a stronger test was added.

## 2. What is real and what is simulated

| Area | Real | Simulated / substituted |
|---|---|---|
| Database | A real PostgreSQL 17 (+pgvector); the tests create and drop their own `afm_test`; the migration test builds `afm_test_mig` at revision 0003 | - |
| Object store | A real S3-protocol server (`pgsty/silo`, a MinIO fork) in a disposable container on `127.0.0.1:19000`; bytes travel over HTTP by signed URL; versioning, multipart, CORS exercised | **It is not IDrive e2, not Backblaze B2 and not upstream MinIO.** Latency and throttling of a real provider are absent. |
| Browser | Real Chromium driven through Playwright against a disposable API + worker + Vite | One desktop profile and a 390 px emulation; **no real phone** |
| Crashes / races | Real threads; hooks that fire at the exact moment (after the object write, mid-processing, lease takeover) | A "crash" is an injected exception, not a killed process |
| Images | Synthetic generated JPEG/PNG/WebP (and noise images for size) | **No screenshots or real people** used as fixtures |
| Providers other than the local ones | - | **IDrive e2 and B2: NOT RUN - OWNER AUTHORIZATION REQUIRED** |

## 3. Official scenario ids (U01-U22 from the Phase 06 prompt) mapped to evidence

The `u01...u22` labels inside test names are this suite's own numbering and **do not** equal the official ids; this table is the authoritative mapping. "Browser" = the real-browser run (section 6).
Coverage is stated honestly: **Covered**, **Partial** (what is missing), or **Not run**.

| ID | Official scenario | Evidence | Verdict |
|---|---|---|---|
| U01 | JPEG and PNG upload persists owner/event/digest/derivatives/usage | `test_u01_small_file_goes_to_private_storage_then_is_committed`, `test_u01_original_is_served_back_unchanged`, `test_u15_a_transparent_png_gets_a_clean_background_not_black` (PNG through the whole pipeline), `test_webp_goes_through_the_direct_path_and_is_processed`, `test_the_ledger_and_the_live_numbers_agree_after_a_mixed_workload`; Browser: JPEGs | Covered (browser did not upload a PNG) |
| U02 | Multi-file and nested-folder upload, duplicate names, Unicode names | `test_folder_import_creates_the_folder_structure_once`, `test_same_name_different_content_makes_two_photos_and_unicode_names_survive`, `test_u12_hostile_names_and_paths_are_neutralised`; Browser: 3 files into `Day1/Sub` + `Day2` | Covered |
| U03 | Multipart interrupted and resumed | `test_u03_multipart_upload_completes_and_matches_the_original`, `..._resume_after_reload_sends_only_the_missing_parts`, `..._complete_with_a_missing_part_is_refused_and_can_be_retried`, `..._part_urls_are_bounded_and_validated`; vitest `resumes: only the parts storage does not hold are sent`, `does not trust a part of the wrong size`; Browser: 20 MB in 3 parts | Covered (interruption simulated at the API/part level, not by cutting a real network) |
| U04 | Pause, resume, cancel; stale parts cleaned | `test_u04_cancel_frees_the_space_and_aborts_the_provider_upload`, `test_u04_a_verified_upload_cannot_be_canceled`, `test_a_canceled_upload_gives_its_space_back_at_once`, `test_u20_stale_multipart_uploads_are_aborted_but_live_ones_are_not`; vitest `stops promptly when the user pauses or cancels`; Browser: pause -> cancel -> resume | Covered |
| U05 | Expired URL, renewal, invalid session, network loss | `test_u05_expired_session_is_closed_refunded_and_cleaned_up`, `test_u05_housekeeping_expires_forgotten_sessions`, `test_u05_an_expired_signature_is_renewed_without_a_new_session`, `test_signed_get_works_then_expires`; vitest `renews an expired signature and tries again`, `gives a transient storage failure back to the queue...` | Covered (network loss simulated through failing PUT callbacks) |
| U06 | Idempotency and lost response | `test_u06_*` (4), `test_u07_the_same_idempotency_key_sent_in_parallel_makes_one_reservation`; vitest `reuses one Idempotency-Key across retries...`, `treats a replay of an already finished upload as success...` | Covered |
| U07 | Quota race | `tests/uploads/test_quota.py` (12; real threads) incl. `test_u07_simultaneous_uploads_cannot_oversubscribe_the_quota`; mutation M2 | Covered |
| U08 | Same file name / different content; same bytes / new request | `test_same_name_different_content_makes_two_photos_...`, `test_u02_exact_duplicate_is_reused_charges_nothing_and_keeps_no_second_copy`, `test_u02_same_bytes_in_another_event_is_a_separate_asset`, `test_u07_two_uploads_of_the_same_bytes_finalized_at_once_make_one_photo`, `test_a_duplicate_of_a_trashed_photo_is_refused_with_a_clear_reason` | Covered |
| U09 | Replay of the staging PUT after finalize or cancel | `test_u08_replaying_a_signed_put_after_finalize_cannot_change_the_committed_photo`, `test_u08_replay_after_cancel_cannot_become_a_photo` | Covered (orphan staging bytes remain until cleanup: P6-B08) |
| U10 | Unauthorized, cross-tenant, guest, forged completion | `test_u09_nobody_outside_the_workspace_can_see_or_drive_a_session`, `..._the_client_cannot_choose_a_bucket_key_or_provider`, `..._completing_without_sending_anything...`, `..._storage_itself_refuses_bytes_of_the_wrong_size_or_type`, `..._bytes_that_do_not_match_the_announced_size...`, `..._the_bytes_actually_read_are_checked...`, `..._wrong_digest_hint...`, `test_u10_signed_links_are_issued_only_to_members`, `test_a_guest_session_cannot_start_inspect_or_finish_an_upload`, `test_the_trash_endpoints_are_scoped_to_the_workspace`; Browser HTTP probe (status codes only) with a second account | Covered |
| U11 | Anonymous bucket GET/list denied; signed links within lifetime | `test_u11_the_bucket_is_private_and_signed_links_are_scoped`, `test_u11_signed_link_is_unavailable_for_the_legacy_disk_provider`, contract tests in `tests/storage/test_contract.py`; `phase6_cloud_cert.py --provider local_s3 --run` 11/11; Browser probe (no signature 403, tampered 403, other key 403) | Covered **on the local store only** |
| U12 | Corrupt, fake MIME, RAW, HEIC, oversized, malformed EXIF | `test_u12_text_renamed_to_jpg_is_refused`, `..._random_bytes_with_a_jpeg_name...`, `..._a_truncated_jpeg_is_refused_as_damaged`, `..._the_bytes_decide_not_the_extension`, `test_u13_heic_and_raw_are_refused_with_an_honest_message`, `test_u14_a_decompression_bomb_...`, `test_u14_empty_and_oversized_declarations...`, `test_u15_malformed_exif_never_breaks_an_upload`; Browser: corrupt `.jpg` -> 415 message; `.heic` refused in the browser | Covered |
| U13 | EXIF rotation, transparency, missing time zone, GPS | `test_u15_every_exif_orientation_is_applied_...` (8 orientations), `test_u15_derivatives_carry_no_metadata_and_the_original_keeps_it` (GPS), `test_u15_a_transparent_png_...`, `test_a_capture_time_without_a_time_zone_is_kept_as_the_camera_wrote_it` | Covered |
| U14 | Worker/storage failure, restart, lease expiry | `test_u16_a_worker_that_lost_its_lease_cannot_commit_over_its_replacement`, `..._a_stale_worker_that_FAILS_...`, `..._fencing_token_changes_with_every_lease`, `..._a_crash_before_the_worker_commits_loses_nothing`, `test_u21_an_unavailable_provider_fails_closed_without_falling_back`, `..._a_deletion_that_could_not_reach_its_provider_is_retried_later`, existing `tests/test_worker.py` | Covered (process restart simulated by dropping the worker object, not by killing a process) |
| U15 | Crash after object write/before commit; after commit/before dispatch | `test_u17_crash_during_finalize_leaves_no_asset_and_is_recoverable`, `test_the_photo_its_original_and_its_job_become_visible_together` (job is part of the commit: there is no later dispatch step) | Covered |
| U16 | Delete during upload or processing | `test_u18_delete_in_the_middle_of_processing_leaves_nothing_behind`, `..._trash_in_the_middle_of_processing_stops_the_worker_cleanly`, `..._deleting_an_event_cleans_up_uploads_still_in_flight`, `test_an_album_deleted_while_the_file_was_uploading_refuses_the_photo_cleanly`, `test_an_archived_event_accepts_no_new_uploads_and_pauses_finalizing` | Covered |
| U17 | Soft delete, restore, purge | `test_u19_*` (6), `test_a_photo_trashed_before_it_was_processed_is_processed_after_restore`, `test_a_failed_photo_can_be_retried_but_a_refused_one_cannot` | Covered (API only; **no portal trash screen**) |
| U18 | Stale session/orphan dry-run and scoped cleanup | `test_u20_dry_run_reports_orphans_and_deletes_nothing`, `..._cleanup_can_be_limited_to_one_workspace`, `..._apply_removes_only_orphans_...`, `..._a_young_object_is_never_an_orphan_yet`, `..._an_object_that_becomes_referenced_after_the_listing_is_spared`, `..._keys_a_deletion_manifest_still_owns_are_left_to_it`, `..._foreign_files_outside_the_managed_prefix_are_never_touched`, `..._the_legacy_local_layout_is_report_only`; mutation M7; CLI dry run on the e2e database | Covered |
| U19 | Default-provider change | `test_u21_changing_the_default_provider_never_moves_or_orphans_existing_photos`, `..._one_event_can_hold_photos_on_two_providers_and_delete_removes_both`, registry tests | Covered |
| U20 | Migration interrupted/resumed, wrong digest, cutover/rollback, restore | `test_u22_migrate_copy_verify_cutover_then_rollback`, `..._the_source_is_never_deleted_and_rollback_refuses_once_it_is_gone`, `..._a_corrupted_source_is_never_propagated...`, `..._a_bad_copy_is_detected_by_reading_the_destination_back`, `..._an_existing_different_object_at_the_destination_is_never_overwritten`, `..._migration_resumes_from_its_checkpoints_and_is_idempotent`, `..._an_object_changed_after_planning_is_left_alone_at_cutover`, `..._planning_rules`, `..._restore_rehearsal_originals_plus_metadata_are_enough`, `test_migration_0004`, `test_manifest_lists_every_stored_representation_without_any_secret`; restore rehearsal script (section 7) | Covered (local disk -> local S3 only; no provider-to-provider run) |
| U21 | Existing flows still work; website unchanged | Baseline 316 + 33 backend and 102 portal tests all still pass inside the final totals; website hash identical (section 1) | Covered |
| U22 | Accessible controls on desktop and mobile | Browser: 390 px pass (no horizontal overflow, no unnamed controls, labelled progress bars, 3 live regions, `lang`, image alts), screenshots `docs/phases/evidence/phase06/phase6_upload_{desktop,mobile}.png`; vitest on the upload panel | **Partial**: no automated axe scan was run on the upload UI, no keyboard-only pass recorded, no screen reader |

## 4. Provider matrix

| Provider | Status | Evidence |
|---|---|---|
| Local disk (`local`) | Tested | contract suite, all legacy behaviour, `test_u21_*`; classic upload benchmark |
| Local S3 substitute (`local_s3`, Silo) | Tested | contract suite (26 tests), all of `tests/uploads`, cert script 11/11, browser, benchmarks, restore rehearsal |
| IDrive e2 (`idrive_e2`) | **NOT RUN - OWNER AUTHORIZATION REQUIRED** | `phase6_cloud_cert.py --provider idrive_e2` exits 3 without any network call; documentation facts only |
| Backblaze B2 (`b2`) | **NOT RUN - OWNER AUTHORIZATION REQUIRED** | same |
| Cloud compatibility | **NOT VERIFIED** | |

## 5. Contract and cert checks on the local S3 store (`phase6_cloud_cert.py --provider local_s3 --run`, 11/11 PASS)

Bucket probe; put/stat/read-back with SHA-256; overwrite refused; signed PUT refuses wrong length and wrong type; signed GET works, filename neutralised, expires; anonymous GET and list denied (403); multipart 5 MiB + 1 MiB
with `list_parts`, assemble, abort; CORS preflight and `ETag` exposed on a real cross-origin PUT; delete all versions; the prefix proved empty. (Local versioning status was "off".)

## 6. Real-browser walkthrough (disposable stack: database `afm_phase6_e2e`, API on 8011, worker, Vite on 5173, throw-away account at `example.com`, synthetic images)

| Step | Result |
|---|---|
| Migrations 0001->0004 on the disposable database | applied; owner's `afm` untouched (still 0003) |
| 3 JPEGs (single PUT each) + 20 MB JPEG (3 parts, cross-origin to the store, `ETag` exposed) | all Ready, thumbnails shown |
| Corrupt file named `.jpg` | rejected at verification (415), session `rejected`, reservation released, message shown |
| `.heic` | refused in the browser with the honest message |
| Pause, cancel, resume | resumed upload completed (see P6-B20 for the duplicate-row wording) |
| Folder import without an album | blocked with "Choose an album to import a folder into"; with an album: folders `e2e_folder/Day1/Sub` and `Day2` created and 3 photos Ready |
| Storage footer | updated (22.3 MB) |
| Database check | sessions and ledger consistent: reserve/commit/release exactly once per session |
| 390 px width | no horizontal overflow; all controls named; progress bars labelled; 3 live regions; `lang=en`; no image without alt |
| Authorization probe (status codes only, second throw-away account) | owner 200; anonymous 401; other tenant 404 on asset original/detail/link/trash, event assets, upload create/get/complete/cancel/urls; signed URL works without cookie; same object without signature 403, tampered 403, signature reused for a different key 403 |

Not covered by the browser pass: a PNG upload through the UI, a real phone, keyboard-only operation, Firefox/Safari.

## 7. Recovery and migration evidence

- **Migration replay** (`tests/test_migration_0004.py`): Phase 5-shaped database (organisation, user, membership, event, ready photo with 3 objects, a succeeded job, an export job) -> upgrade -> counts equal and ORM reads old rows (`backend == 'local'`, `bucket IS NULL`) -> new CHECKs reject bad values -> `alembic check` clean -> downgrade to 0003 with data intact and new structures gone -> re-upgrade.
- **Restore rehearsal** (`scripts/phase6_restore_rehearsal.py` on the 1,329-photo benchmark database): dump 0.96 s (1,136,620 bytes); restore 1.81 s; row counts equal (organization 8, event 6, media_asset 1329, storage_object 3987, upload_session 1231, usage_ledger 2462); **3,987 of 3,987** stored objects read back with matching size and SHA-256 (735,938,937 bytes in 55.01 s), 0 missing -> PASS. This is a one-machine rehearsal, not an RTO/RPO claim.
- `afm usage reconcile`: ok, no findings. `afm storage cleanup --provider local_s3 --grace-hours 0` (dry run) on the same data: 3,887 examined, 3,887 referenced, 0 orphans; the 100 other objects are legacy-key originals from the classic-path benchmark and sit outside the managed prefix.
- `afm queue stats`: 1,329 `process_asset` succeeded, duration p50 0.014 s / p95 0.03 s, 0 failures, derivative ratio 1.0.

## 8. Mutation checks (do the tests bite?)

All eight mutations are now caught (table in `PHASE_06_SECURITY_REVIEW.md`). One (M5, post-stream size check removed) initially survived and led to a new test.
A ninth check covered the guest-authorization test added late: removing the signed-in-user requirement from `GET /uploads/{id}` makes
`test_a_guest_session_cannot_start_inspect_or_finish_an_upload` fail; the file was restored and compared byte for byte with the original.

## 9. Benchmarks (this machine, one uvicorn process + one worker + Silo container on a Docker volume; synthetic 1600x1067 JPEGs of about 270 KB; face search off)

| Run | Files | Concurrency | Upload time | Files/s | MB/s | Latency p50 / p95 / max (s) | Failures | All Ready after |
|---|---|---|---|---|---|---|---|---|
| direct | 20 | 4 | 5.714 s | 3.5 | 0.921 | 1.012 / 1.381 / 1.435 | 0 | +3.236 s |
| direct | 100 | 4 | 22.657 s | 4.41 | 1.151 | 0.865 / 1.005 / - | 0 | +8.489 s |
| direct | 100 | 8 | 17.578 s | 5.69 | - | 1.373 / 1.622 / - | 0 | +15.904 s |
| direct | 1000 | 4 | 207.773 s | 4.81 | 1.25 | 0.803 / 0.984 / 1.113 | 0 | +73.073 s |
| classic POST (baseline path) | 100 | 4 | 6.598 s | 15.16 | - | 0.262 / 0.316 / - | 0 | +19.514 s |
| direct multipart (one 45 MB file) | 1 | - | 7.006 s | - | 6.183 | - | 0 | - |

Stored bytes for the 1000-file run: originals 272,312,140; previews 207,426,676; thumbnails 5,297,552.
**Reading:** on one machine the direct path uploads more slowly than the classic POST (its `complete` step re-reads, hashes, decodes and re-writes each object) while processing finishes sooner. Its benefits are
verified ingestion, resumability and taking large bodies off the API; it is not a speed-up here (P6-B18). **Not measured:** CPU, memory and scratch-disk peaks, database operation counts, egress and API-call counts, browser memory,
runs above 1000 files, a remote object store (P6-B17, P6-B23). Generating 1001 fixture images took 5 m 41 s.

## 10. Known failures and gaps

No failing test. Gaps (all carried to `PHASE_06_PENDING_ITEMS.md`): live cloud runs; real phone; no axe/keyboard/screen-reader pass for the upload UI; process-kill (as opposed to injected-exception) crash tests; provider-to-provider migration; load beyond 1000 files; resource-usage measurement.
