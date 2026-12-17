# Platform architecture (as built at the end of Phase 6; Phase 6.5 changes listed at the end)

A concise description of what exists today, not a design for later phases. Storage details are in `STORAGE_ARCHITECTURE.md`, tables in
`DATABASE_SCHEMA.md`, routes in `API_CONTRACTS.md`.

## Components

```mermaid
flowchart LR
  subgraph Browser
    P[Portal - React/Vite]
    G[Guest pages - same portal]
  end
  W[Marketing website - Astro, frozen]
  subgraph Server
    A[API - FastAPI]
    K[Worker - app.worker]
    D[(PostgreSQL 17 + pgvector)]
  end
  S[(Object store - S3 API: local S3 substitute now; IDrive e2 / B2 prepared)]
  L[(Legacy local disk store)]
  P -- "/api (cookie session)" --> A
  G -- "/api (guest session)" --> A
  P -- "signed PUT/GET, no cookie" --> S
  A --> D
  K --> D
  A -- "stat / read / write / presign" --> S
  K -- "read originals, write derivatives" --> S
  A --> L
  K --> L
  W -. "no API calls, no shared state" .- P
```

| Component | Technology | Responsibility |
|---|---|---|
| Portal | React + Vite + TypeScript, pnpm, vitest | Photographer app and the guest pages (guest links point at the portal). Talks to the API under `/api`; talks to storage only with short-lived signed URLs the API issued. |
| API | FastAPI, SQLAlchemy 2, Alembic | Authentication (session cookie), authorization (membership + role resolved in SQL per request), events/albums/assets, guest access, exports, uploads. |
| Worker | `python -m app.worker`, polls `processing_job` | Decodes originals, writes thumbnail/preview, optional face indexing, export/ZIP building, deletion retries. Leases jobs with a fencing token. |
| Database | PostgreSQL 17 + pgvector (Docker `afm_db`) | All metadata, ownership, quota ledger, job queue, tombstones, audit log. Embeddings are event-local. |
| Object store | provider registry (`app/storage/`) | Bytes only. Every `storage_object` row records provider + bucket + key + SHA-256 + size; routing is per object. |
| Face engine | OpenCV YuNet + SFace (`app/faces/`) | Unchanged by Phase 6. Selfies are never stored. |
| Website | Astro (`website/`) | Marketing site; frozen; independent of the API. |

## Trust boundaries

1. Browser <-> API: cookie session; every route re-derives the caller's organization membership and role; foreign resources answer 404.
2. Browser <-> storage: no cookie, no API credentials; only a signed URL valid for minutes, bound to one key, method, length and content type.
3. API/worker <-> storage: server-held credentials (one set per provider, never in the browser, never logged).
4. API <-> database: one application role; quota/usage written append-only; destructive operations leave tombstones.
5. Guest <-> API: a guest session derived from an access link; a face match only *ranks* photos already visible to that guest.

## Request paths that matter for Phase 6

- **Upload (direct):** portal -> `POST /uploads` (reserve quota, get signed URL) -> `PUT` to staging key -> `POST /uploads/{id}/complete` -> API streams the staged bytes,
  hashes and validates them, writes the verified bytes to the canonical key, creates the photo + queues `process_asset`. Detail: `STORAGE_ARCHITECTURE.md`.
- **Upload (classic):** portal -> `POST /events/{id}/assets` (multipart form) through the API; kept for the legacy disk provider and as an automatic fallback.
- **View/download:** `GET /assets/{id}/{kind}` streams through the API with auth; `.../link` issues a 120 s signed URL for providers that support it.
- **Processing:** worker leases `process_asset`, reads the original, writes derivatives under new keys, records them, marks the photo `ready`; failures are retried with
  backoff and surfaced with a failure code.
- **Operations:** `python -m app.cli storage|usage|queue ...` against the configured database/providers (dry run by default).

## Deliberate non-goals up to now

No CDN, no payments, no external queue, no cloud-hosted anything, no installer or auto-updating desktop app (Phase 20 added a desktop uploader that runs from source; see `DESKTOP_UPLOADER_CONTRACT.md`), no HEIC/RAW decoding **on the server** (the desktop app prepares those files on the photographer's computer), no antivirus, no encryption-at-rest
management (left to the provider; decision backlog P6-B09), no scheduled deletion (R1).

## Phase 6.5 changes to this picture

- **Trash is a first-class screen.** The portal's ordinary delete moves photos to the trash; the Trash tab restores them or, for workspace owners only, erases them (typed confirmation). `DELETE /api/assets/{id}` is owner-only.
- **Both upload paths write managed keys** on object-storage providers (`v1/<org>/<event>/<asset>/original/<token>`); the legacy disk layout is kept only for the `local` provider. Reads route by the key recorded on each object, so old keys keep working.
- **Classic upload no longer holds the workspace lock while writing the object**; the quota is decided under the lock at commit time.
- **Operations added:** `afm storage adopt-orphans`, `afm usage physical`; optional profiling (`AFM_PROFILE=1`, off by default).
- **Storage location vs signed URLs:** the server chooses every location; signed URLs still contain host, bucket and key by nature (see `API_CONTRACTS.md`).
- No new service, queue or framework; the worker and the database remain the only moving parts.

## Phase 7 changes to this picture (security foundation)

- **Edge middleware** (`app/web_security.py`): per-request body-size limits (header and streamed), Origin/Referer/`Sec-Fetch-Site` CSRF check on unsafe methods (own origin, `public_url`, `AFM_ALLOWED_ORIGINS`; header-less non-browser clients allowed), security headers on every response, `Cache-Control: no-store` on `/api/`, HSTS when cookies are Secure, per-process per-IP ceiling. CORS only when `AFM_CORS_ORIGINS` is set (wildcard refused). Docs/OpenAPI served only when `AFM_ENV=dev`. `validate_runtime_config()` refuses to start outside dev with the default secret, no register key or a non-https `public_url`.
- **Rate limiting** (`app/ratelimit.py`): PostgreSQL sliding-window counters keyed by an HMAC of the identity (no IP or e-mail stored), shared by all API processes; failure limiters (login, guest entry, grant password, search) plus request limiters (`DEFAULT_LIMITS`, overridable with `AFM_RATE_LIMIT_OVERRIDES`). One 429 shape: `{detail, code:"rate_limited", retry_after_seconds}` + `Retry-After`.
- **Resource safeguards:** scratch-disk free-space guard (`app/resources.py`), per-workspace cap on concurrent finalizations, active-ZIP caps per user-and-event and per guest session (`export_max_active_per_session`), upload/finalize/URL limits.
- **Deletion register (D8)** (`app/register.py`, `app/reconcile.py`): external signed record of deletions/revocations/withdrawals; guest gate `ensure_gate_open` (fail closed, 503 `reconciliation_pending`); the worker reconciles every 30 s; `afm register ...` CLI. See `docs/runbooks/PHASE_07_REGISTER_RECOVERY_AND_MIGRATION.md`.
- **Malware scanning** (`app/scanning.py`): worker streams each original to `clamd` before decoding when `AFM_MALWARE_SCAN_MODE=required`; detection -> `quarantined`; scanner failure -> never published.
- **Known limits:** register forgeable by someone holding both directory and key; CSRF relies on browser-supplied headers; no WAF/TLS termination here (Phase 23); per-IP ceiling is per process.

- **Photographer portfolio (Phase 21)**: a studio's own public React page at `/p/<address>` (`PORTFOLIO_CONTRACT.md`). One row per workspace, draft then publish with a ticked, versioned statement; photos are shown by id as web-size copies only while allowed (re-checked on every request); the enquiry form is the CRM's pipeline with source `portfolio`. No cookies, analytics, map embeds or third-party requests. **Not server-rendered and no custom-domain serving until the production host (Phase 23).**
- **Billing and platform administration (Phase 22)**: `app/billing/` (`catalog`, `entitlements`, `gateway`, `invoices`, `lifecycle`, `service`) behind `app/api/billing.py` and `app/api/admin.py`. A workspace with **no subscription row is unlimited**; others are held to Frames, live events and seats at the entry points (`uploads.create_session`, event creation and restore, team invitations) with a stable 402, and a suspended workspace gets 423 on the same writes. The gateway is a small protocol (`none`, `fake`, `razorpay`); the Razorpay adapter has never been called. The worker has two more steps: `billing_lifecycle.sweep` (periods, grace, reminders, stale orders) and `rescan.sweep` (photos indexed with other models or another quality gate). The platform administrator is a flag set from the server command line that opens `/api/admin/*` and nothing else. Account mail (confirmation, reset) uses expiring signed tokens in `mailtokens` and the Phase 14 outbox. See `BILLING_CONTRACT.md`. **Known limits:** payments never live (P22-1), feature ladder not gated (P22-4), no recurring payments (P22-6), no re-authentication for administrators (P22-12).
