# Progress: what has been built

> **Current status (2026-12-19):** this file is a history of Phases 0 to 7 and is no longer kept up to date. Phases 0 to 23 are built and pushed (Phase 23 is ready to deploy but **not deployed**). For where things stand now read `docs/SESSION_HANDOFF.md`, the status table in `docs/roadmap/MASTER_IMPLEMENTATION_ROADMAP.md`, the backlog `docs/roadmap/MASTER_PENDING_ITEMS.md` and the per-phase reports in `docs/phases/`.

Status on 2026-12-14: **Phases 0-5 are done** and verified. Phases 6-7 and the open decisions are
still to do (see the last section). *Update 2026-12-15: Phase 6 and the follow-up Phase 6.5 are accepted, committed and pushed, and `afm` is migrated to 0004; see "Phase 6.5" below and `docs/phases/PHASE_06_5_FINAL_CHECKPOINT.md`.*

Portal usability/account update (2026-12-14): refreshed login, workspace navigation, event screens,
tabs and shared controls; added persisted profile/password settings, membership-scoped tracked
storage usage, and direct album sharing/password/QR actions. See [implementation and QA](portal-ui-refresh/README.md).
Selected account/auth/access backend tests pass 49/49; portal tests pass 96/96. This does not close
the existing accuracy, consent, removal, retention, provenance, security or phone-testing decisions.

Media/dropdown follow-up (2026-12-14): shared selects now have fully styled option menus, including
inside dialogs; the upload action reads “Upload photos.” Progressive thumbnail/preview encoding
uses quality floors and soft byte budgets; originals remain intact. Album/folder destinations are
snapshotted per queued file. Format/AV limitations and measurements are recorded in
[media delivery and dropdown notes](portal-media-and-dropdowns/README.md).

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
| - | Website / portal split: `frontend/` became `portal/`; marketing moved to a new Astro `website/` | `cc50ec5` + the commit after it |

Tests when Phase 5 was committed: **304 backend tests** (plus the real-model face tests in
`backend/tests/faces`) and **84 frontend tests**, all passing. Lint, type-check, build and the
database-migration check were clean.

## Phase 0 - Setup

- Monorepo: `backend/` (FastAPI), `portal/` (React; called `frontend/` until the website/portal split), `website/`
  (Astro, added by the split), `scripts/`, `docs/`, `models/` (gitignored).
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

## Phase 4 - Website (now the portal)

Built as one app; the marketing page was split out afterwards (see "Website / portal split" below).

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

## Website / portal split

The marketing site and the product are different audiences, so they are now separate projects:

| | `website/` | `portal/` |
|---|---|---|
| For | people deciding whether to use the product | photographers (sign-in, dashboard) and guests (links, gallery) |
| Built with | Astro, static HTML (at the split: Tailwind, no JavaScript; now plain CSS and ~12 KB of own JS, see "Website redesign" below) | React + Vite (the old `frontend/`) |
| Pages | Home, How it works, Privacy and trust, FAQ, Contact, 404 | `/login`, `/register`, `/app/*`, `/g/:token`, `/guest/*` |
| Talks to the API | never (no `/api` call, no cookies, no CORS) | yes, through the same-origin `/api` proxy |
| Indexed by search engines | yes (sitemap, canonical links) | no (`noindex`) |
| Dev address | `http://localhost:4321` | `http://localhost:5173` |

- Every "Sign in" / "Get started" button on the website goes through one helper (`portalUrl()` in
  `website/src/lib/site.ts`); the portal links back with "Back to website" (`VITE_SITE_URL`).
- The portal's bare address `/` goes to `/app`, and signed-out visitors are sent on to `/login`.
  Signing out lands on `/login`. The website cannot show "Open dashboard" to a signed-in visitor any
  more, because it never learns who is signed in; that is the point of the split.
- Guest links (`AFM_PUBLIC_URL`) point at the portal, where the guest routes live.
- Website copy says only what the product does today: no accuracy figures (D1 is open), no legal
  "compliant" claims (D3 is open), no prices, testimonials or customer counts. The Contact page reads
  its address from `PUBLIC_CONTACT_EMAIL` and says "coming soon" while that is empty.
- Production shape (not deployed yet): the website on one host, the portal on another that also
  proxies `/api` to the API, so session cookies stay first-party.
- Checked: 91 portal tests (84 old + 7 routing) plus lint and build; website `astro check` and build
  (6 pages, no JavaScript, no `/api` anywhere in the output, unique titles and canonical links,
  sitemap and robots); a real-browser walk-through (website -> register -> dashboard -> event -> guest
  link in a separate browser context -> sign out) and phone-width checks of every page.

## Website redesign (EventLens V4)

The owner supplied a 17-page design folder (`EventLens_V4`). It was ported into `website/` as 15 Astro
pages (the design-lab concept page and the prototype portal-handoff page were left out on purpose),
the blurry photos were rebuilt from our full-resolution originals, and about a dozen UI defects were
fixed (clipped buttons in the mock cards, missing current-page/scroll indicators, lightbox scroll lock,
accessibility findings, tap targets). The portal was re-themed to the same blue, type and logo through
its colour tokens, and its phone header (which overflowed) was fixed. The website now ships a small
script of its own for the demos, so the earlier "no JavaScript" statement no longer holds; it still has
no API calls, cookies or tracking. Details, checks and open items: `docs/website-eventlens-v4.md`.
The previous editorial design is kept on branch `website/editorial-redesign-snapshot`.

## Phase 6 - storage, ingestion and image processing (implemented locally; WAITING FOR OWNER REVIEW)

Status 2026-12-15: built and verified **locally only**; **nothing is committed or pushed**, nothing was deployed, and
no cloud storage (IDrive e2 / Backblaze B2) was contacted (`NOT RUN - OWNER AUTHORIZATION REQUIRED`). Verdicts, evidence and
the open items are in `docs/phases/PHASE_06_*.md`; start with `PHASE_06_IMPLEMENTATION_REPORT.md`.

- **Storage abstraction** (`backend/app/storage/`): one S3 adapter plus the old disk store, with a provider registry; every stored object
  remembers its provider and bucket, so a changed default never strands old photos, and an unknown/disabled provider fails closed.
- **Direct-to-storage uploads** (`/api/events/{id}/uploads...`, migration `0004`): short-lived signed URLs bound to size and type, multipart for big
  files, server-side verification (size, SHA-256, decode, format policy) before a photo exists, idempotent and resumable, quota reservations in a
  ledger, orphan-safe cleanup. The portal uses it automatically when the default provider supports it and keeps the old upload path otherwise.
- **Image processing**: fenced worker leases, EXIF orientation handled, derivatives rebuilt from pixels (no EXIF, no GPS), transparent PNGs flattened,
  stale-recipe regeneration, trash/restore/purge (purge stays manual: R1).
- **Operations**: `afm storage cleanup|manifest|migrate|regenerate|purge-trash`, `afm usage reconcile`, `afm queue stats`, restore rehearsal,
  benchmark, seed and cost-worksheet scripts under `backend/scripts/`.
- **Found and fixed**: `.gitignore` had bare `storage/` and `uploads/` rules that hid the source packages `backend/app/storage/` and the
  test folders, so `HEAD` could not be imported from a fresh clone. The rules are now anchored to the repo root; the new files show as untracked and
  **need your review and commit**.
- **Not done**: live IDrive e2 / B2 certification, HEIC/RAW intake (refused with an honest message), a trash screen in the portal, tus (D5), signed-link
  revocation, real-device phone upload (D6). See `docs/phases/PHASE_06_PENDING_ITEMS.md`.

## Phase 6.5 - local closure and readiness audit (accepted by the owner; final checkpoint done)

Status 2026-12-15 (end of day): the owner accepted Phase 6/6.5 with conditions. The work is committed and pushed (`17a66a9`, `b4486a8`, `454787e`, `61a0b59`); the persistent `afm` database was **migrated 0003 -> 0004** after a verified backup, and the local API and worker were started on the new code. No cloud was contacted. Start with `docs/phases/PHASE_06_5_FINAL_CHECKPOINT.md`, then `PHASE_06_5_IMPLEMENTATION_REPORT.md`.

- **Safe deletion in the portal**: the Photos page now only moves photos to the trash; a **Trash** tab restores them or (owners only, by typing DELETE)
  erases them for good. The permanent-delete API is owner-only.
- **Repository reproducibility**: `.gitignore` anchored again; a clean copy of the proposed tree installs, migrates and passes its tests (see the test report);
  `PHASE_06_5_GIT_CHANGE_MANIFEST.md` lists every file in proposed commit groups.
- **Database migration**: runbook written and executed on disposable databases (1,800-photo rehearsal, backup, restore, rollback); `0004` downgrade now refuses to discard data.
- **Performance and storage**: opt-in profiler; classic vs direct upload measured; one real defect fixed (classic upload held a workspace lock during the store write); WebP/AVIF measured, not adopted; `afm usage physical`.
- **Recovery**: independent object backup + dump restore proven byte for byte; `afm storage adopt-orphans`; two privacy findings (restores resurrect deleted rows, backups keep deleted photos).
- **Smaller fixes**: duplicate upload rows, event photo count no longer includes trashed photos, managed storage keys for classic uploads.

## Decisions made so far

- **D2 bystanders**: photographer-mediated removal (no self-service opt-out).
- **D4 guest downloads**: per-link choice, web size (watermarked) or original with metadata removed.
- **R1 retention**: manual only (archive, then typed-name delete); no scheduled auto-delete.
- Standing rules: a match never grants access; search is event-scoped; the selfie is never stored;
  embeddings are event-local, model-versioned and deletable; no minors in test data; AGPL code is
  never pasted.

## Not done yet

See [`OPEN_DECISIONS.md`](OPEN_DECISIONS.md) for the reasoning on each. In short:

- **Phase 6 / 6.5** - the S3-compatible storage adapter, direct/multipart resumable uploads and image-processing
  hardening are built locally and await your review (see the Phase 6 section above); still not done: live cloud
  certification, the watched-folder uploader, NAS connector design, Google Drive (only if allowed), tus (D5).
- **Phase 7 (security foundation)** - implemented locally and awaiting your review (`docs/phases/PHASE_07_COMPLETION_REPORT.md`); not committed; migration 0005 not applied to `afm`. Still ahead later: automated end-to-end suite, load tests, CI, deployment.
- **Before launching the website** - a real contact address (`PUBLIC_CONTACT_EMAIL`), a domain, and a
  decision on pricing (the site says it is undecided).
- **Open decisions** - D1 accuracy test on consented photos (also tunes thresholds), D3 legal review
  of the consent text, D6 selfie camera on a real phone.
- **Before any commercial use** - model provenance audit, India DPDP review, penetration test,
  shared-store rate limiters.

## Phase 7 - security foundation and backend hardening (2026-12-15, awaiting owner review)

- PostgreSQL-backed rate limits (login, registration, guest entry/search, uploads, signed links, downloads, ZIP exports), consistent 429 + `Retry-After`; CSRF/Origin check, security headers, body-size limits, restricted CORS, no docs outside dev, unsafe-config refusal outside dev.
- D8 deletion/revocation register + fail-closed guest gate + reconciliation; full 10-step restore drill passed on disposable targets.
- Malware-scan integration (ClamAV client) with quarantine; off by default, no scanner installed.
- Local S3 dev credentials rotated; dependency and secret scans run; consent/privacy requirements drafted (not legal advice).
- Nothing committed or pushed; `afm` untouched (still revision 0004).
