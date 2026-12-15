# Phase 12 - AI photo delivery integration and accuracy evaluation: completion report

Date: 2026-12-15. Committed and pushed to origin/main on the owner's instruction after this report was written. Nothing was deployed.
Backlog: `docs/roadmap/MASTER_PENDING_ITEMS.md` (Phase 12 limits are P12-1 to P12-8; D1 and P11-7 updated).

## Verdicts (given separately)

| Area | Verdict |
|---|---|
| Implementation | **COMPLETE for the Phase 12 scope**: AI Delivery control center (overview, needs attention, re-scan, exclude, guest-result totals, read-only thresholds) plus the local evaluation tooling. Limits in section 8. |
| Local integration | **PASS.** No migration (`afm` stays at **0009**, `alembic check` clean). API (8000) and worker restarted on the final code. Chromium walkthrough on a disposable database, desktop 1280x800 and mobile 390x844, found and fixed one real defect (section 6). |
| Focused testing | **PASS.** 23 new backend tests, 7 new portal tests; adjacent suites green; whole portal suite 227 passed (cheap, 21 s). No full backend regression (next due after Phase 14). |
| Security and privacy | **PASS.** Writers-only (collaborators and other workspaces get 404), no identities in guest totals, previews excluded, no new storage of selfies or faces, owner photos never copied or viewed by me (section 4). No new penetration test; Phase 07 conditions stand (ClamAV not installed). |
| Accuracy (D1) | **PARTLY DONE.** Face yield measured on 428 of your JPEGs (section 5). **True accuracy (false-match / miss rates) is NOT measured**: your folders are events, not people, so someone has to say who is who. Labelling takes ~10 minutes (section 5). **No threshold or quality-gate value was changed.** |
| Production readiness | **NOT production-ready.** Unchanged blockers: no malware scanner installed, cloud unverified, no pen/load test, D3 legal review, register custody, D1 labelled accuracy. |

## 1. Phase 11 checkpoint

* `main` = `origin/main` = `1a75ca3` (Phase 11 `5c6285a` plus its docs commit), tree clean at start. `afm` at 0009, one user. Website hash `44236a66...f1819` unchanged (re-checked at the end).
* The full regression was **not repeated**.

## 2. What was delivered

**Backend** (no schema change)

* `app/delivery.py`: one place that classifies every ready, non-trashed photo into exactly one of `excluded, waiting, failed, unscanned, no_face, no_usable, partial, scanned` (waiting = a queued/leased face job; failed = never scanned and the last job failed; no_face = zero faces found; no_usable = faces found but none passed the quality gate; partial = some passed). Also the readiness verdict, read-only thresholds, guest delivery totals and the shared `enqueue_scans` (the "enable face search" path now uses it too).
* `app/api/ai_delivery.py`, workspace writers only: `GET /api/events/{id}/ai-delivery` (summary), `GET .../attention?state=&offset=&limit=` (paged, thumbnail URL, plain reason, failure code), `POST .../rescan` (`scope` = `needs_attention` | `failed` | `unscanned` | `all`, or explicit `asset_ids`; 202 with `queued / skipped_waiting / skipped_excluded`; 409 when the event is archived or face search is off; 422 above 2,000 photos; audited `event.ai.rescan`). A re-scan uses a fresh job key, so an old "already done" job cannot block it, and a photo already waiting is not queued twice.
* Guest delivery totals (searches, found photos, found nothing, consents given/withdrawn) come from existing audit and consent rows: **counts only, no guest, selfie or photo identity**; photographer previews are excluded.
* Readiness verdicts: archived, off, empty, scanning, attention, ready. A photo with no person in it is normal and does **not** raise attention; but an event whose photos hold **no searchable face at all** is reported as "needs attention" (section 6).

**Portal**: the People page became the **AI Delivery** page (route and nav label unchanged) with tabs **Overview** (verdict, counts by scan result with "Show these", re-scan buttons with confirmation for "everything", what guests got, how matching decides: thresholds shown read-only with the note that they are untuned, D1), **Needs attention** (state filter, thumbnail, reason, "x of y faces usable", Re-scan, Exclude from face matching with confirmation) and **People** (the existing page, unchanged). Overview polls every 3 s only while photos are being prepared or scanned and stops by itself. States for face matching off, archived and nothing uploaded.

**Evaluation tooling** (private, offline): `backend/app/faces/evalkit.py` (pure measurement helpers) and `scripts/eval_events.py` with `scan` (folder-per-event layout; JPEG/PNG/WebP only; never copies photos) and `score` (reads your labels, reports pair and identification error rates with 95% Wilson bounds, for the production quality gate and for `min_face_px` 40/48/60/80; changes no setting). Outputs go only to the gitignored `data/eval/`.

## 3. Migration

None. `afm` remains **0009 (head)**; `alembic check` shows no drift.

## 4. Privacy handling of your pictures

* Your folder was read in place, read-only. Nothing was copied into the repo, `afm`, logs, reports or any external service. Outputs are in `data/eval/run1/` (gitignored, confirmed): `report.json` (aggregates), `faces.npz` (embeddings; private), `photos.csv` (file paths; private), `sheets/` (face contact sheets; private) and `labels.csv`.
* **I did not open any photo, crop or contact sheet** (they would be sent to the model) and only read the aggregate `report.json`. This report contains no names, file names or images. Event letters below follow scan order, not folder names.
* Synthetic photos only for the browser walkthrough. No Groq call, no paid or cloud service.

## 5. Accuracy evaluation (D1): what was measured

Scan of **428 JPEGs in 5 event folders** (YuNet 2026may + SFace 2021dec, production quality gate, 73.6 photos/minute on this PC, median 0.75 s and 95th percentile 1.44 s per photo). **372 files were not scanned**: 371 HEIC (Phase 20) and 1 video. Event B is therefore only 10 photos (its other 371 are HEIC), so it says almost nothing.

| | A | B | C | D | E | All |
|---|---|---|---|---|---|---|
| Photos scanned | 241 | 10 | 50 | 40 | 87 | **428** |
| Photos with no face | 12 | 4 | 0 | 2 | 9 | 27 |
| Faces detected | 469 | 12 | 380 | 362 | 170 | **1,393** |
| Faces kept by the quality gate | 359 (77%) | 11 | 296 (78%) | 175 (48%) | 111 (65%) | **952 (68%)** |
| Median faces per photo | 1 | 1 | 6 | 7 | 2 | |

* **Why faces are dropped** (a face can have several reasons): head turned 265, low detector confidence 171, too small (<60 px) 75, blurry 72. So the **head-turn and confidence rules cost far more faces than the size rule**.
* **`min_face_px` question (800 px group shots, D1)**: kept faces if the minimum were 40 / 48 / 60 (today) / 80 px = **967 / 964 / 952 / 927** of 1,393. Lowering to 40 px would recover only 15 faces overall (about +1.6%), 12 of them in the busiest event (D). On this set size is not the main loss; but it does show that in the dense event (D) 48% of faces are kept, so guests there would miss many photos.
* **Face size**: 883 of 1,393 faces are 200+ px, 234 are 120-200, 133 are 80-120, 68 are 60-80, 75 are below 60.
* **People grouping sweep** (`people_threshold` 0.35 - 0.55): the number of groups rises steadily with the threshold with no plateau (event A: 62 groups at 0.35, 132 at 0.45, 192 at 0.55; singletons 21 / 65 / 120 of 359 kept faces), so there is no value that is obviously "right" without labels. This is only a hint that at 0.45 the same person is often split into several groups (safe direction: fewer wrong deletions), not an accuracy number.
* **NOT measured**: false-match rate and miss rate. They need identities.

**What I need from you to finish D1 (about 10 minutes):** open `data/eval/run1/labels.csv` (60 groups, ids only) and the matching pictures in `data/eval/run1/sheets/` (one image per group, a row of face crops); write a name next to each id (the same name = the same person; leave blank, or write `skip` or `mixed`, when unsure). Then run, from `backend`:

```
.venv\Scripts\python.exe ..\scripts\eval_events.py score --out ..\data\eval\run1
```

That writes `labelled.json` (miss and false-match rates with confidence bounds for the current gate and for 40/48/60/80 px). Send me the numbers (not the images) and I will **propose** threshold changes in a later phase; nothing is changed automatically. Photos of people who did not consent should not be shared further than this PC.

## 6. Defects found and fixed during this phase

1. **Misleading "Ready to deliver"** (found in the browser walkthrough, tests passed): with 20 photos that all held no searchable face the page said "Every photo has been scanned. Guests can find their photos." Readiness now takes the face count into account (verdict "attention": "No photo has a searchable face yet, so guests will not find anything...") and a backend test covers it. The "20 photos scanned" label became "20 photos".
2. Attention cards were cramped (three columns beside the sidebar; buttons stacked): now two columns. On mobile the "Needs attention" tab wrapped onto two lines: now no-wrap. The tab badge no longer counts excluded photos.
3. `ruff format` on the whole `app` directory touched four unrelated files; I reverted them (git shows only the intended files).

## 7. Tests (actual results)

* Backend focused: `test_phase12_ai_delivery.py` (**16**: states incl. hidden/trashed/excluded, readiness, writers-only and 404 for collaborators/other workspaces, re-scan eligibility (off, archived, queued, excluded, cap, cross-event), fresh generation key, guest totals contain no identity and ignore previews, no searchable face) + `test_phase12_evalkit.py` (**7**: yield maths, histogram, grouping sweep, Wilson bounds, labelled metrics on synthetic embeddings) + `test_guest_search.py` + `test_people.py` + `test_phase11_guest.py` -> **90 passed** (before the last test was added); `test_events_albums.py` with the two Phase 12 files after the last changes -> 40 passed. `ruff check` and `ruff format --check` clean on the changed files.
* Portal: `phase12.test.tsx` (**7**: overview, off/archived, attention list and re-scan, exclude only after confirm, re-scan everything only after confirm, polling stops when done, People tab one click away); whole suite **17 files / 227 passed**. `pnpm exec tsc -b` clean, `pnpm build` clean (pre-existing large-chunk warning). `oxlint src`: warnings only (pre-existing).
* Browser (Chromium, synthetic photos, disposable DB `afm_p12eval`, dropped afterwards): Overview -> Needs attention (20 thumbnails loaded) -> Re-scan one photo (toast) -> Exclude with confirmation (counts updated, `Excluded` 1) -> People tab -> mobile 390x844 (no horizontal overflow). **Console errors: none.** Synthetic photos contain no faces, so every photo is "No face found": real-face states (scanned, partial, no clear face) are covered by backend tests with the scripted face engine, not by this walkthrough (P12-1).
* Website hash unchanged.

## 8. Known limitations

See P12-1 to P12-8. In short: the walkthrough used faceless synthetic photos; labelled accuracy waits for your labels; 371 HEIC files (87% of one event) are excluded until Phase 20; the check on guest "found nothing" is advisory only; thresholds are read-only (no tuning UI, on purpose until D1); no automatic re-scan when models change; the exclude action is one photo at a time (bulk through the Photo Drive); guest totals cover the whole event (no date range).

## 9. Decisions made without explicit guidance

* Scope = full control center (your answer), not a minimal status page.
* No threshold, quality-gate or model change; the control center **shows** them read-only.
* "No face found" does not raise attention by itself (group shots of scenery are normal) except when no photo at all has a searchable face.
* Re-scan reuses the existing job queue and cap of 2,000 per call; "re-scan everything" asks for confirmation.
* The People page stays as the third tab; route `people` and nav label kept.
* Evaluation tooling is a script, not an app feature (it reads your private folder).
* I did not look at your pictures; you do the labelling.

## 10. State left running

* `afm` at 0009. API (8000, PID 23900) and worker (PID 70568, launcher) run on the final Phase 12 code (one later comment-only edit in `events.py`). Logs in `D:\qa_learning\Event_Photo_Platform\backups\run\`. Your Vite on 5173 was not touched.
* My disposable stack (API 8012, worker, Vite 5199) was stopped by PID and `afm_p12eval` dropped. No account was created in `afm`.

## 10a. Follow-up the same day (after the owner labelled the groups)

* **Labelled accuracy (D1)**: you labelled the groups; `score` gave **210 faces, 21 people, 1,816 same-person pairs and 20,129 different-person pairs**. Pair-level results (95% bounds are in `data/eval/run1/labelled.json`):

| Match threshold | Same person missed | Different people wrongly matched |
|---|---|---|
| 0.30 | 0.6% | 7.9% |
| 0.35 (current default is 0.363) | 1.4% | 2.9% |
| 0.40 | 2.7% | 0.84% |
| 0.45 | 6.2% | 0.18% |
| 0.50 | 10.5% | 0.035% |
| 0.55 | 16.1% | 0.0% |

* Caveats: small sample; groups were formed automatically so same-person misses are under-counted; every labelled face was already 80 px or larger, so the `min_face_px` comparison (40/48/60/80) came out identical and says nothing. A guest sees a *photo*, so one wrong face among many in a group shot is enough to show a wrong photo: the real per-photo error is higher than the per-pair number.
* **Decision (owner, 2026-12-15): `match_threshold` raised from 0.363 to 0.40** (wrong matches fall roughly 3.5x, misses rise by about 1.3 points). Applied as `DEFAULT_MATCH_THRESHOLD` in `app/faces/embedder.py`; `AFM_MATCH_THRESHOLD` still overrides. Applies at search time, no re-scan needed. The quality gate and `people_threshold` (0.45) are unchanged.
* **ClamAV** installed locally (docker `afm_clamav`), `AFM_MALWARE_SCAN_MODE=required` set; EICAR test string detected; a clean synthetic file passes. Uploads now fail closed if the scanner is down. API and worker restarted (API PID 74236, worker launcher 16192).
* **Groq** un-parked on your approval; one small synthetic request answered. No photo, face or personal data is ever sent (text-only features).

## 11. Reminders

D1 labelling (section 5) - D3 legal review - D5 tus - D6 real-phone camera and install test - backup retention period - register custody - ClamAV not installed - live cloud certification not authorised - confirm Groq Free plan (P9-2) - `D:\tmp_p9_final.txt` still undeleted (yours to delete).

STOP AFTER PHASE 12 - PROVIDE THE COMPLETION REPORT.
