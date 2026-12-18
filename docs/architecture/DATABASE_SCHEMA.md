# Database schema - Phase 6 changes

Migration **`0004` (`backend/alembic/versions/0004_phase_6_storage_uploads_usage_migrations.py`)**,
revision `0004`, down-revision `0003`. **Additive only**: new tables and new nullable/defaulted
columns; no rename, no drop, no data rewrite. The earlier schema (revisions 0001-0003: accounts,
events, albums/folders, media_asset, storage_object, processing_job, access/guest tables, exports,
tombstones) is unchanged except for the columns below.

Verified: `alembic upgrade head` on an empty database; upgrade → `alembic check` (no drift) →
downgrade to `0003` → upgrade again on a database that already held Phase 5 data
(`backend/tests/test_migration_0004.py`, see the test report). Rolling back drops **only** what 0004
added; it therefore also discards any upload sessions, ledger rows and migration records created
since (data created *by* Phase 6 features is not preserved by a rollback of the schema).

**Phase 6.5:** no schema change. The `downgrade()` of `0004` now **refuses** (before changing anything) when trashed photos,
objects on an object-storage provider (their `bucket` would be dropped) or unfinished upload sessions exist, unless
`AFM_ALLOW_LOSSY_DOWNGRADE=1` is set. Representative rehearsal (1,800 photos): upgrade 0.22 s, every original column of every
row unchanged (`docs/phases/PHASE_06_5_DATABASE_MIGRATION_READINESS.md`). The event photo count shown by the API
(`EventOut.asset_count`) now excludes trashed photos; the deletion record keeps counting everything it erased.

## New tables

### `upload_session` - one browser upload of one file, before anything is committed
| Column | Type | Notes |
|---|---|---|
| `id` | uuid PK | |
| `org_id`, `event_id` | uuid | composite FK `(event_id, org_id)` → `event(id, org_id)` ON DELETE CASCADE |
| `created_by` | uuid → `app_user` | SET NULL |
| `album_id`, `folder_id`, `folder_path` | uuid, uuid, text | destination hint; `folder_path` is a normalised display path from a folder import, never a storage path |
| `idempotency_key`, `request_hash` | text | unique per `(event_id, created_by, idempotency_key)`; same key + other payload is rejected |
| `display_filename` | text | display only; never used in a key or a shell |
| `declared_size`, `declared_content_type`, `declared_sha256` | bigint, text, text | what the client announced; the SHA-256 is a corruption hint, never trusted |
| `mode` | text | `single` \| `multipart` |
| `provider`, `bucket`, `staging_key`, `upload_id` | text | where the staged bytes live (server-chosen; unique `staging_key`) |
| `part_size`, `part_count` | int | multipart only |
| `state` | text | `created`, `uploading`, `finalizing`, `verified`, `rejected`, `canceled`, `expired` |
| `reserved_bytes` | bigint | quota held while the session is active |
| `failure_code`, `asset_id`, `duplicate_of` | text, uuid, uuid | outcome (`asset_id` → `media_asset` SET NULL) |
| `expires_at`, `created_at`, `updated_at`, `finalized_at` | timestamptz | |

Constraints: `state_valid`, `mode_valid`, `declared_size > 0`, `reserved_bytes >= 0`,
`multipart_has_parts`, and **`settled_holds_no_reservation`** (`state IN ('created','uploading','finalizing') OR reserved_bytes = 0`).
Indexes: `(state, expires_at)`, `(event_id, created_at)`, `(org_id, state)`.

### `usage_ledger` - append-only audit of quota movements
`id` (identity), `org_id` → `organization` CASCADE, `event_id`, `session_id` → `upload_session` SET NULL,
`entry` (`reserve` \| `commit` \| `release`), `bytes >= 0`, `reason`, `created_at`.
Unique `(session_id, entry)`: reserve, commit and release each happen **once** per session, even on a
retry or a lost response. Index `(org_id, created_at)`. The live numbers are computed from real rows;
the ledger lets `afm usage reconcile` prove they agree.

### `storage_migration` / `storage_migration_item` - provider migration plan and checkpoints
`storage_migration`: `org_id`, optional `event_id`, `source_backend`, `dest_backend`
(`source_backend <> dest_backend`), `state` (`planned, running, verified, cutover, rolled_back, failed`),
`object_count`, `byte_count`.
`storage_migration_item`: `migration_id` CASCADE, `storage_object_id` SET NULL, `src_backend/src_key/src_bucket`,
`dst_key`, `expected_sha256`, `expected_bytes`, `state` (`pending, copied, verified, switched, rolled_back, failed, skipped`),
`attempts`, `error`. Unique `(migration_id, storage_object_id)`; index `(migration_id, state)`.

## New columns on existing tables
| Table | Columns | Purpose |
|---|---|---|
| `media_asset` | `deleted_at`, `deleted_by` (→ `app_user` SET NULL), `hidden_by_trash` (default false) | soft delete / trash; `hidden_by_trash` remembers a photo that was already hidden before it was trashed |
| `media_asset` | `camera_make`, `camera_model`, `exif_orientation` (1-8), `image_format`, `failure_code` | allow-listed metadata; safe failure code shown to the photographer |
| `storage_object` | `bucket`, `version_id`, `etag`, `checksum_source`, `recipe` | per-object routing (`backend` already existed), provenance of the digest, derivative recipe identity |
| `processing_job` | `lease_token`, `failure_code`, `started_at`, `finished_at` | lease **fencing**, safe error code, duration statistics |
| `organization` | `storage_quota_bytes` (NULL = no quota; `>= 0`) | per-workspace quota |
| `export_job` | `storage_backend` | which provider holds a ZIP |

New partial index `ix_media_asset_event_id_deleted_at` (only trashed rows). New CHECKs:
`ck_organization_storage_quota_non_negative`, `ck_media_asset_exif_orientation_valid`.

## Defaults that keep old behaviour
`storage_object.backend` stays `local` for every existing file, `bucket` is `NULL`, every existing photo is
"not trashed", no workspace has a quota, and no job holds a lease token. The legacy key layout
(`<org>/<event>/<asset>/<kind>.<ext>`) stays readable forever; new objects use `v1/...` keys
(see STORAGE_ARCHITECTURE.md).

## Privacy of what is stored
No GPS, serial numbers, comments or owner identifiers are extracted or stored. Capture time is stored as a
local timestamp **without** a time zone (`captured_at`, pre-existing column) and is `NULL` when EXIF has none.
The upload timestamp (`created_at`) is separate.

## Phase 7 changes (migration `0005`, additive; applied to `afm` on 2026-12-15)

| Table | Columns | Purpose |
|---|---|---|
| `rate_limit_counter` | `bucket` (text, HMAC of identity+limiter), `window_idx` (bigint) - composite PK, `hits` int, `expires_at` timestamptz (indexed) | sliding-window counters shared by all API processes; swept by the worker; holds **no** IP/e-mail |
| `register_applied` | `record_id` (text PK), `applied_at` | which deletion-register records this database has reconciled; a restored older database lacks the newer ids, which is what closes the guest gate |

`media_asset.status = 'quarantined'` already existed (Phase 6); Phase 7 uses it with `failure_code='malware_detected'`. Downgrade drops both new tables (nothing else depends on them). Tested on disposable databases only.

## Phase 8 changes (migration `0006`, additive; applied to `afm` on 2026-12-15)

| Table / column | Purpose |
|---|---|
| `organization` + `business_type`, `description`, `contact_email`, `contact_phone`, `website`, `location`, `brand_color` (nullable text), `social_links`, `settings`, `interests`, `preferred_modules` (JSONB), `onboarding_status` (`pending`/`completed`/`skipped`, **default `completed`** so existing workspaces are never pushed through set-up; new workspaces are created `pending`), `logo_data` (bytea, PNG <= 512 px, re-encoded), `logo_content_type`, `logo_sha256`, `logo_updated_at` | studio profile and brand. The logo lives in the database, not in object storage |
| `app_user` + `account_type` (`photographer`/`studio`/`organizer`, nullable), `preferences` (JSONB: notification categories, time zone) | registration choice and per-user preferences |
| `user_session` + `label` (e.g. "Chrome on Windows"; no IP address) | the active-sessions list |
| `workspace_invitation` (`id`, `org_id`, `email`, `role`, `token_hash` (SHA-256, unique), `invited_by`, `created_at`, `expires_at`, `accepted_at`, `accepted_by`, `revoked_at`) + partial unique index on `(org_id, email)` where pending | invitations. The token itself is never stored |
| `notification` (`id`, `user_id`, `org_id`, `kind`, `title`, `body`, `link`, `read_at`, `created_at`) | in-app notifications per user and workspace |
| `ck_membership_role_valid` widened | roles are now `owner`, `admin`, `photographer`, `collaborator`, `organizer` |

Downgrade drops the new tables and columns, but **refuses** while any member holds a role that the old constraint does not know (`admin`, `collaborator`, `organizer`).
Tested on a disposable database (`tests/test_migration_0004.py::test_0006_*`).

## Phase 9 changes (migration `0007`, additive; applied to `afm` on 2026-12-15 after a verified backup)

| Table / column | Purpose |
|---|---|
| `event` + `event_type`, `location`, `description`, `client_name`, `client_email`, `client_phone`, `internal_notes` (nullable text), `end_date` (date), `cover_asset_id` (FK `fk_event_cover_asset` to `media_asset`, ON DELETE SET NULL) | event details and cover. All null for existing events. **No lifecycle column**: "published" is derived from a live guest link |
| `event_assignment` (`id`, `org_id`, `event_id`, `user_id`, `assigned_by`, `created_at`; composite FK `(event_id, org_id)` to `event` ON DELETE CASCADE; unique `(event_id, user_id)`; index on `user_id`) | which members are assigned to which event. Collaborators/organisers reach only assigned events; checked on every request |
| `ai_usage` (`id` identity, `org_id`, `user_id`, `tool`, `model`, `status`, `prompt_tokens`, `completion_tokens`, `created_at`; indexes on `created_at` and `(org_id, created_at)`) | request ledger of the optional AI tools for budgets. Holds counts and token totals only, never prompts or answers |

Downgrade drops the three additions (Phase 9 data is lost; photos, albums and links are untouched). Tested: `tests/test_migration_0004.py::test_0007_*`.

## Phase 10 changes (migration `0008`, additive; applied to `afm` on 2026-12-15 after a verified backup)

| Table / column | Purpose |
|---|---|
| `media_asset` + `favorite` (bool, default false), `tags` (text[], default `{}`) and GIN index `ix_media_asset_tags` | favourites and tags (tags are lower-cased, <= 30 characters, <= 20 per photo, validated in the API) |
| `album` + `cover_asset_id`, `folder` + `cover_asset_id` (nullable, FK to `media_asset`, ON DELETE SET NULL) | custom covers; null = automatic cover (the first ready photo of the collection) |
| `worker_heartbeat` (`worker_id` pk, `started_at`, `seen_at`) | the worker writes a row every 10 s (rows older than a day are pruned); the Processing page and API report "worker running" when the newest `seen_at` is under 45 s old |

No existing row changes: every photo keeps its album, folder, status and key. Downgrade drops the three additions (favourites, tags, custom covers and heartbeats are lost; photos, albums and folders are untouched). Tested: `tests/test_migration_0004.py::test_0008_*` (with data, plus the models-vs-migrations drift check).
Album and folder names are unique per event (albums) and per parent folder (folders), case-insensitively, enforced in the API under an advisory lock (not a database index; backlog P10-3).

## Phase 11 changes (migration `0009`, additive; applied to `afm` on 2026-12-15 after a verified backup)

* New table `event_highlight` (id, org_id, event_id, asset_id, position, created_by, created_at): the photographer's chosen, ordered highlights. Composite foreign keys to `event(id, org_id)` and `media_asset(id, event_id)` (cascade), unique `(event_id, asset_id)`, index on `(event_id, position)`. Whether a highlight is shown to a guest is decided at read time by the normal guest visibility rule; the row is never changed by hiding or trashing the photo.
* `access_grant.preview` (boolean, default false) and `access_grant.preview_of_kind`: a photographer's temporary preview session. Preview grants have a random discarded token hash, expire in two hours, and are excluded from the link list, the "published" state and guest activity.
* `export_job` scope check now allows `selected` (a guest's chosen photos).
* Downgrade deletes `selected` export rows, restores the check and drops the columns and table. Tested in `tests/test_migration_0004.py::test_0009_*`.


## Phase 14 changes (migration `0010`, additive; applied to `afm` on 2026-12-15 after a verified backup)

Three new tables, nothing existing is changed. Downgrade drops them (queued e-mail, removal requests and alert sign-ups are lost; photos, events and grants are untouched). Tested in `tests/test_migration_0010.py` (up, down, up again, data survival, models == migrations, constraints) on a disposable database.

| Table | Purpose and key points |
|---|---|
| `outbound_message` | The e-mail outbox. Requests only **enqueue**; the worker sends. `kind`, `to_email`, `subject`, `body` and `unsubscribe_url` (both **wiped when the row is `sent` or `failed`**, because invitation and guest links live only in the body), `state` `queued/sending/sent/failed`, `attempts`, `next_attempt_at`, `leased_at` (a stuck `sending` row is reclaimed after 10 minutes), `failure_code` (a short code, never the provider's text), `dedupe_key` (partial unique index while queued or sending), `created_at/sent_at/finished_at`. FK to `organization` and `event` (cascade). Finished rows are deleted 14 days later, queued rows older than 3 days are expired. |
| `photo_removal_request` | A guest asking the studio to remove one photo. `asset_id`, `guest_session_id` (SET NULL when the session is purged), optional `reason` (<= 300 characters, check constraint), `state` `open/hidden/trashed/dismissed`, `resolved_at`, `resolved_by`. Partial unique index `(asset_id, guest_session_id) WHERE state = 'open'`: one open request per guest per photo. **No name, e-mail or any contact detail is collected.** Resolved rows are deleted after 30 days; all rows go with the photo or the event (cascade). |
| `guest_subscription` | A guest's optional "tell me when more photos are added" for **one event**. `grant_id` (cascade), `email`, `state` `pending/active`, `confirmed_at`, count watermark (`notified_count`, `seen_count`, `seen_at`), `last_notified_at`, `alerts_sent`. Unique `(event_id, lower(email))`. Deleted on unsubscribe, link revoke or replace, link expiry, event archive, event delete; pending sign-ups after 48 hours; no more than 10 alerts per subscription. The address is never used for another event and there is no face data in this table. |

Mail links are **not stored**: confirm / unsubscribe / return tokens are derived on demand (`HMAC-SHA256(secret_key, purpose:id)`), so rotating `AFM_SECRET_KEY` invalidates every link already mailed (backlog P14-6).

## Phase 15 changes (migration `0011`, additive; applied to `afm` on 2026-12-16 after a verified backup)

Three new tables and three new columns; nothing is renamed or removed and every existing row keeps its meaning (`event.kind` defaults to `event`, the new grant columns to empty). Tested in `tests/test_migration_0011.py` (up, down, up again, data survival, models == migrations, constraints) on a disposable database; the backup of `afm` was restored into a scratch database first and the table row counts matched before the migration was applied.

| Change | Purpose and key points |
|---|---|
| `gallery_design` (new, one row per event) | `draft`, `published` and `previous` as `jsonb` (each validated by the strict design model before it is stored), `version`, `draft_updated_at/by`, `published_at/by`. Composite foreign key to `event(id, org_id)` (cascade); the user columns are `SET NULL`. Created lazily: an event without a row looks exactly as before (Classic). |
| `collection` (new) | `title`, `description`, `kind` (`manual` or `tag`), `tag` (<= 30 characters), `private`, `position`, `cover_asset_id` (`SET NULL`), `created_by`. Checks `ck_collection_kind_valid`, `ck_collection_tag_matches_kind` (a tag exactly when the kind is `tag`), `ck_collection_title_not_blank`, `ck_collection_tag_length`; unique `(id, event_id)`; index `ix_collection_event_id_position`. |
| `collection_item` (new) | `collection_id`, `asset_id`, `event_id`, `created_at`. Composite foreign keys to `collection(id, event_id)` and `media_asset(id, event_id)`, both cascade, so a photo and a collection can only be joined inside one event; index `ix_collection_item_asset_id`. |
| `event.kind` | text, default `'event'`, check `ck_event_kind_valid` (`event` or `gallery`). |
| `access_grant.collection_id` | optional, composite foreign key to `collection(id, event_id)` (cascade, like albums). Check `ck_access_grant_one_scope`: a link is for an album **or** a collection, never both. |
| `access_grant.preview_draft` | boolean, default false: a photographer's preview that shows the unpublished design. |

Downgrade drops the three tables and the three columns with their constraints (collections, draft and published designs, gallery kinds and collection-only links are lost; photos, events and event-wide links are untouched; a standalone gallery becomes an ordinary event).

## Phase 16 changes (migration `0012`, additive; applied to `afm` on 2026-12-16 after a verified backup)

Four new tables; nothing existing is renamed, removed or changed (`access_grant` is untouched: a client link is an ordinary link). Tested in `tests/test_migration_0012.py` (up from 0011 with data, down, up again, models == migrations, constraints) on a disposable database; the backup of `afm` was restored into a scratch database first and the migration proven there before it was applied.

| Table | Purpose and key points |
|---|---|
| `proofing` (new) | event-scoped: `title`, `instructions` (<= 1000), scope = whole event, one `album_id` or one `collection_id` (composite foreign keys, **no cascade**: an album or collection a proofing uses cannot be deleted, the delete endpoints answer 409 first; `ck_proofing_one_scope`), `min_select`, `max_select` (`>= 1`, `min <= max`), `deadline_at`, `can_download`, `download_quality`, `link_expires_at`, `created_by`. Unique `(id, event_id)`; index on `event_id`. At most 20 per event (application rule). |
| `proof_client` (new) | one invited client; **identity survives link replacement**: `name`, `email` (the studio's own note, nothing is ever sent to it), `grant_id` (foreign key to `access_grant`, `SET NULL`, unique), `state` (`open`, `submitted`, `approved`), `round` (>= 1), `opened_at`, `last_activity_at`, `submitted_at`, `approved_at`, `reopened_at`, `reopen_note`, `client_note`. Composite foreign key to `proofing(id, event_id)` (cascade). At most 20 per proofing (application rule). |
| `proof_selection` (new) | what one client decided about one photo. **Primary key `(client_id, asset_id)` where `asset_id` is the canonical photo id, never the file name.** Composite foreign keys to `proof_client` and to `media_asset(id, event_id)` (both cascade, so a photo of another event cannot be marked). `choice` (`selected`, `maybe`, `rejected` or none), `favorite`, `note` (1 to 500 characters), `updated_at`; check `carries_something` (a row has a choice, a favourite or a note, otherwise it is deleted). At most 5,000 marked photos per client (application rule). Indexes `(client_id, choice)` and `asset_id`. |
| `proof_submission` (new) | the frozen record of one submit: `round`, `submitted_at`, `selected_count`, `snapshot` (`jsonb`, `[{asset_id, filename, note}]` as they were then), `client_note`, `resolution` (`approved` or `reopened`), `resolved_at/by`. Unique `(client_id, round)`. The review page compares the snapshot with the live photo to show "file name changed since submission" and "no longer available". |

What is deliberately **not** stored: no e-mail is ever sent to `proof_client.email`, no selfie or face data is involved, and the export files are built when downloaded and never stored.

Downgrade drops the four tables (proofings, clients, selections and submissions are lost; photos, events and links are untouched, a client link simply becomes an ordinary link).

## Phase 17 changes (migration `0013`, additive; applied to `afm` on 2026-12-16 after a verified backup)

Two new tables; nothing existing is renamed, removed or changed. Tested in `tests/test_migration_0013.py` (up from 0012, down, up again, models == migrations) on a disposable database; the backup of `afm` (`afm_20261216-051819_rev0012_pre0013.dump`) was restored into a scratch database first and the migration proven there (43 to 45 tables, no existing row count changed) before it was applied (43 to 45 tables, no row count changed).

| Table | Purpose and key points |
|---|---|
| `invitation` (new) | one per event, primary key `event_id`, composite foreign key to `event(id, org_id)` with cascade. `draft` and `published` (`jsonb`, the validated `InvitationContent`), `live`, `version`, `link_version` (>= 1; **the link is derived from it and the event id, never stored**), `password_hash`, the **live RSVP rules** `rsvp_enabled`, `rsvp_deadline_at`, `max_guests_per_reply` (1 to 10), `capacity_total` (null or 1 to 5000), `remind_days_before` (null or 0 to 14), `last_manual_reminder_at`, draft / publish audit columns. Check `live_needs_published` (`NOT live OR published IS NOT NULL`). |
| `rsvp_response` (new) | one reply: `id`, `org_id`, `event_id` (foreign key to the event and to `invitation`, cascade), `name` (1 to 100), `attending` (`yes`, `maybe`, `no`), `guests` (yes / maybe 1 to 10, no 0), `note` (<= 300), `email` (null unless the guest opted in), `email_state` (`none`, `pending`, `active`; check `email_matches_state`: an address exists exactly when the state is not `none`), `created_at`, `updated_at`, `email_requested_at`, `confirmed_at`, `reminded_at`. Index `(event_id, created_at)`. At most 2,000 replies per invitation (checked in code under a row lock on the invitation). |

What is deliberately **not** stored: the invitation link or any token (derived on demand), the password in the clear, any selfie or face data; the CSV is built when downloaded and never stored; a guest's e-mail address is removed on unsubscribe, withdraw, 48 hours if unconfirmed, 14 days after the event and on archive. The e-mail body of a queued message is wiped once sent (Phase 14 behaviour).

Downgrade drops the two tables (invitations and replies are lost; events, photos and links are untouched).

## Phase 18 changes (migration `0014`, additive; applied to `afm` on 2026-12-16 after a verified backup)

Six new tables and two nullable columns plus one check on `event`; nothing existing is renamed, removed or changed. Tested in `tests/test_migration_0014.py` (up from 0013 with data, the e-mail back-fill, every constraint, down, up again, models == migrations) on a disposable database.

| Table / column | Purpose and key points |
|---|---|
| `event_metric_day` (new) | durable daily counters: primary key `(event_id, day, metric)`, `value` >= 0, cascade with the event. **Only e-mail outcomes today** (`mail.sent.<family>`, `mail.failed.<family>`, `mail.expired.<family>`, day = UTC): the outbox deletes finished rows after 14 days, so delivery numbers are added here as each message finishes. The migration back-fills it from finished `outbound_message` rows that still exist. A counter is a whole number for an event and a day, never a person or an address. |
| `event_report_link` (new) | one per event: `enabled`, `link_version` (>= 1). The report link itself is **derived** from the version and never stored; replacing it bumps the version. |
| `event_sponsor` (new) | `name` (1 to 80), `url` (https only, check), `logo_data` (PNG <= 256 px, re-encoded), `logo_content_type`, `logo_sha256`, `sort_order`, `show_in_gallery`, `use_in_overlay`; unique `(id, event_id)` so other tables can refer to it per event; cascade with the event. At most 6 per event is enforced by the API under the event row lock. |
| `event_overlay` (new) | one per event: `text_position`, `text_opacity` 10 to 100 (default 59, today's look), `logo_source` (none / workspace / sponsor), `sponsor_id` (composite foreign key to `event_sponsor(id, event_id)`, `SET NULL (sponsor_id)` when the sponsor goes), `logo_position`, `logo_opacity`, `logo_scale` 8 to 40. Checks keep every choice inside its list. |
| `lead_capture` (new) | one per event: `enabled`, `headline` (1 to 80), `purpose` (<= 200), `recipient_label` (<= 80), `share_with_sponsor_id` (same composite key, `SET NULL`), `ask_name`, `ask_company`, `notice_version` (>= 1), `updated_by`. |
| `lead` (new) | `name` (1 to 100 or null), `email`, `company` (1 to 100 or null), `state` (`pending`, `confirmed`, `unverified`), `notice_version` and `notice_text` (**the words the guest ticked, stored with the answer**), `created_at`, `confirmed_at`. Unique `(event_id, lower(email))`; cascade with the event. **No guest-session id, no asset id, no link to a search or a face**: a test fails if a column name mentions one. |
| `event.guest_paused_at`, `event.guest_pause_note` (new columns) | the "pause guest access" switch; the note is <= 200 characters (check `ck_event_pause_note_length`). |

What is deliberately **not** stored: visitor ids, network addresses, user agents, fingerprints, per-person analytics, the report link, and any face or selfie data. The CSV files are built when downloaded and never stored. Unconfirmed leads are deleted after 48 hours and every lead 90 days after the event (`leads.sweep`).

Downgrade drops the six tables and the two columns (sponsors, overlay settings, leads and the daily counters are lost; events, photos and links are untouched, and every overlay falls back to the plain text watermark).

## Post-Phase 18 additive changes (migrations `0015`–`0018`, applied locally to `afm`)

All four revisions are additive and reversible; `alembic current` is `0018 (head)`:

| Revision | Table / columns | Purpose |
|---|---|---|
| `0015` | `access_grant.require_otp` (bool, default `false`); `guest_session` + `contact_channel`, `contact_value`, `otp_verified_at` (nullable text / timestamptz) | Optional guest e-mail code on share links (test mode: nothing is sent yet). `contact_value` is not written: the address is not kept |
| `0016` | `access_grant` + `revoked_by` (FK `app_user.id`, `SET NULL`), `revoke_reason` (text), `replaced_by_id` (FK `access_grant.id`, `SET NULL`) | Revocation and replacement attribution on share links |
| `0017` | `album.cover_x`, `album.cover_y` (`SmallInteger`, default `50`, checks `ck_album_cover_x_range` / `ck_album_cover_y_range` `0..100`) | Focal-point coordinates for custom album cover framing |
| `0018` | `membership.permissions`, `workspace_invitation.permissions` (JSONB arrays, default `'[]'::jsonb`) | Per-member granular capability grants (and pre-assigned invitation permissions) for Owner-first permission control |

## Phase 19 changes (migration `0019`, additive; applied to `afm` on 2026-12-17 after a verified backup restored into a scratch database first)

Fourteen new tables, all carrying `org_id` (cascade) with composite foreign keys `(x_id, org_id)` where they point at another workspace-owned row, so a row can never reference another workspace:

* `crm_settings` (one row per workspace): currency (allow-list with minor-unit exponent), default tax, payment terms, quotation validity, number prefixes and counters (counters only move forward), payment instructions, invoice terms, enquiry form switch, notice text, **link version and notice version** (the link itself is derived, never stored).
* `contact` (kind person, company, vendor, freelancer; optional `company_id`; archive and `erased_at`), `crm_lead` (named so it never collides with the Phase 18 guest `lead`; source, stage, follow-up date, lost reason, notice version), `crm_note` (note, call, meeting or follow-up with `due_at`, `done_at`, `notified_at`).
* `job` (state booked, completed or cancelled; shoot and delivery dates; venue; **`event_id` nullable and unique**, so one event belongs to one job), `job_assignment` (a team member or a freelancer contact, role label, fee), `appointment` (start and end with an IANA zone), `equipment` and `equipment_booking` (overlap refused under a lock on the equipment row).
* `crm_package`, `crm_template` (kind contract, quote terms, invoice terms, enquiry reply).
* `crm_doc`: **one table for quotation, contract and invoice** (`kind`, `number`, `state` draft, issued or void, lines as JSON, server-computed `subtotal_minor`, `tax_minor`, `total_minor`, the frozen body, `client_snapshot`, `text_sha256`, `link_version`, sent, viewed and decision fields). Invoice paid, part paid and overdue are **derived** from `payment` and the due date, never stored. `payment` (signed amount: a refund is negative, method, date, reference) and `expense` (category, amount, date, optional job, billable flag).

Privacy notes for the schema: no table here references `guest_session`, `face`, `embedding`, `search` or `media_asset` data (a test greps the CRM code for them); the only bridge from the guest side is a copied name, e-mail and company on a confirmed Phase 18 lead. Issued documents and payments survive an erase of the contact (their `client_snapshot` is kept as issued).


## Phase 20 - linked computers (migration 0020, additive)

* `desktop_pairing` (`id`, `org_id`, `user_id`, `code_hash` unique, `expires_at`, `used_at`, `created_at`): a one-time linking code, stored only as a hash; single use through one atomic `UPDATE ... RETURNING`; composite FK `(org_id, user_id)` -> `membership` `ON DELETE CASCADE`; index on `expires_at`. The worker deletes rows expired for over an hour.
* `desktop_device` (`id`, `org_id`, `user_id`, `label` 1-60 characters, `token_hash` unique, `client_version`, `created_at`, `last_seen_at`, `expires_at`, `revoked_at`): a linked computer, stored only as the SHA-256 of its key; same composite FK (removing a member removes their computers); index `(org_id, user_id)`. Sliding 90-day expiry, capped at 365 days from linking; expired or revoked rows are deleted after 30 days.

Privacy: neither table holds a photo, face, embedding or search reference. The desktop app's own local database (`state.db` on the photographer's computer) is described in `DESKTOP_UPLOADER_CONTRACT.md`.

## Phase 21 - portfolio (migration 0021, additive; applied to `afm` on 2026-12-17 after a verified backup restored into a scratch database first)

* `portfolio` (`org_id` primary key -> `organization` cascade; `slug` unique, 3-40 characters `[a-z0-9-]`; `draft` and `published` JSONB; `live`; `version`; `indexable` default false; `enquiry_enabled` default true; `custom_domain` unique and lower-case, nullable; `authorization_version`, `authorized_at`, `authorized_by` -> `app_user` set null, `authorized_photo_count`; `draft_updated_at/by`, `published_at/by`; `created_at`). Checks: slug shape, `NOT live OR published IS NOT NULL`, lower-case domain. The content holds asset ids only: no photo is copied, and the published snapshot also holds the studio details the studio ticked (copied at publish).
* `crm_lead.source` check gains `portfolio` (downgrade first rewrites those rows to `other`, keeping `source_detail`).

Privacy: no face, embedding, selfie or visitor identifier is stored; enquiries are ordinary CRM leads under the CRM's retention and erase rules.
## Phase 22 - billing, platform administration, approval queue (migration 0022, additive; applied to `afm` on 2026-12-17 after a verified backup `backups/afm_20261217_1618_rev0021_pre0022.dump`, restored into a scratch database first; upgrade, downgrade and upgrade proved there)

* `plan` (catalogue, key primary; `kind` free|paid|custom|legacy; `frame_limit`, `live_event_limit`, `seat_limit` nullable = unlimited; `prices` JSONB paise per cycle; `sort`; `active`). Seeded with eight rows; the application re-seeds missing rows when it finds the table empty.
* `subscription` (`org_id` primary -> `organization` cascade; `plan_key`, `cycle`, `state` active|past_due|expired|canceled, period start/end, `grace_until`, `cancel_at_period_end`, `complimentary`, `overrides` JSONB, `extra_frames`, `extra_seats`, provider fields). **No row = founding workspace, unlimited.**
* `event_pass` (workspace, SKU kind, frames, `valid_days`, `bought_at`, `activate_by`, `event_id`, `activated_at`, `expires_at`, invoice).
* `billing_profile` (legal name, GSTIN, address, state code, billing e-mail), `platform_setting` (one row: supplier name, GSTIN, address, SAC, footer, grace days, GST percent).
* `billing_invoice` (series INV|CN, number unique per series, state open|paid|void, kind, `lines` JSONB with the price at the time, subtotal, CGST/SGST/IGST/total paise, customer and supplier snapshots, provider ids, `paid_method`, `credit_note_of`, `reason`). Issued rows are never updated except for void/credit linkage.
* `payment_event` (webhook inbox: `provider`, `event_id` unique together, kind, order ref, amount, state). **Ids and amounts only.**
* `app_user.email_verified_at`, `app_user.is_platform_admin` (default false; set only from the server command line), `organization.suspended_at` + `suspended_reason`.
* `media_asset.review_state` (pending|approved|rejected, NULL = never reviewed), `reviewed_by`, `reviewed_at`, `face_index_gate` (fingerprint of the quality gate used when the photo was indexed); `event.review_new_uploads` (default false), `event.poster_design` JSONB.

Privacy: no card data, no face data and no photo content in any billing table; the admin console reads counts, plan state and the owner's e-mail address only.

## Post-Phase 22 changes (migrations `0023` & `0024`, additive; applied to `afm` on 2026-12-17)

* **Migration `0023` (`0023_admin_storage_caps.py`)**: adds `platform_setting.storage_caps` (`JSONB`, default `{}`) for advisory per-provider capacity caps (such as `{"b2": 10737418240}`), used by `/api/admin/overview` and `/api/admin/storage` to compute occupied vs allotted/free space and 75%/90% alerts. Backup before applying: `backups/afm_20261217_2001_rev0022_pre0023.dump`.
* **Migration `0024` (`0024_offline_payment_details.py`)**: adds `payment_channel` (`Text`, check-constrained to `gateway | bank | upi | cash | cheque | card | other`), `payment_details` (`JSONB`, default `{}` storing non-secret Bank/UPI/Cheque/Card/Cash verification metadata), and `collected_by` (`UUID` FK to `app_user.id`) to `billing_invoice`, plus indexes `ix_billing_invoice_state_created_at` and `ix_billing_invoice_payment_channel`. Backup before applying: `backups/afm_20261217_2130_pre0024.dump`.

## Phase 22.2 - accounts and privacy (migration `0025`, additive)

* `app_user`: `pending_email`, `previous_email`, `previous_email_until`, `deletion_requested_at`, `deletion_due_at`, `deleted_at`, `totp_secret_enc` (encrypted with `AFM_ENCRYPTION_KEY`), `totp_enabled_at`, `totp_last_step`, `recovery_codes` (hashes).
* `organization`: `deletion_requested_at`, `deletion_due_at`, `deletion_requested_by` (`app_user`, set null), `deleted_at`. A deleted workspace stays as a blank row, because invoices point at it; every other table with `org_id` is emptied except `audit_event`, `billing_invoice`, `billing_profile`, `deletion_tombstone` and `payment_event`.
* `user_session.reauth_at`; `guest_match.face_id` (which face matched, for "remove my face").
* `privacy_request` (`org_id`, `event_id`, `kind`, `email`, `message`, `faces`, `state`, `confirmed_at`, `resolved_at`, `resolved_by`, `resolution`).
* New deletion-register kinds: `account_deleted`, `workspace_deleted`, `guest_unsubscribed`; `reconcile` applies them to a restored backup.

## Phase 22.3 - messaging (migration `0026`, additive)

* `outbound_message`: `channel` (default `email`), `to_phone`, `purpose`, `params`, `push_subscription_id`, `guest_subscription_id`, `provider_message_id`, `delivery`, `delivery_at`; `to_email` is now nullable and a row must have some destination.
* New `message_suppression` (channel, address), `message_usage` (workspace, month, channel, count), `push_subscription` (a signed-in person's browsers).
* `guest_subscription`: `email` now nullable, plus `push_endpoint`, `push_p256dh`, `push_auth`.
* `app_user.phone`, `phone_verified_at`; `plan.message_allowance` (seeded: pinhole 0, lens 100, prime 300, zoom 500, wide 1000, panorama 2000; others no limit); `proof_client.phone`, `reminded_at`; `proofing.auto_remind`, `deadline_notice_at`.
* Downgrade deletes queued non-e-mail messages and browser-only guest alert sign-ups.

## Phase 22.4 - payments (migration `0027`, additive)

* New `gateway_subscription` (a mandate), `gateway_plan` (the gateway's plan per price), `gateway_refund` (platform and studio refunds), `studio_gateway` (one per workspace; secrets encrypted), `studio_order` (a client's order).
* `subscription.dunning_step`; `payment.gateway_ref` (unique per workspace) and payment method `online`.
* A workspace deletion keeps `gateway_refund` and `gateway_subscription` (money records) and removes the studio's keys and orders.
* Downgrade turns `online` payments into `other`.

## Phase 22.5 - plan features and add-ons (migration `0028`, additive)

* `plan.features` (JSONB, `NULL` = everything), `plan.cull_allowance`, `plan.gallery_days`; seeded plans get their feature lists and 60-day window (Pinhole).
* `event.keepsake_from`, `keepsake_extended_until`, `keepsake_warned_at`, `sponsor_strip`; `platform_setting.free_workspace_limit` (2).
* New `darkroom_request`.
* Downgrade drops them; nothing else changes.

## Phase 22.7 - backlog sweep (migration `0029`)

* `event_assignment.expires_at`; `organization.guest_hidden` (JSONB list); `platform_setting.worker_alert_state` / `worker_alert_at`.
* New `workspace_name_history`.
* `album` and `folder`: generated lower-case key columns and unique indexes (existing duplicate names are renamed by the migration; downgrade drops the indexes).
* `proof_client.joint_with` (self reference, cascade); `access_grant.preview_client_id`.
* New `invitation_guest`, `invitation_reminder_log`; `rsvp_response.guest_id` (unique, set null) and `companions` (JSONB).
* CRM: `crm_doc.link_password_hash`, `crm_doc.link_expires_at`; new `expense_receipt` (one row per expense, cascade; the file is kept in the database beside the expense so a backup, an erase and an export cover it); `crm_settings.feed_version`, `feed_enabled`, `feed_invoices`.
* Portfolio: new `portfolio_old_slug` (slug, org, retired_at).
* Analytics: `event_report_link.password_hash`, `expires_at`, `schedule`, `recipients` (JSONB), `last_sent_at`.
* Downgrade drops all of it, in reverse; rehearsed upgrade, downgrade, upgrade on a restore of `afm` with no model differences.

## Phase 23 - production readiness (migration `0030`, additive)

`ix_media_asset_event_gallery_order` on `media_asset (event_id, captured_at ASC NULLS LAST, created_at, id)` where `hidden_at IS NULL AND deleted_at IS NULL`: serves the guest gallery's first page in order. At 10,000 photos the query went from 54 ms to 0.05 ms. Downgrade drops the index. No data changes.

