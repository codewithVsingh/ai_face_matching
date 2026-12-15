# UI/UX guidelines - upload, storage and processing screens (Phase 6 scope only)

This is **not** a platform-wide design system; that belongs to Phase 8 (portal architecture) and builds on the owner's existing portal refresh
(`docs/portal-ui-refresh/`, tokens in `portal/src/index.css`, shared components in `portal/src/components/ui/`). It records the rules the Phase 6 screens follow and
that were checked in a real browser, so later phases do not undo them. Competitor screenshots were used as functional references only
(`COMPETITOR_REFERENCE_MAPPING.md`); no branding or layout was copied.

## Principles for anything that moves photo bytes

1. **Say what is true, now.** A row is "Uploading", "Paused", "Verifying", "Processing", "Ready" or an explicit failure. Never show "Ready" before the server
   committed the photo (upload is only complete after `complete` returns), and never show a progress bar that implies processing is done when only the upload is.
2. **Failures name the cause and the next step in plain words**, not codes: "Only JPEG, PNG and WebP photos are supported." (HEIC/RAW), "Choose an album to import a folder into",
   quota ("not enough storage left"), "paused - tap to resume". Technical codes (`failure_code`) are for the log/API, not the main message.
3. **One file never blocks the rest.** A rejected or failed file is skipped, listed under a "Some files were not uploaded" notice, and the others continue.
4. **Pause/resume/cancel/retry are real controls with real effects** (cancel frees the reserved space; resume re-uses the server session and sends only missing parts).
5. **No hidden permanence.** The portal's photo delete says "Delete permanently" and "This cannot be undone". The soft-delete (trash) API exists but has no screen yet
   (P6-B04): until then do not add a "Trash" wording that the interface cannot honour.
6. **Show storage honestly:** used bytes in decimal units with the workspace total when a quota exists; reservations of in-flight uploads count. Do not show prices or plans (Phase 22).
7. **Unimplemented means invisible or clearly "not available"**, never a button that appears to work (roadmap rule).

## Behaviour verified in a browser (Chromium, synthetic images, local S3 substitute)

| Behaviour | Result |
|---|---|
| Several JPEGs at once; a 20 MB file goes as three parts, cross-origin, with the storage origin's CORS allowing PUT and exposing `ETag` | all reach "Ready", thumbnails render |
| Corrupt file named `.jpg` | server rejects at verification; row shows "Skipped: Only JPEG, PNG and WebP photos are supported."; reservation released |
| `.heic` file | refused in the browser before any bytes move, same sentence |
| Pause, cancel, resume | resumed upload completes; a canceled row sits under the "Some files were not uploaded" notice (see P6-B20: two rows for the same file share one server session, so canceling one cancels both - wording to polish) |
| Folder import without an album | blocked with "Choose an album to import a folder into"; with an album, nested folders are created and photos land in them |
| Storage footer | updates after uploads |
| Phone width (390 px) | no horizontal overflow; every control has an accessible name; progress bars are labelled; three live regions announce status; `lang="en"` set; no unlabeled images |

## Accessibility rules to keep

"Checked" means seen in the 390 px browser pass or in the source; "rule" means it is the standard to hold but was not separately measured.

- Every progress indicator is a `progressbar` with `aria-valuenow` and an `aria-label` made of its state and the file name ("Uploading IMG_0001.jpg", "Paused ...", "Checking ..."). *Checked (source + browser).*
- The queue summary is a polite `role="status"` live region. *Checked (source; three live regions counted in the browser).* Errors must not rely on colour alone. *Rule.*
- Interactive targets are at least 24 px (WCAG 2.2 AA 2.5.8) and keyboard operable. *Rule; the only small targets the browser pass found were the hidden file inputs and the skip link.*
- File names are user data: rendered as text (React escapes them), truncated visually. *Checked (source).*

## Not covered by Phase 6 (open)

Native assistive-technology review, real-phone camera/upload checks (D6, P6-B15), drag-and-drop of whole directories (P6-B04), a trash/restore screen, and a
platform-wide visual system.
