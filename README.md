# AI Face Matching — Event Photo Platform

Event photo platform where a guest opens an event link/QR, takes a selfie and gets back **their** photos from the event. Photographers upload and manage events, albums and access.

Status: **Phase 0 complete (scaffold)**. Research and decisions live in `../Event_Photo_Research/` (start with `FINAL_TECHNOLOGY_RECOMMENDATION.md`).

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
.\.venv\Scripts\uvicorn app.main:app --reload   # http://127.0.0.1:8000/healthz

cd ..\frontend
pnpm install
pnpm dev                                      # http://localhost:5173
```

Reference repos (one-time): `powershell -ExecutionPolicy Bypass -File scripts\clone_reference_repos.ps1`

Port note: the DB uses host port **54329** because 5432/5433 are commonly taken by local PostgreSQL installs.

## Roadmap

0 Setup → 1 Face engine + CLI → 2 Backend core → 3 Guest search API → 4 Website → 5 Full-feature layer → 6 Storage adapters → 7 Hardening. Details in the project plan.
