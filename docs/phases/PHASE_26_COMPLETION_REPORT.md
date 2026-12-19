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
* **No drag-to-place editor, no per-photo watermark, no "folder cover", no staff quick-share link per photo** (all on the gap list, none promised).
* A watermark deters casual reuse; it cannot stop a screenshot. Originals and the photographer's own views are never stamped.
* Rolling the code back would show a gallery that uses a Phase 26 value in the classic look (the existing fallback), without losing data.
* Wording on the new cards and the six new theme names are my draft (D23).

STOP AFTER PHASE 26
