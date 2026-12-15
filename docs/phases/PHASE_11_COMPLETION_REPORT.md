# Phase 11 - Premium guest-facing portal and event experience: completion report

Date: 2026-12-15. Local only: **nothing was pushed, merged or deployed, and nothing is committed yet** (the Phase 11 prompt did not authorise a commit; the work is in the working tree on top of `624f62b`, which is what origin/main holds).
Backlog: `docs/roadmap/MASTER_PENDING_ITEMS.md` (Phase 11 limits are P11-1 to P11-9).

## Verdicts (given separately)

| Area | Verdict |
|---|---|
| Implementation | **COMPLETE for the Phase 11 scope**, with the limits in section 8 (no guest-to-photographer removal request form; preview cannot show expired/revoked states; masonry not virtualised; physical-phone test not done). |
| Local integration | **PASS.** `afm` backed up (restore-verified), migrated 0008 -> **0009**, `alembic check` clean; API (8000) and worker restarted on the final code. Browser walkthrough on a disposable database at mobile (390x844) and desktop (1280x800) found and fixed two real defects (section 6). |
| Focused testing | **PASS.** 16 new backend tests + 1 migration test, 21 new portal tests; adjacent suites green. No full backend regression (not due until after Phase 14). |
| Security | **PASS WITH CONDITIONS.** A real publication bypass was found and fixed (section 4). Preview never creates a link, reveals a secret or counts as guest activity. Conditions: no new penetration test; Phase 07 conditions stand (ClamAV not installed). |
| PWA | **WORKS in desktop Chromium, provisional.** Manifest, icons and a worker that stores only static build files; verified that no `/api` response is cached. **Install on a real phone was not tested (D6).** |
| Storage compatibility | **Unchanged.** No storage or provider code touched; no live IDrive e2 / Backblaze calls. |
| Production readiness | **NOT production-ready.** Unchanged blockers: no malware scanner installed, cloud unverified, no pen/load test, D3 legal review, register custody. |

## 1. Phase 10 checkpoint (task 1)

* Phase 10 was committed locally (`2628f7c`, docs `624f62b`) and pushed on your instruction earlier; origin/main = `624f62b`. Nothing in this phase was pushed.
* Smoke account, workspace and events from Phase 10 were removed earlier (events archived then deleted through the app, then the two synthetic users and workspaces in one SQL transaction, after a verified backup). `afm` holds only `demo@eventlens.dev` and its event.
* Revision 0008 accepted. API and worker are running on Phase 11 code (section 4a).
* The Phase 10 full regression was **not repeated**.

## 2. What was delivered

**Guest portal (no new app; same routes, sessions, consent, discovery, favourites, downloads)**

* **Event home** (`/guest`): cover photo (the event cover if guests may see it, else the first highlight, else the first visible photo), event name, date, location, description, studio name/logo, website and the studio's social links (only `http(s)`), **Find my photos** as the primary action (or **Browse photos** when face matching is off) and **Browse albums** as secondary, highlights strip, How it works, privacy/help link. Everything comes from the event and studio records; client names, e-mail, phone and notes are never sent to guests.
* **Guest shell**: desktop sidebar and a mobile bottom bar with a **More** sheet. Items appear only when they work on this link: Event home, My photos (face matching available, not in preview), Albums, Highlights (only when at least one is visible), Favourites, Downloads (only when downloads are allowed), Private access (only for password or album-scoped links), Help & privacy. Leave is in the sidebar and the More sheet. The studio brand colour is applied, darkened until buttons meet 4.5:1 contrast.
* **Albums and folders** (`/guest/albums`, `/guest/albums/:id?folder=`): authorised albums with covers and visible-only counts, "All photos" (also when a single album exists but photos are unfiled), nested folders with breadcrumbs, grid or masonry toggle, lazy thumbnails, 60-photo incremental loading, loading/empty/error states. Empty albums and folders are hidden.
* **Highlights**: chosen by workspace writers from the Photo Drive (selection toolbar, context menu, new "Highlights" library) and ordered/removed on a new **Highlights** page of the event control center. Nothing is automatic (max 60). A highlight that is hidden, trashed, failed, not ready or outside the guest's scope disappears from guest views and returns with the photo.
* **Viewer**: full-screen dialog, swipe, previous/next, pinch/wheel/double-click zoom, Fit, full screen, keyboard, favourite, download with progress and clear errors, Share through the browser share sheet where supported. Download and Share exist only when the link allows downloads; no file names, GPS or private URLs are shown.
* **Selected-photo download**: "Select photos" in any grid; one photo downloads directly, several become the existing background ZIP with a new `selected` scope (the server filters the chosen ids through the same visibility rule). Web/original quality still follows the link; metadata stripping and watermark policy are unchanged. No new unrestricted download path.
* **Downloads page**, **Private access page** (what the link allows, when the visit ends, leave; never shows the link or password), **Help & privacy** (access, how finding photos works, camera permission, no match/still processing, downloading, private access, withdraw consent, leave, photo removal, privacy, optional install). Help separates what you can do yourself (withdraw consent, leave) from what only the photographer can do (hide or remove a photo), says there is no request form yet, and states the consent wording is pending legal review (D3). No private contact details are shown.
* **Discovery** (consent, selfie, results, still processing, no result) is the existing flow, now inside the new shell with clearer 503 and preview messages. No model, threshold or biometric change; no cross-event recognition.

**Photographer side**

* **Guest preview** (event control center -> *Guest preview*): match an existing live link's policy (album, downloads, quality, password-protected or not) or set custom options, then **Preview on mobile** (phone-sized popup) or **Preview on desktop** (new tab). It uses a temporary two-hour preview session; no link is created or revealed, previews are excluded from the link list, "published" status and guest activity, and face search is switched off (no consent or match records).
* **Highlights** page and Drive integration as above. The "Show to guests" controls are only offered to workspace writers (section 4).

**PWA (optional, provisional branding)**: `manifest.webmanifest` (scope `/guest`), three generated placeholder icons, `sw.js` registered only from guest pages. The worker stores only hashed build files under `/assets/` and `/icons/` (no query string), never `/api`, never page navigations, and deletes old caches on activation. The manifest link is added only while guest pages are mounted. The photographer portal and the Astro website are unchanged. Nothing is shown unasked: the install button appears only on the Help page when the browser offers it.

## 3. Migration

`0009_phase_11_guest_portal` (additive): table `event_highlight`; columns `access_grant.preview` (default false) and `access_grant.preview_of_kind`; export scope check widened with `selected`. Downgrade removes `selected` export rows, restores the check, drops the columns and table.

* Disposable proof: `test_migration_0004.py` (8 passed, including the model-drift check at head and a 0009 upgrade/downgrade test that keeps links and downloads).
* Backup before applying: `D:\qa_learning\Event_Photo_Platform\backups\afm_20261215-180059_rev0008_pre0009.dump`, restored into a scratch database (revision 0008, 1 user, 1 event) and dropped.
* `afm` now at **0009 (head)**, `alembic check`: no new upgrade operations.

## 4. Guest-access protections and the publication bypass

* **Bypass found and fixed.** Review question: can scoped staff publish hidden photos through Photo Drive? **Yes, they could**: bulk `unhide` accepted any role with `assets.write` (collaborators), and `PATCH /api/assets/{id}` with `hidden:false` did too. Collaborators could therefore publish photos the photographer had hidden. Now bulk unhide requires a workspace writer (owner, admin, photographer; collaborators get 404 as for any other event they cannot manage) and the PATCH returns 403 with a clear message; collaborators can still **hide**. Tested (`test_collaborator_can_hide_but_not_unhide...`) and the portal hides the control.
* Visibility stays defined in one place (`visible_asset_filter`): covers, counts, thumbnails, tree, folders, highlights, searches, downloads, ZIP exports and selected downloads all use it, so hidden, trashed, failed, quarantined and out-of-scope photos never appear anywhere (tested for each, including covers a guest cannot choose or see and a folder id from another event, which returns 404).
* Every request still re-validates the session, grant and event state; deletion-register gate and fail-closed behaviour are unchanged. Logout (Leave) ends the session and clears the portal's cached guest data; after it `/api/guest/session` answers 401 and `/guest` returns to the "ended" page (verified in the browser). Opening a preview or another event's link ends the previous guest session in that browser.
* Preview: needs `sharing.manage`, event must be active, grant secrets are never returned (the preview grant's token is random and discarded), previews expire in two hours, are audited as `guest.preview`, are not counted as guest engagement or "published", and cannot run face search (409).
* The service worker never touches `/api`, navigations or query strings.

## 4a. State left running

* `afm` at 0009. API (8000, PID 50252 launcher) and worker (PID 60984 launcher) run on the final Phase 11 code; the owner's Vite on 5173 (PID 50516) was not touched. Logs in `D:\qa_learning\Event_Photo_Platform\backups\run\`.
* My disposable walkthrough stack (API 8012, worker, Vite 5199) was stopped by PID and its database `afm_p11walk` dropped. No synthetic account was created in `afm` this phase.

## 5. Tests (actual results)

* Backend focused: `test_phase11_guest.py` (16) + `test_guest_access.py` + `test_guest_search.py` + `test_phase10_drive.py` + `test_events_albums.py` + `test_migration_0004.py` -> **130 passed**; after the last small query change `test_phase11_guest.py` + `test_guest_access.py` -> 48 passed. `ruff check` on the changed files clean. (`ruff check app tests` reports one pre-existing finding in `tests/uploads/test_quota.py`, untouched.)
* Portal: all 16 files / **220 tests passed** (this is a whole-suite run, it takes 12 s; 21 are new in `src/test/phase11.test.tsx`; two older fixtures were updated for the new session shape). `pnpm exec tsc -b` clean, `pnpm build` clean (one pre-existing large-chunk warning). `oxlint`: warnings only, no errors.
* Website hash unchanged: `44236a66...f1819`.
* The 21 portal tests cover home content and link safety, navigation rules, preview banner and manifest lifecycle, albums, folders and breadcrumbs, unfiled photos, empty/unavailable states, highlights, viewer navigation/favourite/download visibility, selected-photo ZIP, downloads page, private access, help and consent withdrawal, discovery unavailable in preview, highlights management, preview start, and the service worker/manifest rules.
* Backend tests cover event home data and privacy, cover fallback, logo session-only, tree counts/covers incl. nested folders, quarantined/failed, folder listing and cross-event folder, album-scoped link, highlight lifecycle and validation, writers-only and isolation, the unhide bypass, selected downloads, preview (not a link, not published, not activity, search blocked, imitates password link, permission and state checks), session exit and event-switch isolation.

## 5a. Browser walkthrough (Chromium, synthetic photos, disposable database)

Mobile 390x844 and desktop 1280x800: link entry -> home (primary action in the first screen) -> albums -> album -> folder with breadcrumbs -> viewer (next/previous, swipe, favourite) -> selection and selected ZIP (prepared by the worker) -> All photos in masonry -> More sheet -> Downloads -> Help -> Leave (session gone, redirected to "ended"); desktop sidebar; photographer Highlights page (reorder) and Drive "Highlights" library; Guest preview in a new tab (banner, preview session, no downloads, Close preview). Hidden photo was absent from every count (19 of 20 visible); a hidden-only album was not listed. Console errors: none except the expected 401s when no guest session exists. Screenshots are in the scratchpad, not in the repo. **Not done:** physical phone (D6); face search with real faces (synthetic photos contain none, so only the consent/selfie screen was reached); revoked/expired link screens in the browser (covered by backend tests).

## 6. Defects found and fixed during this phase

1. **Viewer arrows did nothing in a real browser** (jsdom unit tests passed): pointer capture on the viewer stage swallowed clicks on the arrows inside it. Gestures now ignore pointer events that start on a button. Re-checked in Chromium (buttons and swipe).
2. **Unfiled photos unreachable** when an event had exactly one album and some photos were in no album ("All photos" was hidden). Now shown whenever unfiled photos exist (portal test added).
3. Publication bypass (section 4).
4. Deprecated `DISTINCT ON` usage replaced with the supported SQLAlchemy extension.

## 7. Groq

No Groq dependency, call or flag. The key is untouched (parked); confirming the Free plan (P9-2) is still yours.

## 8. Known limitations and deferred items

See P11-1 to P11-9 in the backlog. In short: no guest -> photographer photo-removal request (guests are told to contact the studio; to be built with notifications in Phase 14); preview cannot show expired/revoked states; masonry and grid are not virtualised (content-visibility plus 60-photo pages); social links have no per-field publish control; collaborator uploads become visible once processed (existing policy); the PWA icons and name are placeholders and install was only checked in desktop Chromium; the service worker's scope is `/` (it only caches static hashed files, but it does see portal asset requests); HEIC/RAW deferred to Phase 20; multi-album per photo to Phase 15.

## 9. Decisions made without explicit guidance

* Preview opens a new window/tab (the guest portal forbids framing) and signs that browser out of any guest visit.
* Preview disables face search rather than recording test matches.
* Photo removal is photographer-mediated; no endpoint added now.
* "Private access" appears only where it carries information (password or album-scoped links).
* Highlights are managed by workspace writers only (they are a publication choice).
* The selected-photo download reuses the ZIP system instead of a multi-file download route.
* All saved studio social links are shown (there is no per-field setting yet); email/phone never are.

## 10. Reminders

D1 accuracy test - D3 legal review (Help states it is pending) - D5 tus - D6 real-phone camera and install test - backup retention period - register custody - ClamAV not installed - live cloud certification not authorised - confirm Groq Free plan - `D:\tmp_p9_final.txt` still undeleted (yours to delete).

STOP AFTER PHASE 11 - PROVIDE THE COMPLETION REPORT.
