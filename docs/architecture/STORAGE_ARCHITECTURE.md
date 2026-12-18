# Storage architecture (Phase 6)

Status: implemented and locally tested against a disposable S3-compatible store. Cloud providers
(IDrive e2, Backblaze B2) are **documented, not live-tested** (see
[`PHASE_06_CLOUD_PROVIDER_VALIDATION`](../runbooks/PHASE_06_CLOUD_PROVIDER_VALIDATION.md)).

## 1. Principles

1. **Storage holds bytes; the database decides who may see them.** Tenant, event, asset state and
   guest visibility are checked in SQL on every request. A bucket name or an object key never grants
   access. Buckets are private; an anonymous GET and an anonymous listing are refused (probed).
2. **Provider-independent.** One S3-compatible adapter, configured per provider; no provider SDK
   other than `boto3`. Provider differences live in a *profile* (capabilities), not in call sites.
3. **Per-object routing, fail closed.** Every stored object records `backend` and `bucket`. Reads go
   to *that* provider whatever the default is; the default only decides where NEW objects go. An
   unknown, disabled or unconfigured provider, or a provider id that now points at another bucket,
   raises `ProviderUnavailable`. Nothing falls back to another provider.
4. **Keys are opaque.** Built only from UUIDs and random tokens generated server-side; user
   filenames, folder names and paths never reach the storage layer (nothing to traverse).
5. **The browser can write only to staging.** Canonical keys are never signed for a browser.
6. **Verified bytes only.** What becomes an asset is what the server read back, hashed and validated
   itself, never what the client claimed.
7. **Originals are immutable.** `put_*` refuses to overwrite unless the caller says it is a
   regenerable derivative.

## 2. Components

| Piece | File | Role |
|---|---|---|
| Contract (errors, keys, capabilities, Protocols) | `backend/app/storage/base.py` | `ObjectStore` protocol; key regexes; stable error classes with `retryable` |
| Local disk adapter | `backend/app/storage/local.py` | Legacy provider `local` (no signed URLs, no multipart) - kept readable forever |
| S3 adapter | `backend/app/storage/s3.py` | boto3 SigV4; timeouts, bounded retries, error translation, no credential in `repr` |
| Profiles + env loading | `backend/app/storage/providers.py` | `local_s3`, `idrive_e2`, `b2`; TLS always verified; plain http only for loopback/private hosts |
| Registry | `backend/app/storage/registry.py` | routing, default, disabled set, bucket check |
| Image policy | `backend/app/imagepolicy.py` | byte-level format/pixel/frame validation, metadata, stable reject codes |
| Upload sessions | `backend/app/uploads.py`, `backend/app/api/uploads.py` | state machine, signed URLs, finalize |
| Quota + ledger | `backend/app/usage.py` | reservations, append-only ledger, `reconcile` |
| Lifecycle / ops | `backend/app/storageops.py` | cleanup, migration, purge, regenerate, queue stats |
| CLI | `backend/app/cli.py` | `afm storage ...`, `afm usage reconcile`, `afm queue stats` |

### Provider profiles

| id | Meaning | Evidence level of its capability claims |
|---|---|---|
| `local` | legacy filesystem layout (Phases 2-5) | tested (no signed URLs / multipart / range by design) |
| `local_s3` | disposable local S3-compatible container (see §7) | `local_tested` - exercised by the contract suite |
| `idrive_e2` | IDrive e2 | `documented` - **not live-tested** |
| `b2` | Backblaze B2 S3-compatible API | `live_tested` (`photolens` us-west-004, 11/11 PASS in `PHASE_06_CLOUD_PROVIDER_VALIDATION.md`; default local target `AFM_STORAGE_DEFAULT_PROVIDER=b2`); always versioned; SigV4 only; no POST-policy |

Configuration can only **remove** a capability (`AFM_STORAGE_<ID>_DISABLE_CAPS=multipart,...`); it can
never claim one the profile does not have. An unsupported operation raises `UnsupportedCapability`
rather than silently downgrading security.

## 3. Key layout

```
legacy   <org>/<event>/<asset>/<original|thumb|preview>.<ext>     and  <org>/<event>/exports/<id>.zip
v1       v1/<org>/<event>/<asset>/<original|thumb|preview>/<32-hex token>      server-only, immutable
staging  v1/staging/<org>/<event>/<session>/<32-hex token>                     browser-writable, never served
```

Cleanup tools may only ever list or delete under the managed prefix `v1/`. The legacy layout is
report-only.

**Phase 6.5 (P6-B19).** A classic (multipart-form) upload to an object-storage provider now also writes its
original under a `v1/` key; only the legacy `local` disk provider keeps the old key shape. Photos already stored
under legacy keys are untouched and keep working: reads, trash/restore, exports and permanent deletion go by the
key recorded on each `storage_object` row, never by its shape (`tests/uploads/test_key_compat.py`). Rewriting old
keys is not done (P6-B29).

## 4. Upload flow (direct to staging)

```
Browser                       API / DB                         Storage
  | POST /events/{id}/uploads  |                                  |
  |  Idempotency-Key, size,    | authz (membership, write role)   |
  |  type, filename            | quota check + RESERVE (org lock) |
  |--------------------------->| create session, staging key      |
  |<---- signed PUT or parts --|                                  |
  | PUT bytes (no cookies) ---------------------------------------> staging (length+type bound)
  | POST /uploads/{id}/complete|                                  |
  |--------------------------->| CAS created/uploading->finalizing|
  |                            | stream staged bytes -> scratch   |
  |                            | SHA-256, imagepolicy validation  |
  |                            | put VERIFIED bytes -> v1 key     |
  |                            | ONE transaction: asset, storage_ |
  |                            | object, job, ledger commit       |
  |<---- asset / duplicate ----| delete staging object            |
```

* Modes: `single` (signed PUT) below `upload_multipart_threshold_bytes` (16 MiB), `multipart` above
  (8 MiB parts, up to 10 000). Part URLs are issued in batches of at most 8 per call and can be
  re-issued; `list_parts` is the authority when resuming.
* The signature binds exact `Content-Length` and `Content-Type`; a PUT with another length or type
  is refused by the store (probed on the local store; **must be re-proved on each cloud provider**).
* Sessions expire (`upload_session_ttl_minutes`, 120 by default). Expiry/cancel release the
  reservation and abort the multipart upload.
* `Idempotency-Key` + request hash: same key and same payload returns the same session; same key and
  a different payload is rejected (409).
* Duplicates (same SHA-256 already in the event, live or trashed) return the existing photo and cost
  no quota; a duplicate that is in the trash gets an explicit `duplicate_in_trash` message.
* Finalize on an archived event is refused with 409 `event_archived`; the session stays resumable.
* Classic `POST /api/events/{id}/assets` stays as the fallback (and for the `local` provider); it
  now also enforces quota and stores bucket/checksum metadata.

### Session state machine

`created -> uploading -> finalizing -> verified`, with `rejected` (bad bytes), `canceled`, `expired`
as terminal states. Every transition is a compare-and-set `UPDATE ... WHERE state = <expected>`, so
two racing requests cannot both win. A DB `CHECK` guarantees a settled session holds no reservation.

## 5. Quota and usage

* Policy (engineering default, **not a plan promise**): a workspace's quota counts **original bytes**
  plus bytes **reserved** by in-flight uploads. Previews, thumbnails, staging objects and ZIP exports
  are measured and shown but not charged (regenerable or short-lived).
* Reservations are serialised per workspace with `SELECT ... FOR UPDATE` on the organization row, so
  two simultaneous uploads cannot both take the last free bytes (tested with real threads).
* `usage_ledger` is append-only with a unique `(session, entry)`: reserve / commit / release happen
  exactly once even on retry. `afm usage reconcile` proves ledger and live rows agree.
* Live numbers always come from real rows; the ledger is the audit, not the source.
* No payments, plans or billing.

## 6. Processing, lifecycle and recovery

* Worker: `processing_job` queue, `FOR UPDATE SKIP LOCKED` leases with a **fencing token**
  (a stale worker can no longer complete or fail a job it lost). Lock order is event row → photo row
  everywhere; the worker takes the photo row lock last (a deadlock with the face-search toggle was
  found and fixed in this phase).
* Derivatives: JPEG thumbnail (480 px) and preview (1920 px) with quality floors and byte budgets;
  EXIF orientation applied; transparency flattened on white; derivatives are rebuilt from pixels so they
  carry **no EXIF at all**. Only an allow-list of metadata (dimensions, format, camera make/model,
  capture time) is stored in the database; **GPS is never extracted or stored**. The untouched
  original file keeps whatever EXIF the camera wrote (it is served only to authorised staff). HEIC/RAW are refused with an honest
  message. Derivative recipe version allows `afm storage regenerate` to rebuild stale ones.
* Trash: `deleted_at` soft delete; face data removed; restore re-queues work. **Purge is manual only
  (R1)**: `afm storage purge-trash` is dry-run by default; the single-photo `DELETE` purges that photo.
* Deletion is tombstone-first: the keys to delete are recorded in the same transaction that removes
  the rows, then removed with retries, so a crash cannot leave an unrecorded orphan.
* Cleanup (`afm storage cleanup`): dry-run default, managed prefix only, grace period, a key is
  deleted only if nothing references it (storage_object, active upload_session, export_job, pending
  tombstone) - checked again immediately before each delete.
* Migration between providers (`afm storage migrate plan|run|status|cutover|rollback`): copies through
  the app, SHA-256 verified at the source and again by reading the destination back, per-object
  checkpoints, **source never deleted**, cutover is a compare-and-set of the object's provider,
  rollback refuses if the source is gone.
* Re-adoption (Phase 6.5, `afm storage adopt-orphans --provider P [--apply]`): after a database is restored from
  an older dump, objects written later exist without a row. The tool finds unreferenced `v1/.../original/` objects
  older than the grace period, streams and hashes each one, checks it is a readable image, and (only with
  `--apply`) recreates the photo **in the trash and hidden** so nothing reappears to guests until a staff member
  restores it. It skips objects named by a pending deletion record, duplicates, unknown or foreign events and
  anything unreadable. It never deletes.
* The trash is not a retention policy: abandoned *upload* leftovers (stale sessions, orphan staging objects) may be
  cleaned operationally, while trashed photos are removed only by a person (single photo, owner only) or by the
  manual `purge-trash` command (R1).
* Recovery: see [`PHASE_06_RECOVERY_AND_MIGRATION`](../runbooks/PHASE_06_RECOVERY_AND_MIGRATION.md).

## 7. Local S3-compatible store: what it is and is not

Upstream MinIO's community repository is archived, so it was **not** used. The disposable local
store is `pgsty/silo:RELEASE.2026-09-03T13-18-01Z` (a MinIO-compatible fork, AGPL-3.0), run as a
separate dev container `afm_s3` bound to `127.0.0.1:19000` (compose profile `s3`). It is called a
**"local S3-compatible substitute"** everywhere. Passing against it is **not** MinIO verification and
**not** IDrive/B2 verification. It runs with root credentials (no least-privilege user was created).
No Silo code is copied or linked; see `docs/THIRD_PARTY_NOTICES.md`.

Probed behaviour: anonymous GET and listing refused (403); signed PUT bound to length/type; multipart
`ListMultipartUploads` prefix filtering is unreliable, so the adapter filters client-side;
`Access-Control-Expose-Headers` includes `ETag` on the real PUT response (needed by browser multipart).

## 8. Security properties (summary; full review in `PHASE_06_SECURITY_REVIEW.md`)

Tenant isolation by membership (404, not 403, for foreign objects); signed GET links are issued per
request with a short TTL (`asset_link_ttl_seconds`, 120 s) and `Cache-Control: no-store`; staging is
never served; no secret, signed URL or query signature is logged or returned in error bodies;
decompression-bomb limits (pixel budget, single frame); filename is display-only.

## 9. Configuration reference (environment, prefix `AFM_`)

| Setting | Default | Meaning |
|---|---|---|
| `STORAGE_DEFAULT_PROVIDER` | `local` | where NEW objects are written |
| `STORAGE_DISABLED_PROVIDERS` | empty | comma list; fail closed |
| `STORAGE_REQUEST_TIMEOUT_SECONDS` / `_MAX_ATTEMPTS` | 30 / 4 | adapter timeouts and bounded retries |
| `STORAGE_<ID>_ENDPOINT/REGION/BUCKET/ACCESS_KEY_ID/SECRET_ACCESS_KEY` | - | per provider; all five or inactive |
| `STORAGE_<ID>_PUBLIC_ENDPOINT/ADDRESSING/DISABLE_CAPS` | - | browser-facing host; `path`/`virtual`; capability removal |
| `UPLOAD_SESSION_TTL_MINUTES` | 120 | session lifetime |
| `UPLOAD_SIGNED_URL_TTL_SECONDS` | 900 | signed PUT/part lifetime |
| `UPLOAD_MULTIPART_THRESHOLD_BYTES` / `UPLOAD_PART_BYTES` | 16 MiB / 8 MiB | switch to multipart / part size |
| `UPLOAD_MAX_PENDING_SESSIONS_PER_EVENT` / `_BYTES_PER_EVENT` | 200 / 20 GiB | abuse bound |
| `DEFAULT_ORG_QUOTA_BYTES` | unset (unlimited) | per-workspace quota; `organization.storage_quota_bytes` overrides |
| `ASSET_LINK_TTL_SECONDS` | 120 | signed GET link lifetime |
| `JOB_MAX_RUNNING_PER_ORG` | 0 (off) | opt-in fairness cap per workspace |

## 10. Phase 7 additions (security)

- **Signed URLs vs. a delivery gateway.** Staff `GET /assets/{id}/{kind}` and every guest file/download/ZIP stream **through the API** (authorised, audited, rate-limited, revocable at once). Only staff `.../link` returns a short-lived presigned GET (`asset_link_ttl_seconds`); **a presigned URL cannot be revoked before it expires** (it is a bearer capability), so the TTL is kept short, links are rate-limited and audited, and quarantined originals get none. A gateway for staff links would add revocation at the cost of API bandwidth; deferred (decision for the owner, with D5/Phase 23 sizing).
- **Credentials:** provider keys live only in `.env.local` / the secret store, never in the database, logs, errors or the register; rotation procedure in `docs/runbooks/PHASE_07_REGISTER_RECOVERY_AND_MIGRATION.md` section 3 (local S3 dev credentials were rotated in Phase 7).
- **Originals are immutable** (unchanged); quarantine keeps the object but never serves it.
- **Deletion across backups (D8):** a permanent deletion writes the register record *before* removing anything; after restoring an older database or object backup, reconciliation re-deletes every object by manifest keys **and prefix sweeps** (`v1/<org>/<event>/<asset>/`, legacy path, event prefixes, staging, export ZIP prefixes). Recovered orphans stay hidden in Trash; `adopt-orphans` refuses registered deletions.
- **Still pending on a real provider (not testable locally):** bucket policy/least-privilege key, CORS for direct uploads, server-side encryption, object versioning and version deletion, lifecycle rules, provider error text. Not claimed.
