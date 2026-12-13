# AI Face Matching — Event Photo Platform

Event photo platform where a guest opens an event link/QR, takes a selfie and gets back **their** photos from the event. Photographers upload and manage events, albums and access.

Status: **Phases 0-2 complete** (scaffold, face engine + CLI, backend core: accounts, events, albums/folders, uploads, background processing). Next: Phase 3 guest search API. Research and decisions live in `../Event_Photo_Research/` (start with `FINAL_TECHNOLOGY_RECOMMENDATION.md`).

## Principles (from the research)

- A face match only **ranks photos the guest is already allowed to see**. It never grants access.
- Search is **event-scoped**. No cross-event or global identity index, no public face lookup.
- Selfies are processed in memory and discarded. Embeddings are event-local, tied to a model version and deletable on consent withdrawal.
- Originals are immutable. Previews strip GPS/EXIF. Storage keys are opaque IDs, never user paths.
- Models: **YuNet** (detector, MIT) + **SFace** (embedder, Apache-2.0) from OpenCV Zoo. InsightFace weights are non-commercial: benchmark only, never shipped.

## Layout

```text
backend/    FastAPI API + worker (Python 3.12)
frontend/   React + TypeScript + Vite
scripts/    clone_reference_repos.ps1, db-init/, (later) download_models.py, eval_faces.py
models/     gitignored model files (see models/MODELS.md)
docs/       REFERENCE_INDEX.md, THIRD_PARTY_NOTICES.md
```

Reference repos (Immich, LibrePhotos, DeepFace, …) are cloned **outside** this repo into `../reference_repos/`. See `docs/REFERENCE_INDEX.md` for which repo/path to read per feature, and the license rule there.

## Quick start (Windows / PowerShell)

```powershell
copy .env.example .env
docker compose up -d db                      # Postgres 17 + pgvector on 127.0.0.1:54329

cd backend
py -3.12 -m venv .venv
.\.venv\Scripts\python -m pip install -e ".[dev]"
.\.venv\Scripts\alembic upgrade head         # create / update the schema
.\.venv\Scripts\afm models download          # YuNet + SFace, SHA-256 verified

.\.venv\Scripts\uvicorn app.main:app --reload     # API: http://127.0.0.1:8000/docs
.\.venv\Scripts\python -m app.worker              # worker (separate terminal); add --once to drain and exit

cd ..\frontend
pnpm install
pnpm dev                                      # http://localhost:5173
```

Tests: `cd backend; .\.venv\Scripts\python -m pytest` (needs the database container; real-model tests also need `afm models download`). Reference repos (one-time): `powershell -ExecutionPolicy Bypass -File scripts\clone_reference_repos.ps1`.

Port note: the DB uses host port **54329** because 5432/5433 are commonly taken by local PostgreSQL installs.

## What exists now

**Face engine (Phase 1)**: multi-scale YuNet detection, SFace 128-d embeddings, quality gate, selfie validation; `afm detect|index|search|models`, `scripts/eval_faces.py` for accuracy and threshold tuning.

**Backend (Phase 2)**

| Area | Endpoints |
|---|---|
| Accounts | `POST /api/auth/register`, `login`, `logout`, `GET /api/auth/me` |
| Events | `POST/GET /api/events`, `GET/PATCH /api/events/{id}`, `GET /api/events/{id}/processing` |
| Albums / folders | `POST/GET /api/events/{id}/albums`, `PATCH/DELETE /api/albums/{id}`, `POST/GET /api/albums/{id}/folders`, `PATCH/DELETE /api/folders/{id}` |
| Photos | `POST/GET /api/events/{id}/assets`, `GET/DELETE /api/assets/{id}`, `GET /api/assets/{id}/thumb\|preview\|original` |

Design decisions worth knowing:

- **Face search is OFF per event by default.** Only an owner can switch it on (`PATCH /api/events/{id}` with `face_search_enabled`). Switching it off deletes all of the event's face vectors and cancels pending indexing; a job already in flight re-checks the flag under a row lock before writing, so it cannot leave biometric data behind.
- **Upload path**: stream to a temp file (size cap and SHA-256 computed on the fly) -> content type from magic bytes, not filename -> immutable original under a UUID-only storage key -> asset row + storage row + job row committed in one transaction. Identical bytes inside one event are deduplicated.
- **Worker** (`python -m app.worker`) is a separate process using a PostgreSQL queue (`FOR UPDATE SKIP LOCKED` leases, retry with exponential backoff, expired leases are reclaimed). It decodes with a pixel budget, writes thumbnail/preview JPEGs **without EXIF/GPS**, optionally indexes faces, and quarantines undecodable files instead of retrying them.
- **Authorization**: objects are always looked up through the caller's organization membership. Someone outside the organization gets `404`, not `403`, so they cannot tell that an event or photo exists. The database also enforces tenant/event consistency with composite foreign keys.
- **Sessions**: opaque random token in an HttpOnly, SameSite=Lax cookie; only its SHA-256 is stored; passwords use argon2id; repeated failed logins are throttled (in-memory, single process - move to the database before running several API processes).

Known limits (planned): uploads are a single request (resumable tus uploads come with the website), no guest access or selfie search endpoint yet (Phase 3), HEIC/RAW not accepted yet.

## Roadmap

0 Setup → 1 Face engine + CLI → 2 Backend core → 3 Guest search API → 4 Website → 5 Full-feature layer → 6 Storage adapters → 7 Hardening. Details in the project plan.
