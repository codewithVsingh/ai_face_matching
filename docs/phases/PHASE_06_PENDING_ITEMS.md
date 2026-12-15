# Phase 6 - Pending items

Date: 2026-12-15. Two kinds of item are kept apart on purpose: **(A) waiting for the owner** (authorization, a decision, an action) are *not* engineering defects, and
**(B) engineering follow-ups**. No critical defect is known in the tested scope. No Phase 7 prompt was written; section C only lists inputs for it.

Severity here means impact on the roadmap, not "how broken": **High** = blocks a claim the owner will want to make; **Medium** = should be resolved before real users; **Low** = polish or measurement.

## A. Waiting for the owner (authorization, decision or action)

| ID | Item | Sev | Impact | Workaround now | Depends on | Owner decision / action | Future phase |
|---|---|---|---|---|---|---|---|
| P6-B01 | **Live IDrive e2 certification** | High | Cloud compatibility stays NOT VERIFIED; the capability table is documentation only | Use the local S3 substitute | Disposable bucket + scoped key + region + budget + cleanup plan | Authorize in writing with provider/bucket/prefix (`AFM_CLOUD_CERT_AUTHORIZED=...`); run `scripts/phase6_cloud_cert.py --run` (`PHASE_06_CLOUD_PROVIDER_VALIDATION.md`) | before Phase 23 at the latest |
| P6-B02 | **Live Backblaze B2 certification** | High | same | same | same | same | same |
| P6-B27 | **Provider choice**: primary vs backup, region, retention/Object Lock/versioning policy, cost inputs (GB/month, egress ratio, free tiers, minimum storage duration) | High | The roadmap says primary/backup is decided "through actual integration tests" | cost worksheet with your own prices (`scripts/phase6_cost_worksheet.py`) | P6-B01/B02 results | Choose after the live runs | 22/23 |
| P6-B28 | **Review and commit the new, untracked source** (`backend/app/storage/`, `uploads.py`, `usage.py`, `storageops.py`, `imagepolicy.py`, tests, migration `0004`, scripts, docs) and the `.gitignore` fix. `HEAD` cannot run without `app/storage` (baseline audit F1) | High | Until committed the repository history lacks code the committed files import | none | Your review; the project rule is commit per finished phase, push only on your OK | Review, then commit; push only if you say so | now |
| P6-B14 | **Apply migration `0004` to the persistent development database** (`afm`) and, later, any hosted database. Phase 6 applied it only to disposable databases (`afm_test`, `afm_test_mig`, `afm_phase6_e2e`). | **High for anyone restarting the dev app** | `afm` is still on revision 0003. The API (port 8000) and worker you started on 2026-12-14 run **without `--reload`**, so they still hold the old code in memory (treat them as stale); but **a restart on the new code before `alembic upgrade head` will fail** (the models now name columns that `afm` lacks) | do not restart the dev API/worker until `afm` is backed up and migrated, or stay on the old commit | Backup of `afm` first (`pg_dump`) | Approve, then `alembic upgrade head`, then restart API + worker | now / 23 |
| P6-B03 | **HEIC / camera RAW intake** | Medium | iPhone (HEIC) and pro-camera (RAW) uploads are refused with an explanation | Export JPEG | Decoder choice and licence/platform review (LibRaw-class and HEIF libraries have their own licences), colour/orientation policy, embedded-preview strategy | Decide whether, which formats, and which decoder | 10 or a later ingest phase |
| P6-B06 | **tus resumable uploads (D5)** | Low | S3 multipart already resumes big files; tus adds a service | none | decision D5 | Say whether provider multipart is enough | after review |
| P6-B09 | **Encryption at rest / SSE / key management** | Medium | Relies on provider defaults (B2 documents SSE-KMS as unsupported) | none | provider choice | Decide requirement | 7 / 23 |
| P6-B16 | **Quota policy** (originals only today; plans, soft limits, trash counting) | Low | A workspace can use unbounded derivatives/trash space | per-workspace `storage_quota_bytes` | product/billing | Decide | 22 |
| P6-B15 | **Real-phone upload and camera test (D6)** | Medium | Only desktop Chromium and a 390 px emulation were exercised | none | your phone + an HTTPS/localhost origin | Perform or authorize | before real guests |
| P6-B24 | **Local S3 substitute choice.** Silo (a MinIO fork, AGPL-3.0, container only) was used because upstream MinIO's community repository is archived. | Low | Results are "S3-compatible substitute", never "MinIO verified" | none | licence preference | Keep Silo or name another local store (the contract suite is store-agnostic) | any |
| P6-B26 | **Retention / expiry scheduling** (R1 is manual-only) | Medium | Nothing ever expires on its own; trash and old events are kept until an operator purges | `afm storage purge-trash --days N --apply` by hand | D3 legal review | Decide policy | with D3 |
| D1, D3, D5, D6 | Existing open decisions (accuracy test, consent text, resumable uploads, phone camera) | - | unchanged by Phase 6 except D5 (see its updated row) | - | - | see `docs/OPEN_DECISIONS.md` | - |

## B. Engineering follow-ups

| ID | Item | Sev | Impact | Workaround | Depends on | Future phase |
|---|---|---|---|---|---|---|
| P6-B04 | Portal: **trash/restore screen** and **drag-and-drop of whole directories** (APIs exist; the folder *picker* works) | Medium | Soft delete is API-only; the portal's delete button is permanent | API call, or the folder picker | Phase 10 design | 10 |
| P6-B05 | **Least-privilege provider keys, bucket policy and CORS** on a real provider (local store used root credentials) | Medium | A leaked server credential would have more power than needed | follow the runbook when creating keys | P6-B01/B02 | 7 / 23 |
| P6-B07 | **Early revocation of signed download links** | Low-Med | A leaked link works until it expires (120 s default) | shorter `AFM_ASSET_LINK_TTL_SECONDS` | proxy/gateway design | 7 |
| P6-B08 | A replayed signed PUT can leave an **orphan staging object**; cleanup is manual (R1) | Low | Small storage waste | `afm storage cleanup --apply` | R1 / P6-B26 | 7 |
| P6-B10 | WebP/AVIF derivatives | Low | Larger previews than necessary | none | decision | later |
| P6-B11 | **Malware scanning** of originals | Medium | Files are validated as images, not scanned | none | scanner choice | 7 |
| P6-B12 | Provider-side composite checksums for multipart | Low | Integrity is already proven by the server's read-back hash | none | provider support (unverified) | later |
| P6-B13 | Fairness cap between workspaces is **off by default** | Low | One busy workspace can delay others on a single worker | `AFM_JOB_MAX_RUNNING_PER_ORG` | measure with real load | 23 |
| P6-B17 | **Egress / API-operation instrumentation**, plus CPU, memory, scratch-disk and DB-operation measurements (none were recorded) | Medium | Cost model rests on assumptions | cost worksheet | - | 23 |
| P6-B18 | **Direct upload is slower than the classic POST on one machine** (22.7 s vs 6.6 s for 100 files; finalize re-reads, hashes, decodes, re-writes) | Medium | Acceptable for correctness; may matter for big galleries | classic fallback exists; raise parallelism | profiling; optionally async finalize | 7 / 23 |
| P6-B19 | **Classic upload to an S3 provider writes the original under a legacy key**, outside the managed `v1/` prefix | Low-Med | Cleanup reports but never deletes such objects | `storage cleanup --legacy-report` | switch the classic path to `v1/` keys | 10 |
| P6-B20 | Two UI rows for the same file share one server session: canceling one cancels both; wording of the canceled row ("Some files were not uploaded") | Low | UX confusion | resume | UI polish | 10 |
| P6-B21 | No tool to **re-adopt orphan objects** after restoring an older database dump | Low-Med | Photos uploaded after the last dump exist as unreferenced objects | keep them (cleanup is dry-run, grace-limited); do not `--apply` | design | 23 |
| P6-B22 | `ruff format` would reformat `backend/app/config.py` (already unformatted at `HEAD`; not part of Phase 6) | Low | none | - | - | any |
| P6-B23 | **Measurement gaps**: no run above 1000 files; browser memory not measured; benchmark was one machine with a loopback store (no network latency); face search was off during benchmarks | Medium | Throughput claims apply to this machine only | - | cloud run | 23 |
| P6-B29 | Backfill: existing photos keep the legacy `<org>/<event>/<asset>/<kind>.<ext>` keys and the `local` provider until an operator migrates them (`storage migrate`) | Low | None | migration tool exists | owner schedule | 23 |

## C. Inputs to hand to Phase 7 (not a prompt, not started)

CSRF review of cookie-session POSTs; shared-store rate limits (login, upload initiation, link issuance); concurrency limits for in-process verification; malware scanning (P6-B11); signed-link revocation (P6-B07);
dependency and secret scanning in CI; provider key rotation procedure; audit-log review of the new `upload.*`, `storage.migration.*`, `asset.*` actions.

## D. Test status of anything unfinished

Every item above that says "not tested" had no automated or browser evidence in Phase 6. There are **no known failing tests and no skipped tests** in the final full run (see the test report).
