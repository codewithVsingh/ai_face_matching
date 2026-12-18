# AI Face Matching — Event Photo Platform

Event photo platform where a guest opens an event link/QR, takes a selfie and gets back **their** photos from the event. Photographers upload and manage events, albums and access.

Status: **Phases 0–22 complete, plus Post-Phase 22 Platform Administration, Backblaze B2 default storage, Offline Payment Collection, and Screen Pagination** (local database at Alembic revision `0024`). Research and decisions live in `../Event_Photo_Research/` (start with `FINAL_TECHNOLOGY_RECOMMENDATION.md`). Open owner decisions are tracked in [`docs/OPEN_DECISIONS.md`](docs/OPEN_DECISIONS.md), and the latest working state is in [`docs/SESSION_HANDOFF.md`](docs/SESSION_HANDOFF.md).

## Principles (from the research)

- A face match only **ranks photos the guest is already allowed to see**. It never grants access.
- Search is **event-scoped**. No cross-event or global identity index, no public face lookup.
- Selfies are processed in memory and discarded. Embeddings are event-local, tied to a model version and deletable on consent withdrawal.
- Originals are immutable. Previews strip GPS/EXIF. Storage keys are opaque IDs, never user paths.
- Models: **YuNet** (detector, MIT) + **SFace** (embedder, Apache-2.0) from OpenCV Zoo. InsightFace weights are non-commercial: benchmark only, never shipped.

## Layout

```text
backend/    FastAPI API + worker (Python 3.12, Alembic migrations 0001-0024)
portal/     The product: studio app, CRM, portfolio, platform admin console + guest UI (React + TypeScript + Vite)
desktop/    Python desktop uploader + local AI culling utility (paired per device)
website/    Marketing site only (Astro, static, no API, no login; EventLens V4 design; frozen until Phase 24)
scripts/    clone_reference_repos.ps1, db-init/, download_models.py, eval_faces.py
models/     gitignored model files (see models/MODELS.md)
docs/       SESSION_HANDOFF.md, OPEN_DECISIONS.md, architecture/*, phases/*, roadmap/*, runbooks/*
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

cd ..\portal
pnpm install
pnpm dev                                      # http://localhost:5173  (open it as localhost, not 127.0.0.1)

cd ..\website                                 # optional: the marketing site, a separate project
pnpm install
pnpm dev                                      # http://localhost:4321
```

The portal's dev server proxies `/api` to the API on `127.0.0.1:8000` (override with `AFM_API_URL`), so the browser only ever talks to one origin and the session cookies stay same-site. Vite listens on IPv6 `localhost`, which is why `http://127.0.0.1:5173` does not answer.

Tests: `cd backend; .\.venv\Scripts\python -m pytest` (uses `afm_test` — never run two pytest sessions concurrently; object-storage tests need `afm_s3`, see `docs/runbooks/PHASE_06_LOCAL_STORAGE_SETUP.md`; real-model tests need `afm models download`). Portal: `cd portal; pnpm exec vitest run; pnpm exec tsc -b; pnpm build`. Desktop: `cd desktop; ..\backend\.venv\Scripts\python.exe -m pytest tests`. Website: `cd website; pnpm build`. Reference repos (one-time): `powershell -ExecutionPolicy Bypass -File scripts\clone_reference_repos.ps1`.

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

**Guest side (Phase 3)**

| Area | Endpoints |
|---|---|
| Links (photographer) | `POST/GET /api/events/{id}/grants`, `DELETE /api/grants/{id}` (revoke), `GET /api/events/{id}/guest-activity`, `PATCH /api/assets/{id}` (`hidden`, `album_id`, `folder_id`: only the fields sent change) |
| Entry (guest) | `GET /api/guest/consent-notice`, `POST /api/guest/enter`, `GET /api/guest/session`, `POST /api/guest/exit` |
| Gallery | `GET /api/guest/albums`, `GET /api/guest/assets`, `GET /api/guest/assets/{id}/thumb\|preview\|download` |
| Favourites | `PUT/DELETE /api/guest/favorites/{id}`, `GET /api/guest/favorites` |
| Find my photos | `POST /api/guest/search` (body = the selfie image), `GET /api/guest/matches`, `POST /api/guest/consent/withdraw` |

How it works:

- **Links.** A photographer makes an *invite* link (secret token) or a *password* link (token + shared password), optionally limited to one album, with an expiry and a download switch. The token is shown **once** at creation and only its SHA-256 is stored. The website turns `path` (`/g/<token>`) into a URL / QR code.
- **Guest sessions.** Entering a link creates a short-lived session (default 24 h, never longer than the link) in its own cookie `afm_guest`, scoped to `/api/guest` so the browser never sends it to photographer endpoints, and vice versa. Every request re-checks session, link, expiry, revocation and that the event is active, so revoking a link cuts access on the next request. Unknown, revoked and expired links give the identical `404`. Link guessing and password guessing are rate limited.
- **One visibility rule.** `visible_asset_filter` (`app/guest_deps.py`) defines which photos a guest may see (their event, processed, not hidden, inside the link's album). Gallery, files, favourites, downloads **and search** all use it, so face matching can only *rank* what the guest can already see.
- **Search.** The request body *is* the selfie (`Content-Type: image/jpeg|png|webp`, max 10 MB), read straight into memory - no multipart spooling, nothing written to disk, storage or logs. Consent for the current notice version must be recorded first (before any biometric processing); one dominant face is required; the embedding is compared by exact pgvector cosine search against **this event's** embeddings from the same model; only photos above the threshold are returned, each re-checked against the visibility rule. Responses contain photos only - no scores, boxes, vectors or other people.
- **What is remembered.** Only the ordered ids of matched photos (`guest_match`) so the guest can come back to them. They are deleted on consent withdrawal, exit, link revocation, session expiry (worker sweep every 10 min), hiding the photo, or switching face search off for the event. Consent records (notice version + time, no identifiers) are kept as evidence.
- **Budgets.** Per session (10), per link (2000) and per client IP (60/hour) so a link cannot be used as an oracle for "is this person in the event?". Defaults in `app/config.py`.
- **Downloads** depend on the link: *web size* (the preview, watermarked if the event has a watermark) or *original* (full resolution, metadata cut out). Details under Phase 5.

**Full-feature layer (Phase 5)** - the website for all of this is described under Phase 4's routes.

| Area | Endpoints |
|---|---|
| Watermark | `PATCH /api/events/{id}` with `watermark_text` (null/blank clears; Latin text, <= 60 chars) |
| Link quality | `POST /api/events/{id}/grants` with `download_quality: "web" \| "original"` |
| Guest ZIP | `POST/GET /api/guest/exports`, `GET/DELETE /api/guest/exports/{id}`, `GET /api/guest/exports/{id}/download` |
| Photographer ZIP | `POST/GET /api/events/{id}/exports`, `GET/DELETE .../{export_id}`, `GET .../{export_id}/download` |
| Archive / delete | `PATCH /api/events/{id}` with `state`, owner-only `POST /api/events/{id}/delete` `{confirm_name}` |
| Per-photo opt-out | `PATCH /api/assets/{id}` with `faces_excluded` |
| People (photographer only) | `GET /api/events/{id}/people`, `GET /api/events/{id}/faces/{face}/crop`, `POST /api/events/{id}/people/remove`, `POST /api/events/{id}/people/hide` |
| Owner's log | `GET /api/activity` (`event_id`, `category`, `before`), `GET /api/deletions` |

- **Metadata-free originals** (`app/mediastrip.py`). A guest original is the stored file with its metadata *cut out*, not re-encoded, so the picture is bit-identical. JPEG, PNG and WebP are parsed by hand with an **allow-list** (picture data, the colour profile and a minimal orientation tag are kept; EXIF/GPS, XMP, IPTC, comments, camera serials, thumbnails, trailing data are dropped), then the result is decoded again and compared (format, size, mode). Anything unexpected raises and the file is **not served** (fail closed). Mutation-tested: every rule has a test that fails without it.
- **Watermark** (`app/watermark.py`). Stamped on the fly over thumbnails, previews and web-size downloads/ZIPs a guest sees (a tiled diagonal pattern with a small cache), never over originals, never on the photographer's own views, never stored. Changing the text applies immediately.
- **ZIP downloads** (`app/exports.py`). A request only records *what* was asked for (the photo list is taken from the same visibility rule as the gallery); the worker builds the ZIP later, checks access and visibility **again** at build time, uses opaque names for guests (`photo-0001.jpg`, fixed timestamps) and the photographer's own names (made safe and unique) for owners, and stores it under an opaque key. It expires after 24 h or the moment the guest's session or link ends, the event is archived or deleted. A guest can only ever see their own ZIPs (another guest's id answers 404).
- **Retention without leftovers** (`app/tombstones.py`). Deleting rows and deleting files cannot be one step, so the *tombstone* (what, who, when, counts, and the list of stored files) is written in the **same transaction** as the row delete; the files are then removed, and whatever fails is retried with backoff by the worker until it is gone. Archiving deletes the event's face vectors (and the match lists made from them) and cancels pending indexing; un-archiving re-indexes. Deleting an event needs the owner, an archived event and the exact name.
- **People** (`app/people.py`). Faces of one event are grouped (cosine similarity to a group centre, `people_threshold`, untuned) only for the photographer, recomputed on every request - **no group or identity is stored anywhere**. "Delete face data" removes the vectors and remembers only a *rectangle on that photo* (`face_suppression`) so a later re-index skips it; "hide" removes the photos from every guest's gallery. A photo can also be opted out of face matching entirely.
- **Worker** now also builds ZIPs and, every 30 s, retries file deletions and expires old ZIPs (the 10-minute guest-data sweep is unchanged). In-flight indexing jobs re-check, under row locks, that the event is active and the photo is not opted out before writing anything.
- **Guest freshness.** The session carries `face_search.photos_pending` (photos still being processed or scanned) and the Find page says so, so a search that ran before the last uploads finished is not mistaken for a final answer.

**Portal (Phase 4)** - React 19 + TypeScript + Vite, Tailwind v4, React Router, TanStack Query, a window-virtualised photo grid. It is the product only; the marketing pages live in `website/` (below).

| Route | What it is |
|---|---|
| `/`, `/login`, `/register` | `/` goes to `/app` (signed-out visitors end up on `/login`); photographer sign-in / sign-up, e-mail confirmation (`/verify-email`), password reset (`/forgot-password`, `/reset-password`) |
| `/app` | Studio home, events list, standalone **Galleries**, **Team** (owner-first granular permissions), **Portfolio** builder, **Subscription & Invoices** (`InvoicePage`), **Storage**, **Computers** (desktop pairing), **Account** & **Activity** |
| `/app/crm` | **Studio CRM**: dashboard, leads & public enquiry form (`/enquire/:token`), contacts & client accounts, jobs & event linking, calendar (`.ics`), quotations/contracts/invoices & client links (`/d/:token`), hand-recorded payments/expenses, equipment clash checks, reports & CSVs |
| `/app/events/:id` | **Overview**, **Photos** (direct uploads, select/hide/move/trash, ZIPs, **Needs approval** queue, face opt-out), **Albums** (nested folders & focal cover framing), **People**, **Design** (themes, collections, draft/publish), **Proofing** (`/app/events/:id/proofing`), **Invitation & RSVP** (`/app/events/:id/invitation`), **Sharing** (invite/password/OTP links, **QR Studio** & poster designer), **Analytics**, **Sponsors & Leads**, **AI Delivery**, **Settings** |
| `/admin` | **Platform Administration** (requires CLI-granted `is_platform_admin`): Workspaces, Users & access (`/admin/users`), Plans & prices, **Invoices & offline collection** (`/admin/invoices`, `/admin/invoices/:invoiceId` — Bank/UPI/Cash/Cheque/Card/manual charges, credit notes, void), Payment events (`/admin/webhooks`), **Storage & caps** (`/admin/storage` — Backblaze B2 capacity vs occupied & per-user disk usage), Operations & audit log (`/admin/operations`), Platform settings |
| `/g/:token`, `/guest/*` | Guest entry (password / test-mode e-mail OTP), gallery, **Find my photos**, favourites, guest proofing, alerts, removal requests |
| `/i/:token`, `/p/:slug`, `/r/:token` | Public digital invitation + RSVP (`/i/:token`), photographer public portfolio (`/p/:slug`), read-only analytics report (`/r/:token`) |

Design decisions worth knowing:

- **Same-origin cookies.** The dev server proxies `/api`, so photographer (`afm_session`, path `/`) and guest (`afm_guest`, path `/api/guest`) cookies stay separate and `SameSite=Lax` works without CORS. A guest link opened in the photographer's own browser does not mix the two.
- **The selfie never leaves the page as anything but a small JPEG.** It is downscaled to at most 1280 px in a canvas (which also drops EXIF/GPS), sent as the raw request body, shown only as a local preview, and the preview and file are dropped as soon as the search finishes or consent is withdrawn. The camera stream is always stopped.
- **Share links are shown once.** The server keeps only a hash, so the dialog says so plainly, offers copy and a QR download, and a new link always starts from the safest defaults (invite, whole event, downloads off).
- **The UI never overstates what face matching did.** A group shot where the faces were too small shows "0 of 4 faces" instead of "0 faces", and guests are told matching "can miss photos".
- **Accessibility basics are built in:** native `<dialog>` for modals and the lightbox (focus trap, Esc, focus restore), labelled controls, status announcements for bulk actions, visible focus rings, reduced-motion support, a skip link, and no horizontal overflow at phone width (checked at 390 px).
- **Brand.** "EventLens" is a placeholder name (`portal/src/lib/brand.ts`, `website/src/lib/site.ts`, `portal/index.html`).
- **Not indexed.** The portal and every guest page carry `noindex, nofollow`; guest links contain a secret.

Known limits (planned): uploads are plain multi-file requests with progress, concurrency 3 and retry (resumable tus uploads are deferred - see D5 in `docs/OPEN_DECISIONS.md`), HEIC/RAW not accepted yet, rate limiters are in-memory (single API process), guest sessions are not resumable after expiry (favourites are lost), the face engine runs serialised inside the API process (fine for one box; scale-out later).

**Marketing website (`website/`)** - Astro, static HTML with plain CSS: the EventLens V4 design (see `docs/website-eventlens-v4.md`). Pages: Home, Features, Photo discovery, How it works, Interactive demo, Sample galleries, For photographers, For event organisers, Solutions, Weddings, Corporate events, Privacy and trust, FAQ, Contact, 404, plus `sitemap-index.xml` and `robots.txt` (only when indexing is switched on). The portal uses the same blue, logo and type, set through its Tailwind tokens (`portal/src/index.css`).

- **No API, no cookies, no tracking, nothing from other companies.** It does ship about 12 KB of its own JavaScript, used only for the local sample demos (menus, a scripted sample gallery, tabs); that script makes no network calls, and a build check can confirm `dist/` has no `/api` string. Because it never learns who is signed in, there is no "Open dashboard" button; every Sign in / Get started button links to the portal through `portalUrl()` in `website/src/lib/site.ts`.
- **Configuration** is three optional values in `website/.env` (see `website/.env.example`): `PUBLIC_SITE_URL` (this site), `PUBLIC_PORTAL_URL` (the portal) and `PUBLIC_CONTACT_EMAIL` (empty = the Contact page says "coming soon"). The portal learns the site address from `VITE_SITE_URL`, and guest links use `AFM_PUBLIC_URL` (the portal).
- **Copy rule.** The text says only what the product does today: no accuracy figures (D1 is open), no "GDPR/DPDP compliant" claims (D3 is open), no prices, testimonials or customer counts.
- **Production shape** (not deployed here): the website on one host (for example `eventlens.example`); the portal on another (`app.eventlens.example`) that serves the built portal and reverse-proxies `/api` to FastAPI, so the session cookies stay first-party and no CORS is needed.
- `website` pins TypeScript 6 because `astro check` does not support TypeScript 7 yet; the portal uses 7.

**Open privacy items (need a decision, not just code)**

- *Bystanders.* Faces of every person in an event photo get an embedding when face search is on. Consent withdrawal by a guest deletes what *their* search produced (their match list); it does not purge face vectors in the photographer's photos (a self-service delete would let anyone with a link delete someone else's vectors). Since Phase 5 the photographer can remove a person's face data on request (People tab) and opt single photos out of face matching - see D2 for what that does and does not cover.
- *Consent text* (`app/consent.py`) is a draft; it needs legal review before any commercial launch (India DPDP, GDPR).
- *Thresholds* (`match_threshold`, quality gate) are untuned starting points until the consented-photo accuracy test is done.
- *Download limits and retention schedule* are guesses (D4, R1).

All of these, with the reasoning and when to revisit them, are in [`docs/OPEN_DECISIONS.md`](docs/OPEN_DECISIONS.md).

## Roadmap & Current Platform Capabilities

Phases 0–22 are implemented locally (`0 Setup` → `1 Face engine + CLI` → `2 Backend core` → `3 Guest search API` → `4 Portal` → `5 Full-feature layer` → `6 Storage adapters` → `7 Hardening & D8 register` → `8 Workspaces & team` → `9 Dashboard & AI` → `10 Photo Drive` → `11 Guest portal` → `12 AI delivery` → `13 QR Studio` → `14 E-mail & alerts` → `15 Premium galleries & collections` → `16 Proofing` → `17 Invitations & RSVP` → `18 Analytics & corporate` → `19 Studio CRM` → `20 Desktop uploader & culling` → `21 Portfolio` → `22 Billing, subscriptions & platform admin`).

**Post-Phase 22 updates**:
- **Backblaze B2 live certification & default storage**: S3-compatible `b2` adapter certified against live bucket (`docs/runbooks/PHASE_06_CLOUD_PROVIDER_VALIDATION.md`), `AFM_STORAGE_DEFAULT_PROVIDER=b2` active locally, and existing objects migrated from `local` to `b2`.
- **Platform Admin Console & Storage Analytics**: Redesigned `/admin`, added `/admin/users` (user directory, account-type/status management, resolved permissions), `/admin/operations` (workers, queues, outbox, audit log), and `/admin/storage` (provider caps such as Backblaze B2 10 GiB free tier vs total occupied space and per-user disk/cloud usage).
- **Offline Payment Collection & Invoices**: Platform-admin-only collection for Bank transfer (NEFT/IMPS/RTGS/SWIFT), UPI (VPA/App/UTR), Cash, Cheque, Card/POS, and custom/manual charges; printable `/admin/invoices/:invoiceId` receipt & collection audit view; customer-safe payment method display on `/app/subscription`; and server/client pagination across Admin, Billing, Studio, and CRM tables.

Next milestones (pending owner direction): **Phase 23** (production hardening, live Razorpay checkout, managed AV/SMTP) and **Phase 24** (marketing website release). Details in [`docs/SESSION_HANDOFF.md`](docs/SESSION_HANDOFF.md) and [`docs/roadmap/MASTER_IMPLEMENTATION_ROADMAP.md`](docs/roadmap/MASTER_IMPLEMENTATION_ROADMAP.md).
