# Phase 6 - Implementation report (Cloud storage, ingestion and image processing)

Date: 2026-12-15. Repository `D:\qa_learning\Event_Photo_Platform\ai_face_matching`, branch `main`, HEAD `de6fbb3`. **Nothing is committed or pushed.**

## 0. Verdicts (kept separate on purpose)

| Question | Verdict | Why |
|---|---|---|
| Local engineering | **PASS WITH CONDITIONS** | Everything in 6.1-6.4 that can be verified without a cloud account is implemented and tested against a real PostgreSQL and a real (local, S3-compatible) object store, plus a real-browser walkthrough. Conditions: HEIC/RAW not ingested, no trash screen in the portal, direct upload is not faster on one machine (finding below), local store used root credentials. |
| IDrive e2 live | **NOT RUN - OWNER AUTHORIZATION REQUIRED** | No live call was made; no credentials, bucket, budget or cleanup plan was authorized. |
| Backblaze B2 live | **NOT RUN - OWNER AUTHORIZATION REQUIRED** | Same. |
| Cloud compatibility | **NOT VERIFIED** | The adapter is a standard S3 (SigV4) client verified against a local MinIO-fork substitute. Provider facts are documentation-only. |
| Production | **NOT AUTHORIZED / NOT CERTIFIED** | Nothing was deployed. Roadmap Phase 23 owns certification. |
| Roadmap completion gate ("real upload, retrieval, processing, recovery and deletion end to end in an authorized test environment") | Met for the local disposable environment; **HOLD** for cloud (needs the owner) | |
| Owner hold | **Yes** - stop and wait for review. Phase 7 was not started and no Phase 7 prompt was written. | |

## 1. What was built, by sub-phase (checklist with evidence)

Legend: **Done** = implemented and covered by automated tests (and browser where stated); **Partial**; **Not done**. Test files are under `backend/tests/` (counts and
the official scenario mapping are in `PHASE_06_TEST_REPORT.md`).

### 6.1 Repository audit and storage abstraction

| Requirement | Status | Evidence |
|---|---|---|
| Audit Phases 0-5 | Done | `PHASE_06_BASELINE_AUDIT.md` (found F1: `HEAD` missing `app/storage`, fixed in `.gitignore`) |
| Universal provider interface | Done | `app/storage/base.py` (`StorageAdapter`/`ObjectStore`, `Capabilities`, errors, key builders), `local.py` (legacy disk), `s3.py` (`S3Storage`, boto3 SigV4) ; `tests/storage/test_contract.py` runs the same contract against disk and S3 |
| Retain a MinIO-compatible local store for development | Done, with a deviation | `docker-compose.yml` profile `s3`, service `afm_s3` (`pgsty/silo`, MinIO fork; upstream MinIO's community repo is archived). Labelled "local S3-compatible substitute, not a MinIO verification". |
| IDrive e2 and B2 prepared | Done (prepared, **not exercised**) | `app/storage/providers.py` profiles with `evidence="documented"`; env-var configuration; `scripts/phase6_cloud_cert.py` (opt-in); `docs/runbooks/PHASE_06_CLOUD_PROVIDER_VALIDATION.md` |
| Configurable providers without changing workflows | Done | `app/storage/registry.py`: default provider for NEW objects, per-object routing by `storage_object.backend`/`bucket`, fail-closed on unknown/disabled/unconfigured provider or bucket mismatch; tests `test_u21_*` in `tests/uploads/test_lifecycle.py`, `tests/storage/test_registry_and_config.py` |
| Storage usage tracking | Done | `app/usage.py` (append-only `usage_ledger`, reservations, `reconcile`), `/api/account/usage` extended, portal Storage page footer; `tests/uploads/test_quota.py`, `tests/test_account.py` |

### 6.2 Upload and ingestion engine

| Requirement | Status | Evidence |
|---|---|---|
| Individual, multiple-file and folder uploads | Done for file picker and folder picker; drag-and-drop of a whole directory **not done** (P6-B04) | `portal/src/features/upload/directUpload.ts`, `UploadPanel.tsx`; `test_folder_import_creates_the_folder_structure_once`; browser run (3 photos into `Day1/Sub`, `Day2`) |
| Direct-to-object-storage | Done | `app/uploads.py` `initiate`, `sign_urls`, `finalize`; routes `app/api/uploads.py`; signed PUT bound to exact length + content type (`test_u09_storage_itself_refuses_bytes_of_the_wrong_size_or_type`) |
| Multipart and resumable | Done (provider-side parts; resume = ask the store which parts it holds) | `test_u03_*`; browser: 20 MB file in 3 parts. tus not built (D5, P6-B06) |
| Background upload queue; pause/resume/cancel/retry | Done | `uploadManager.ts`, `directUpload.ts`, `portal/src/test/directUpload.test.ts`, browser pause->cancel->resume |
| Interrupted-network recovery | Done | `test_u03_resume_after_reload_sends_only_the_missing_parts`, `test_u05_an_expired_signature_is_renewed_without_a_new_session`, `directUpload.test.ts` |
| Duplicate detection | Done (exact bytes within an event, by SHA-256) | `test_u02_exact_duplicate_*`, unique partial index in `0004` |
| Checksum verification | Done: the server **reads the staged bytes back and hashes them** (provider checksums are not relied on); optional client digest is checked | `finalize`, `test_u09_*digest*`, `test_u09_the_bytes_actually_read_are_checked_not_just_the_size_the_store_reports` |
| Original filename preserved | Done (display name, NFC-normalised, never in a storage key) | `clean_display_name`, `test_same_name_different_content_makes_two_photos_and_unicode_names_survive` |
| File-type and size validation | Done: bytes decide, not extension/declared type; pixel-count limit before decode | `app/imagepolicy.py`, `test_u12_*`, `test_u14_*` |
| Quota enforcement | Done: originals + in-flight reservations, serialised per workspace | `usage.lock_org`, `test_u07_*` (real threads); mutation M2 proves the lock matters |
| Idempotency | Done | `Idempotency-Key` + request hash, `test_u06_*` |

### 6.3 Image processing

| Requirement | Status | Evidence |
|---|---|---|
| Thumbnail and web-optimised image | Done (JPEG derivatives, existing sizes 480 px / 1920 px) | `app/media.py`, `app/worker.py`; `test_u01_small_file_goes_to_private_storage_then_is_committed` |
| Original preserved | Done, byte for byte | `test_u01_original_is_served_back_unchanged` |
| EXIF extraction; orientation; capture date; camera | Done (only orientation, make, model, capture time are kept; GPS is never read or stored) | `imagepolicy._read_exif`; `test_u15_*` (8 orientations, GPS stays in original only, malformed EXIF, no time zone invented) |
| Background workers; retries; failed-file recovery; status | Done | `app/worker.py`, `app/jobs.py` (fenced leases), `POST /assets/{id}/retry`, `failure_code`; `test_u16_*`, `test_a_failed_photo_can_be_retried_but_a_refused_one_cannot` |
| JPEG, PNG, WebP | Done | `test_webp_goes_through_the_direct_path_and_is_processed`, transparent PNG test, browser JPEG |
| Supported HEIC | **Not done** - refused with an honest message | `test_u13_heic_and_raw_are_refused_with_an_honest_message`; P6-B03 |
| Camera RAW compatibility assessment | Assessment only: refused, not decoded | this report section 5; P6-B03 |
| Processing progress | Done (status polling, `/events/{id}/processing`, `queue stats`) | `test_queue_stats_describe_backlog_durations_retries_and_failures` |

### 6.4 Storage lifecycle

| Requirement | Status | Evidence |
|---|---|---|
| Deletion and restoration | Done (API): trash, restore, permanent purge; **portal has no trash screen** (P6-B04) | `tests/uploads/test_lifecycle.py` `test_u19_*` |
| Temporary file cleanup | Done: expiry of abandoned sessions, staging cleanup, stale multipart abort | `test_u05_housekeeping_expires_forgotten_sessions`, `test_u20_stale_multipart_uploads_are_aborted_but_live_ones_are_not` |
| Orphan detection | Done, dry run by default, managed prefix only, grace period, re-check before delete, optional per-workspace scope | `storageops.cleanup`, `test_u20_*` |
| Event retention and expiry | Manual only (decision R1). `purge-trash` is an operator command, never scheduled. | `test_u19_nothing_is_purged_unless_an_operator_asks` |
| Backup and recovery strategy | Done as procedure + measured rehearsal | `docs/runbooks/PHASE_06_RECOVERY_AND_MIGRATION.md`, `scripts/phase6_restore_rehearsal.py` |
| Storage reconciliation | Done | `usage.reconcile`, `afm usage reconcile`, `afm storage manifest` |
| Provider migration | Done (copy via process, SHA-256 at both ends, checkpoints, source never deleted, CAS cutover, rollback) | `storageops.plan_migration/run_migration/cutover/rollback`, `test_u22_*` |

## 2. How the pieces fit

```mermaid
sequenceDiagram
  participant B as Browser (portal)
  participant A as API
  participant S as Object store (private)
  participant W as Worker
  B->>A: POST /events/{id}/uploads (Idempotency-Key, name, size, type)
  A->>A: lock workspace row, reserve quota, create session
  A-->>B: session + signed PUT url(s)  (no bucket/key/provider disclosed)
  B->>S: PUT bytes to staging key (no cookie)
  B->>A: POST /uploads/{id}/complete
  A->>S: read staged bytes -> scratch file + SHA-256
  A->>A: validate (format, pixels, EXIF) ; duplicate check
  A->>S: write VERIFIED bytes to canonical key (never overwrites)
  A->>A: ONE transaction: media_asset + storage_object + processing_job + ledger commit + session=verified
  A-->>B: asset (status uploaded)
  W->>A: lease job (fencing token) via DB
  W->>S: read original, write thumb + preview (new keys)
  W->>A: commit if still the lease holder -> status ready
```

Session states: `created -> uploading -> finalizing -> verified`; terminal `rejected`, `canceled`, `expired`; every transition is a compare-and-set, and only
the first three hold a reservation (database CHECK `settled_holds_no_reservation`).

## 3. Schema, API, worker and portal changes

- **Migration `0004_phase_6_storage_uploads_usage_migrations`** (additive; downgrade tested with data): new tables `upload_session`, `usage_ledger`, `storage_migration`,
  `storage_migration_item`; new columns on `storage_object` (bucket, version id, etag, checksum source, recipe; `backend` already existed), `media_asset` (deleted_at, deleted_by,
  hidden_by_trash, camera make/model, EXIF orientation, image format, failure code), `organization` (`storage_quota_bytes`), `processing_job` (lease token, failure code, started/finished times). Full detail: `docs/architecture/DATABASE_SCHEMA.md`.
  `tests/test_migration_0004.py` upgrades a Phase 5 database holding real rows, checks nothing is lost, constraints bite, `alembic check` is clean, then downgrades and re-upgrades.
- **Routes** (`docs/architecture/API_CONTRACTS.md`): `/events/{id}/uploads`, `/uploads/{id}` (+ `/urls`, `/complete`, `/cancel`), `/assets/{id}/{kind}/link`, `/assets/{id}/trash|restore|retry`; account usage extended.
- **Worker**: fenced leases (`jobs._fence`), asset-row lock taken last, optional per-workspace fairness cap (off by default), derivative recipe tracking and regeneration.
- **CLI**: `afm storage cleanup|manifest|migrate|regenerate|purge-trash`, `afm usage reconcile`, `afm queue stats`.
- **Portal**: `directUpload.ts` (direct sender with classic-POST fallback), changes to `uploadManager.ts`/`UploadPanel.tsx` for pause/resume/cancel/retry with verification status, storage numbers in `Storage.tsx`.
- **Scripts**: `phase6_seed.py`, `phase6_benchmark.py`, `phase6_cloud_cert.py`, `phase6_restore_rehearsal.py`, `phase6_cost_worksheet.py`.

### Files touched
New (untracked): `backend/alembic/versions/0004_*.py`, `backend/app/{storage/, imagepolicy.py, uploads.py, usage.py, storageops.py, api/uploads.py}`, `backend/tests/{storage/, uploads/, test_migration_0004.py}`,
`backend/scripts/phase6_*.py`, `portal/src/features/upload/directUpload.ts`, `portal/src/test/directUpload.test.ts`, the docs listed in the roadmap file.
First touched by Phase 6 (tracked files): `backend/app/api/{assets,event_exports,events,export_common,guest,people}.py`, `backend/app/{cli,exports,guest_deps,jobs,models,tombstones}.py`, `backend/app/faces/imaging.py`,
`backend/pyproject.toml` (boto3), `docker-compose.yml`, `.gitignore`.
Owner's uncommitted files that Phase 6 edited on top: `backend/app/{config,worker,main,media}.py`, `backend/app/api/account.py`, `portal/src/features/upload/{uploadManager.ts,UploadPanel.tsx}`,
`portal/src/api/{photographer,types}.ts`, `portal/src/pages/app/Storage.tsx`, `.env.example`, `docs/{PROGRESS,OPEN_DECISIONS,THIRD_PARTY_NOTICES}.md`.
`website/` was not touched (hash and `git status` verified).

## 4. Deviations from the prompt (all deliberate, all disclosed)

| # | Prompt said / expected | What was done | Why |
|---|---|---|---|
| 1 | MinIO for local development | MinIO-fork `pgsty/silo` as a separate dev container | Upstream MinIO's community repository is archived; AGPL-3.0, container only, nothing copied |
| 2 | Web-optimised images possibly WebP; thumb 320 / preview 1600 as examples | JPEG derivatives; kept the project's existing configured sizes (thumb 480 px, preview 1920 px) | The sizes are the project's/owner's existing settings; changing them would alter delivery and downloads outside Phase 6. WebP/AVIF is P6-B10 |
| 3 | Per-workspace fairness | Implemented but **off by default** | Keeps the worker's default behaviour unchanged; opt-in with `AFM_JOB_MAX_RUNNING_PER_ORG` (P6-B13) |
| 4 | Quota | Counts **original bytes + reservations**, not derivatives | Product decision pending (P6-B16); derivatives are rebuildable |
| 5 | Retention and expiry | Manual only | Owner decision R1 |
| 6 | HEIC "supported formats" | Refused with explanation | No decoder was approved for licence/platform; P6-B03 |
| 7 | Signed-link lifetime | 120 s for downloads, 900 s for upload URLs; no early revocation | Stateless signing; revocation needs a gateway (P6-B07) |
| 8 | `.gitignore` untouched | Edited (anchored four rules) | Fixes F1; the package would otherwise never be committed |
| 9 | Vite dev server | Started a second instance with `--bypass-lock` for the browser run, then stopped it | The owner's dev server was left running; a dependency re-optimisation may have touched `node_modules/.vite` |
| 10 | Local test bucket | One bucket (`afm-phase6-test`) was shared by the tests and the browser run | Disposable; cleaned at the end |

## 5. Findings worth the owner's attention

1. **Direct upload is not faster on one machine.** 100 files with 4 parallel uploads: 22.7 s direct vs 6.6 s with the classic POST (both 0 failures), because `complete` re-reads, hashes,
   decodes and re-writes the object. Its value is verified ingestion, resumability and taking large bodies off the API process, not raw speed here. A separate-host or CDN-fronted deployment
   may differ; it was not measured (P6-B18).
2. **Local store credentials were root credentials** (a disposable container). Least-privilege keys, a bucket policy and per-bucket CORS are part of the real-provider setup (P6-B05).
3. **Classic upload to an S3 provider still writes the original under a legacy key** (`<org>/<event>/<asset>/original.<ext>`); cleanup covers only the managed `v1/` prefix, so such objects
   are reported but never auto-removed (P6-B19).
4. **RAW assessment:** most camera RAW formats (CR2, NEF, ARW, DNG, ORF, RW2, ...) are TIFF-based containers, so they carry no JPEG/PNG/WebP signature. They are *recognised by file
   extension and, for some formats, by header* (`imagepolicy.classify_unsupported`: 19 extensions plus CR3/Fuji/Rollei headers) and **refused with `raw_unsupported`** instead of being mis-decoded;
   HEIC/HEIF is recognised by its `ftyp` brand, extension or declared type and refused with `heic_unsupported`. Only the first bytes decide what is *accepted* (JPEG/PNG/WebP signatures), so a RAW
   file renamed to `.jpg` is refused too. Real RAW ingestion would need a decoder (a LibRaw-class library; check its licence), a per-format colour and orientation policy, large-file handling
   and an embedded-preview strategy: a licence and product decision, not a code gap, so it is held for the owner (P6-B03). No RAW or HEIC decoding was tried in Phase 6.
5. **Privacy stance unchanged:** no new biometric processing; GPS is never read; derivatives carry no EXIF; the selfie path is untouched.

## 6. Operator workflow (short)

1. `docker compose --profile s3 up -d afm_s3` and configure the local provider in `.env.local` (see `docs/runbooks/PHASE_06_LOCAL_STORAGE_SETUP.md`).
2. Apply migration `0004` **to a disposable database first** (`alembic upgrade head`); applying it to the persistent development database is the owner's call.
3. Run API + worker, set `AFM_STORAGE_DEFAULT_PROVIDER=local_s3`, upload from the portal.
4. Inspect with `afm usage reconcile`, `afm queue stats`, `afm storage cleanup --provider local_s3` (dry run).
5. Cloud: follow `PHASE_06_CLOUD_PROVIDER_VALIDATION.md`; migration/recovery: `PHASE_06_RECOVERY_AND_MIGRATION.md`.

## 7. Known limitations and unresolved defects

Listed with ids, severity and owners in `PHASE_06_PENDING_ITEMS.md`. No critical defect is known in the tested scope; see `PHASE_06_SECURITY_REVIEW.md` for residual risk.
Next recommended step: owner review; then the owner's choice of Phase 7 (security foundation and backend hardening) or live cloud certification first.
