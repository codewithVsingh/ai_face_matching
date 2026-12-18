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

## Phase 8 changes (workspaces, team, notifications, settings)

**Active workspace.** The portal sends `X-Workspace-Id: <org id>` with every `/api/...` request. A value that is not one of the caller's workspaces answers **404**.
Without the header, list endpoints behave as before (all of the caller's workspaces). Honoured by: events list/create, `/api/account/usage`, `/api/activity` (+ deletions), `/api/notifications`.

**Roles and capabilities** (`backend/app/permissions.py`, enforced on the server): `owner`, `admin`, `photographer`, `collaborator`, `organizer`.
`workspace.view` (all) - `workspace.manage`, `team.view`, `team.manage`, `activity.view` (owner, admin) - `events.write`, `storage.view` (owner, admin, photographer) - `workspace.delete_data` (owner only; permanent deletion stays owner-only).
Admins can assign or manage only photographer/collaborator/organizer; nobody can promote above their own level; the last owner cannot be removed, demoted or leave.
Collaborators and organisers see no event data until per-event assignment exists (planned). A missing capability inside your own workspace answers **403**, another person's workspace **404**.

| Endpoint | Notes |
|---|---|
| `GET/POST /api/workspaces`, `GET/PATCH /api/workspaces/{id}` | list (with role, capabilities, completeness), create (max 10 owned; rate-limited), profile; PATCH validates phone, URL (http/https hosts only), `#rrggbb`, IANA time zone, social keys, interests/modules |
| `POST /api/workspaces/{id}/onboarding` | `{status: completed|skipped}`; owner/admin |
| `PUT/DELETE/GET /api/workspaces/{id}/logo` | multipart image; re-encoded to PNG <= 512 px; GET is ETag-cached |
| `GET /api/workspaces/{id}/permissions` | role table + what the caller may assign |
| `GET /api/workspaces/{id}/members`, `PATCH|DELETE .../members/{user_id}` | DELETE on yourself = leave |
| `GET/POST /api/workspaces/{id}/invitations`, `DELETE .../invitations/{id}` | the create response returns the token **once** plus `accept_path` and `delivery: "link"`; **no e-mail is sent** |
| `GET /api/invitations/{token}` (public, rate-limited), `POST /api/invitations/{token}/accept` | 404 unknown, **410** used/expired/revoked, 403 when the signed-in e-mail differs |
| `POST /api/auth/register` | new optional `account_type`, `invite_token` (joins that workspace; no personal workspace is created) |
| `GET /api/notifications`, `POST .../{id}/read`, `POST .../read-all` | per user and active workspace; preference categories `team`, `uploads`, `system` |
| `GET/DELETE /api/account/sessions[/{id}]`, `POST /api/account/sessions/revoke-others` | revocations are written to the deletion/revocation register |
| `GET/PATCH /api/account/preferences`, `GET /api/support` | `configured` is true only when `AFM_SUPPORT_EMAIL` is set |

## Phase 9 changes (events, dashboard, event team, optional AI)

**Event fields.** `POST/PATCH /api/events` accept optional `event_type` (preset or custom text), `end_date`, `location`, `description`, `client_name`, `client_email`, `client_phone`, `internal_notes`; PATCH also `cover_asset_id` (a non-deleted, non-failed photo of the same event; null removes it). POST accepts `assign_user_ids` (validated first; nothing is created if one is not allowed). A blank string clears a text field. Responses add `cover_url`, `album_count`, `published` (derived: active + a live guest link), `last_activity_at`, `my_role`, `access` (capabilities the caller has on this event). Client fields and notes are `null` for collaborators. Archived/active (`state`), watermark and face search still need a workspace writer; plain details also allow an assigned organiser.

**Event-scoped access.** Collaborators and organisers reach only assigned events: `GET /api/events` returns just those; anything else answers 404. Allowed: collaborator = view, read photos (not originals), upload, albums/folders; organiser = view, read photos, edit details, manage guest links. Everything else (originals, trash/delete, people, exports, settings, event delete, `faces_excluded`) answers 403/404 for them. Removal of the assignment takes effect on the next request.

| Endpoint | Notes |
|---|---|
| `GET /api/dashboard` | numbers for the active workspace and the events the caller may see: events total/active/archived/published/unpublished, photos by status, uploads in progress, recent/upcoming events, failed photos |
| `GET /api/events/{id}/team` | members with access, and (owner/admin) candidates who could be assigned; e-mail addresses only for those who manage the team |
| `POST /api/events/{id}/team` `{user_id}`, `DELETE /api/events/{id}/team/{user_id}` | owner/admin; assignee must be a member of the workspace with an assignable role; idempotent; audited (`event.assign`, `event.unassign`) and notified |
| `GET /api/ai/status` | `configured` (key present), model, workspace usage today; never the key |
| `POST /api/ai/event-description` `{event_type, place?, style?, keywords?, tone?}` | -> `{description, source: "ai"|"template", notice}`; 422 when input looks like contact details |
| `POST /api/ai/album-suggestions` `{event_type, style?}` | -> `{albums, source, notice}` |

AI endpoints need an owner/admin/photographer, return text only, and fall back to a local template (with a notice) when the key is missing, a budget is used up, or the provider fails. Budgets (`AFM_AI_*`): 10/min and 300/day application-wide, 25/day per workspace, 4/min per user.

## Phase 10 changes (Photo Drive)

**`GET /api/events/{id}/assets`** now takes server-side filters and sort (all optional, combinable): `album_id`, `folder_id`, `include_subfolders`, `unfiled`, `status` (comma list; `processing` = uploaded + processing), `q` (file-name search), `favorite`, `hidden`, `tag`, `uploaded_from/to`, `captured_from/to`, `camera_make/model`, `image_format`, `recent_days`, `trash` (writers only, else 403), `sort` (`default` = shot time then upload time, `name`, `captured`, `size`, `uploaded`), `dir` (`asc`/`desc`), `limit` (<= 200) and `offset`. Each item adds `favorite`, `tags`, `deleted_at`, `album_title`, `folder_name`.
**`PATCH /api/events/{id}/assets/{asset}`** also accepts `favorite` and `tags`.

| Endpoint | Notes |
|---|---|
| `GET /api/events/{id}/drive/summary` | counts: all, ready, processing, failed, quarantined, hidden, favorites, recent, unfiled, trash (`null` for non-writers) and facets (formats, cameras, tags) |
| `GET /api/events/{id}/drive/tree` | albums and folders with accurate counts (trashed photos excluded, folder counts include sub-folders), `cover_asset_id`, `cover_url`, `cover_is_custom` |
| `GET /api/events/{id}/drive/tag-suggestions` | local templates by event type; no AI, no photo data |
| `POST /api/events/{id}/assets/bulk` `{action, ids \| scope, ...}` | actions `move`, `hide`, `unhide`, `favorite`, `unfavorite`, `tag_add`, `tag_remove`, `trash`, `restore`, `purge`. Target is **either** `ids` **or** a `scope` (the same filters as the list). Cap 2,000 per request (422 "Narrow the filters"). Response `{action, matched, succeeded, failed[<=100 {id, reason}], failed_total}`: one transaction, per-photo outcomes, never crosses events. Organising actions need `assets.write` (collaborators allowed); `trash`/`restore` need a writer role; **`purge` is owner-only, only for photos already in the trash, and needs `confirm_count` equal to the number of targets**; purge also writes the deletion register |
| `PATCH /api/events/{id}/albums/{album}` `{title?, cover_asset_id?}`, `PATCH .../folders/{folder}` (same) | cover must be a ready, non-deleted photo inside the collection (sub-folders included); `null` = automatic. Duplicate names answer 409 |
| `POST /api/events/{id}/albums/order` `{ids}` | reorder albums |
| `POST /api/events/{id}/assets` (classic upload) | new optional form field `relative_path` (needs `album_id`): the sub-folders of the path are found or created (case-insensitive), so a picked folder keeps its hierarchy also on local-disk storage; `../` paths answer 422 |
| `GET /api/events/{id}/processing` | adds `worker {alive, last_seen_at}`, `active_uploads`, `oldest_queued_seconds`, `recent_failures` (10, with plain failure codes) |

Groq budgets (Free-plan limits, all `AFM_AI_*` config): application 8 requests/min and 80/day, 6,000 tokens/min and 150,000 tokens/day; 10 requests/day per workspace; 2/min per user. Token use is estimated before the call (bounded prompt) and reserved atomically in the existing `ai_usage` ledger; over budget or provider trouble falls back to the local template with a notice.

## Phase 11 changes (guest portal)

**Guest (`/api/guest`, cookie session)**: `GET /session` now also returns `event.location/description/cover_url`, `studio {name, logo_url, website, social_links, brand_color}`, `access {kind, album_scoped, preview}`, `albums_count`, `highlights_count`. `GET /albums` lists only non-empty authorised albums with `cover_url`. New `GET /tree` (albums, folders with visible-only counts and covers, `unfiled_count`), `GET /highlights` (visible highlights in the photographer's order), `GET /logo` (session only). `GET /assets` accepts `folder_id` (folder and its subfolders; 404 for an unknown or other event's folder). `POST /exports` accepts `scope: "selected"` with `asset_ids` (filtered through the visibility rule; 422 `no_photos` when none are visible; `asset_ids` with another scope is 422). `POST /search` answers 409 `{"code":"preview_only"}` in a preview session.

**Photographer**: `GET/POST /api/events/{id}/highlights`, `POST .../highlights/remove`, `PUT .../highlights/order` (workspace writers only; list items carry `visible_to_guests` and a reason; max 60). `POST /api/events/{id}/guest-preview` (needs `sharing.manage`, event active; body `grant_id?`, `album_id?`, `can_download`, `download_quality`; sets the guest cookie and returns `{path, expires_at, ...}`, never a secret). `GET /api/events/{id}/assets` accepts `highlight=true`; assets carry `highlighted`; drive summary carries `highlights`.

**Authorisation change**: bulk `unhide` (`POST /api/events/{id}/assets/bulk`) and `PATCH /api/assets/{id}` with `hidden:false` now require a workspace writer (owner, admin, photographer); collaborators can still hide.

## Phase 12 changes (AI delivery)

All three need a workspace writer (owner, admin, photographer); collaborators, organisers and other workspaces get 404.

| Endpoint | Notes |
|---|---|
| `GET /api/events/{id}/ai-delivery` | `{enabled, event_state, readiness {verdict: archived\|off\|empty\|scanning\|attention\|ready, text, n}, photos, not_processed, states {scanned, waiting, partial, no_usable, no_face, failed, unscanned, excluded}, faces, models, thresholds {match_threshold, people_threshold, min_face_px, min_det_score, max_yaw_ratio, min_sharpness}, guests {searches, searches_with_results, searches_without_results, consents_given, consents_withdrawn}}`. Counts cover ready, non-trashed photos; each photo is in exactly one state. Thresholds are read-only. Guest totals are counts only and exclude preview sessions |
| `GET /api/events/{id}/ai-delivery/attention?state=&offset=&limit=` | `{total, items[{asset_id, original_filename, thumb_url, state, reason, faces_detected, faces_indexed, failure_code, can_rescan, can_exclude}]}`; `state` is one of failed, unscanned, no_face, no_usable, partial, excluded (omitted = all of them); empty when face search is off or the event is archived |
| `POST /api/events/{id}/ai-delivery/rescan` `{scope?: failed\|unscanned\|needs_attention\|all, asset_ids?}` | 202 `{queued, skipped_waiting, skipped_excluded}`; fresh job key per call; photos already waiting or excluded are skipped; 409 when archived or face search is off; 422 `too_many` above 2,000; audited `event.ai.rescan` |

Excluding a photo from face matching reuses `PATCH /api/assets/{id}` `{faces_excluded: true}` (unchanged).

## Phase 13 changes (QR Studio and sharing)

| Endpoint | Notes |
|---|---|
| `POST /api/grants/{id}/replace` `{expires_at?}` | 201 `GrantCreated` (secret shown once, as at creation). Same kind, label, album, download flags and quality; a password link keeps its password; the old link is revoked in the same transaction (sessions ended, match lists deleted, consent ended, ZIPs expired, register note). Needs `sharing.manage` (others 403/404); archived event 409; a preview grant 404; if the old link has expired `expires_at` is required and must be in the future (422). Audited `grant.replace` |
| `GET /api/events/{id}/grants` | items add `visits` (guest sessions started through the link), `searches` (sum of selfie searches) and `last_visit_at`; counts only, previews excluded |

Posters, PDFs and share messages are made in the browser; the server never sees the secret again after creation.

## Phase 14 changes (e-mail, notifications, removal requests, guest alerts)

**Settings** (`AFM_` prefix): `SMTP_HOST`, `SMTP_PORT` (587), `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_SECURITY` (`starttls` | `ssl` | `none`; `none` only to a loopback or private host), `SMTP_TIMEOUT_SECONDS`, `MAIL_FROM_ADDRESS`, `MAIL_FROM_NAME`, `MAIL_INVITATIONS_PER_ORG_PER_DAY` (20), `GUEST_ALERT_MAX_PER_EVENT` (500); `SUPPORT_EMAIL` becomes the `Reply-To`. E-mail is "configured" only when a host and a valid from-address are set; nothing is switched on or off by a flag.

**Workspace owners and admins** (`workspace.manage`; other roles 403, other workspaces 404)

| Endpoint | Notes |
|---|---|
| `GET /api/workspaces/{org}/email` | `{configured, problem, from_address, support_address_set, waiting, sent_24h, failed_24h, last_test {state, failure_code, created_at, finished_at}}`; `problem` is safe wording, never a secret |
| `POST /api/workspaces/{org}/email/test` | 202 `{result: queued \| not_configured \| too_soon \| invalid_address \| duplicate}`; queues one real e-mail to the caller's own address, sent by the worker; limit 5 per hour; audited `workspace.email_test` |

**Changed responses**: `POST /api/workspaces/{org}/invitations` adds `email_delivery` (`queued` \| `not_configured` \| `limit_reached` \| `invalid_address` \| `duplicate`; the copy-link flow is unchanged and the link is still returned once). `GET/PATCH /api/account/preferences` add `email` (per category, `PATCH` accepts `{email: {team: false}}`) and `email_configured`; categories are now `team, uploads, system, guests`; e-mail defaults are on for team, system and guests and off for uploads; an e-mail copy is only made when the in-app notification is also on (one mail per person and category per minute). The activity log category "Team" now includes `event.assign` and `event.unassign`.

**Photographer, per event** (`settings.manage`)

| Endpoint | Notes |
|---|---|
| `GET /api/events/{id}/removal-requests?state=open\|resolved` | `{open, items[{asset_id, filename, thumb_url, preview_url, photo: visible\|hidden\|trashed, state, requests, reasons[<=5], first_at, last_at}]}` grouped per photo |
| `POST /api/events/{id}/removal-requests/{asset_id}/resolve` `{action: hide \| trash \| dismiss}` | reuses the existing hide and move-to-trash code; every open request for that photo is closed; audited `guest.removal_resolved` (meta `outcome`); the requesters stay anonymous |

**Guest** (`/api/guest`, cookie session; a photographer's preview session gets 403 on removal requests and alert sign-up)

| Endpoint | Notes |
|---|---|
| `POST /api/guest/assets/{id}/removal-request` `{reason?}` | 201, or 200 `{already: true}` when this guest already asked; only for photos the guest can see (404 otherwise); limits `guest.removal` 20/hour per session, 60/hour per IP address; nothing is hidden automatically; the first request for a photo notifies owners, admins and the event creator (category `guests`) |
| `POST /api/guest/alerts` `{email}` | 202 with the same body whatever the address was (no enumeration); 409 `email_not_configured` when the installation has no mail server; limits per session 5/hour, per IP 20/hour, per address 3/day; a double opt-in mail is queued |
| `POST /api/guest/alerts/confirm` `{token}` | 200 `{event_name}`; a button on the page the mail links to (a link opened by a mail scanner changes nothing) |
| `POST /api/guest/alerts/unsubscribe` `{token}` and `POST /api/guest/alerts/one-click?t=` | both 204 and idempotent, whatever the token; the second is the RFC 8058 `List-Unsubscribe-Post` target (query only, body ignored) |
| `POST /api/guest/return` `{token, password?}` | 200 `GuestSessionOut`; opens a new guest session for the **same link** through the same rules as `POST /api/guest/enter` (revoked, expired, archived, password, rate limits); the return link in a mail is as sensitive as the gallery link itself |
| `GET /api/guest/pulse` | `{photos, photos_pending}`; the gallery polls it every 60 seconds while the tab is visible and offers "N new photos"; limit 240/hour |

`GET /api/guest/session` adds `alerts_available` (mail configured, not a preview) and `removal_available` (not a preview).

Failure codes stored on a message: `not_configured, invalid_address, smtp_auth, recipient_refused, sender_refused, smtp_rejected, smtp_temporary, smtp_timeout, smtp_tls, smtp_connect, unknown`. Retries after 1, 5, 30 and 120 minutes, at most 5 attempts; a refused recipient fails at once; a connection failure pauses sending for a minute without using up attempts.

## Phase 15 changes (premium galleries, collections, design draft and publish)

All routes are under `/api`. Migration `0011` adds the data (see `DATABASE_SCHEMA.md`).

**Gallery design, per event** (`settings.manage`; collaborators 403, other workspaces 404). A strict, allow-listed document: unknown fields are refused (422), and there is no HTML, CSS or URL in it.

| Endpoint | Notes |
|---|---|
| `GET /api/events/{id}/design` | `DesignState` = `{status: never_published \| published \| draft, working, published, has_draft, has_previous, version, published_at, draft_updated_at}`; `working` is what the editor loads (the draft, else the published design, else the built-in Classic look) |
| `PUT /api/events/{id}/design` (the whole design) | saves the **draft** only; nothing a guest sees changes; 422 when the cover or a featured collection does not belong to the event, or the cover is not a ready photo; audited `design.draft_saved` (no content in the audit row) |
| `POST /api/events/{id}/design/publish` | the draft becomes what guests see now; the version it replaces is kept as `previous`; 409 when there is no draft; audited `design.publish` |
| `POST /api/events/{id}/design/discard` | drops the draft |
| `POST /api/events/{id}/design/restore-previous` | publishes the previous version again and keeps the current one as the new `previous` (so it can be undone too); 409 when there is none; a draft in progress is left alone |

Design fields: `theme` (`classic`, `fine_art`, `cinematic`, `modern_corporate`, `wedding_editorial`), `cover_layout` (`full`, `split`, `centered`, `minimal`), `cover_asset_id`, `headline` (<= 120), `description` (<= 1500, plain text), `heading_font`, `body_font`, `accent` (`#rrggbb` or none, then the workspace brand colour), `mode` (`theme`, `light`, `dark`), `photo_layout` (`grid`, `masonry`, `editorial`), `allow_layout_switch`, `show_date`, `show_location`, `slideshow`, `slideshow_seconds` (3 to 10), `allow_sharing`, `featured_collection_ids` (at most 6, in order). Access rules (links, hidden, trashed, private) are **not** versioned: they apply immediately.

**Collections, per event** (non-private operations need `albums.write`; **private** collections, and anything that changes which photos are visible through a private collection, need workspace writers; other workspaces 404)

| Endpoint | Notes |
|---|---|
| `GET /api/events/{id}/collections` | `[{id, title, description, kind: manual \| tag, tag, private, position, asset_count, visible_count, cover_asset_id, cover_url, link_count}]`; `assets.read` |
| `POST /api/events/{id}/collections` `{title, description?, kind, tag?, private}` | 201; a tag collection needs `tag` and fills itself from the photos that carry it; at most 50 per event (409); the tag text is never shown to guests |
| `PATCH /api/collections/{id}` | title, description, `private`, `tag` (tag collections only), `cover_asset_id` (explicit `null` = automatic cover) |
| `DELETE /api/collections/{id}` | 204; ends the links made for it (through the same revoke path as deleting an album, so the deletion register records it) |
| `POST /api/events/{id}/collections/order` `{ids}` | reorders |
| `PUT /api/collections/{id}/items` `{asset_ids}` / `POST /api/collections/{id}/items/remove` | idempotent, same-event photos only, at most 2,000 per call (409 on a tag collection: tag the photos instead) |

**Changed endpoints**

* **Links**: `POST /api/events/{id}/grants` accepts `collection_id` (not together with `album_id`: 422; a collection of another event: 404) and the grant list returns it. `POST /api/events/{id}/guest-preview` accepts `collection_id` and `design: published \| draft`; a draft preview needs a draft to exist and shows the "Draft preview" bar; the preview is never counted as guest activity.
* **Photo Drive**: bulk actions `collection_add` and `collection_remove` (with `collection_id`; same per-photo outcome list as the other bulk actions) and a `collection_id` filter on the photo list.
* **Events**: `kind` (`event` or `gallery`) on create and in every event response, chosen once and not changeable; `GET /api/events?kind=` filters; `PATCH face_search_enabled=true` on a gallery answers 409. `GET /api/dashboard` adds `galleries_total` (galleries are counted apart from events).
* **Guest** (`/api/guest`): `GET /api/guest/collections` lists only collections with at least one visible photo for **this link** (`[{id, title, description, photo_count, cover_url}]`); `GET /api/guest/assets?collection_id=` answers 404 for a collection that is not in that list (a guest never learns that a private collection exists). `GET /api/guest/session` adds `design` (the published look, or the draft in a draft preview), `collections_count`, `access.collection_scoped`, `access.collection_title` and `access.design_draft`.

**Visibility rule (one place, `app/guest_deps.py` + `app/collections.py`)**: a photo that is in any *private* collection is visible only through a link made for a private collection that holds it. Event-wide links, album links and public-collection links never see it, in lists, thumbnails, previews, downloads, ZIPs, favourites, search, highlights, counts, the "new photos" pulse and alert e-mails.

## Phase 16 changes (client proofing and album selection)

All routes are under `/api`. Migration `0012` adds the data (see `DATABASE_SCHEMA.md`).

**Studio** (`proofing.view` to read and export: owner, admin, photographer, organizer and assigned collaborators; `proofing.manage` to change anything: owner, admin, photographer, organizer; a collaborator is read-only (403 on changes), other workspaces and unassigned events answer 404)

| Endpoint | Notes |
|---|---|
| `GET /api/events/{id}/proofings` | `[ProofingOut]`: settings, scope title, `total_photos`, `deadline_passed`, `completion_percent` (clients submitted or approved / invited) and the clients with their state, counts, `needed`, `percent` and link status |
| `POST /api/events/{id}/proofings` | `{title, instructions?, album_id? \| collection_id?, min_select?, max_select?, deadline_at?, can_download, download_quality, link_expires_at?}`; 201; at most 20 per event (409); a past deadline on create is refused (422); unknown fields 422; works for events and standalone galleries |
| `GET/PATCH/DELETE /api/proofings/{id}` | PATCH changes only what is sent and **cannot change the photo scope**; a deadline in the past closes selection now; DELETE ends every client link through the shared revoke path (the deletion register records it) |
| `POST /api/proofings/{id}/clients` | `{name, email?, kind: invite \| password, password?}` -> 201 with the link secret **once** (same shape as a created share link) plus the client; the link is an ordinary access grant carrying `proof_client`; at most 20 per proofing (409) |
| `DELETE /api/proofings/{id}/clients/{cid}` | removes the client, their selection and ends the link |
| `POST /api/proofings/{id}/clients/{cid}/approve` | only from submitted (409 otherwise); locks the selection |
| `POST /api/proofings/{id}/clients/{cid}/reopen` `{note?}` | from submitted or approved; starts a new round and shows the note to the client |
| `GET /api/proofings/{id}/review?client=all\|<id>&choice=&q=&limit=&offset=` | what the chosen client (or all together) marked, photo by photo; `choice` is `selected`, `maybe`, `rejected`, `favorite`, `noted`, `all`, `selected_all` (chosen by every client) or `unavailable`; each item carries the thumbnail, album, per-client marks and the flags `available` and `renamed_since_submission` |
| `GET /api/proofings/{id}/export/check?format=&client=&include=&ext=` | what to know before downloading a list: duplicates, spaces, commas, line breaks, a very long list, photos no longer available |
| `GET /api/proofings/{id}/export?format=csv\|filenames\|lightroom&client=&include=selected\|maybe\|rejected\|favorites\|noted\|all&ext=0\|1` | streamed as a file, **never stored**, audited with counts only (`proofing.export`) |

`POST /api/grants/{id}/replace` is proofing-aware: the new link is repointed to the same client, so **the selection is kept**; its response also carries `proofing_title` and `proof_client`. `GET /api/events/{id}/grants` returns `proofing_title` and `proof_client` for client links (the Sharing tab shows a "Proofing: title - client" badge). `DELETE` of an album or a collection that a proofing uses answers 409.

**Client** (`/api/guest/proofing`, the ordinary guest cookie; the client is found **from the session's own grant**, never from a request field, so one client can never read or write another's selection; a photographer's guest preview gets 403 on writes)

| Endpoint | Notes |
|---|---|
| `GET /api/guest/proofing` | title, instructions, min/max, deadline, state, `lock_reason` (`submitted`, `approved`, `deadline_passed` or none), `counts`, `needed`, `percent`, `can_submit`, reopen note, round, `total_photos`, `can_download` |
| `GET /api/guest/proofing/marks` | every mark this client has made (small; the grid fetches all pages when a filter is used) |
| `PUT /api/guest/proofing/marks/{asset_id}` | partial `{choice?: selected \| maybe \| rejected \| null, favorite?, note?}`; only sent fields change; 404 for a photo this link may not see; **max enforced under a row lock on the client**, so two tabs cannot exceed it |
| `POST /api/guest/proofing/submit` `{note?}` | needs `min <= selected <= max` counted over photos still visible; freezes a snapshot; notifies the studio |

Error codes (409 unless noted): `locked`, `deadline_passed`, `max_reached`, `below_minimum`, `above_maximum`, `nothing_selected`, `too_many_marks`, `not_submitted`. `GET /api/guest/session` adds `proofing {title, state}`; the portal then lands a proofing link on **My selection**.

**Notifications and audit**: new category `proofing` ("Client selections", e-mail copy on by default) with `proofing.submitted`, titled generically ("A client submitted their photo selection", no client name). Audit actions carry ids and counts only: `proofing.create|update|delete`, `proofing.client_add|client_remove`, `proofing.submit|approve|reopen`, `proofing.export`; they show on the Activity page. New guest rate limit `guest.proof` (3000 per hour).

**Export formats** (pure functions in `app/proofing_export.py`): **CSV** (UTF-8 with BOM, CRLF; columns `client, state, choice, favourite, filename, asset_id, album, folder, note, still_available, captured_at, marked_at`; cells starting with `= + - @`, a tab or a carriage return are prefixed with `'` so a client's note cannot run as a spreadsheet formula); **file names** (one per line, extension on by default); **Lightroom** (one line, names separated by comma and space, no quotes, extension off by default). The Lightroom list follows what Adobe Community posts describe (Library Filter > Text > File Name > Contains) and has **not been tried in Lightroom here (owner item D13)**.

## Phase 17 changes (digital invitations and RSVP)

Migration `0013` adds the data (see `DATABASE_SCHEMA.md`). Invitations belong to events: for a standalone gallery (`kind = gallery`) every route below answers 409.

**Studio** (`/api`; `invitation.view` to read: owner, admin, photographer, organizer and assigned collaborators; `invitation.manage` to change anything: owner, admin, photographer, organizer; a collaborator is read-only (403 on changes), cannot see guests' e-mail addresses (`email` is null), cannot export, and `link_path` is null for them; other workspaces and unassigned events answer 404)

| Endpoint | Notes |
|---|---|
| `GET /api/events/{id}/invitation` | `InvitationOut`: `status` (`none`, `draft`, `published`, `changes` = published with a newer draft, `unpublished`), `draft`, `published`, `link_path` (managers only, derived, never stored), `rules`, `totals`, `mail_configured`, `remind` (`ok`, `reason`, `recipients`, `next_at`), `draft_updated_at`, `published_at`, `can_manage` |
| `PUT /api/events/{id}/invitation/draft` | the whole `InvitationContent` (strict, `extra=forbid`, plain text only): `template` wedding / celebration / corporate / conference, `accent`, `heading_font`, `mode`, `cover_layout` full / split / minimal, `title`, `tagline`, `hosts` (<= 4), `message` (<= 1500), `starts_at` / `ends_at` (clock at the venue, no zone) + IANA `timezone`, `venue_name`, `address`, `maps_url` (https, Google / Apple / OpenStreetMap hosts only), `schedule` (<= 12), `details` (<= 4), `contact_line`, `cover_asset_id`, `photo_ids` (<= 6: ready, non-trashed photos **of this event**, else 422); creates the invitation row on first save; archived event 409 |
| `POST /api/events/{id}/invitation/publish` | copies the draft to the published version and sets `live`, bumps `version`; 409 "Save the invitation first" when there is no saved draft, 422 when the draft lacks a title or a start time or refers to a photo that is no longer usable; returns the `InvitationOut` |
| `POST /api/events/{id}/invitation/unpublish` | `live = false`; the link answers 404 until published again |
| `PATCH /api/events/{id}/invitation/settings` | live RSVP rules, **applied at once** (not part of draft / publish): `rsvp_enabled`, `rsvp_deadline_at` (with a zone, null clears), `max_guests_per_reply` (1 to 10), `capacity_total` (1 to 5000, null clears), `remind_days_before` (0 to 14, null = no automatic reminder), `password` (4 to 128) or `clear_password` |
| `POST /api/events/{id}/invitation/replace-link` | bumps `link_version`; the old link, QR codes and mail links under it answer 404; replies are kept; 404 when there is no invitation yet; returns the `InvitationOut` with the new `link_path` |
| `GET /api/events/{id}/invitation/replies?attending=&q=` | `{total, items, totals}`; `totals` = replies, people coming (yes), maybe, no, places left; items hold name, answer, guests, note, `email` (managers only), `email_state` (`none`, `pending`, `active`), times |
| `DELETE /api/events/{id}/invitation/replies/{rid}` and `DELETE .../invitation/replies` | one reply, or every reply; queued unsent e-mail for those addresses is cancelled; audited (`invitation.reply_delete`) without names |
| `GET /api/events/{id}/invitation/replies/export.csv` | managers only; UTF-8 with BOM, CRLF, cells starting with `= + - @`, tab or CR prefixed with `'`; `Cache-Control: no-store`; **built on download, never stored**; audited (`invitation.export`) with a count |
| `POST /api/events/{id}/invitation/remind` | send the reminder now to confirmed Yes / Maybe addresses; 409 `{code}` with `email_not_configured`, `not_live`, `too_soon` (once per 12 hours), `event_over` or `nobody`; rate limit `invite.remind` per user; returns `{queued}` |

Audit actions (ids and counts only, never a name, note, address or link): `invitation.save`, `.publish`, `.unpublish`, `.settings`, `.replace_link`, `.reply` (answer only), `.reply_delete`, `.remind`, `.export`. Notification category `rsvp` ("RSVP replies", in-app by default, e-mail off, at most one unread per event per hour, no guest name).

**Public** (`/api/invite/...`, **no login and no cookie on purpose**: the secret in the link is the credential; listed in `PUBLIC_STAFF` of `test_phase7_isolation.py`; the portal does not send `X-Workspace-Id` here). An unknown, forged, replaced, switched-off, archived or deleted link answers the **same 404**.

| Endpoint | Notes |
|---|---|
| `GET /api/invite/{token}` | published snapshot only: `{locked, title, content, version, rsvp: {open, reason (disabled / deadline_passed / event_over / full), deadline_at, max_guests, spots_left}, mail_available}`; with a password and no valid `X-Invite-Pass` it answers `{locked: true}` and nothing else; never the draft, internal notes or organisation data; rate limit `invite.view` per IP |
| `POST /api/invite/{token}/unlock` `{password}` | 12-hour signed pass (`{pass}`) to send as header `X-Invite-Pass`; 403 for a wrong password (counted by the failure limiter), 429 when limited |
| `GET /api/invite/{token}/photo/{asset_id}` | web-size derivative of **only** the cover and the chosen photos, never an original, never another photo; needs the pass when a password is set; `invite.file` per IP |
| `GET /api/invite/{token}/calendar.ics` | `text/calendar`, UTC times, `\ ; ,` escaped, no personal data |
| `POST /api/invite/{token}/rsvp` | `{name (1 to 100), attending yes / maybe / no, guests (0 to 10; yes and maybe need >= 1, no is 0), note (<= 300), email?, email_consent}` -> 201 `{edit_token, reply, email: none / check_your_inbox / not_available}`; 409 `{code}`: `rsvp_closed` (switched off, event over, or 2,000 replies), `deadline_passed`, `full` (+ `left`), `too_many_guests` (+ `max`); capacity and the cap are checked **under a row lock on the invitation**; the e-mail answer is identical for any address; limits `invite.rsvp` per IP and per invitation, `invite.rsvp_address` 3 a day per address |
| `GET / PUT / DELETE /api/invite/{token}/reply` | read, change or withdraw one's own reply with header `X-Rsvp-Edit: <edit token>` (derived from the reply id, bound to that reply and that invitation; another reply's or another invitation's token is 404); withdraw deletes the row and the address; PUT accepts `remove_email`; `invite.reply` per IP |
| `POST /api/invite/mail/confirm` `{token}` | the button on `/i/mail/confirm` (a GET never changes anything: mail scanners open links); activates the address, returns `{title}`; 404 once expired (48 hours), replaced or changed |
| `POST /api/invite/mail/unsubscribe` `{token}` and `POST /api/invite/mail/one-click?t=` | delete the address and keep the reply; the second is the RFC 8058 one-click used by the `List-Unsubscribe` header |

**Mail**: new kinds `invitation.confirm` and `invitation.reminder` through the Phase 14 outbox (`dedupe_key` per reply, queued unsent mail cancelled when an address is dropped); new token purposes `invite`, `rsvp`, `rsvp_confirm`, `rsvp_unsub` in `app/mailtokens.py` (derived, nothing stored). The confirmation's "change your reply" link is `/i/<link>?e=<edit token>`: the page keeps the token on that device and removes it from the address bar. Worker: `invitations.sweep` every 5 minutes (automatic reminder once per reply when "days before" is reached; unconfirmed addresses dropped after 48 hours; every address dropped 14 days after the event ends and on archive).

Portal routes: `/app/events/:id/invitation`, `/app/events/:id/invitation/replies` (studio, event tab "Invitation"); `/i/:token`, `/i/mail/confirm`, `/i/mail/unsubscribe` (guests, outside the app shell).

## Phase 18 changes (analytics and corporate solutions; migration `0014`)

**Privacy rule that governs every endpoint below:** analytics are aggregates. No response, CSV, report or audit row carries a guest session id, token, network address, user agent, e-mail address or any face / embedding data, and no endpoint lists or looks up individual visits. Face data is never read by `app/analytics.py` (a test fails if the word "embedding" appears there).

**New capabilities** (`app/permissions.py`, `api/events.py`): `analytics.view` (assigned collaborator and organizer, and the full-access roles), `leads.manage` (assigned organizer and full-access roles), `analytics.manage` and `sponsors.manage` (owner, admin and photographer only). Others get 404 like any event they cannot see.

### Analytics (studio)

| Endpoint | Notes |
|---|---|
| `GET /api/events/{id}/analytics?first=&last=&tz=&grain=` | needs `analytics.view`; `first` / `last` are local dates (default: last 30 days), `tz` an IANA zone (default: the workspace's, else UTC; unknown -> 422), `grain` `hour` / `day` / `month` (default hour for 1 to 2 days, else day). At most **400 days**; hourly at most **31 days**. Returns `Analytics`: `visits`, `unique_visitors` (an estimate that can only be too high), `returning_visits`, `unclassified_visits` (visits recorded before Phase 18), `sources` (qr / link / alert_email / other), `registrations` (face-search consents, alert sign-ups, active subscribers now, RSVP replies, leads: **never blended**), `discovery` (searches, found, found nothing, withdrawn consents, `nothing_rate` only when `enough_data`, i.e. at least 20 searches), `downloads` (single web / original, ZIP requests and fetches, photos in ZIPs, shares), `funnel` (visits -> consented -> searched -> found -> downloaded, computed per session **inside SQL**, five totals returned), `series` (a bucket per hour / day / month, empty ones as zeros, local time), `links` (per link: label, state, visits, searches, downloads; durable), `processing`, `storage`, `mail` (from the durable daily counters plus the live queue), `photographers` (team members who uploaded: name, photos, ready, failed, bytes) and `definitions` (what each number means). Staff previews are never counted. Rate limit `analytics.read`. |
| `GET /api/events/{id}/analytics/export.csv` | same query and permission; UTF-8 with BOM, CRLF, cells starting with `= + - @`, tab or CR prefixed with `'`; `Cache-Control: no-store`; built on download, never stored; audited (`analytics.export`) with a row count |
| `GET /api/workspaces/{org}/analytics` | owner / admin / photographer of that workspace: totals and a per-event table (id, name, visits, searches, downloads) |
| `GET /api/events/{id}/operations` | needs `analytics.view`: paused flag and note, jobs waiting / running, failure rate over 24 hours, guest sessions open now, visits and searches in the last 15 minutes, e-mail waiting, photos processing / failed. Polled every 10 seconds by the portal (rate limit `analytics.live`) |
| `POST /api/events/{id}/operations/pause` `{note?}` and `.../resume` | needs `analytics.manage`; note <= 200 characters. While paused `POST /api/guest/enter` and every guest request answer **503** `{code: "guest_paused", message}` with `Retry-After: 60`; staff previews still work. Audited (`event.guest_pause` with only `has_note`, `event.guest_resume`). `EventOut` gains `guest_paused` and `guest_pause_note`. |
| `GET / POST / DELETE /api/events/{id}/report-link` | needs `analytics.manage`; `POST ?replace=true` makes a new link and the old one answers 404 at once. Returns `{enabled, path}`; the link is **derived** (`HMAC("report:<event>:<version>")`), never stored. Audited (`report_link.enable`, `.replace`, `.disable`) |
| `GET /api/report/{token}?first=&last=&tz=&grain=` | **public, no login and no cookie**: engagement only (event name and date, visits, unique visitors, sources, registrations, discovery, downloads, funnel, series, definitions). No links, photographers, processing, storage, mail, leads or replies. A forged, replaced, switched-off or archived link answers one 404. `Cache-Control: no-store`, `X-Robots-Tag: noindex, nofollow`; rate limit `report.view` per IP |

`GET /api/events/{id}/grants` per-link `visits` / `searches` now take the larger of the session-derived and the audit-derived count, so they no longer shrink when guest sessions are purged. `GET /api/dashboard` gains `guest_activity` (30-day totals across the events the caller can see). `GET /api/events/{id}/ai-delivery` guests block gains `enough_data` and excludes staff previews.

### Guest-side measurements

* `POST /api/guest/enter` accepts `src: "qr"` (the only value; anything else is 422). The audit row `guest.enter` now carries `grant`, `returning` (the browser held a valid, not revoked session) and `src` (`qr`, `link` or `alert_email`). QR Studio adds `?s=qr` **only inside the encoded QR**, so a pasted link is told apart from a scan; older printed codes count as links.
* `guest.search`, `guest.download`, `guest.consent_granted` and `guest.export.request` carry `grant` (and `preview: true` for a staff preview); `guest.export.request` also carries `session` (so the funnel can be counted inside SQL; it is never returned).
* `POST /api/guest/share` (204): counts one successful share-sheet call (`guest.share`, rate limit `guest.share`); carries no photo, name or address.

### Sponsors, overlay and leads (studio)

| Endpoint | Notes |
|---|---|
| `GET / POST /api/events/{id}/sponsors`, `PATCH / DELETE .../{sid}` | needs `sponsors.manage`; at most 6 per event (serialised by the event row lock); `name` 1 to 80, `url` https only (no credentials, spaces or dotless hosts), `show_in_gallery`, `use_in_overlay`, `sort_order`. Audited (`sponsor.add`, `.edit`, `.delete`) |
| `PUT / DELETE /api/events/{id}/sponsors/{sid}/logo`, `GET` | PNG, JPEG or WebP, one frame, pixel cap from settings, re-encoded to PNG <= 256 px (metadata dropped); bad files 422. Audited (`sponsor.logo_set`, `.logo_removed`) |
| `GET / PUT /api/events/{id}/overlay` | the look of the stamp guests see: `text_position` (tiled, center, four corners), `text_opacity` 10 to 100, `logo_source` none / workspace / sponsor, `sponsor_id`, `logo_position` (3 x 3 grid), `logo_opacity` 10 to 100, `logo_scale` 8 to 40. The defaults reproduce the Phase 15 text watermark **byte for byte**. Audited (`overlay.save`) |
| `POST /api/events/{id}/overlay/preview` | stamps a made-up gradient picture with the settings in the body and returns the JPEG (`no-store`); saves nothing; rate limit `overlay.preview` |
| `GET / PUT /api/events/{id}/leads/config` | needs `leads.manage`: `enabled`, `headline`, `purpose`, `recipient_label`, `share_with_sponsor_id`, `ask_name`, `ask_company`. Returns the **exact notice a guest ticks** (`notice`), `notice_version` (rises only when purpose, recipient, sponsor, or what is asked changes), `mail_configured`, totals, `retention_days` (90). Audited (`leads.config`) |
| `GET /api/events/{id}/leads?state=&q=&limit=&offset=`, `DELETE .../{lid}` | list (name, e-mail, company, state `pending` / `confirmed` / `unverified`, notice version, times) and delete one. Audited (`leads.delete`, no address) |
| `GET /api/events/{id}/leads/export.csv` | neutralised, `no-store`, includes a `verified` column, never stored; audited (`leads.export`) with a row count |

The staff overlay never touches originals or staff views: only `GET /api/guest/assets/{id}/file?...` for web-size photos and guest ZIPs are stamped (`overlay.resolve`), and the cache key includes the whole spec and the logo's hash.

### Guest-side corporate features

| Endpoint | Notes |
|---|---|
| `GET /api/guest/corporate` | `{sponsors: [{id, name, url, logo_url}], lead: {headline, notice, notice_version, ask_name, ask_company, recipient, shared_with, verification: email / none, preview} \| null}`; only sponsors marked "show in gallery" |
| `GET /api/guest/sponsors/{sid}/logo` | inside a guest session only |
| `POST /api/guest/lead` `{email, name?, company?, consent, notice_version}` | needs a guest session and a **ticked box** (422 otherwise); `notice_version` must match (409 `notice_changed`); a staff preview answers 409 `preview`; a full card (5000) 409 `closed`; the answer is the same for a new and an existing address; rate limits `guest.lead` (per session), `guest.lead_ip`, `guest.lead_address` (3 a day). The lead row has **no session id and no link to a search, a photo or a face**; the audit row `guest.lead` carries only the event id. With mail set up the lead is `pending` and a double opt-in mail (`lead.confirm`) is queued; without mail it is stored `unverified` and labelled so |
| `POST /api/lead/mail/confirm` `{token}`, `POST /api/lead/mail/withdraw` `{token}`, `POST /api/lead/mail/one-click?t=` | **public**: the buttons behind the mail links (a GET never changes anything). Confirm answers `{event_name, recipient}` or 404 (expired after 48 hours or withdrawn); withdraw and one-click delete the lead and cancel any queued mail, and answer 204 even for a forged token |

Retention: unconfirmed leads are deleted after 48 hours, every lead 90 days after the event's last day (undated events: 90 days after it was given), when the event is archived and with the event; the worker sweeps (`leads.sweep`) every 5 minutes.

**Mail**: new kind `lead.confirm`; token purposes `report`, `lead_confirm`, `lead_unsub` in `app/mailtokens.py`. Finished mail now also bumps the durable daily counter `mail.<sent|failed|expired>.<family>` so delivery numbers survive the 14-day deletion of outbox rows.

**Gallery design**: theme `conference` and photo layout `sessions` are added to the fixed choices (anything else is still 422).

Portal routes: `/app/events/:id/analytics`, `/app/events/:id/analytics/report` (print page), `/app/events/:id/sponsors`, `/app/events/:id/leads` (studio); `/r/:token` (public report), `/l/mail/confirm`, `/l/mail/withdraw` (guests, outside the app shell).

## Post-Phase 18 changes (OTP, grant tracking, cover framing, workspace gating & granular permissions)

Migrations `0015`–`0018` (additive). Full details in `docs/phases/POST_PHASE_18_UPDATES.md`.

### Guest OTP, Share Link Controls & Revocation Attribution (`0015`, `0016`)

| Endpoint | Notes |
|---|---|
| `POST /api/guest/otp/request` `{token, contact}` | Public guest endpoint; `contact` is an **e-mail address only**. **Sending is not built**: in test mode (`AFM_ENV=dev` only) returns `{channel: "email", contact, expires_in_seconds, challenge_token, test_otp}`; anywhere else `503 otp_unavailable`. `POST /api/guest/enter` accepts `contact`, `otp_code`, `challenge_token` when `require_otp` is set (`401` `otp_required` / `wrong_otp`). An alert-e-mail return link does not ask (the address was proven by that mail). The address is not stored. |
| `PATCH /api/grants/{id}` `{can_download?, download_quality?, require_otp?}` | Toggles downloads (`links.download_toggle`) and OTP requirement (`links.otp_toggle`) on active links. |
| `GET /api/grants/{id}/share` | Needs `links.qr`; re-opens active link URL & QR token via `recoverable_grant_token` (`409` `legacy_unrecoverable` for pre-recovery links). |
| `POST /api/grants/{id}/action-otp` & `POST /api/grants/{id}/revoke` | Confirmed revoke (`links.revoke`) / replace (`links.replace`): type `REVOKE` / `REPLACE`, or a test-mode code (`409` outside test mode). There is **no unconfirmed revoke** (`DELETE /api/grants/{id}` was removed). `revoked_by`, `revoke_reason`, `replaced_by_id` are kept on the link; audit rows carry ids and counts only, and `GET /api/activity` reads the label and reason from the link. |
| Turning codes on | `POST /api/events/{id}/grants` or `PATCH /api/grants/{id}` with `require_otp: true` answers `409` outside test mode. |
| `POST /api/events/{id}/sponsors/{sid}/logo/fetch` `{url?}` | `sponsors.manage`; https on the default port, public addresses only (checked address is the one connected to), streamed with a size and time limit, the sponsor's own site only (no icon services); `422` when nothing usable is found. |

### Album & Gallery Cover Framing (`0017`)

| Endpoint | Notes |
|---|---|
| `PATCH /api/albums/{id}` | Accepts `cover_x` and `cover_y` (`0..100`, default `50`) alongside `cover_asset_id`; `AlbumOut` returns `cover_x`, `cover_y`. |
| `GET / PUT /api/events/{id}/design` | `DesignConfig` / `GalleryLook` include `cover_x` and `cover_y` (`0..100`, default `50`) for hero framing across `full`, `split`, and `centered` layouts. |

### Workspace Creation Gating & Owner-First Granular Permissions (`0018`)

| Endpoint | Notes |
|---|---|
| `GET /api/auth/me` & `POST /api/workspaces` | `MeOut` includes `can_create_workspace` (`true` only for `account_type` in `studio`, `organizer`). `POST /api/workspaces` returns `403` for `photographer` and invited-only (`None`) accounts. |
| `GET /api/workspaces/{org}/permissions` | Returns `can_edit_permissions` (`true` for `owner`), grouped grantable capabilities `groups`, and `strict_owner_only` (`workspace.delete_data`, `event.delete`, `team.permissions`). |
| `PATCH /api/workspaces/{org}/members/{id}/permissions` `{permissions}` | Owner-only (`403` for non-owners; `422` for strictly owner-only keys). Non-owners start view-only (`BASELINE_BY_ROLE`) until granted explicit keys, **and a role change clears the grants**. |
| `POST /api/workspaces/{org}/invitations` `{email, role, permissions?}` | Owner may pre-assign granular `permissions` on invite; `MemberOut` and `InvitationOut` expose `permissions` (and `effective_permissions` on members). |

## Phase 19 changes (Studio CRM; migration `0019`)

All staff routes are under `/api/workspaces/{org}/crm` (written `CRM` below), need an active member of that workspace with the permission shown, and answer `403` otherwise (owner-first: only the owner has the four CRM keys until granted; `collaborator` and `organizer` can never hold them). Money is whole minor units (`*_minor`), quantity in hundredths (`qty_x100`), tax and discount in basis points (`tax_bp`, `discount_bp`); the **server computes every total**. Audit rows carry ids and counts only.

| Area | Routes | Permission |
|---|---|---|
| Settings | `GET/PATCH CRM/settings` (currency, default tax, terms, prefixes and counters that only move forward, payment instructions, invoice terms; currency locked once used); `GET/PUT CRM/enquiry`, `POST CRM/enquiry/replace` | view: `crm.view`; change: `finance.manage` (settings), `crm.manage` (enquiry) |
| Contacts | `GET/POST CRM/contacts`, `GET/PATCH CRM/contacts/{id}`, `POST .../archive`, `.../unarchive`, `.../erase` (`{confirm_text: "ERASE"}`), `GET .../account` (client account view: jobs, events, documents, billed / paid / owed; money fields need `finance.view`) | `crm.view` / `crm.manage` |
| Leads and notes | `GET/POST CRM/leads`, `GET/PATCH/DELETE CRM/leads/{id}`, `POST .../stage` (lost needs a reason), `POST .../convert`, `GET/POST CRM/notes`, `PATCH/DELETE CRM/notes/{id}` (a note with `due_at` is a follow-up), `GET CRM/follow-ups` | `crm.view` / `crm.manage` |
| From the event side | `POST /api/events/{event_id}/leads/{guest_lead_id}/to-crm` (confirmed Phase 18 leads only; `409` if already added), `GET /api/events/{event_id}/crm-job` (`null` for anyone without `crm.view`) | `crm.manage` / `crm.view` |
| Jobs | `GET/POST CRM/jobs`, `GET/PATCH/DELETE CRM/jobs/{id}`, `GET .../progress` (nine steps read from real records), `POST .../assignments`, `DELETE .../assignments/{id}`, `POST .../create-event` (copies name, dates, venue, client details and the allocation into event assignments), `POST .../link-event`, `.../unlink-event` | `crm.view` / `crm.manage` |
| Calendar and equipment | `GET CRM/calendar`, `GET CRM/calendar.ics` (built on request, dates and titles only), `GET/POST CRM/appointments`, `PATCH/DELETE CRM/appointments/{id}`, `GET/POST CRM/equipment`, `PATCH/DELETE CRM/equipment/{id}`, `GET CRM/equipment/{id}/bookings`, `GET/POST CRM/jobs/{id}/equipment`, `DELETE CRM/equipment-bookings/{id}` (overlap `409` under a row lock) | `crm.view` / `crm.manage` |
| Packages and templates | `GET/POST CRM/packages`, `PUT/DELETE CRM/packages/{id}`, `GET/POST CRM/templates`, `PUT/DELETE CRM/templates/{id}`, `GET CRM/template-variables` (a closed list; unknown `{{names}}` are refused) | `crm.view` / `crm.manage` |
| Documents | `GET/POST CRM/docs` (`kind` quote, contract or invoice), `GET/PATCH/DELETE CRM/docs/{id}` (drafts only), `POST .../issue` (freezes the text and client block, gives the number), `.../void`, `.../mark-sent`, `.../replace-link`, `GET .../link` (the client path, shown to staff only), `POST .../to-invoice`, `.../create-job`. `DocOut.client` is the client block as issued (name, address, tax number) | quotes and contracts: `crm.view` / `crm.manage`; invoices: `finance.view` / `finance.manage` |
| Money | `GET/POST CRM/docs/{id}/payments` (`amount_minor`, `refund`, method, date, reference; refund is limited to what was paid, payment to the balance), `GET CRM/payments`, `DELETE CRM/payments/{id}`, `GET/POST CRM/expenses`, `PUT/DELETE CRM/expenses/{id}`. Invoice status (`unpaid`, `part_paid`, `paid`, `overdue`) is derived | `finance.view` / `finance.manage` |
| Reports | `GET CRM/dashboard`, `GET CRM/reports/{sales\|finance\|operations}?from&to`, `GET CRM/reports/{group}/{section}.csv` (formula-neutral, never stored, rate limited as `crm.export`) | `crm.view`; the finance group `finance.view` |

**Public routes (no sign-in; the link is the credential; every unusable link answers one identical `404`):**

| Route | Behaviour |
|---|---|
| `GET /api/enquire/{token}`, `.../logo` | Studio name, logo, brand colour, notice text and version, event types. Rate limited (`enquiry.view`). |
| `POST /api/enquire/{token}` | `{name, email, phone?, event_type?, wanted_date?, location?, message?, consent, notice_version, website}`; `website` is a honeypot (any value is silently dropped with the normal answer); consent is required; rate limited per link and per address (`enquiry.submit`, `enquiry.address`); creates a `crm_lead` (source `enquiry_form`, notice version recorded) and one in-app notification. |
| `GET /api/doc/{token}`, `.../logo` | The issued document as the client sees it (client block as issued, lines, totals, body, status for invoices); marks it viewed. Draft, void, replaced and forged links are `404`. |
| `POST /api/doc/{token}/decision` | `{decision: accepted\|declined\|agreed, name?, note?, confirm}`; one decision only; a contract needs the typed `name`; a quotation past its valid date refuses. Stores the typed name, the time and a SHA-256 of the exact text; **no IP, no user agent**. |

Tokens are derived HMACs (`app/mailtokens.py`, purposes `enquiry` and `doc`; Replace link raises the version) and are never stored, logged or audited. Notification category `crm` is new. The Activity API has a new filter `category=studio` (`crm.*` actions).


## Phase 20 - desktop uploader (migration 0020)

Full contract: `DESKTOP_UPLOADER_CONTRACT.md`. Summary:

| Route | Auth | Notes |
|---|---|---|
| `POST /api/workspaces/{org}/devices/pairings` | cookie session, `assets.upload` | one-time code `XXXXX-XXXXX`, shown once, 10 minutes, max 5 open |
| `GET /api/workspaces/{org}/devices` | cookie session | linked computers (label, last seen, version); never a key |
| `DELETE /api/workspaces/{org}/devices/{id}` | cookie session | revoke at once; admins/owners may revoke anyone's, others only their own (else 404) |
| `POST /api/device/pair` | public, rate-limited per IP | `{code, label, client_version}` -> device key, once |
| `GET /api/device/me`, `GET /api/device/events` | device key | who it acts as; events (with albums and folders) it may upload to |
| `POST /api/device/events/{event}/reconcile` | device key | up to 500 `{sha256, size}` -> `uploaded / in_trash / in_progress / missing`, that event only |
| `POST/GET /api/device/events/{event}/uploads`, `GET /api/device/uploads/{id}`, `.../urls`, `.../complete`, `.../cancel` | device key | wrappers over the existing upload handlers (quota, duplicates, scanning, image policy, audit) |

The device key is accepted **only** on `/api/device/*`; cookies are never read there. Rate-limit keys `device.create` 20/h, `device.pair` 10/h, `device.call` 6000/min. Audit actions `device.pairing_created`, `device.linked`, `device.revoked` (ids only). The Photo Drive's HEIC/RAW refusal message now points to the desktop app; the server's accepted types are unchanged.

## Phase 21 - photographer portfolio (migration 0021)

Full contract: `PORTFOLIO_CONTRACT.md`. Summary:

| Route | Auth | Notes |
|---|---|---|
| `GET /api/workspaces/{org}/portfolio` | cookie session, `portfolio.manage` | draft, published content, status, `missing_photos`, authorization wording, custom domain state |
| `PUT .../portfolio/draft` | same | strict content; 422 for a hidden, trashed, unknown or foreign photo |
| `PATCH .../portfolio/settings` | same | `slug`, `indexable`, `enquiry_enabled`, `custom_domain` (409 if taken) |
| `GET .../portfolio/slug-check?slug=` | same | `{available, problem}` |
| `POST .../portfolio/publish`, `.../unpublish` | same | publish needs `{confirm: true, version}` (409 if the wording changed), a headline and no missing photo |
| `GET .../portfolio/photo/{asset_id}?size=thumb\|preview` | same | editor preview of a showable photo |
| `GET /api/portfolio/{slug}` | public | published content with photos filtered by eligibility; `X-Robots-Tag: noindex, nofollow` unless indexable; 404 for unknown, draft and switched-off alike |
| `GET /api/portfolio/{slug}/photo/{asset_id}?size=thumb\|preview` | public | only ids named in the published content and still showable; never an original |
| `GET /api/portfolio/{slug}/logo`, `GET /api/portfolio/sitemap.xml` | public | the sitemap lists indexable live pages only |
| `POST /api/portfolio/{slug}/enquiry` | public, rate-limited | same body, consent, notice version and honeypot as `/api/enquire/{token}`; creates a CRM lead with source `portfolio` |

Rate-limit keys `portfolio.view` 240/min, `.file` 900/min, `.sitemap` 30/min, `.enquiry` 5/h per IP, `.enquiry_page` 60/h per portfolio, `.enquiry_address` 3/day per e-mail address, `.edit` 120/min. Audit actions `portfolio.draft_saved`, `portfolio.settings_changed`, `portfolio.published`, `portfolio.unpublished` (ids and counts only).
## Phase 22 - billing, platform administration, account mail, approval queue (migration 0022)

Full billing contract: `docs/architecture/BILLING_CONTRACT.md`. Summary of what is new:

* **Workspace billing** `/api/workspaces/{org}/billing`: `GET ""`, `GET|PUT /profile`, `POST /checkout` (201; `{invoice, checkout: {kind: none|simulated|live, order_ref, key_id?}}`), `POST /simulate/{invoice}` (fake gateway only), `POST /cancel`, `POST /resume`, `POST /passes/{id}/activate`, `GET /invoices` (light rows with `description`, no `lines`), `GET /invoices/{id}`. Permissions `billing.view` / `billing.manage`.
* **Webhook** `POST /api/billing/webhook/{provider}` (public, signature first, idempotent on `(provider, event_id)`, always a small JSON answer).
* **Limit errors**: `402 {"detail": {"code": "plan_limit", "message", "what": "frames|events|seats", "limit", "used"}}`; `423 {"detail": {"code": "workspace_suspended", ...}}`; checkout without a gateway `503 payments_not_configured`.
* **Platform administration** `/api/admin/*` (404 unless the caller has the platform flag; every mutation needs `reason`): `overview`, `workspaces` (list, detail), `workspaces/{org}/plan|limits|extend|passes|suspend|unsuspend|record-payment`, `invoices` (list), `invoices/{id}/mark-paid|credit-note`, `plans` (list, `PUT /plans/{key}`), `settings` (get, put), `webhooks`.
* **Account mail** `/api/auth`: `POST /verify-email/send`, `POST /verify-email`, `POST /forgot-password` (always the same answer), `POST /reset-password` (204). `GET /api/auth/me` now carries `email_verified` and `is_platform_admin`. Registration sends a confirmation mail.
* **Approval queue** `/api/events/{id}`: `GET /review`, `POST /review/approve`, `POST /review/reject`; `PATCH /api/events/{id}` accepts `review_new_uploads`; event items carry `review_new_uploads` and `pending_review`.
* **Poster design** `GET|PUT /api/events/{id}/poster-design` (strict model, fonts from the bundled list, background must be one of the event's own ready photos; the link's secret is never part of it).
* **AI Delivery summary** gains `updating` (photos waiting for an automatic re-scan).
* Restoring a *rejected* photo from Trash returns it to the approval queue (hidden), never live.

## Post-Phase 22 changes (admin directory, storage analytics, offline payments, invoices & pagination; migrations `0023`, `0024`)

* **Admin overview & directory** (`/api/admin`):
  * `GET /overview` adds `users_total`, `users_active`, `users_verified`, `users_by_account_type`, `storage_original_bytes`, `storage_total_bytes`, `storage_provider`, `storage_cap_bytes`, `storage_free_bytes`, `storage_used_pct`, `workers_online`.
  * `GET /workspaces` adds `plan`, `suspended`, `sort` filters and storage totals; `GET /workspaces/{org}` adds `storage`, `events_breakdown`, `processing`, `ai_30d`, `invitations_pending`, `members`.
  * `GET /users`, `GET /users/{id}`, `POST /users/{id}/account-type`, `POST /users/{id}/status` (disabling revokes active sessions; self-disable refused with `409`).
  * `GET /operations` (workers, job queue, outbox, storage by backend/kind, desktop devices) and `GET /audit` (paginated `admin.*` events).
  * `GET /storage`, `PUT /storage/caps`, `GET /storage/users` (allotted capacity vs occupied & free space, 30-day/12-month series, per-user disk/cloud usage).
* **Platform-admin-only offline payment collection & invoices**:
  * `POST /api/admin/workspaces/{org}/record-payment` and `POST /api/admin/invoices/{id}/mark-paid` support `kind`: `subscription | addon | pass | manual`, `collect_now` (`true` settles and numbers `EL/INV/...`, `false` creates an `open` order), and structured `channel` (`bank | upi | cash | cheque | card | other`) + verification fields (`reference`, `received_on`, `payer_name`, `payer_contact`, `upi_id`, `upi_app`, `bank_name`, `transfer_mode`, `account_last4`, `cheque_number`, `cheque_date`, `branch`, `card_network`, `card_last4`, `custom_method`, `notes`).
  * `POST /api/admin/invoices/{id}/void` cancels an `open` order with mandatory `reason`.
  * `GET /api/admin/invoices/{id}` returns full invoice + collection record for `/admin/invoices/:invoiceId`.
  * `GET /api/admin/invoices` supports `org_id`, `q`, `state` (`open|paid|credited|void`), `channel`, `kind`, returning `summary` KPIs alongside `{total, items}`.
  * Customer-facing `GET /api/workspaces/{org}/billing/invoices/{id}` exposes `payment_channel`, `payment_ref`, and safe `payment_details` while stripping admin-only keys (`notes`, `payer_contact`, `account_last4`, `branch`).
* **Pagination**: `GET /api/admin/webhooks` (with `q`, `provider`, `state`) and `GET /api/workspaces/{org}/billing/invoices` accept `paginated=true&offset=&limit=` returning `{total, items}` while preserving list responses when `paginated` is omitted.

## Phase 22.2 - accounts and privacy (migration `0025`)

**The person's account** (`/api/auth`):

* `POST /login` accepts `code`; with one-time codes on, a missing or wrong code is `401` with `code` `totp_required` or `totp_invalid` (only after the password matched).
* `GET /security` (pending address, deletion date, one-time-code state).
* `POST /email` `{email, current_password}` (`202`; `503 mail_not_configured` without a mail server), `DELETE /email/pending`, and `POST /email/{confirm,cancel,undo}` `{token}` (no sign-in; the token comes from the mail). Confirming signs every session out; undo (14 days) also retires the password.
* `POST /delete-account` `{current_password}` (`409 owns_workspaces` with the list, `409 last_admin`), `POST /delete-account/cancel`. Carried out after 14 days by the worker: memberships, sessions and linked computers are removed and the row is anonymised.
* `POST /totp/{setup,enable,disable}`; enabling returns ten one-use recovery codes once.
* `POST /reauth` `{password, code?}`.
* `GET /me` adds `deletion_due_at`, `totp_enabled` and, per membership, `deletion_due_at`.

**Workspace** (`/api/workspaces/{org}`, owners only): `POST /delete` `{current_password, confirm_name}`, `POST /delete/cancel`, `POST /transfer-ownership` `{current_password, user_id}`; `GET|PUT /retention` (`archive_events_days`, `delete_rsvp_days`, `delete_enquiry_days`, `erase_contact_days`; `null` = keep). While a deletion is waiting, guest links, invitation, enquiry, document and portfolio pages are closed, and new uploads and events are refused (`workspace_closing`).

**Privacy requests:** guest `GET|POST /api/guest/privacy` (`kind`: `remove_face | delete_data | copy | other`); public `POST /api/privacy/confirm` `{token}`; studio `GET /api/events/{id}/privacy-requests?state=open|resolved` and `POST /api/events/{id}/privacy-requests/{rid}/resolve` `{action: done|declined, note?, remove_faces?}`.

**Platform administration:** every non-`GET` under `/api/admin` needs a password typed in the last 15 minutes (`403 reauth_required`). Outside `dev`/`test`, the administrator also needs one-time codes (`403 totp_setup_required`). Changing an account's type or status now mails the person. `python -m app.cli admin totp-reset --email ...` recovers a lost phone.

## Phase 22.3 - messaging (migration `0026`)

Channels: `email`, `sms`, `whatsapp`, `push`. A channel that is not set up is refused or reported as unavailable; nothing is queued for it.

**The person** (`/api/account`): `GET /messaging` (channel availability, `push_key`, browser count, confirmed phone, choices); `POST /phone` `{phone}` -> `{phone, challenge_token, channel, test_code}` (`test_code` only in dev/test when no channel can carry it); `POST /phone/confirm` `{phone, code, challenge_token}`; `DELETE /phone`; `PATCH /channels` `{sms?, whatsapp?}` (`409` without a confirmed number); `POST /push` `{endpoint, p256dh, auth}`; `POST /push/stop` `{endpoint}`.

**Workspace** (`/api/workspaces/{org}`, needs `workspace.manage`): `GET /messages?problems=true&offset&limit` -> `{total, items[{id, channel, kind, to, state, delivery, failure_code, created_at}], used{sms, whatsapp}, allowance, channels}`. `to` is masked; message texts are never returned.

**Sending by hand:** `POST /api/proofings/{id}/clients/{cid}/send` `{channel, kind: invite|reminder}` and `POST /api/workspaces/{org}/crm/docs/{id}/send` `{channel}`, both `-> {result, message}`, where `result` is `queued` or a refusal (`suppressed`, `over_allowance`, `too_soon`, ...). `409` when the client has no address for the channel. Proofings take `auto_remind`; clients take `email` and `phone` (`PATCH .../clients/{cid}`).

**Guests:** `POST /api/guest/otp/request` takes an e-mail address or a mobile number and answers with `channel` (`email | sms | whatsapp | screen`); `test_otp` is present only for `screen`. The code is single use with five tries; 3 per address and 10 per network per hour. `POST /api/guest/alerts/push` `{endpoint, p256dh, auth}` and `.../push/stop` `{endpoint}`; the guest session carries `push_key`.

**Public:** `POST /api/messaging/stop` `{token}` (`204`, the token from a client's message); `POST /api/messaging/webhook/brevo` (`404` until `AFM_BREVO_WEBHOOK_TOKEN` is set, `401` for a wrong `Authorization: Bearer`). Hard bounces, blocks, spam reports and unsubscribes add the address to the suppression list.

**Platform:** plans carry `message_allowance` (SMS + WhatsApp a calendar month; `null` = no limit). `python -m app.cli messaging vapid` prints a new push key; `messaging unsuppress --channel --address` lifts a suppression.

`401 otp_required` carries `by_phone`: whether a mobile number can be used on this server.

## Phase 22.4 - payments (migration `0027`)

See `BILLING_CONTRACT.md` sections 4 and 6 for the rules.

* Platform: `POST /api/workspaces/{org}/billing/checkout` (+`autopay`), `.../checkout/confirm`, `.../autopay/on|off|simulate`; `POST /api/admin/invoices/{id}/refund`, `.../credit-note` (+`amount_paise`).
* Studio (`/api/workspaces/{org}/crm`): `GET /gateway` (`finance.view`) -> `{configured, provider, key_id, enabled, usable, webhook_url, events, can_edit, simulation_allowed}`; `PUT /gateway` `{provider, key_id, key_secret?, webhook_secret?, enabled, current_password}` and `POST /gateway/remove` `{current_password}` (owner only); `POST /payments/{id}/refund` `{amount_minor?, reason}` -> `{state, amount_minor}` (`finance.manage`). `DELETE /payments/{id}` answers `409` for method `online`.
* Public: `GET /api/doc/{token}` carries `online_pay` (`{simulated}` or `null`); `POST /api/doc/{token}/pay` -> `{kind, order_ref, key_id?, amount_paise}`; `.../pay/confirm` `{order_ref, payment_ref, signature}` -> `{state}` (`400 bad_signature`); `.../pay/simulate` (dev/test practice service only); `POST /api/billing/studio/{hook_id}` (signed webhook).

## Phase 22.5 - plan features and add-ons (migration `0028`)

* Any gated write answers `402 {detail: {code: "plan_feature", message, what, from_plan}}`; a closed gallery answers guests `410 {code: "gallery_closed"}`.
* `GET /api/auth/me` memberships carry `features` (sorted list). `GET /api/events/{id}` adds `closes_at`, `closed`, `sponsor_strip`. `GET /api/guest/session` adds `platform_badge`.
* Billing overview adds `features`, `feature_labels`, `event_addons {keepsake|sponsor: {label, price_paise}}`; plans add `features`, `cull_allowance`, `message_allowance`, `gallery_days`. `POST .../billing/darkroom {contact_name, email, phone?, message}`.
* Admin: plans accept `features`, `cull_allowance`, `gallery_days`; `GET /api/admin/darkroom`, `POST /api/admin/darkroom/{id}/handled`; platform settings `free_workspace_limit`.
* Desktop: `POST /api/device/cull {photos}` -> `{allowed, used, limit}`.

## Phase 22.7 - backlog sweep (migration `0029`)

All additions are additive; no existing field or status code changed (new fields have defaults).

**Platform.** `POST /api/event-assignments` (bulk: many people, many events, optional `until`); `PATCH` on an assignment accepts `until`; `GET/PATCH /api/workspaces/{id}` carry `guest_hidden` (which studio details guests must not see); `GET /api/workspaces/{id}/name-history`; `GET/DELETE /api/account/push/browsers`. The platform admin is e-mailed when the worker heartbeat stops and again when it returns.

**Proofing.** A client takes `joint_with` (another client of the same proofing; at most 3 share one selection); client rows carry `joint_with` / `joint_with_name`; `GET /api/proofings/{id}/clients/{cid}/rounds` lists earlier rounds; the guest-preview start body accepts `proof_client_id` (read-only view of that client's page).

**Collections and galleries.** `POST /api/guest/exports` accepts `collection_id` with scope `all`.

**Invitations.** `GET|POST /api/events/{id}/invitation/guests`, `POST .../guests/import` (CSV, strict: a bad line is reported and skipped), `PATCH|DELETE .../guests/{gid}`, `POST .../guests/send` (e-mail, SMS or WhatsApp; the guest's own opt-out is honoured), `GET .../invitation/reminders` (the log). The public invitation takes `?g=<personal token>`; its reply carries `companions` (plus-one names) and `can_decline` when full.

**CRM.** Client documents: `GET|PUT /api/workspaces/{org}/crm/docs/{id}/link-settings` (`password`, `remove_password`, `expires_on`), `POST /api/doc/{token}/unlock` -> `{pass}` sent back as header `X-Doc-Pass` on `GET /api/doc/{token}`, `/logo`, `/pdf`, `/decision`, `/pay*`; a locked page answers `401 {code: password_required}` on the page itself and a plain 404 elsewhere. PDFs: `GET .../docs/{id}/pdf` (staff) and `GET /api/doc/{token}/pdf` (client). Expenses: `PUT|GET|DELETE .../expenses/{id}/receipt` (multipart `file`; JPEG, PNG, WebP or PDF; 3 MB; the type is read from the bytes). Accountant exports: `GET .../accounting.csv?what=invoices|payments|expenses&from&to`. Calendar: `GET|PUT .../calendar-feed`, `POST .../calendar-feed/replace`, public `GET /api/studio-feed/{token}.ics` (read-only; `404` when off or replaced).

**Portfolio.** Gallery blocks take `captions` (photo id -> text, 140 characters); content takes `watermark` (stamp the studio name on shown photos; publishing is refused when the name cannot be drawn). `GET /p/{slug}` returns the page's HTML with its own tags and text when `AFM_PORTAL_INDEX_PATH` is set (404 otherwise). An old address answers `301` on `/p/{slug}` and `/api/portfolio/{slug}`.

**Reports.** `GET|PUT /api/events/{id}/report-link/settings` (`password`, `remove_password`, `expires_on`, `schedule` weekly|monthly, `recipients` = team members); `POST /api/report/{token}/unlock` -> pass sent as `X-Report-Pass`. The worker sends the scheduled summaries (only when mail is set up; nothing is marked sent otherwise).

## Phase 23 - production readiness

| Route | Who | Notes |
|---|---|---|
| `GET /internal/domain-ok?domain=<host>&k=<token>` | the web server only (Caddy `ask`); **not** reachable through Caddy | 200 only when `k` equals `AFM_INTERNAL_TOKEN` (constant-time) and the host is a studio's live custom domain whose DNS points here and whose plan includes `own_domain`; otherwise 404. The only gate before Caddy requests a certificate |
| `GET /_own` | public, reached by Caddy rewriting `/` on a studio's own domain | the studio's portfolio at the domain root: title, description, canonical `https://<host>/`, `<meta name="afm-portfolio" content="<slug>">` so the portal shows only that portfolio |
| `GET /api/workspaces/{org}/portfolio` and `PATCH .../settings` | unchanged paths | `custom_domain` is now an object with `state` = `not_set_up`, `plan`, `waiting` or `live`, plus `target` (the host to point a CNAME at) and a note; changing the domain forgets the DNS cache |
| `GET /healthz` | public | unchanged; Caddy also serves it on the platform address only |

HTML pages (`/p/*`, `/_own`) no longer carry the API's `default-src 'none'` policy; Caddy's app policy applies instead (it allows `checkout.razorpay.com` and the storage host from `AFM_CSP_STORAGE`).
New settings: `AFM_CUSTOM_DOMAIN_TARGET`, `AFM_INTERNAL_TOKEN` (32+ characters, required when a target is set), `AFM_BACKUP_STATUS_DIR`, `AFM_BACKUP_OFFSITE_EXPECTED`, `AFM_ALERT_WEBHOOK_URL`. New CLI: `afm ops check`, `afm ops watch [--every N] [--once]`.

