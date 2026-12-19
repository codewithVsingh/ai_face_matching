# Phase 26 completion report: design templates, watermark presets, a wider look catalogue

Date: 2026-12-19. Second phase of the competitor-gap programme (Phase 25 was gallery access controls). One additive migration, `0032_design_templates_presets` (`afm` is now at `0032`; backed up first as `D:\qa_learning\Event_Photo_Platform\backups\afm_20261219_0953_rev0031_pre0032.dump`, 90 data tables listed on restore check; the downgrade to `0031` and back up to `0032` was run on the test database and worked; every test run also upgrades an empty database to head).

**Numbering note:** "Phase 24" is still the public website and stays last (owner decision). `website/` was not touched.

## Built

| Area | What | Gap id |
|---|---|---|
| Design templates | A workspace keeps named gallery looks. "Save current look as template" on the Gallery design page; "Apply to draft" copies a template into any event's **draft**. The event keeps its own cover photo and framing, headline, description and featured sets; guests see nothing new until the photographer publishes. Rename, delete, 30 per workspace, names unique (case-insensitive) | B1 |
| Wider catalogue | Themes 6 to **12** (Linen, Noir, Botanical, Terracotta, Harbour, Festival: our own names, each with a light and a dark palette), cover layouts 4 to **7** (Framed, Stacked, Banner), heading fonts 5 to **11** and body fonts 3 to **6** (Lora, Libre Baskerville, Montserrat, Bodoni Moda, Josefin Sans, Work Sans, Manrope; all SIL OFL, loaded only when a gallery uses them), new **photo size** (small, medium, large) and **space between photos** (tight, normal, wide), six ready-made accent colours. Medium and normal change nothing: an undesigned gallery looks exactly as before | B2 |
| Watermark presets | A workspace keeps named watermark setups (text position and strength, distance from the edge, the workspace logo or none, optionally the text). "Save current setup as preset", "Apply to this event" (copies the values into the event), rename, delete, 30 per workspace. One preset can be the **default for every new event** | B3 |
| Finer watermark | Text can sit on any of the **nine grid spots** (a 3 x 3 picker beside the list), tiled, or on a soft **strip along the bottom edge**; a **distance from the edge** slider (automatic by default). The live preview on a made-up picture follows | B3 |
| Watermark step | A line beside the upload buttons in Photo Drive: which watermark guests see, a preset chooser with Apply, and the sentence "Applied when guests view; your originals are never stamped." (The stamp is laid over the web-size photo when a guest looks, so nothing is baked in at upload; choosing it before or after uploading is the same) | B4-lite |

Design points: templates and presets are **copies**, so editing or deleting one never changes a gallery that already used it. A template is validated by the same model as a design (unknown keys refused, no HTML, CSS or URLs). A preset cannot hold a sponsor logo (a sponsor belongs to one event). The audit trail records that a template or preset was saved, applied, renamed or deleted, never its name or text. Default values (no padding, tiled text, medium size, normal gap) render byte for byte what every event had before (existing tests prove it).

Files: backend `gallery_design.py` (catalogue, `TEMPLATE_FIELDS`, `apply_template`), `api/design_templates.py`, `api/design.py` (`apply-template`), `watermark.py` (nine spots, band, padding), `watermark_presets.py`, `api/watermark_presets.py`, `api/sponsors.py`, `api/events.py` (default preset on create), `guest_view.py`, `models.py`, migration `0032`; portal `features/gallery/TemplatesCard.tsx`, `themes.ts`, `fonts.ts`, `GalleryHero.tsx` styles in `guest.css`, `features/overlay/WatermarkPresets.tsx`, `pages/app/EventDesign.tsx`, `EventSponsors.tsx`, `features/drive/PhotoDrive.tsx`.

## Checks

| Check | Result |
|---|---|
| New backend tests | 20 in `tests/test_phase26_templates.py` (catalogue values saved and old designs still load; template keeps the look and drops event-own parts; apply changes the draft only and keeps the event's own headline, description and cover framing; delete or rename never changes a published gallery; names, limit of 30, no HTML or unknown keys; permissions and other-workspace refusal; audit holds no names; preset copies into the overlay; text-less preset keeps the event's text; no sponsor logo and a workspace logo is required; default preset on new events with one default only; a missing logo never blocks a new event; all 11 text positions render and differ; padding moves the stamp and the default stays byte-identical; the guest session carries size, gap, theme and cover) |
| Adjacent backend tests | design, galleries, sponsors and overlay, watermark, events, guest, Phase 25 access, workspace: **211 passed** (one run before the last change); after it, design + galleries + guest + new file: 80 passed. One existing test that pins the exact guest design was updated for the two new default fields |
| New portal tests | 18 in `phase26.test.tsx` (12 themes and 7 covers and fonts drawable, accent presets readable, size and gap painted only when not the usual, three new covers render, templates list/apply/ask before replacing unsaved changes/save/rename/delete, size/gap/accent saved in the draft, presets apply/save without sponsor logo/set default, 3 x 3 spot picker and distance, no distance control for tiled or strip, the Photo Drive line) |
| Adjacent portal tests | phase 5 to 18, 25 and guest: 332 passed together with the new file; the six new themes also pass the existing contrast test (ink 7:1, muted 4.5:1, white on the buttons 4.5:1) in light and dark |
| `tsc`, `ruff`, `oxlint` | clean (oxlint: warnings of the kind the project already has) |
| Migration | applied to `afm`; API (51328) and worker (64644) restarted on the new code, owner's Vite server untouched |
| **Browser walkthrough** (Chrome, 1400 and 390 wide, synthetic data) | Festival theme + Banner cover in the editor preview and on a **real guest page**; template saved, then applied to a second event as a draft (published stayed empty), then published and opened as a guest; large photos and wide gap reached the guest (13.5 rem tile, 16 px gap, one column on a phone); watermark text on "bottom left" with a 10 % distance and on the strip; preset saved, made default, a **new event started with it**, and applied from the Photo Drive line; Framed and Stacked covers; the unsaved-changes guard fired when leaving the editor |

**The walkthrough found one real defect:** the guest session left out the new size and gap fields (a response model listed fields by hand), so guests would never have seen them. Fixed and covered by a test.

## Not verified or not built, honestly

* Not clicked through: rename and delete inside the manage lists, the "include my watermark text" box, every one of the 12 themes by eye in light and dark (all 24 palettes pass the contrast test), the Stacked cover on a phone. Please try the Gallery design and Sponsors & branding pages once.
* Text watermarks need the Prime plan (existing rule); to try them I put my synthetic walkthrough workspace (`walk26@example.com`) on the `prime` plan by hand in `afm`. It can be deleted.
* Templates and presets are shared by the whole workspace; anyone who may manage design (templates) or sponsors and overlay (presets) can save, rename or delete them. Confirm in D23.
* A preset that only draws text shows nothing on an event with no watermark text; the Photo Drive line says so.
* **No drag-to-place editor and no per-photo watermark** (on the gap list, none promised). The folder cover and the quick-share link per photo were built afterwards, see Phase 26.1 below.
* A watermark deters casual reuse; it cannot stop a screenshot. Originals and the photographer's own views are never stamped.
* Rolling the code back would show a gallery that uses a Phase 26 value in the classic look (the existing fallback), without losing data.
* Wording on the new cards and the six new theme names are my draft (D23).

## Phase 26.1 (added 2026-12-19, owner request): folder cover and a quick-share link per photo

**Folder and album cover from any view.** "Set as folder cover" and "Set as album cover" now appear on a photo's menu (and in the full-screen viewer) for the folder and album that photo is in, also from All photos, Search or a filter. Before, they worked only while browsing inside that folder or album. No server change: the existing cover calls already require the photo to be in that folder or album.

**Quick-share link per photo.** Right-click a photo (or open it) and choose "Share this photo…": a dialog gives a link that opens only that photo, with Copy, WhatsApp, e-mail and a QR code, and a switch to let guests download it (needs the download permission).
* `POST /api/events/{id}/assets/{asset_id}/quick-share` (permission `links.create`, `links.download_toggle` for a download link). Asking again for the same photo and download choice returns the same link, so repeated taps never pile up links; a revoked or expired one is replaced.
* Stored as an ordinary link with a new `access_grant.asset_id` (migration **0033**, additive; one scope per link is enforced by the database: album, collection or photo, never two). Every place that decides what a link may show (photo lists, previews and downloads, counts for new-photo alerts, face-search scope) now passes the photo too.
* The event's own access rules still apply to the link: PIN to open, PIN to download, closing date, view only. A photo in a private set, a hidden photo, a processing photo, a trashed photo or an archived event is refused. Deleting the photo ends its link.
* Guests on such a link land straight on the photo; the menu shows only Photo, Downloads (if allowed), Private access and Help; no albums or event home. The staff Sharing tab lists it as "One photo" with the label "Photo: <file name>", so it can be revoked there.
* Checks: 9 backend tests (`test_phase261_quick_share.py`), 7 portal tests (`phase261.test.tsx`); 227 adjacent backend tests (guest, access controls, collections, galleries, proofing, downloads) and 307 adjacent portal tests pass. Real browser: made the link from the Photo Drive, opened it as a guest, it showed only that photo. Migration backed up first (`D:\qa_learning\Event_Photo_Platform\backups\afm_20261219_1040_rev0032_pre0033.dump`) and applied to `afm`.
* Not checked: the download switch and a PIN-protected event through the real browser (covered by tests only), the revoke path from the Sharing tab by hand, a phone width.
* Limit: a quick link shows one photo; the "Photos" page of the guest still calls it "Shared photo". Per-photo PIN is not built (P25-4).

STOP AFTER PHASE 26
