# API contracts - Phase 6 additions

All routes are under `/api`, use the existing session cookie, and resolve the actor's **membership
and role in SQL on every call** (roles `owner` and `photographer` may write). A resource the caller may
not touch answers **404, not 403**, so identifiers cannot be probed. Responses that carry signed URLs
or upload state send `Cache-Control: no-store`. The full machine-readable schema is the live OpenAPI
document (`/openapi.json`); this page records behaviour and error codes.

Error bodies from the upload routes: `{"detail": {"code": "<stable_code>", "message": "<safe text>", ...}}`.
A message never contains file content, EXIF values, signed URLs or credentials.

## Direct uploads (`backend/app/api/uploads.py`)

| Method & path | Purpose |
|---|---|
| `POST /events/{event_id}/uploads` | Reserve quota and get restricted URL(s) for ONE file. Header `Idempotency-Key` (required, 8-128 safe chars). Body: `filename`, `size` (>0), `content_type`, optional `sha256` (hint), `album_id`, `folder_id`, `relative_path`. `201` new session, `200` the same session again (same key + same payload). |
| `GET /events/{event_id}/uploads?active=true&limit=` | The caller's in-flight uploads for the event (restores the portal queue after a reload). |
| `GET /uploads/{session_id}` | Authoritative status. For multipart the parts listed come from the **provider**, not from the client. |
| `POST /uploads/{session_id}/urls` | `{"parts":[1,2,...]}` (max 50, bounded again by `upload_max_part_urls_per_call`): fresh signed URL(s) for an ACTIVE session; how an expired signature is renewed. |
| `POST /uploads/{session_id}/complete` | Verify and commit. No body: the server asks the store what it holds. Idempotent. Returns the session plus the `asset` once verified (or `duplicate: true` with the existing asset). |
| `POST /uploads/{session_id}/cancel` | Abort the provider upload, release the reservation. A verified upload cannot be canceled. |

`UploadOut` fields: `id, event_id, state, mode (single|multipart), filename, size, content_type,
part_size, part_count, expires_at, asset_id, duplicate, failure_code, message, uploads[], uploaded_parts[],
max_part_urls, asset`. Each `uploads[]` entry is `{number, size, method, url, headers}`: send exactly that
method, those headers and **no cookie**; the browser talks to the storage origin directly.

The client never sends or chooses a bucket, key, provider, upload id or part ETag (tested).

**What the client can still see.** The server chooses the storage location; the client never supplies one. A
signed direct-upload URL, however, necessarily contains the storage host, the bucket name (in the host or the
path) and the staging key it is signed for: that is how a signed URL works and it cannot be hidden from the
browser that uses it. Those values are short-lived, can only write one staging object, and grant nothing else
(the canonical key, the provider's credentials and other objects are never exposed). Do not log or paste signed
URLs.

### Upload error codes
| HTTP | code | Meaning / client action |
|---|---|---|
| 400 | `empty_file` | zero bytes |
| 404 | `album_not_found`, `folder_not_found` | destination gone; also returned if it disappears while uploading |
| 409 | `event_archived` | event is closed; session stays resumable if it already exists |
| 409 | `idempotency_conflict` | same key, different request |
| 409 | `direct_upload_unavailable` | default provider has no signed uploads (legacy disk): use `POST /events/{id}/assets` |
| 409 | `finalizing` / `parts_missing` / `upload_missing` | complete called too early: retry; `parts_missing` lists the missing part numbers |
| 409 | `duplicate_in_trash` | identical bytes already in this event's trash: restore instead |
| 413 | `too_large`, `quota_exceeded` | `quota_exceeded` carries `available_bytes` and `requested` |
| 415 | `unsupported_format`, `heic_unsupported`, `raw_unsupported`, `type_mismatch` | bytes are not an accepted photo; the file is rejected and staging is removed |
| 422 | `invalid_filename`, `invalid_path`, `invalid_idempotency_key`, `invalid_digest`, `folder_requires_album`, `album_required`, `parts_required`, `too_many_parts`, `invalid_part` | validation |
| 422 | `size_mismatch`, `digest_mismatch`, `corrupt_image`, `too_many_pixels`, `animated_unsupported`, `empty_file` | verification failed; session `rejected` |
| 429 | `too_many_pending_uploads` | per-event bound on in-flight sessions/bytes |
| 502 / 503 | `storage_error` / `storage_unavailable` | provider problem; retryable |

### Session states
`created → uploading → finalizing → verified`; terminal: `rejected`, `canceled`, `expired`. Only the first three
hold a reservation.

## Photos (`backend/app/api/assets.py`)

| Method & path | Change in Phase 6 |
|---|---|
| `POST /events/{event_id}/assets` | classic multipart-form upload kept (fallback and legacy disk provider). Now enforces the workspace quota (`413 quota_exceeded`), and records bucket/checksum source. An exact duplicate is returned without charging quota. **Phase 6.5:** on an object-storage provider the original is stored under a managed `v1/<org>/<event>/<asset>/original/<token>` key (like a direct upload); on the legacy `local` disk provider the old key shape is kept. Both shapes are read, served, exported and purged by the same code. |
| `GET /events/{event_id}/assets?trash=false\|true&status=&album_id=&folder_id=&limit=&offset=` | trashed photos are excluded unless `trash=true`. |
| `GET /assets/{id}` | `AssetOut` gains `failure_code`, `deleted`, `image_format`, `camera_make`, `camera_model` (polled by the portal while a photo is `processing`). |
| `PATCH /assets/{id}` | `409` while the photo is in the trash. |
| `GET /assets/{id}/{thumb\|preview\|original}` | unchanged: authenticated streaming through the API. Staff can still open a trashed photo's files (to inspect before purging); no signed link is issued for it. |
| `GET /assets/{id}/{kind}/link` | **new.** Short-lived signed GET URL (`ttl = asset_link_ttl_seconds`, default 120 s), `Cache-Control: no-store`, membership re-checked at issue time. `404` when trashed/missing, `409 signed_links_unavailable` on the legacy disk provider, `503` when the object's provider is unavailable. An issued link cannot be revoked before it expires. |
| `POST /assets/{id}/trash` | soft delete: immediately invisible to every guest view and export, face data removed, not processed; idempotent. |
| `POST /assets/{id}/restore` | un-trash; re-queues processing/face indexing if needed; a photo hidden before trashing stays hidden. |
| `POST /assets/{id}/retry` | `202`: re-queue a `failed` photo (authorised, bounded attempts). |
| `DELETE /assets/{id}` | permanent purge (the trash's "delete forever"): row lock, tombstone **and** deletion in one transaction, then the files are removed with retries. **Phase 6.5: workspace owner only** (`404` for other roles, like any resource they may not touch). The portal never calls it from the Photos page: it moves photos to the trash and offers "Delete permanently…" only in the Trash tab, to owners, behind a typed confirmation. |

`AssetOut.status`: `uploaded` → `processing` → `ready` | `failed` | `quarantined`. A photo is invisible to guests
until `ready` (unchanged rule).

## Usage

`GET /account/usage` (existing) gains per workspace: `quota_bytes`, `available_bytes`, `reserved_bytes`,
`pending_uploads`, `trashed_photo_count`. Bytes are integers; the portal formats decimal units.
`quota_bytes: null` means no quota. The quota counts **originals + reserved in-flight bytes** only.

## Operator CLI (`python -m app.cli ...`, uses the database in your environment)

```
storage cleanup --provider P [--org ID] [--apply] [--grace-hours 24] [--legacy-report]   dry run by default
storage manifest --org ID [--event ID] [--provider P] [--exclude-trashed] [--out file]    private inventory, no secrets
storage regenerate [--org ID] [--event ID] [--stale-recipe] [--apply]
storage purge-trash [--org ID] [--days N] [--apply]                                          manual only
storage adopt-orphans --provider P [--org ID] [--event ID] [--grace-hours 24] [--apply]      Phase 6.5: bring back objects whose database row was lost
storage migrate plan|run|status|cutover|rollback ...
usage reconcile                                                                              ledger vs live rows
queue stats                                                                                  job counts, ages, p50/p95, failures by code
```

Everything destructive is a dry run unless `--apply` is given.

## Worker / events boundary

When a photo becomes `ready` the worker (and only the worker) may schedule later, separately authorised work
(for example face indexing when the event enables it) using the tenant/event/asset ids; no URL or credential
is passed. Phase 6 adds no biometric processing.

## Phase 7 changes

- **429** (every limiter, one shape): `Retry-After` header and body `{"detail": "...", "code": "rate_limited", "retry_after_seconds": N}`. New limits: registration, login (failure-based), guest entry/search, classic upload, upload initiate/part-URLs/complete, staff `original`/signed link, guest photo and download requests, ZIP export creation and download.
- **403 `csrf_origin`**: unsafe method with a cross-site `Origin`/`Referer` or `Sec-Fetch-Site: cross-site`.
- **413 `body_too_large`**: JSON body over `max_json_body_bytes` (1 MiB), upload over `max_upload_bytes`+1 MiB, selfie over `max_selfie_bytes`+1 MiB (checked on `Content-Length` and while streaming).
- **503 `reconciliation_pending`** (guest endpoints, `Retry-After: 60`): the deletion register is not reconciled / unreadable / altered. **503 `register_unavailable`**: a permanent deletion was refused because it could not be recorded (nothing deleted). **503** on uploads when scratch disk is nearly full.
- **409** on `GET /api/assets/{id}/original` and its `/link` for a quarantined asset.
- `/docs`, `/redoc`, `/openapi.json` exist only when `AFM_ENV=dev`.
- Every response carries `X-Content-Type-Options`, `Referrer-Policy`, `X-Frame-Options`, `Cross-Origin-Resource-Policy`, `Permissions-Policy`, a CSP, and `/api/` responses `Cache-Control: no-store`.
- Operator CLI: `afm register status|verify|reconcile|backfill|ack-missing`.
