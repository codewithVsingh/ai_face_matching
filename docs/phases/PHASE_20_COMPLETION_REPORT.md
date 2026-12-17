# Phase 20 - Desktop uploader and local AI culling: completion report

Date: 2026-12-17. Built, focused-tested and walked through in Chromium locally. **Commit is local; push happens only on the owner's word.** Nothing was deployed, no real e-mail was sent and no live cloud call was made. All walkthrough data was synthetic (`@example.com`, generated images); the owner's pictures were not read or copied.

Backlog: `docs/roadmap/MASTER_PENDING_ITEMS.md` (**P6-B03, P11-9 and P12-3 closed as scoped**; new limits P20-1 to P20-11). Decisions: `docs/OPEN_DECISIONS.md` (**D17 new**; D5 extended). Contracts: `docs/architecture/DESKTOP_UPLOADER_CONTRACT.md` (new), `API_CONTRACTS.md` and `DATABASE_SCHEMA.md` (Phase 20 sections); privacy: `docs/privacy/PRIVACY_AND_CONSENT_REQUIREMENTS_DRAFT.md`. How to run: `desktop/README.md`.

## Verdicts (given separately, for 20.1 and 20.2)

| Area | 20.1 Desktop uploader | 20.2 Local AI culling |
|---|---|---|
| Implementation | **COMPLETE for the agreed scope** (section 1), with the deviations in section 7 (no installer, no tray icon, plain HTML/JS screens, polling watcher). | **COMPLETE for the agreed scope** (section 1). The closed-eye check is a heuristic, stated as such. |
| Local integration | **PASS.** Migration **0020** applied to `afm` after a verified backup (section 3). Chromium walkthrough on a disposable stack, 1280 and 390 px: link, watch, upload, pause, kill and resume a 21 MB file, offline recovery, duplicate folder, reconcile, revoke (section 4). It found six real defects the tests had not, all fixed (section 6). | **PASS** for the mechanics: settings, compare, manual override, undo, export selected, upload selected, originals byte-identical (section 4). |
| Focused testing | **PASS** (section 5). | **PASS** on synthetic images and a stub face detector. **Accuracy on real photos is NOT measured.** |
| Security and privacy | **PASS with open owner decisions.** Per-computer revocable key, hashed at rest, reachable only on `/api/device/*`, re-checked on every call, killed by password change / member removal / removal in the portal; same quota, duplicate, scan and image-policy path as the browser. D17(c): the key sits in a private file, not the OS keyring. | **PASS.** Local only; **no selfie, no embedding, no SFace**, YuNet boxes and eye points only, kept as numbers in the app's own database; nothing about faces leaves the computer; originals are only read (static test + hash-before-and-after test + the walkthrough). |
| Production readiness | **NOT READY for photographers at large.** No installer, auto-update, signing or tray icon; runs from source on Windows only; a console process must be running to upload (P20-2). | **NOT READY.** Every threshold is an untuned starting number (D17a, P20-1). Do not present the picks as reliable until a labelled run on consented photos has been done. |

## 1. What was built

**Server (small, additive, migration 0020).** Tables `desktop_pairing` and `desktop_device`; `app/devices.py`; `app/api/device.py`. A member makes a one-time code in **Settings > Computers**; the app swaps it for a revocable key. The key acts as that member inside that one workspace and only on `/api/device/*`: `me`, `events` (with albums and folders), `reconcile` (which of these hashes does the event already hold: uploaded / in trash / in progress / missing, that event only), and wrappers around the existing upload handlers. The worker tidies expired codes and computers. Full contract: `DESKTOP_UPLOADER_CONTRACT.md`.

**Portal.** *Settings > Computers*: link a computer (code shown once, with countdown, hide and copy), the list with Remove (confirm dialog), an honest "run from source, no installer" notice. Activity page labels for the three new audit actions.

**Desktop app (`desktop/`, package `eventlens_desktop`; own tests; does not import the backend).** A Python process that serves its screens on `127.0.0.1` only (Host check, per-launch secret cookie, Origin check, CSP) and opens them in the browser.

20.1 uploader: connection and link; **watched folders** with event and album, optional sub-folder to folder mapping; a persistent **queue** (SQLite); background upload, **pause and resume**, **speed limit** and **active hours**; large files in 8 MiB parts that **resume from the server's own list of stored parts**, also after the app is killed; **offline recovery** (back-off, then a cheap probe); **upload history**; **duplicate detection** (a file the event already has is recorded as "Already in the event"); **reconcile report** per folder ("Compare with cloud"); RAW uploads the embedded preview, HEIC is converted only with a locally installed decoder (otherwise skipped with a plain message); "Try all failed again".

20.2 culling: blur, exact duplicates, near-duplicate bursts (perceptual hash within a time window, "best of N"), exposure, low resolution, **possible closed eyes**. Every rule can be Ignore / Flag for me to decide / Suggest rejecting, with numbers you can change ("Apply settings"). Grid with reason tags, filters, **compare side by side** (up to four, synced scroll, 100% toggle, keys 1 to 4, Z, Esc), **manual keep or reject** that always wins, **undo**, a live summary computed from the folder ("19 of 26 selected", bytes not uploaded), **Copy selected to a folder** (never overwrites, never moves) and **Upload selected only**. Undecided photos are not selected until you decide.

## 2. Decisions the owner made

Python app with local web screens (no installer); closed eyes as a heuristic on YuNet eye points; HEIC/RAW read on the computer while the server stays JPEG, PNG and WebP; 20.1 and 20.2 together in one commit with separate verdicts.

## 3. Migration

`0020` (additive: `desktop_pairing`, `desktop_device`). Backup `backups/afm_20261217_125414_rev0019_pre0020.dump` (482 entries, verified), restored into a scratch database first; 0020 applied there, downgraded to 0019 and applied again; then applied to `afm`, which is now at **0020**; scratch dropped. `afm` holds no linked computers (the walkthrough used a disposable database).

## 4. How it was verified in a browser (disposable stack, then removed)

Disposable database `afm_p20wt` at 0020, my own API (8031), worker, Vite (5191, `--bypass-lock`), a throw-away bucket on the local S3-compatible substitute, a studio account and event (`@example.com`), 27 generated photos (bursts, blurry, dark, tiny, an exact copy, a big 21 MB file, a synthetic RAW and a fake HEIC). Flow walked, with the desktop app in its own Chromium tab:

1. Portal creates a code; the app links with it ("Linked to the workspace ... as Asha Rao").
2. Folder added with an album; "Look now" fills the queue while paused; speed limit set; resume.
3. **Kill mid-file**: the app process was killed while the 21 MB file was 6.7 MB in; restarted; the **same server session** continued and the file arrived; **its SHA-256 on the server equals the original's**.
4. History: uploaded, "Already in the event" for the exact copy, RAW preview note, HEIC skipped with its note.
5. **Reconcile**: 24 files on this computer, 23 already in the event, 0 to upload, 1 not readable here.
6. **Offline**: API stopped by PID, two new photos dropped in the folder, the app showed "Offline: will retry"; API started again; both uploaded by themselves.
7. **Same folder added again**: nothing uploaded twice.
8. **Removed the computer in the portal** (confirm dialog); the next scan showed "Link lost: link again", the queue stayed; linked again with a new code and the waiting file went up.
9. **Cull** on the same folder: summary, settings changed and applied (19 of 26 selected), two photos compared side by side, manual reject, **undo**, manual keep on a blurry one, **Copy selected** (19 photos to an export folder), **Upload selected only** (19 sent to the queue; photos the event already had were not sent again).
10. **Originals byte-identical**: SHA-256 manifest of all 27 files before and after: identical.
11. 1280 and 390 px: no horizontal page overflow on any tab; compare stacks on a phone width. Console: only the expected 401 before login and 502/401 while I had stopped the API or restarted the app.

About 30 screenshots are kept outside the repository (`.playwright-mcp` of the session and copies in `D:\qa_learning\Event_Photo_Platform\backups\p20_screenshots\`). My processes were stopped by PID, the database and bucket dropped and the scratch folders deleted. **Your Vite (5173) and the API on 8000 were not touched.**

**Speed (synthetic, measured, not a promise).** 2,000 generated photos (1600 x 1067, 287 MB): scan and enqueue 0.6 s; SHA-256 of all of them 16 s (18 MB/s including one database write per file; cause not isolated); **culling analysis 226 s on this machine = about 9 photos a second** with three workers. The generated images are smooth, so every one was judged blurry: this run says nothing about accuracy. **10,000 photos was not measured.**

Not walked in the browser: real faces (none in synthetic photos, so the closed-eye path ran only against a stub detector in tests), dark mode (the app has none), a screen reader, a real phone.

## 5. Tests

* **Backend (19 new)**: `test_phase20_devices` (13: code single use and expiry, hashed code and key never in audit or logs, key rejected on cookie routes and cookies on device routes, permission matrix owner / admin / photographer / collaborator / organizer / another workspace, revoke, password change and member removal end a computer, rate limits, reconcile answers only for that event), `test_migration_0020` (up, down, up; models equal migrations), `uploads/test_phase20_device_upload` (5, real S3 substitute: single and 17 MiB multipart upload, quota, duplicate, HEIC refusal). `test_migration_0004` revision list updated.
* **Desktop (43, pytest, synthetic images)**: upload engine (resume from stored parts, kill-and-restart recovery, offline back-off and recovery, pause, active hours, bandwidth cap, revoked key, reconcile, duplicates, half-copied files, quota refusal, cancel, "try all failed again"), culling (metrics, hashes, groups, exposure, eye heuristic on stub faces, decisions and overrides, export never overwrites, **non-destructive snapshot and a static test that no delete, move or rename of a source path exists**), local server (Host and Origin checks, link, folders, queue, culling endpoints).
* **Portal (5 new)**: `phase20.test.tsx` (code shown once and hidden, copy, list and revoke with confirm, empty and error states).
* **Run (focused)**: 177 backend tests (the Phase 20 suites, `test_migration_0004`, `test_uploads`, `uploads/test_direct_upload`, Photo Drive, workspace, activity and isolation suites) pass. `test_phase7_isolation` first failed because the ten new `/api/device/*` routes were not on its list of routes that are not cookie-session routes; I added them with a comment (their own isolation is tested in the Phase 20 suites) and it passes. `ruff check app` and the new tests are clean. Portal: `phase20`, `phase8`, `phase19` and `account` suites (53) pass, `tsc -b` clean, oxlint no new findings, one `pnpm build` passes. Desktop: 43 pass. Full regression is not due until after Phase 22 (owner rule).

## 6. Found only by the browser walkthrough (fixed, with a test where possible)

1. **A job left "uploading" by a killed app was never picked up again** (the queue only took "waiting" jobs). The app now puts such jobs back in line at start. Test added.
2. **Stray text "null"** on the cull start screen and under the photo grid (a missing value passed straight to the DOM). Fixed.
3. **Two "Start watching" buttons / screens stacking**: a slow earlier screen could append into a newer one. Every screen now draws into its own container.
4. **No way to retry many failures** after a server-side refusal: only one button per file. Added "Try all failed again" (test added).
5. **Compare view was see-through** (page text showed behind the top bar); now opaque.
6. **Narrow screens squeezed the Note column**; the queue table now scrolls sideways instead. Also a favicon request 404 removed, and the "Upload selected only" message no longer says "added" for photos that were already uploaded.

(Also found while setting up: my disposable API had no storage provider, so every upload was refused with the server's "direct uploads are not enabled" sentence. That was my setup, not a defect, but it shows the honest message reaches the screen.)

## 7. Decisions I made without guidance, and what is not built

Decisions to confirm or change:

* **Pairing with a per-computer key**, not reuse of the cookie session; the computer acts as the member who linked it, only on `/api/device/*`, with `assets.upload` re-checked each call. Collaborator and organizer roles can link only if they hold that permission (owner-first model).
* **Culling is suggestion only**; undecided photos are never counted as selected; "fewer to upload" is computed from the folder, not the illustrative 70%.
* **Closed eyes**: contrast inside a small window at each YuNet eye point (an open eye has a dark iris and a light white, a closed lid is smooth), the lower of the two eyes; only for faces above a minimum size and not turned away, skipped (not guessed) otherwise. Sunglasses, shadow, squinting and glare confuse it.
* **No SFace, no embeddings, no keyring, no `watchdog`, no HEIC decoder**: no new dependency to licence-check. The key therefore lives in a private file (D17c); I tried to tighten its Windows permissions and the attempt locked me out of my own test file, so I removed it.
* **Polling watcher** (files must stop changing for 5 s).
* **Plain HTML and JavaScript screens** instead of Vite and React (the plan said React): fewer moving parts and nothing to build, but there is no `tsc` or `vitest` for them.

**Not built** (so it is not mistaken for working): installer, auto-update, code signing, tray icon and background service; macOS and Linux; Lightroom or Capture One plug-ins; cloud-side culling; face recognition on the desktop; tus (D5 stays; multipart kept); a bundled HEIC decoder (D17b); full-resolution RAW decode and uploading RAW originals; video; conflict resolution between several computers beyond server duplicate detection; accuracy claims for blur, duplicate and closed-eye settings on real photos (D17a).

## 8. Correction added in Phase 21 (2026-12-17)

**P11-8** (upload approval queue) and **P12-5** (automatic re-scan when the model or quality gate changes) were targeted at Phase 20 in the backlog. **This phase neither built them nor mentioned them**, and the report above should have said so. They are now re-phased to **Phase 22** by the owner's decision (with **P13-2**, poster designs). Nothing else in this report changes.

## 9. Process notes

* Standing rules kept: focused tests only; no default-off flags; website hash unchanged (`44236a66...f1819`, 77 files); no secrets printed (pairing codes only shown on screen during the walkthrough, never logged); no real e-mail; no live cloud calls; no history rewrite; the owner's pictures untouched.
* **Open owner decisions to remember**: D1, D3, D5, D6, D10, D11 (`.env.local` sets `AFM_MATCH_THRESHOLD=0.45`, overriding the chosen 0.40), D12, D13, D14, D15, D16, **D17 (new)**, backup retention, register custody, ClamAV in production, Groq plan, `D:\tmp_p9_final.txt`.

**STOP AFTER PHASE 20**
