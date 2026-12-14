# Open decisions and deferred items

Things that need a human decision, real data, or legal input - collected so they are not lost.
Claude is asked to **re-surface this list at the start of every phase, before any push, and before
anything "commercial"**. Tick items off (and date them) as they are settled.

## Needs you (decision or action)

| # | Item | Why it is open | When to revisit |
|---|---|---|---|
| D1 | **Consented-photo accuracy test** (deferred by you). Put ~20-50 photos in `data/eval/<person>/...` (gitignored): group shots, low light, glasses; **everyone consented, no minors**. Then run `scripts/eval_faces.py`. | The match threshold (`match_threshold`, SFace default 0.363), the **people-grouping threshold** (`people_threshold`, 0.45, used by the photographer's People tab), the quality gate (`min_face_px=60`, `min_det_score=0.8`, `max_yaw_ratio=0.5`, `min_sharpness=15`) and the selfie rules are **untuned starting points**. Phase 1 only had 3 people / 8 photos - explicitly *not* a validation. In 800 px group shots 35 of 55 faces were skipped as too small (<60 px): decide whether to lower `min_face_px`. The photographer UI now shows this ("0 of 4 faces" on a group shot), so you will see it in practice. | Before showing the product to real guests; before any accuracy claim |
| D2 | **Bystander faces - decided (Phase 5), with limits.** Chosen: *photographer-mediated removal*. A person asks the photographer; the photographer finds them in the **People** tab and deletes their face data (and can hide their photos). Per photo there is also a "don't match faces in this photo" switch. | Withdrawing consent still only deletes the guest's own match list (a self-service "delete my face from the event" would let anyone with a link delete someone else's vectors). **Still open:** (a) there is no self-service or verified opt-out; (b) a removed face is remembered only as a *box on that photo*, so the same person in a *different* photo is not covered, and a re-uploaded copy with different bytes is re-indexed from scratch; (c) people groups use `people_threshold` (0.45), **untuned** - see D1; wrong groups would delete the wrong faces, which is why the UI shows the photos first. | Before real guests; again before commercial use |
| D3 | **Consent notice wording** (`backend/app/consent.py`, version `2026-12-v1`) is a draft. | Needs legal review for the places you operate (India DPDP, GDPR, ...). Changing the text means bumping `NOTICE_VERSION` (guests are asked again). | Before any commercial launch |
| D4 | **Guest downloads - decided (Phase 5).** Per link: *web size* (the 1920 px preview, stamped with the event watermark if set) or *original* (full resolution, **every metadata block cut out losslessly**, never watermarked). Guests can also ask for a ZIP (built in the background, deleted after 24 h or when their access ends). | Original-quality downloads give a guest the photographer's full-resolution file: that is the point of the option, but it is a business decision per link, so it defaults to web size. The stripper is an allow-list that fails closed (a file it cannot prove clean is not handed out). **Still open:** limits (`export_max_files` 1000, `export_max_bytes` 2 GiB per guest ZIP, 3 active ZIPs per guest) are guesses; HEIC/RAW are not accepted yet so are not exported. | When you see how guests use it |
| R1 | **Retention - decided (Phase 5).** Manual only: the owner archives (closes the event, deletes its face vectors and ZIPs) and may then delete the event for good by typing its name. Every deletion leaves a *tombstone* (what, who, when, counts - no photos, no biometrics) and the stored files are removed by a retrying queue. There is **no scheduled auto-delete**. | A policy such as "delete events 12 months after the date" is a business/legal choice; the pieces for it exist (archive purge + delete), only the scheduler is missing. Decide with the consent-text review (D3). | With D3 / before commercial use |
| D5 | **Resumable uploads (tus/tusd)** deferred. Phase 4 ships multi-file upload with progress, concurrency and retry on the existing endpoint. | tusd adds a service + auth hooks; worth it once uploads of many/large files over flaky links matter. | Phase 6 (with storage adapters) or earlier if uploads fail in practice |
| D7 | **Accept the EventLens V4 look and photos** (2026-12-14). The blue, the logo and the name are provisional, and the whole site's photography is three synthetic scenes cropped many ways (the mosaics visibly repeat). Also: self-host the Inter font (`@fontsource-variable/inter`, SIL OFL) so the type looks as designed on every device. | Brand identity, photo rights and a new dependency are your calls. See `docs/website-eventlens-v4.md`. | Before showing the site to anyone outside, and before any public launch |
| D6 | **Try the selfie camera on a real phone.** The website's "Use camera" path (getUserMedia) could not be exercised in the automated browser (no camera); only the upload path was tested end to end. | Needs a real device over HTTPS or `localhost` (browsers only allow the camera on a secure origin). Check: permission prompt, front camera, capture, the stream stopping afterwards, and what happens when permission is refused. | Before showing the site to real guests |

## Before any commercial launch (all still open)

- **Model provenance:** audit the training-data licensing/provenance of YuNet and SFace (the OpenCV Zoo licences are permissive, the training data was not audited). InsightFace weights are non-commercial: benchmark only, never ship.
- **Law:** India DPDP (in force 13 May 2027 per the research), plus any other jurisdiction; controller/processor roles; retention; age handling.
- **Security:** independent penetration test; move login/guest rate limiters from in-memory to a shared store (they are per process); DB-backed throttling.
- **Test-data hygiene:** adults who consented only; no minors.

## Known limits (not decisions, just so they are visible)

- Rate limiters are in memory and per process (single API process only).
- Watermark text can only use Latin letters, digits and common punctuation (the built-in font has no other scripts), up to 60 characters.
- A guest's original download and a ZIP read the whole file into memory (fine at 100 MB uploads, revisit with the S3 adapter).
- A photo deleted while the worker is still writing its thumbnails can leave an orphaned derivative file (tiny window; not tracked by a tombstone).
- The People tab recomputes groups on every open (nothing stored, on purpose); it is fine for thousands of faces, not for hundreds of thousands.
- Exports are removed 24 h after they are ready (`export_ttl_hours`), by the worker's 30-second sweep; if the worker is not running they linger but can no longer be fetched once expired or once the guest's access ends.
- HEIC/RAW photos are not accepted yet (JPEG/PNG/WebP only).
- After a photographer deletes a person's face data, the photo tile reads "0 of N faces" like any photo whose faces were too small or unclear; the tile cannot tell the two apart (the removed spots are kept only as plain rectangles).
- The deletion record of a permanently deleted event does not keep the event's name (on purpose: the name goes with the event), so it reads "An event (its name was removed with it)" with the date, photo count and who deleted it.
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
