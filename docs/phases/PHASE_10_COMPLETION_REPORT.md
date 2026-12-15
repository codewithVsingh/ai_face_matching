# Phase 10 - Smart Photo Drive and photographer platform integration: completion report

Date: 2026-12-15. Local only: **nothing was committed, pushed, merged or deployed.** The Phase 10 work is **uncommitted** in the working tree on top of `cf2e9a9` (Phase 09, committed and pushed earlier on your instruction); this prompt did not authorise a commit.
Backlog: `docs/roadmap/MASTER_PENDING_ITEMS.md` (Phase 10 limits are P10-1 to P10-8).

## Verdicts (given separately)

| Area | Verdict |
|---|---|
| Implementation | **COMPLETE for the Phase 10 scope**, with the limits in section 8 (HEIC/RAW not supported; masonry not virtualised; one album per photo). |
| Local integration | **PASS.** `afm` backed up (restore-verified), migrated 0007 -> **0008**, `alembic check` clean; API (8000) and worker restarted on the final code; smoke test with a synthetic user passed (login, event list, album, uploads, processing with the worker alive, drive summary). Browser walkthrough on a disposable database found and fixed two real defects (section 6). |
| Focused testing | **PASS.** 24 new backend tests + 1 migration test, 24 new portal tests, adjacent suites green. |
| Milestone A regression | **PASS after one test correction.** Full backend: 713 passed, 1 failed on the first run; the failure was a test that created the same album name three times (the new duplicate-name rule correctly answers 409), fixed in the test, file re-run 44/44. Full portal: **199/199**; `tsc -b` + `vite build` clean. Website hash unchanged. Details in section 5. |
| Security | **PASS WITH CONDITIONS.** Every new endpoint is server-authorised with the Phase 09 matrix (tested: collaborators, organisers, other workspaces, revocation); purge is owner-only, only for trashed photos, and needs the exact count; bulk never crosses events; no GPS is exposed; no photo, selfie or embedding goes to Groq. Conditions: no new penetration test; Phase 07 conditions stand (ClamAV not installed). |
| Storage compatibility | **PASS (local S3-compatible substitute and local disk).** No storage key or provider code changed; the new classic `relative_path` works on local disk; direct uploads unchanged. **Cloud providers were not run** (no live IDrive e2 / Backblaze, as instructed). |
| Production readiness | **NOT production-ready.** Unchanged blockers: no malware scanner installed, cloud unverified, no pen/load test, D3 legal review, register custody, HEIC unsupported. |

## 1. Phase 09 checkpoint (task 1)

* `afm` was at 0007 and consistent (`alembic check` clean, register reconcile clean: pending 0, invalid [], missing [], guests may enter).
* **Documentation discrepancy fixed:** the handoff still said Phase 09 was uncommitted and DB at 0006; it now says committed and pushed (`cf2e9a9`) and DB 0008.
* My API (8000) and worker were restarted on the final Phase 10 code after migrating; the owner's Vite (5173) was not touched.
* Backup before this phase's migration: `D:\qa_learning\Event_Photo_Platform\backups\afm_20261215-171527_rev0007.dump`, restored into a scratch database (same revision and row counts: 1 event, 1 user), scratch database dropped.
* **`D:\tmp_p9_final.txt` is NOT deleted.** My attempt to remove it was blocked by the safety check, so I left it. It is yours to delete if you agree it is the Phase 09 temp file.

## 2. Groq limits (task 2)

* Defaults now match the Free plan: application 8 requests/min, 80/day, 6,000 tokens/min, 150,000 tokens/day; workspace 10/day; user 2/min. Prompts are bounded and estimated before the call; reservations are atomic in the existing PostgreSQL `ai_usage` ledger; over budget -> deterministic local template with a notice. **No new enable/disable flag.**
* **The real key is parked:** its line in `backend/.env.local` is commented out with `# PARKED until the Groq Free plan is confirmed`. The effective runtime config has no key (checked programmatically; the value was never printed). To enable it after you confirm the Free plan, remove the prefix and restart.
* Tests and the browser processes cannot reach real Groq (a fake provider; a second guard refuses `groq.com` under pytest). **No live Groq request was made in this phase.**
* Smart organisation (tag suggestions) uses **local templates by event type only**; no photo, selfie or embedding is ever sent anywhere.

## 3. What was delivered

**Photo Drive** (event control center, `/app/events/{id}/photos`): library (All photos, Recent uploads, Favorites, Processing, Failed uploads, Hidden, Not in an album, Trash for writers) with live counts; collapsible album/folder tree; breadcrumbs; grid, list and masonry layouts; thumbnail-size slider; debounced server-side file-name search; filters (status, format, camera, tag, upload dates, favourites only); sort (shot time, name, capture date, size, upload time); URL-state views (shareable, back button works); selection toolbar; "select all N in this view" with explicit scope wording; context menus; drag photos onto an album/folder; loading, empty and error states; narrow-screen layout (library becomes a toggle below 1280 px).
**Albums and folders:** create, rename, reorder albums, nested folders, custom or automatic covers, accurate counts (trashed photos excluded, folders include sub-folders), duplicate names refused (case-insensitive, 409), cycle and cross-album moves refused, deleting an album keeps its photos, folder import keeps the hierarchy.
**Upload center:** floating dock on every event page; drag and drop, files or a picked folder; destination chooser; progress, speed and ETA; pause/resume/cancel/retry; duplicates; lanes Waiting / Uploading / Verifying / Processing / Ready / Failed / Quarantined / Cancelled; **a photo is never shown as ready before it is processed**; interrupted-session notice; warns before leaving. Classic (local-disk) uploads now keep sub-folders through a new `relative_path` field.
**Organisation:** favourites, tags (add/remove in bulk, local suggestions), hide/show to guests, move, trash, restore, purge. Bulk actions take `ids` **or** a filter `scope`, cap 2,000 ("Narrow the filters"), and report per-photo outcomes.
**Viewer:** previous/next, keyboard (arrows, +, -, 0, F, I, S), zoom/pan, fit, fullscreen, filmstrip, info panel (name, size, dimensions, format, upload date, status, album, guest visibility, tags, camera; **no GPS**), favourite, hide, move, tags, download original (writers), trash, set as cover.
**Processing center:** real counts, active uploads, oldest wait, worker running/not running (heartbeat every 10 s, alive under 45 s), plain-language failure reasons, retry one or all; polling only while something is pending, slower when the worker is down.
**Trash:** thumbnails, names, deletion date, original album/folder, server search, select all matching, bulk restore, **owner-only** purge with typed DELETE and the exact count; nothing is deleted automatically.
**Permissions:** per the Phase 09 matrix, enforced on the server; collaborators organise assigned events only; trash list and count are for owner/admin/photographer; revocation takes effect on the next call (tested).
**HEIC/HEIF:** evaluated and **not adopted** (section 7). RAW deferred.

## 4. Migration

`0008` (additive, applied to `afm`): `media_asset.favorite`, `media_asset.tags` + GIN index; `album.cover_asset_id`, `folder.cover_asset_id` (FK, ON DELETE SET NULL); table `worker_heartbeat`. Existing photos, albums and folders keep every id, status and key (tested with data: upgrade, downgrade, re-upgrade on a disposable database, plus the models-vs-migrations drift check). Procedure: verified backup -> scratch restore -> `alembic upgrade head` on `afm` -> `alembic current` = 0008 (head) -> `alembic check` clean. Downgrade (`alembic downgrade 0007`) loses only favourites, tags, custom covers and heartbeats.

## 5. Tests

* **Focused backend:** `tests/test_phase10_drive.py` 24 scenarios (filters, sort, pagination, nested folders, duplicate names, counts and covers, cycles, reorder, tree, album delete keeps photos, bulk move/hide/favourite/tag/trash/restore/purge incl. scope, cap, per-photo outcomes, owner-only purge with `confirm_count`, register consistency after purge, collaborator assignment and revocation, cross-workspace isolation, summary, local tag suggestions, processing center with a stale/alive worker, no GPS, unsupported formats, classic upload keeps sub-folders); migration `test_0008_*`; two new Groq budget tests in `test_phase9_events.py`.
* **Focused portal:** `src/test/phase10.test.tsx` 24 tests (model, library counts, server filtering/sorting, folders, bulk move with outcomes, select-all scope, trash scope, role differences, viewer/favourite, upload lanes never "Ready" early, destination and hierarchy, processing center, trash restore/purge); `trash.test.tsx` updated to the bulk API.
* **Milestone A regression (once, after all changes, local S3-compatible substitute `afm_s3` up):**
  * Backend full suite: **713 passed, 1 failed** in 11 min. The failure (`tests/uploads/test_direct_upload.py::test_u12_hostile_names_and_paths_are_neutralised`) is a test that created album "A" three times in a loop; the new duplicate-name rule correctly returns 409. Test corrected, file re-run: 44 passed. Not re-running the whole suite a second time, per the acceleration policy; no application code changed after the full run.
  * Portal full suite: **199 passed (15 files)**. Two earlier portal runs, made while the backend suite was using the CPU, timed out on a different test each time; the clean run passed everything, so I treat those as load, not defects.
  * `tsc -b` + `vite build`: clean (one existing >500 kB chunk warning, P8-12). oxlint: warnings only, pre-existing kind.
  * Website: file-set hash `44236a664d6c26240e86af9cabf923296f34a05152daed0e36f460db8d4f1819`, 77 files, **unchanged**.
* **Browser (real Chromium, disposable database `afm_p10walk`, own API/worker/Vite on other ports, deleted afterwards).** Journey: register a synthetic owner (`@example.com`) -> skip onboarding -> workspace home -> create event (wizard) -> Photo Drive -> upload a folder of 23 files (20 valid JPEGs with EXIF in nested folders, a broken JPEG, a HEIC placeholder, a text file) -> upload center ("20 ready, 2 need attention", text file skipped) -> processing page (worker running, all ready) -> albums with the Haldi / Mehendi / Stage folders and counts -> bulk favourite -> bulk tag -> tag filter -> viewer (keyboard, info, no GPS) -> trash -> restore -> narrow-width layout. **Not exercised in the browser:** team assignment and the collaborator view (covered by backend and portal tests), drag-to-album, album rename/duplicate dialog, owner purge dialog (portal tests cover them).
* **Smoke test on `afm`** (synthetic `smoke10-...@example.com`): register, logout, login, create event/album, three uploads, processing ready 3/3 with the worker alive, summary 3/3/0.

## 6. Defects found and fixed during this phase

1. **Classic uploads lost folder hierarchy** (local-disk storage falls back to the classic POST, which ignored `relative_path`). Added the field to the classic upload and to the portal sender. A second bug in the same fix: the upload path rolls back before writing the file, which discarded the freshly created folders; they are now committed first (test and browser verified).
2. **Photo viewer crashed the page in a real browser** ("destroy is not a function"): an effect returned the result of `scrollIntoView`. jsdom does not have the method, so no unit test could see it; fixed and re-verified in Chromium.
3. A pre-existing test relied on duplicate album names (section 5).

## 7. Supported formats and HEIC/RAW

* **Supported:** JPEG, PNG, WebP (decided by the bytes, not the extension), up to 100 MB each, pixel-bomb guard unchanged.
* **HEIC/HEIF: not adopted.** I inspected the `pillow-heif` 1.9.0 wheel: the source is BSD, but the **binary wheel is GPLv2** (it bundles libx265 GPLv2, libde265 LGPLv3, libheif LGPLv3) and needs Pillow >= 13. Shipping it would impose GPL terms on the product. Options for you: an LGPL-only libheif build without x265 (decode only), or a licence decision. Until then HEIC/HEIF are refused before any byte is stored, with the honest message "export as JPEG" (tested). **Camera RAW** is also refused with the same style of message; support is deferred (P6-B03).

## 8. Known limitations and deferred items

* A photo belongs to **one** album/folder (move semantics; no multi-album membership or smart albums) - P10-1.
* Masonry layout is not virtualised (grid and list are) - P10-2. Name uniqueness is app-level, not a DB index - P10-3.
* Trash list/count are not visible to collaborators and organisers (403) - P10-4. Worker health is one heartbeat table, no alerts - P10-5. Bulk cap 2,000 - P10-6. Tags are free text and not shown to guests - P10-7.
* Directory drag-and-drop works only where the browser exposes folder entries; the "Upload folder" picker is the supported route (P6-B04).
* No tus and no desktop sync (D5 stays open; multipart plus classic fallback was kept). Direct upload is still slower than classic on one machine (P6-B18).
* One synthetic smoke user, workspace and event remain in `afm` (`smoke10-...@example.com`); I did not delete them (not covered by an authorisation). Say so and I will remove them as in Phase 08.

## 9. Decisions made without explicit guidance

1. One canonical album/folder per photo (kept the existing model, no join table).
2. Trash/restore need a writer role (owner, admin, photographer); collaborators may organise (favourite, tag, hide, move) but not trash.
3. Purge: owner only, only photos already in the trash, `confirm_count` must equal the number of targets.
4. Bulk cap 2,000 per request with a clear message instead of silent truncation.
5. Worker is "running" if its heartbeat is under 45 s old.
6. A picked folder with no chosen album creates (or reuses) an album named after the folder.
7. Duplicate album/folder names are refused rather than auto-renamed.
8. HEIC not adopted for licence reasons (section 7).

## 10. State left running and reminders

* Running, started by me: API on port 8000 and one worker, both on the final Phase 10 code. Your Vite on 5173 is untouched. My disposable API, worker, Vite and database were stopped and dropped.
* **Decisions for you:** commit Phase 10 locally? (push only when you say); HEIC licence route (P6-B03); confirm the Groq Free plan and un-park the key (P9-2); delete `D:\tmp_p9_final.txt`; remove the synthetic smoke rows?
* Still open from before: **D1** accuracy test, **D3** legal review of the consent text, **D5** tus, **D6** real-phone selfie, backup retention and register custody (D8-P7), **ClamAV** (P7-1).

**STOP AFTER PHASE 10 - PROVIDE THE COMPLETION REPORT.**
