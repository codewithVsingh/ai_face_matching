# Desktop uploader contract (Phase 20)

This is the contract between the portal/API and the EventLens desktop app (`desktop/`, package `eventlens_desktop`). It is the document Phase 6 promised. The desktop app is **not** a second client of the cookie session: it holds its own revocable per-computer key and can only reach `/api/device/*`.

## 1. Linking a computer (pairing)

1. A signed-in member (cookie session) with `assets.upload` opens **Settings > Computers** and chooses *Link a computer*: `POST /api/workspaces/{org}/devices/pairings` returns a one-time code, **shown once**, ten characters in two groups of five (`XXXXX-XXXXX`, no `0 O 1 I L`), valid **10 minutes**, stored only as a hash. At most 5 open codes per member.
2. The desktop app sends the code to the public `POST /api/device/pair` (`{code, label, client_version}`), rate-limited per IP (`device.pair`). The code is redeemed by one atomic `UPDATE ... RETURNING`, so it works once. The answer carries the **device key** (shown to the app once; stored only as a hash on the server). At most 10 computers per member.
3. The device acts **as the member who linked it, inside that one workspace**. Every call re-checks that the user is active, still a member, and still holds `assets.upload` (`device_context`). Cookies are never read on `/api/device/*`; the device key is never accepted anywhere else.
4. Lifetime: 90 days sliding, never more than 365 days from linking. The worker deletes expired codes (after 1 hour) and expired or revoked computers (after 30 days).
5. A computer stops working at once when: it is removed in the portal (`DELETE /api/workspaces/{org}/devices/{id}`; admins/owners may remove anyone's, others only their own), the member changes their password, the member is removed from the workspace (composite foreign key to `membership`, `ON DELETE CASCADE`), the user is deactivated, or the member loses `assets.upload`. The app then shows "Link lost: link again" and keeps its queue.
6. Audit actions (ids only, never the code or the key): `device.pairing_created`, `device.linked`, `device.revoked`. They show on the Activity page under "Team".

## 2. Device routes

| Route | Purpose |
|---|---|
| `GET /api/device/me` | who this computer acts as, workspace name, server time |
| `GET /api/device/events` | events the member may upload to, with albums and folders (for assignment) |
| `POST /api/device/events/{event}/reconcile` | up to 500 `{sha256, size}`; answers `uploaded / in_trash / in_progress / missing` **for that event only**, for the hashes asked |
| `POST /api/device/events/{event}/uploads`, `GET .../uploads` | create / list an upload session (same body and rules as the Photo Drive) |
| `GET /api/device/uploads/{id}`, `POST .../urls`, `POST .../complete`, `POST .../cancel` | the same handlers as the portal |

The upload routes **wrap the existing `app/api/uploads.py` handlers**, so quota, duplicate detection (`uq_media_asset_event_id_sha256`), ClamAV scanning, the image policy and the audit trail are one code path, not a copy. Every route checks the event belongs to the device's workspace (404 otherwise).

## 3. Upload rules the app follows

* Files up to **16 MiB** go as one direct PUT; larger files as multipart with **8 MiB** parts. Both need a provider with presigned PUT (the local S3-compatible substitute has it; the old disk store answers `direct_upload_unavailable`, and the app shows that sentence).
* **Resume**: the app keeps the session id and the same `Idempotency-Key`; after a kill, a lost connection or a restart it asks the server (`GET /uploads/{id}`) which parts are stored and sends only the rest. A job left "uploading" by a kill is put back in line at start.
* A `403` from storage means the signed URL expired: the app asks for a new URL once and goes on.
* The app sends the SHA-256 it computed in the create request, exactly as the Photo Drive does; what the server does with it (duplicate detection, the `verified` state) is the existing upload pipeline, documented in `STORAGE_ARCHITECTURE.md`.
* Offline (connection refused, timeout): exponential back-off, then a cheap `GET /device/me` probe; uploads continue by themselves when the server answers. `401` means "link lost" and is never retried.
* Bandwidth cap (token bucket, applies to a file already uploading), optional active hours, pause/resume.
* **Server image policy is unchanged: JPEG, PNG, WebP.** The app prepares everything else on the computer: RAW files upload their **embedded preview JPEG** (smaller than the sensor image; the RAW itself is never uploaded); HEIC/HEIF is converted only if a decoder is already installed on the computer (`pillow_heif`, never bundled, never a dependency); otherwise the file is skipped with an honest message. Converted copies live in the app's own cache; the original is never touched.
* A photo the event already has is recorded as "Already in the event", not an error and not uploaded again.

## 4. What the desktop app stores on the computer

`%LOCALAPPDATA%\EventLensDesktop` (or `EVENTLENS_DESKTOP_HOME`): `state.db` (SQLite: settings, watched folders, queue, history, hash cache, cull results), a thumbnail and converted-copy cache, and the device key (OS keyring if `keyring` is installed, otherwise a file `device.token` in that private folder; never printed, never in the database). **No selfies, no embeddings, no face data other than YuNet boxes and eye points used on the spot for culling** (kept only as numbers in the local cull table). Nothing about faces is sent anywhere.

## 5. The local screens

The app serves its screens on `127.0.0.1` only (random port by default): `Host` header check (DNS rebinding), a per-launch secret in the link turned into an `HttpOnly` cookie, an `Origin` check on every non-GET, no CORS, a strict CSP, `X-Frame-Options: DENY`. The screens are plain HTML and JavaScript that write text with `textContent` only.

## 6. Non-destructive guarantee

The app **reads** originals and **copies** for export. It has no delete, move or rename of a source file anywhere; a static test fails if such a call appears outside the app's own cache and state folders, and a test hashes a folder (content, size and modification time) before and after every operation. Culling only suggests; a manual keep or reject always wins; undo is available; export and upload act only on photos the person kept.

## 7. Installed program, key store and updates (22.6)

* **Key.** The device key goes to Windows Credential Manager (`keyring`); a key saved earlier in the private file moves there the next time it is read and the file is removed. Without `keyring` the private file is still used and the screen says so.
* **One copy.** A Windows mutex; a second start reads `session.json` (port and local key, in the app's own folder) and opens the first copy's page. `GET /health` answers without a key and says nothing else.
* **Start with Windows.** One value, `EventLensDesktop`, under the current user's `Run` key (`HKCU`), set from the screen or the installer; turning it off deletes exactly that value.
* **Icon.** `pystray`; menu: open, pause/resume, check for updates, version, quit. Without `pystray` there is no icon and the screen says so.
* **Updates.** `<server>/desktop-updates/latest.json` + `latest.json.sig` (Ed25519 over the exact manifest bytes; public key compiled in). Manifest: `{version, released, notes, installer: {file, sha256, size}}`. Offered only if the signature verifies, the version is newer, the file is a plain `*.exe` name and the numbers are sane; the download is kept only if its size and SHA-256 match, and checked again just before `/SILENT /CLOSEAPPLICATIONS /RESTARTAPPLICATIONS /NOCANCEL` is started, only by the installed program and only when the person presses Install. Plain `http` is accepted for this computer only.
* **Screens API.** `GET /api/update`, `POST /api/update/check|download|install`, `POST /api/startup {enabled}`, `POST /api/settings {raw_full}`; state adds `raw_decoder`, `raw_full`.
* **RAW.** With `rawpy` (LibRaw) the sensor image is developed to a full-size JPEG on this computer (setting `raw_full`, default on); on any failure for a file, or when off, the embedded preview is uploaded as before. The server still accepts JPEG, PNG and WebP only.
* **Folders.** A folder's "done" count is by where the file is (path and event), so a folder that was stopped and added again keeps its counts (P20-9).
