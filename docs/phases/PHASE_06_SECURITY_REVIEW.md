# Phase 6 - Security review (storage, ingestion, processing)

Date: 2026-12-15. Scope: the code and behaviour added or changed by Phase 6, exercised against a real PostgreSQL and a **local** S3-compatible store.
**This review does not declare the system production-secure.** No cloud provider was contacted, no penetration test was done, and Phase 7 (security foundation) is
where the platform-wide items live. "Tested" below means an automated test or a recorded browser/HTTP probe exists; anything else is "reviewed" (read in the code) or "open".

Result in the tested scope: **no known critical authorization, cross-tenant or storage-access defect.** Residual risks are listed in section 3 and in `PHASE_06_PENDING_ITEMS.md`.

## 1. Threat model and what stops each threat

| # | Threat | Control | Evidence | Residual |
|---|---|---|---|---|
| T1 | **IDOR / cross-tenant access** to an upload session, photo, original, link, trash action | Every route resolves membership + role in SQL (`WRITE_ROLES = owner, photographer`); a foreign object answers **404**, never 403 or a different body | Tests: `test_u09_nobody_outside_the_workspace_can_see_or_drive_a_session`, `test_u10_signed_links_are_issued_only_to_members`, `test_the_trash_endpoints_are_scoped_to_the_workspace`. HTTP probe (status codes only) with a second throw-away account: 404 on foreign asset original/detail/link/trash, event assets, upload create/get/complete/cancel/urls; anonymous 401. Mutations M3/M3b (membership check removed) are caught. | Roles are only owner/photographer; finer roles come in Phase 8 |
| T2 | **Guest or anonymous** reaching upload routes | Guest sessions are a separate cookie scoped to `/api/guest`; upload routes need a user session | `test_a_guest_session_cannot_start_inspect_or_finish_an_upload`; anonymous probe 401 | none known |
| T3 | **Forged completion** (client claims a file arrived, or lies about size/type/digest) | `complete` has no body: the server asks the store what it holds, streams the staged bytes through SHA-256, re-checks size, decodes and validates format; signed PUT is bound to exact `Content-Length` and `Content-Type`; a client digest is only a hint that must match | `test_u09_storage_itself_refuses_bytes_of_the_wrong_size_or_type`, `..._bytes_that_do_not_match_the_announced_size_are_rejected`, `..._the_bytes_actually_read_are_checked_not_just_the_size_the_store_reports`, `..._wrong_digest_hint...`, `test_u09_completing_without_sending_anything_is_refused_and_recoverable`; mutations M4, M5 caught | Provider-side header binding on IDrive e2/B2 **not verified** (documented only) |
| T4 | **Client chooses where bytes go** (bucket, key, provider, upload id, part ETags) | None of these are accepted from the client; keys are server-generated with random tokens; canonical keys are never reused | `test_u09_the_client_cannot_choose_a_bucket_key_or_provider`; session JSON contains none of them (`test_u01_small_file_goes_to_private_storage_then_is_committed`) | none known |
| T5 | **Signed PUT replay** after finalize or cancel to swap the photo's bytes | The photo's bytes live under a *different*, server-written canonical key; the staging key is deleted at finalize/cancel | `test_u08_replaying_a_signed_put_after_finalize_cannot_change_the_committed_photo`, `test_u08_replay_after_cancel_cannot_become_a_photo` | A replayed PUT can re-create an **orphan staging object** until the URL expires (15 min) and cleanup runs; it never becomes a photo and counts against nothing (P6-B08) |
| T6 | **Signed GET leakage/replay** | Short TTL (120 s default), `no-store`, bound to one key and method, filename neutralised; membership re-checked when issued; none for trashed photos | Probe: no signature 403, tampered signature 403, signature reused for another key 403, works without cookie within lifetime; `test_u11_the_bucket_is_private_and_signed_links_are_scoped`, `test_signed_get_works_then_expires` | **A leaked link cannot be revoked before it expires** (P6-B07). Treat 120 s as the exposure window |
| T7 | **Public bucket** / anonymous listing | Application never needs public access; objects private | Contract + cert run on the local store: anonymous GET and list denied | Real providers: bucket privacy must be set by the owner in the console and **verified with the cert script** (not run) |
| T8 | **Quota abuse / races** (parallel uploads exceeding quota, reservation leaks) | Reservations written under a `SELECT ... FOR UPDATE` on the workspace row; append-only ledger; bounded pending sessions per event (429); expired/canceled sessions release in the same statement | `tests/uploads/test_quota.py` (real threads), `usage.reconcile`, DB CHECK `settled_holds_no_reservation`; mutation M2 (lock removed) caught | Quota counts originals only (P6-B16). **No request rate limits** yet (Phase 7; limiters elsewhere are in-memory per process) |
| T9 | **File bombs / hostile files** (huge pixel dimensions, truncated, fake MIME, animated, polyglot) | Size cap at initiation; pixel-count check from the header **before** decoding; animated refused; bytes (not name/type) decide; decode failures reject cleanly | `test_u14_a_decompression_bomb_is_refused_before_any_pixel_is_decoded`, `test_u12_*`, `test_u13_heic_and_raw_are_refused_with_an_honest_message` | **No antivirus/malware scan** (P6-B11). Verification decodes inside the API process (CPU/memory per request is bounded by the caps, but there is no per-user concurrency limit yet) |
| T10 | **Metadata leakage** (GPS, device, owner name) | GPS is never read or stored; only orientation, make, model and capture time are kept; derivatives are rebuilt from pixels with no EXIF; guest "original" downloads strip all metadata (existing D4 behaviour) | `test_u15_derivatives_carry_no_metadata_and_the_original_keeps_it`, `test_u15_malformed_exif_never_breaks_an_upload` | The stored **original keeps its EXIF, including GPS**, by design; it is private to members and stripped on guest downloads. Camera make/model/capture time are visible to members |
| T11 | **Deletion races** (delete or trash while uploading/processing; resurrecting files) | Purge locks the asset row, writes the tombstone and deletes rows in one transaction; worker takes the asset row last and checks its lease **token** before committing; trash stops processing | `test_u18_*`, `test_u16_*` (stale worker cannot commit or fail its replacement's job); mutation M1 (token reloaded from DB) caught; `test_an_album_deleted_while_the_file_was_uploading_refuses_the_photo_cleanly` | none known in tested paths |
| T12 | **Orphans and over-deletion by cleanup** | Dry-run default; only the managed `v1/` prefix; grace period; second independent reference check before each delete; tombstone-owned keys skipped | `test_u20_*` (7 tests); mutation M7 (reference check removed) caught | Legacy-key objects are reported, never auto-deleted (P6-B19) |
| T13 | **Provider outage / misconfiguration** (wrong bucket, disabled provider, silent fallback) | Fail closed: no fallback to another store; bucket recorded per object and compared | `test_u21_an_unavailable_provider_fails_closed_without_falling_back`, registry tests; mutation M6 (bucket check disabled) caught | none known |
| T14 | **Crash windows** (after the object write, before the DB commit; processing crash) | Canonical object is withdrawn on failure; asset, original row, ledger and job commit in ONE transaction (no separate "dispatch" step to lose); stale `finalizing` sessions are taken over after the lease | `test_u17_crash_during_finalize_leaves_no_asset_and_is_recoverable`, `test_the_photo_its_original_and_its_job_become_visible_together`, `test_u16_a_crash_before_the_worker_commits_loses_nothing` | none known |
| T15 | **Idempotency abuse / lost responses** | Key + request hash; same key with a different request = 409; completion idempotent | `test_u06_*`, `test_u07_the_same_idempotency_key_sent_in_parallel_makes_one_reservation` | Keys are per-user random, not secrets |
| T16 | **Secret leakage** (credentials, signed URLs, signatures in logs/reports/tracked files) | Credentials only from environment / git-ignored `.env.local`; `.env.example` holds placeholders; manifest and cleanup reports contain provider ids, opaque keys, counts - never URLs; the cert script never prints signatures | `test_manifest_lists_every_stored_representation_without_any_secret`; review of the new modules; benchmark and cert reports checked | **No automated log-scraping test**; storage-client debug logging must stay off in production. The local store's **root** credentials were used for the disposable container only |
| T17 | **CORS** misuse | Local store: origins limited to the portal's dev origins (`AFM_S3_CORS_ORIGINS`); cert script checks a real cross-origin PUT exposes `ETag` | Browser run (cross-origin multipart worked); cert check on the local store | Cloud buckets' CORS **not configured or tested**; must list the portal origin only (runbook) |
| T18 | **Cookie-session CSRF** on the new POST routes | Not changed by Phase 6 (JSON body + `Idempotency-Key` header requirement, SameSite cookie settings of the existing session) | not separately tested | **Open for Phase 7** (P7 input list) |

## 2. Mutation checks (do the security tests actually bite?)

Each mutation was applied to the real code, the targeted tests were run, and the file was restored (verified by diff).

| Mutation | Result |
|---|---|
| M1 worker fencing token reloaded from the DB instead of held in memory | caught (`test_u16_*` fail) |
| M2 `with_for_update` removed from the workspace-row lock | caught (quota race test fails) |
| M3 / M3b membership user or organisation check dropped in `load_session` | caught (`test_u09_*` / `test_u10_*` fail) |
| M4 declared SHA-256 hint not enforced | caught |
| M5 post-stream size check removed | **initially survived** -> added `test_u09_the_bytes_actually_read_are_checked_...` -> caught |
| M6 registry bucket-mismatch check disabled | caught |
| M7 cleanup's second reference check disabled | caught |

## 3. Residual risk and what the owner must still do

1. **Cloud providers unverified** (T3/T7/T17): run the opt-in certification (`PHASE_06_CLOUD_PROVIDER_VALIDATION.md`) with a disposable bucket before trusting any provider claim.
2. **No early revocation of signed GET links** (T6).
3. **No malware scanning, no per-user concurrency/rate limits, in-process decode** (T8, T9): Phase 7.
4. **Encryption at rest** is whatever the provider offers; B2 documents SSE-KMS as unsupported; no key-management decision exists (P6-B09).
5. **Originals keep GPS** (T10): confirm this is the intended product behaviour; changing it would alter what a photographer's "original" means.
6. **Least privilege**: use bucket-scoped application keys (P6-B05).
7. Versioned or Object-Lock buckets can keep bytes after "delete forever" (see the cloud runbook): decide before real guest data is stored.
8. The `.gitignore` finding (baseline audit F1) means the storage package is **not yet in version control**; commit it after review or the deployed code cannot run.

## 4. What was deliberately not tested

Live provider behaviour; browser XSS/CSP of the portal as a whole; TLS configuration; dependency/vulnerability scan (Phase 7/23); load against a remote object store; native assistive technology.
