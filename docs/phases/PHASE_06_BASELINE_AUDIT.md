# Phase 6.1 - Baseline audit (taken 2026-12-15, before any Phase 6 change)

Scope: verify the "Phases 0-5 complete" claim against the actual repository, record what Phase 6 started from, and list the gaps it had to close.
Everything below was measured on this machine; commands and counts are quoted, not remembered.

## 1. Repository facts

| Item | Value |
|---|---|
| Repository root | `D:\qa_learning\Event_Photo_Platform\ai_face_matching` |
| Branch / HEAD | `main` / `de6fbb3` ("Docs: keep the old website research captures out of the repository") |
| Remote operations | none performed (no fetch/push/pull) |
| Owner's uncommitted work at start | **33 modified + 149 untracked files** (lists kept in the session scratchpad; categories below). Left untouched except where Phase 6 had to extend the same file (listed in the implementation report). |
| Frozen paths | `website/` (Astro marketing site, 77 files). SHA-256 over the file list+contents at baseline: `44236a66...f1819`; `git status --short website` empty. Re-verified at the end: **identical** (see the test report). |

Owner's pre-existing uncommitted work (not Phase 6 work), by area: portal UI refresh (layout, buttons, dialogs, fields, auth pages, event pages, new
`Account.tsx`, `Storage.tsx`, `SelectField.tsx`, `Icon.tsx`, `ShareLinkDialogs.tsx`, `workspace.css`), account/usage API (`backend/app/api/account.py`,
`backend/tests/test_account.py`, `test_media_delivery.py`, `backend/scripts/benchmark_delivery.py`), media/watermark changes
(`media.py`, `watermark.py`, `worker.py`, `config.py`), and two large documentation folders (`docs/portal-ui-refresh`, `docs/portal-media-and-dropdowns`).

## 2. Feature map of Phases 0-5 (what the code actually contains)

| Phase | Claimed | Found in the repository |
|---|---|---|
| 0 | Scaffold, Postgres + pgvector (Docker), reference repos | `docker-compose.yml` (`afm_db`, port 54329), `backend/`, `portal/`, `website/`, `scripts/` present |
| 1 | Face engine YuNet + SFace, quality gate, model registry, CLI | `backend/app/faces/*`, `app/cli.py`; `tests/faces` (33 tests, real models) pass |
| 2 | Accounts, events, albums, uploads, worker | models: Organization, User, Membership, UserSession, Event, Album, Folder, MediaAsset, StorageObject, ProcessingJob, AuditEvent; routes in `app/api/*`; `app/worker.py` |
| 3 | Guest links, event-scoped selfie search | AccessGrant, GuestSession, ConsentRecord, GuestMatch, Favorite, FaceEmbedding; `app/api/guest.py` |
| 4 | Portal: photographer app + guest gallery | `portal/` (moved from `frontend/`), upload manager with progress/retry |
| 5 | Watermark, downloads, ZIPs, people tools, retention, activity log | ExportJob, DeletionTombstone, FaceSuppression; `exports.py`, `tombstones.py`, `watermark.py` |
| 24-site | Marketing site | `website/` (Astro, 15 pages) - **not touched** |

Database at baseline: three Alembic revisions (`0001_initial_schema`, `0002_guest_access`, `0003_phase_5_exports_tombstones_watermark`), 20 model classes.

Storage at baseline: **one adapter, the local disk** (`LocalStorage`), selected by `get_storage()`. Originals and derivatives were written under `<org>/<event>/<asset>/<kind>.<ext>`.
Uploads were one `multipart/form-data` POST per file **through the API process**. No S3 code, no signed URLs, no quota, no checksum verification of the stored bytes, no
provider recorded on the object row, no usage ledger.

## 3. Baseline test results (before any Phase 6 edit)

| Check | Command | Result |
|---|---|---|
| Backend | `pytest --ignore=tests/faces` (disposable `afm_test` database) | **316 passed**, 1 warning, 4 m 08 s |
| Face engine, real models | `pytest tests/faces` | **33 passed**, 1 warning |
| Backend lint | `ruff check app tests scripts` | clean (but see finding F1: it silently skipped the storage package) |
| Portal unit tests | `pnpm exec vitest run` | **102 passed** (10 files) |
| Portal types / lint | `tsc -b` / `oxlint` | exit 0 / warnings only (react-refresh "only-export-components") |

The numbers differ from those quoted in `docs/PROGRESS.md` for the Phase 5 commit (304 backend, 84 portal) because the owner's later uncommitted work added tests.

## 4. Findings and gaps

| ID | Finding | Evidence | Consequence / what Phase 6 did |
|---|---|---|---|
| F1 | **`HEAD` is not self-contained.** `.gitignore` had bare `storage/` and `uploads/` rules, which also match the source package `backend/app/storage/` (and, once created, `backend/tests/storage`, `backend/tests/uploads`). Committed code does `from app.storage import get_storage` (`git grep` at HEAD: `api/assets.py:46`, `api/events.py:26`, ...), yet `git ls-tree HEAD` contains **no** `backend/app/storage/*`. A fresh clone cannot start the API. The same rule also hid the package from ruff, which respects `.gitignore`. | `git grep "app.storage" HEAD -- backend`; `git ls-tree -r HEAD --name-only | grep app/storage` (no output); `git check-ignore` before/after the fix | `.gitignore` now anchors the data-directory rules to the repository root (`/uploads/`, `/storage/`, `/backend/uploads/`, `/backend/storage/`). The source packages now show as untracked and **need the owner's review and commit**. Ruff then began linting that package and 7 style findings in my new code appeared and were fixed. |
| F2 | Only the legacy disk store existed; the roadmap's real-storage integration was unverified. | `app/storage/*` (local only) | Phase 6 added the S3 adapter and verified it against a local S3-compatible store. Cloud providers remain unverified. |
| F3 | No object-provider/bucket recorded per object, so changing the store would strand data. | `StorageObject` columns | Migration `0004` adds `backend`, `bucket`, `version_id`, checksum fields; legacy rows default to `local`. |
| F4 | Uploaded bytes were never re-read and digest-checked; an interrupted request left nothing resumable; no quota existed. | `api/assets.py` upload route | Direct, verified, resumable ingestion plus a quota ledger (`0004`). |
| F5 | Delete during processing could orphan a derivative (documented in `OPEN_DECISIONS.md` "Known limits"). | `docs/OPEN_DECISIONS.md` | Row-locked, tombstone-first purge and lease fencing; race tests added. |
| F6 | MinIO, the roadmap's local store, has an archived community repository. | vendor repository state, 2026-12 | A MinIO-fork container (Silo) is used as a **disposable substitute**, labelled as such everywhere. |
| F7 | Real-world accuracy of the AI engine is unvalidated (decision D1). | `docs/OPEN_DECISIONS.md` | Out of Phase 6 scope; unchanged. |
| F8 | Production deployment has not happened and is not authorized. | roadmap | Unchanged; Phase 6 deploys nothing. |
| F9 | HEIC/RAW are rejected by the existing code with a generic message. | `app/media.py` / format check | Phase 6 keeps refusing them but explains why; intake is backlog P6-B03. |

## 5. What was classed as working / incomplete / mocked / missing at the start

- **Working (verified by the tests above):** accounts, events, albums, guest links, face search with real models, exports, tombstones, the portal flows covered by 102 tests.
- **Incomplete:** resumable/direct upload (D5), HEIC/RAW, quota, storage provider abstraction beyond the local disk.
- **Mocked:** none found in the product code; tests use a real PostgreSQL and the local disk store (storage "integration" was only ever against the local disk).
- **Missing:** everything in finding F2-F4, backup/restore evidence, provider migration, orphan detection.

## 6. Not audited (stated so it is not assumed)

The marketing website (frozen), the 87+47 documentation files of the owner's portal refresh (not read line by line), accessibility and security of Phase 0-5 beyond what
the existing tests exercise, and AI accuracy (D1).
