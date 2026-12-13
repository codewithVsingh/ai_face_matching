# Progress: what has been built

Status on 2026-12-14: **Phases 0-5 are done** and verified. Phases 6-7 and the open decisions are
still to do (see the last section).

Goal of the project: an event photo platform where a guest opens a link or QR code, takes a selfie
and gets back **their** photos from that event, and where photographers manage events, albums,
uploads and access. Learning/portfolio first, commercial later.

## At a glance

| Phase | What it delivered | Commit |
|---|---|---|
| 0 | Repo scaffold, Postgres + pgvector in Docker, reference repos cloned and indexed | `541a77b` |
| 1 | Face engine (YuNet + SFace), quality gate, model registry, CLI, evaluation script | `dc86d10` |
| 2 | Backend core: accounts, events, albums, uploads, background worker | `2e00993` |
| 3 | Guest access links and the event-scoped selfie search API | `34666f1` |
| 4 | The website: landing, photographer app, guest gallery, "Find my photos" | `e26585d` |
| 5 | Full-feature layer: watermark, downloads, ZIPs, people tools, retention, activity log | `f865647` |

Tests when Phase 5 was committed: **304 backend tests** (plus the real-model face tests in
`backend/tests/faces`) and **84 frontend tests**, all passing. Lint, type-check, build and the
database-migration check were clean.

## Phase 0 - Setup

- Monorepo: `backend/` (FastAPI), `frontend/` (React), `scripts/`, `docs/`, `models/` (gitignored).
- `docker-compose.yml` runs PostgreSQL 17 with the pgvector extension.
- `scripts/clone_reference_repos.ps1` cloned 11 reference repos into `../reference_repos/` (outside
  this repo) and pinned their commits in `REFERENCE_PINS.txt`.
- `docs/REFERENCE_INDEX.md` says which repo and path to read for each feature, and the licence rule:
  MIT/Apache code may be copied with a line in `docs/THIRD_PARTY_NOTICES.md`; AGPL repos (Immich,
  PhotoPrism, Ente, Photoview) are read for ideas and reimplemented, never pasted. Nothing has been
  copied so far.

## Phase 1 - Face engine

- OpenCV **YuNet** (detector) + **SFace** (128-number embeddings) behind swappable interfaces.
  Both have licences that allow commercial use. InsightFace weights are non-commercial, so they are
  for benchmarking only and are never shipped.
- Multi-scale detection (copes with both small faces and very large ones), a quality gate (size, sharpness,
  head angle, detector confidence) that abstains instead of guessing, and strict selfie validation
  (exactly one dominant face).
- A model registry with pinned SHA-256 checks and licence notes.
- CLI: `afm detect | index | search | models`. `scripts/eval_faces.py` measures precision, recall
  and error rates and can tune the match threshold.

## Phase 2 - Backend core

- Accounts with argon2id passwords and cookie sessions (only a hash of the session token is stored).
- Events, albums and nested folders. Everyone who registers owns their own organization.
  Someone outside an organization gets `404`, not `403`, so they cannot tell if something exists.
- Uploads: streamed to a temp file with a size cap and SHA-256, file type taken from the bytes (not
  the file name), immutable original stored under an opaque id, identical files inside one event deduplicated.
- A separate worker process with a PostgreSQL job queue (leases, retries with backoff, quarantine of
  broken files). It makes thumbnails and previews with GPS/EXIF removed and, if switched on,
  indexes faces.
- Face search is **off by default** per event; turning it off deletes all of that event's face data.

## Phase 3 - Guest access and search

- Share links: invite link or link + password, optionally limited to one album, with an expiry and a
  download switch. The token is shown once; only its hash is stored. Revoking cuts access on the
  next request.
- Guest sessions in their own cookie, re-validated on every request.
- One visibility rule used by the gallery, files, favourites, downloads **and** search, so a face
  match can only rank photos the guest may already see.
- Selfie search: consent first, the selfie is read into memory only (never stored or logged),
  exact pgvector comparison inside that one event, results contain photos only (no scores, boxes
  or other people).
- Only the list of matched photo ids is remembered, and it is deleted on withdrawal, exit,
  revocation, expiry or hiding. Search budgets per session, per link and per IP stop a link from
  being used to ask "is this person in the event?".
- Favourites, anonymous activity counts for the photographer.

## Phase 4 - Website

- React 19 + TypeScript + Vite, Tailwind, TanStack Query, a virtualised photo grid.
- Photographer app: events, upload with progress and per-file retry, select/hide/move/delete,
  lightbox, albums with folders, sharing (show-once link + QR), settings.
- Guest app: link entry (password prompt if needed), gallery, "Find my photos" (consent, camera or
  upload, results, withdraw consent), favourites.
- The selfie is shrunk in the browser (which also drops its metadata) and never leaves the page as
  anything but a small JPEG. Accessibility basics are built in (native dialogs, labels, focus,
  skip link, phone-width layout).

## Phase 5 - Full-feature layer

- **Watermark**: text per event, stamped on what guests see (gallery, previews, web-size
  downloads). Never on originals, never on the photographer's own views, never stored.
- **Download quality per link**: web size (watermarked) or full-size original with all metadata
  removed **without re-compressing** (an allow-list stripper that refuses to serve a file it
  cannot prove clean).
- **ZIP downloads** for guests and for photographers, built in the background, access re-checked at
  build time, deleted after 24 hours or when access ends. Guests get anonymous file names; the
  photographer gets their own names, byte for byte.
- **Bystander handling**: a photographer-only People tab groups faces within one event (no names,
  nothing stored). The photographer can delete a person's face data (the spot is remembered only as
  a rectangle so it is not re-indexed), hide their photos, or switch face matching off for a single
  photo.
- **Retention**: archiving deletes the event's face data and ZIPs (restoring re-scans). Only an owner
  can delete an event for good, after archiving it and typing its exact name. Deletions leave a
  tombstone record, and file removal retries until the files are really gone.
- **Owner-only Activity page** with a deletions list. It never contains selfies, face data, links
  or passwords.
- **Freshness**: guests are told when photos are still being processed.
- Migration `0003`, tested up, down and up again.

### How Phase 5 was checked

- Mutation checks: each new safety rule was broken on purpose to confirm a test notices. Three were
  missed at first; tests were added or fixed and all are now caught.
- A browser walkthrough of the new flows with a scripted browser and real sample faces: watermark,
  guest ZIP, selfie search (5 of 5 matching photos found, none of the other people), deleting a
  person's face data, per-photo opt-out, photographer ZIP (byte-identical), archive, typed-name
  delete, activity page. The test data was removed afterwards.

## Decisions made so far

- **D2 bystanders**: photographer-mediated removal (no self-service opt-out).
- **D4 guest downloads**: per-link choice, web size (watermarked) or original with metadata removed.
- **R1 retention**: manual only (archive, then typed-name delete); no scheduled auto-delete.
- Standing rules: a match never grants access; search is event-scoped; the selfie is never stored;
  embeddings are event-local, model-versioned and deletable; no minors in test data; AGPL code is
  never pasted.

## Not done yet

See [`OPEN_DECISIONS.md`](OPEN_DECISIONS.md) for the reasoning on each. In short:

- **Phase 6** - storage and ingestion adapters (S3-compatible storage, watched-folder uploader,
  NAS connector design, Google Drive only if allowed) and resumable uploads (D5).
- **Phase 7** - hardening and shipping: automated end-to-end suite, load tests, CI, dependency and
  secret scanning, backup/restore drill, deployment.
- **Open decisions** - D1 accuracy test on consented photos (also tunes thresholds), D3 legal review
  of the consent text, D6 selfie camera on a real phone.
- **Before any commercial use** - model provenance audit, India DPDP review, penetration test,
  shared-store rate limiters.
