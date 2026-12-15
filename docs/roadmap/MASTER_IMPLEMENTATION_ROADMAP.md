# Master implementation roadmap - status tracker

Source: the owner's "Revised Master Implementation Roadmap" (supplied with the Phase 06 prompt, 2026-12-15). This file keeps the owner's
phase order and priorities unchanged and records **status only**. It does not re-plan anything; later phases are listed to show where Phase 6
output is consumed. No phase starts automatically, each needs its own prompt, report, test results and owner approval.

Standing owner decisions that shape every phase: product first, website last (the marketing website is frozen until Phase 24); extend the
existing codebase rather than rebuild; no push/merge/deploy without explicit approval; no live provider calls without a named, authorized test setup;
privacy by design (selfie never stored, embeddings event-local); deployment is a separate approval from local integration.

## Status at 2026-12-15

| Phase | Implementation | Priority | Status |
|---|---|---|---|
| 0-5 | Existing implementation (face engine, backend core, guest access, portal, full-feature layer) | Completed, subject to audit | **Audited in Phase 6.1** (`docs/phases/PHASE_06_BASELINE_AUDIT.md`): baseline backend 316 + 33 face tests, portal 102 tests passed before any Phase 6 change. One defect found (see below). |
| 6 | Cloud storage, ingestion and processing | Critical | **Implemented locally; awaiting owner review.** Local engineering PASS WITH CONDITIONS; IDrive e2 and B2 **NOT RUN - OWNER AUTHORIZATION REQUIRED**; cloud compatibility **NOT VERIFIED**. Not committed. |
| 6.5 | Local closure, stabilization and readiness audit (an owner-requested stop between 6 and 7; adds no roadmap phase) | - | **Accepted by the owner (2026-12-15) with conditions; final local checkpoint done.** Committed and pushed (`17a66a9`..`61a0b59`); dev database `afm` migrated 0003 -> 0004 and the local API/worker restarted; cloud NOT VERIFIED; production NOT READY. See `docs/phases/PHASE_06_5_FINAL_CHECKPOINT.md`. **Phase 7 must carry D8 (backup/deletion reconciliation) as a mandatory privacy requirement.** |
| 7 | Security foundation and backend hardening | Critical | **Implemented locally; awaiting owner review. Not committed.** Local security engineering PASS WITH CONDITIONS (see `docs/phases/PHASE_07_COMPLETION_REPORT.md`); D8 backup/deletion reconciliation implemented and drilled locally; migration 0005 prepared, **not applied to `afm`**; cloud security NOT VERIFIED; production NOT READY. |
| 8 | Portal architecture, accounts and onboarding | Critical | Not started |
| 9 | Photographer dashboard and event management | Critical | Not started |
| 10 | Smart Photo Drive | Critical | Not started (consumes Phase 6 uploads, trash and derivatives) |
| 11 | Guest portal, access and consent | Critical | Not started |
| 12 | AI photo delivery integration | Critical | Not started |
| 13 | QR Studio and event sharing | High | Not started |
| 14 | Guest accounts, notifications and live delivery | High | Not started |
| 15 | Premium galleries and event customization | High | Not started |
| 16 | Client proofing and album selection | High | Not started |
| 17 | Digital invitations and RSVP | High | Not started |
| 18 | Event analytics and corporate solutions | High | Not started |
| 19 | Studio Workspace and CRM | High | Not started |
| 20 | Desktop uploader and local AI culling | Advanced | Not started (out of Phase 6 scope: no desktop app, no watched-folder sync) |
| 21 | Photographer portfolio builder | Advanced | Not started |
| 22 | Subscription, billing and platform administration | Critical | Not started (Phase 6 only adds per-workspace quota fields and usage numbers; no payments) |
| 23 | Complete platform integration and production readiness | Mandatory | Not started; final deployment certification lives here |
| 24 | Public marketing website | Last | Frozen. `website/` was verified unchanged throughout Phase 6. |

## Phase 6 scope and result

| Sub-phase | Roadmap scope | Result | Where to look |
|---|---|---|---|
| 6.1 | Audit 0-5; storage abstraction; retain MinIO-style local dev; prepare IDrive e2 and B2; configurable providers; usage tracking | Implemented and locally tested. Local dev store is a **MinIO-fork substitute (Silo)** because upstream MinIO's community repository is archived. IDrive e2 and B2 are *prepared* (configuration, profiles, certification script) but **never contacted**. | `PHASE_06_BASELINE_AUDIT.md`, `STORAGE_ARCHITECTURE.md` |
| 6.2 | Single/multi/folder upload, direct-to-storage, multipart/resumable, queues, pause/resume/cancel/retry, network recovery, duplicate detection, checksums, filename preservation, validation, quota | Implemented and locally tested (API + real browser against the local S3 substitute). Drag-and-drop of whole directories and tus are **not** implemented (backlog). | `API_CONTRACTS.md`, `PHASE_06_TEST_REPORT.md` |
| 6.3 | Thumbnails, web images, original preserved, EXIF, orientation, capture date/camera, workers, retries, failed-file recovery, progress, JPEG/PNG/WebP/"supported HEIC", RAW assessment | Implemented for JPEG/PNG/WebP. **HEIC is refused with an honest message; RAW is assessed only** (no decoder is bundled; licence/platform review needed, backlog P6-B03). | `PHASE_06_IMPLEMENTATION_REPORT.md` |
| 6.4 | Deletion/restoration, temp cleanup, orphan detection, retention/expiry, backup/recovery, reconciliation, provider migration | Implemented: trash/restore/purge, dry-run-first cleanup, reconcile, manifest, migrate/cutover/rollback, restore rehearsal. **Retention/expiry is manual only** (owner decision R1): there is no scheduler. | `PHASE_06_RECOVERY_AND_MIGRATION.md` |

Completion gate in the roadmap: "Real file upload, retrieval, processing, recovery and deletion must work end to end **in an authorized test environment**."
Met for the **local** authorized environment (a disposable local database and local S3-compatible store). **Not met for the cloud providers**: no authorized cloud
test environment existed, so that part of the gate is **HOLD** (needs the owner).

## Handover to later phases (inputs only; nothing here is started)

- Phase 7 (security): CSRF review, shared-store rate limits, least-privilege provider keys and bucket policy on a real provider, signed-link revocation, encryption
  at rest decision, malware scanning decision. See `docs/phases/PHASE_06_SECURITY_REVIEW.md` and `PHASE_06_PENDING_ITEMS.md`.
- Phase 10 (Photo Drive): directory drag-and-drop, upload queue persistence across reloads, per-folder views, richer trash (previews, dates, search). Phase 6.5 built only a minimal Trash tab (restore, owner-only permanent delete); no Photo Drive redesign was started.
- Phase 22 (billing/admin): quota is stored per workspace and enforced on originals; plans/prices are not modelled.
- Phase 23: live cloud certification, load/soak at provider, restore drill against a real bucket, deployment rehearsal; confirm the Phase 6.5 findings on real providers (lock-free classic upload, server-side copy and worker-side verification for direct upload, backup retention of deleted photos, deletion log outside the database).

## Documents the roadmap lists after every phase

| Document | Status |
|---|---|
| `docs/roadmap/MASTER_IMPLEMENTATION_ROADMAP.md` | this file |
| `docs/phases/PHASE_06_IMPLEMENTATION_REPORT.md`, `_TEST_REPORT.md`, `_SECURITY_REVIEW.md`, `_PENDING_ITEMS.md`, `_BASELINE_AUDIT.md` | written (kept unchanged as history) |
| `docs/phases/PHASE_06_5_{IMPLEMENTATION_REPORT, TEST_REPORT, SECURITY_REVIEW, PERFORMANCE_REPORT, DATABASE_MIGRATION_READINESS, RECOVERY_REPORT, GIT_CHANGE_MANIFEST, PENDING_ITEMS, OWNER_DECISION_REGISTER}.md` | written |
| `docs/architecture/DATABASE_SCHEMA.md`, `API_CONTRACTS.md`, `STORAGE_ARCHITECTURE.md` | written |
| `docs/architecture/PLATFORM_ARCHITECTURE.md` | written (a concise as-built overview, not a design for later phases) |
| `docs/references/COMPETITOR_REFERENCE_MAPPING.md` | written (coverage of the screenshot folder is partial and stated in the file) |
| `docs/references/UI_UX_DESIGN_GUIDELINES.md` | written, limited to what Phase 6 built (upload, storage and processing screens); a platform-wide guideline belongs to Phase 8 |
| `docs/runbooks/PHASE_06_{LOCAL_STORAGE_SETUP, CLOUD_PROVIDER_VALIDATION, RECOVERY_AND_MIGRATION}.md` | written |

## Verdict vocabulary (from the roadmap)

PASS = requirements implemented and verified. PASS WITH CONDITIONS = implementation complete with documented external or non-critical blockers.
PARTIAL = some required functionality incomplete. FAIL = critical requirements or acceptance tests failed. HOLD = owner approval or external dependency required.
Phase 6 verdicts are stated separately (local engineering / cloud compatibility / production) in the implementation report.
