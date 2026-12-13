# Open decisions and deferred items

Things that need a human decision, real data, or legal input - collected so they are not lost.
Claude is asked to **re-surface this list at the start of every phase, before any push, and before
anything "commercial"**. Tick items off (and date them) as they are settled.

## Needs you (decision or action)

| # | Item | Why it is open | When to revisit |
|---|---|---|---|
| D1 | **Consented-photo accuracy test** (deferred by you). Put ~20-50 photos in `data/eval/<person>/...` (gitignored): group shots, low light, glasses; **everyone consented, no minors**. Then run `scripts/eval_faces.py`. | The match threshold (`match_threshold`, SFace default 0.363), the quality gate (`min_face_px=60`, `min_det_score=0.8`, `max_yaw_ratio=0.5`, `min_sharpness=15`) and the selfie rules are **untuned starting points**. Phase 1 only had 3 people / 8 photos - explicitly *not* a validation. In 800 px group shots 35 of 55 faces were skipped as too small (<60 px): decide whether to lower `min_face_px`. The photographer UI now shows this ("0 of 4 faces" on a group shot), so you will see it in practice. | Before showing the product to real guests; before any accuracy claim |
| D2 | **Bystander faces.** Withdrawing consent deletes the guest's own match list and stops their searches; it does **not** delete face vectors of people in the photographer's photos. | Removing "their" vectors safely needs a *verified* opt-out flow; otherwise anyone with a link could delete someone else's vectors. The owner's `face_search_enabled` switch is the event-wide control. Decide: verified opt-out ("exclude my face") flow, retention limits, or leave as is. | Phase 5 (retention/deletion), and before commercial use |
| D3 | **Consent notice wording** (`backend/app/consent.py`, version `2026-12-v1`) is a draft. | Needs legal review for the places you operate (India DPDP, GDPR, ...). Changing the text means bumping `NOTICE_VERSION` (guests are asked again). | Before any commercial launch |
| D4 | **Guest downloads** are the EXIF-stripped *preview* (max 1920 px), not the full-resolution original. | Full-res originals / ZIP are a Phase 5 decision (strip metadata on export? watermark? size caps?). | Phase 5 |
| D5 | **Resumable uploads (tus/tusd)** deferred. Phase 4 ships multi-file upload with progress, concurrency and retry on the existing endpoint. | tusd adds a service + auth hooks; worth it once uploads of many/large files over flaky links matter. | Phase 6 (with storage adapters) or earlier if uploads fail in practice |
| D6 | **Try the selfie camera on a real phone.** The website's "Use camera" path (getUserMedia) could not be exercised in the automated browser (no camera); only the upload path was tested end to end. | Needs a real device over HTTPS or `localhost` (browsers only allow the camera on a secure origin). Check: permission prompt, front camera, capture, the stream stopping afterwards, and what happens when permission is refused. | Before showing the site to real guests |

## Before any commercial launch (all still open)

- **Model provenance:** audit the training-data licensing/provenance of YuNet and SFace (the OpenCV Zoo licences are permissive, the training data was not audited). InsightFace weights are non-commercial: benchmark only, never ship.
- **Law:** India DPDP (in force 13 May 2027 per the research), plus any other jurisdiction; controller/processor roles; retention; age handling.
- **Security:** independent penetration test; move login/guest rate limiters from in-memory to a shared store (they are per process); DB-backed throttling.
- **Test-data hygiene:** adults who consented only; no minors.

## Known limits (not decisions, just so they are visible)

- Rate limiters are in memory and per process (single API process only).
- HEIC/RAW photos are not accepted yet (JPEG/PNG/WebP only).
- Guest sessions last 24 h; after expiry the favourites are gone (config: `guest_session_hours`).
- The face engine runs serialised inside the API process (fine for one box).
- Uploads are single requests per file (no resume) - see D5.
- Entering a second link in the same browser ends the first guest session (one guest session per browser, by design).
- Testing gaps: the browser walkthrough was done by hand through a scripted browser; there is **no automated end-to-end suite yet** (Phase 7) and **no automated accessibility scanner** has been run (only manual checks: labels, focus, roles, keyboard, overflow at phone width).
- The draft consent text is long; on a phone it is a wall of text. Shortening it belongs with the legal review (D3).

## Standing rules (settled, do not re-litigate)

- A face match only *ranks* photos a guest may already see; it never grants access.
- Search is event-scoped; no cross-event/global identity index.
- Selfie is never stored; embeddings are event-local, model-versioned, deletable.
- AGPL reference repos (Immich, PhotoPrism, Ente, Photoview): read for ideas, reimplement, never paste code. Log anything copied from MIT/Apache repos in `docs/THIRD_PARTY_NOTICES.md`.
- Git: nothing is pushed without your explicit OK.
