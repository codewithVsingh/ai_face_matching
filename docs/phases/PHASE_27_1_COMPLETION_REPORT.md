# Phase 27.1 completion report: guests add their own photos (held for approval)

Date: 2026-12-19. Follow-up to Phase 27 at the owner's request ("plan this to implement"). One additive migration, `0035_guest_uploads` (`afm` is now at `0035`; backed up first as `D:\qa_learning\Event_Photo_Platform\backups\afm_20261219_1210_rev0034_pre0035.dump`, verified by listing it; downgrade to 0034 and upgrade proven on `afm_test`).

**Owner answers used (2026-12-19):** every guest photo is held for the studio's approval first; only links with "allow uploads" switched on take photos.

## Built

| Area | What |
|---|---|
| Per-link switch | New link dialog: "Let guests add their own photos" (unticked); a switch on every active link in the Sharing table ("Guests add photos"); shown in the link's details. Not offered on one-photo (quick-share) links, collection links or proofing links; the server refuses those too. A replaced link keeps the choice. |
| Guest page | "Add photos" in the guest menu only on links that allow it. The guest ticks "I took these photos or have the right to share them" on every visit, picks files, each is sent in turn with its own result ("Sent for review" or the reason), then "Thanks. The host will review your photos." The Help page gains a line. |
| Guest endpoint | `POST /api/guest/uploads` (one file). Same ingest as the staff upload (type sniff, duplicate check, workspace storage quota, plan Frames, object write; malware scan and thumbnails by the worker): the staff route and this one now share `ingest_original()` in `app/api/assets.py`. |
| Always held | A guest photo is created pending and hidden whatever the event's own approval setting says, so no guest list, preview, download, ZIP, search or portfolio shows it. Approve shows it; Reject moves it to the trash (restorable). |
| Faces only after approval | The worker makes thumbnails but does not face-scan a waiting guest photo; approving queues the scan. |
| Studio queue | "Needs approval" lists guest photos as "Guest upload (link label)" and the page text says guest photos always wait there. |
| Limits | 25 MB a file, 20 photos per guest visit (rate counter on the guest session; 60 a day per client IP), 500 guest photos per event (settings `guest_upload_*`). A full workspace or plan limit answers "This gallery is not taking more photos." without saying why. |

## Privacy

* A photo keeps only `source_grant_id` (the link) and `uploaded_by = NULL`. No guest id, session, name or address is stored with it; the audit row has no actor. If the link is deleted the photo stays and the field is cleared.
* A duplicate of an existing photo answers like a new one, so a guest cannot probe what is in the gallery.
* Staff previews, one-photo links and proofing client links never take uploads.
* Guest photos use the studio's storage and Frames; removal requests work as for any photo.

## Checks

* Backend `test_phase271_guest_uploads.py`: 14 tests (switch off refuses; held, hidden and unscanned; approve then scanned and visible; reject trashes; event cap; size, type and empty file; duplicate; quota or plan refusal leaves nothing behind and reveals nothing; preview, one-photo and proofing links; album link files into the album; switch change and replace; revoked link; no person column, link deleted keeps the photo, no actor in the audit; staff upload unchanged). Adjacent: 252 backend tests (uploads, review, guest, quick share, gate, QR, access) pass; one process-kill timing test failed under load and passed when rerun alone.
* Portal `phase271.test.tsx`: 7 tests; 115 adjacent portal tests pass; tsc and ruff clean; oxlint only old warnings.
* **Real browser** (Chrome via the dev server): made a link with the box ticked, opened it as a guest, "Add photos" appeared, ticked the sentence, sent two photos ("Sent for review"), the guest still saw only the one approved photo; the studio queue showed both as "Guest upload (Family)"; approved one (guest sees it; `faces_indexed` is empty before approval and 0 after, so the scan ran only then) and rejected the other (trashed, never scanned).
* Not clicked: phone width, a PIN-protected gallery together with uploads, a photo with real faces (that path is covered by the test engine only).

## Not built or limits (honest)

* No per-guest upload history, no "my uploads" list for the guest, no contributor album, no bulk "remove everything from this link" (the link id is stored so it can be added).
* Storage is charged when the photo arrives, not when it is approved; rejected photos sit in the trash until purged.
* If an approval lands in the instant a photo is still being processed, its face scan may be missed; the AI Delivery page's "scan faces" finds such photos.
* Wording and limits are my drafts: new decision **D25**.
* My synthetic workspace (`walk26@example.com`) now also has the throwaway event "Guest photos walk" with a link that takes uploads.

STOP AFTER PHASE 27.1
