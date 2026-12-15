# Phase 15 - Premium galleries and event customization: completion report

Date: 2026-12-16. Built and tested locally. **Not committed and not pushed** (you commit when you say so). Nothing was deployed and no real e-mail was sent; the browser walkthrough used a disposable database, synthetic photos with no faces and `@example.com` only.
Backlog: `docs/roadmap/MASTER_PENDING_ITEMS.md` (closed: P10-1; reduced: P10-7, P13-2 re-phased; new limits P15-1 to P15-9). Decisions: `docs/OPEN_DECISIONS.md` (**D12** new).

## Verdicts (given separately)

| Area | Verdict |
|---|---|
| Implementation | **COMPLETE for the agreed scope**: a theme library (classic + Fine Art, Cinematic, Modern Corporate, Wedding Editorial), cover layouts, grid / masonry / editorial photo layouts, bundled open fonts, brand/accent colour, descriptions, slideshow, share-button control, **draft vs published design**, collections (hand-picked, by tag, featured, **private**), links made for one collection, standalone galleries, and an editor with mobile / tablet / desktop previews. Not built: section 8. |
| Local integration | **PASS.** Migration **0011** applied to `afm` after a verified backup (section 3); the dev API (8000) and worker were restarted on the final code. Chromium walkthrough on a disposable stack at 1280, 820 and 390 px (section 4). |
| Focused testing | **PASS.** 62 new backend tests, 58 new portal tests, plus the adjacent suites (section 5). |
| Full regression | **NOT RUN, by your rule** (next after Phase 18). The adjacent suites that touch the changed code were run instead (section 5). |
| Security and privacy | **PASS for what can be tested here** (section 6). The private-collection rule is enforced in one SQL place and proven with a matrix over every guest surface. No new biometric data; no free HTML, CSS or URL is ever stored in a design. |
| Visual quality | **PASS on a desktop browser at three widths**; **real phone and print not checked** (D6 still open). Fonts are open-licence and self-hosted; the licence check is yours (**D12**). |
| Production readiness | **NOT production-ready.** Unchanged blockers: no real mail provider, ClamAV is a local container only, cloud unverified, no pen/load test, D3 legal review, register custody. |

## 1. Phase 14 checkpoint

`main` = `663c551` (Phase 14 `e970bd3` and the docs commits are pushed up to `35e6201`; `663c551` is a docs-only commit; it is already on `origin/main`). Tree clean at the start; `afm` at 0010; website hash `44236a66...f1819` (re-checked at the end: **unchanged**).

## 2. What was delivered

**Data (migration 0011, additive)**
* `event.kind` (`event` default, or `gallery`), check constraint.
* `gallery_design` (one row per event, created when first saved): `draft`, `published`, `previous` as JSON, `version`, who/when saved and published.
* `collection` (event-scoped: title, description, `kind` manual or tag, `tag`, `private`, `position`, `cover_asset_id`) and `collection_item` (composite foreign keys to the event's own photos, so a photo of another event cannot be added).
* `access_grant.collection_id` (a link made for one collection; cannot be combined with an album) and `access_grant.preview_draft` (a preview session that reads the draft).

**Design and draft / publish (`app/gallery_design.py`, `app/api/design.py`)**
* A design is a **strict schema, not free-form**: theme, cover layout, headline (<= 120), description (<= 1500, plain text), heading and body font (allow-lists), accent `#rrggbb`, light/dark/theme mode, photo layout, "let guests switch layout", show date / location, slideshow on/off and 3 to 10 seconds, Share button on/off, up to 6 featured collections, cover photo. Unknown fields are refused. No HTML, CSS or URL can be stored.
* **Guests only ever read the published snapshot.** A gallery that was never published renders exactly as before (classic). A preview session started with "Open draft as a guest" reads the draft and the preview bar says "Draft preview". Save draft, **Publish** (asks first), **Discard**, **Restore previous version** (the first publish can be undone back to the built-in look). Needs `settings.manage` (owner, admin, photographer). Audit rows carry no content.
* **Who may open the gallery is not versioned**: links, private collections, hide and trash take effect immediately (the editor says so).

**Collections and the private rule (`app/collections.py`, `app/api/collections.py`)**
* Create, edit, delete, reorder (max 50 per event); add / remove photos (idempotent, same event only); Photo Drive bulk action **Collection...** (add / remove), a Collection filter, and "Open in Photo Drive". **By tag**: every photo carrying the tag is in it; guests never see the tag text.
* **Private collection**: a photo that is in *any* private collection of its event is visible **only** through a link made for a private collection that holds it. Event-wide and album links never see it; a link for a public collection never reveals a photo that is also in a private one. The rule lives in `guest_deps.visible_filter / scope_filter` (correlated SQL `EXISTS`) and every guest surface goes through it.
* Guests never learn that a private collection exists: the list shows only collections with at least one visible photo, and asking for one the link cannot open answers 404 like a missing one.
* Permissions: assigned collaborators can build public collections; making a collection private or public, deleting one, changing the tag of a private one, or removing a tag that backs a private collection is for workspace writers only.
* Deleting a collection ends the links made for it (the same revoke path as deleting an album, recorded in the deletion register with reason `collection_deleted`).

**Standalone galleries**: the same engine with `kind = gallery` ("same engine, new kind", your decision). Face matching cannot be turned on (409); a **Galleries** page (the menu item is real now) with a short "New gallery" form; the control centre says "Gallery control center", has no AI Delivery tab, and the app shell shows Galleries as the current item. The dashboard counts galleries apart from events; the Events page lists events only. A gallery is still an event record underneath (documented honestly, no second storage or access model).

**Guest portal**: new design layer on `.guest-root` (CSS variables, `data-theme`, `data-mode`; classic + light writes **no** variables so undesigned galleries are unchanged), four cover layouts, **container queries** (layouts follow the page width, not the window), editorial layout (a magazine rhythm), a grid / masonry / editorial switch remembered per gallery, featured collections on the home, a **Collections** page and menu item (only when the link can open some), a notice when the link opens a single collection, full-screen viewer **slideshow** (play / pause, wraps, stops when the guest takes over, pauses in a hidden tab or when zoomed, no cross-fade for people who ask for less motion), and a Share button that follows the design.

**Fonts**: Playfair Display, Cormorant Garamond, Oswald and Source Serif 4 (Inter was already bundled), all **SIL OFL 1.1**, self-hosted through `@fontsource-variable/*` packages, loaded lazily only for a gallery that uses them (the build shows them as separate files); no font CDN, nothing sent to a third party; the CSP already allows `font-src 'self'`. Logged in `docs/THIRD_PARTY_NOTICES.md`.

**Contrast**: every theme has a light and a dark palette; a test checks every text and button pair (body text >= 7:1, muted text and white-on-button >= 4.5:1). A chosen accent colour is darkened until white button text stays readable.

**Editor (portal)**: a **Gallery design** tab (theme cards, cover, typography and colour, photos, featured collections) beside a **live preview at Mobile 390 / Tablet 820 / Desktop 1280** drawn with the same components the guest pages use (the real guest portal cannot be framed: `frame-ancestors 'none'`), a status badge (Not published yet / Published / Draft with unpublished changes), "Unsaved changes", a browser warning when leaving with unsaved changes, and a **Collections** tab. The Sharing tab can make a link for one collection; Guest preview can preview one collection and the draft.

## 3. Migration

**0011 (additive)**. Proven first on disposable databases (`tests/test_migration_0011.py`: up from 0010 with data, models equal migrations, all constraints, cascades, down and up again keep the rows). Then applied to `afm`:
* backup `D:\qa_learning\Event_Photo_Platform\backups\afm_20261216-014249_rev0010_pre0011.dump` (114,540 bytes); **restored into a scratch database: 36 tables, per-table row counts identical to `afm`, revision 0010**; scratch database dropped;
* `alembic upgrade head` -> **0011 (head)**; `collection`, `collection_item` and `gallery_design` exist and are empty; every existing event kept `kind = event`; no existing row was touched.

## 4. How it was verified in a browser (disposable stack, then removed)

Disposable database `afm_p15wt` at 0011, my own API (8013), worker and Vite (5198), own storage and register folders, 24 synthetic face-free photos (gradients and shapes), 3 albums, a public collection, a tag collection, a **private** collection, 3 links (everyone, family-only collection link, one public collection link) and a second standalone gallery with 12 photos. Observed:
1. **Editor**: picked Cinematic -> "Unsaved changes" -> previews at Mobile 390 / Tablet 820 / Desktop 1280 -> **Save draft**. A live guest link opened in a separate browser context **stayed classic** while the draft existed. **Open draft as a guest** showed the Cinematic design with the "Draft preview" bar. **Publish...** (confirm dialog) -> the live guest page became Cinematic (dark) on reload. **Restore previous version** -> the live page went back to the earlier design. Discarding unsaved changes asked first and reset the form.
2. **Themes and layouts** (published through the API, guest screenshots at 1280 and 390, tablet for one): Fine Art + split cover + masonry, Modern Corporate + centred cover + a custom green accent (button colour still readable), Wedding Editorial + minimal cover + editorial layout + Cormorant headings, Cinematic + full cover. **No horizontal overflow** on any guest page (home, albums, collections, collection, downloads) at 390 px or on the editor pages at 390 and 820 px.
3. **Slideshow**: in the viewer "Slideshow" moved 1 / 20 -> 2 / 20 after the chosen interval; a click on Next stopped it and it stayed stopped; it also worked on a phone-sized touch browser.
4. **Private collection**: the wide link listed only "Best of the day" and "Portraits" (the private "Family only" collection, even when featured in the design, was **not** shown); asking the server for it from that session returned **404**; "All photos" showed **20 of 24** (the 4 private ones hidden). The family-only link, opened by a different guest, showed **only its 4 photos**, no Collections menu, the line "This link opens one collection", and a 404 for any other collection.
5. **Standalone gallery**: Galleries menu -> "Create your first gallery" -> control centre labelled **Gallery**, no AI Delivery tab, Galleries highlighted in the menu; Photo Drive right-click -> **Collection...** added a photo to a new collection; enabling face search on the gallery was refused (**409**); its guest page showed **no "Find my photos"** and no "My photos" menu. The Events page lists events only; Home says "1 gallery apart".
6. Console: the photographer pages showed only the expected 401 before sign-in; the guest phone session recorded no console error and no page error.

**Defects found by the walkthrough and fixed** (section 7): the editor's two-column layout was too narrow at 1280 px, the action bar covered the preview, the draft preview bar had a doubled full stop, date and place were left-aligned under a centred title, the preview screen was not centred, and a gallery was shown as "Event" in the top breadcrumb and under Events in the menu.

Screenshots (33) are kept outside the repository in `D:\qa_learning\Event_Photo_Platform\backups\p15_screenshots\`. My processes were stopped by PID, the disposable database dropped and the scratch folder (photos, register, links) deleted. Your Vite (5173) was not touched.

## 5. Tests (actual results)

* **Backend, new (62):** `test_phase15_collections.py` **22** (the private-rule matrix: 6 links x 5 photos across list, thumbnail, preview, download, favourite, removal request, highlights, tree, pulse, exports, face search and the photographer preview; direct set-equality checks of `visible_filter`, `scope_filter` and the alert counter; hide and trash through a collection link; publishing by removing the last private set or tag; guest list and 404 rules; grants; delete cascade and its register entry; CRUD, validation, order and the 50-collection cap; idempotent, event-local items; Photo Drive bulk add / remove and the filter; collaborator versus writer permissions; the private-tag guard; other workspace and anonymous; audit rows carry no content), `test_phase15_design.py` **34** (validation incl. parametrised bad input, the never-designed classic payload, draft isolation, publish / discard / restore, preview of the draft, cover and featured visibility safety, corrupt stored JSON falls back to classic, permissions, audit), `test_phase15_galleries.py` **5**, `test_migration_0011.py` **1**.
* **Older tests updated (3):** `test_migration_0004.py` (knows 0011), `test_phase11_guest.py` (the exact `access` object has three more fields).
* **Run:** the five files above together (`tests/test_phase15_*`, `test_migration_0011`, `test_phase11_guest`): **78 passed**. Before that, one session of the adjacent suites (guest access, phase 7 isolation, phase 8 workspace, phase 9 events, phase 10 drive, phase 11 guest, phase 13 QR, phase 14 guest and mail, migrations 0004 / 0010 / 0011, downloads, activity and freshness): **272 passed, 1 failed** (the exact-`access` assertion, fixed; it passes in the run above). `ruff check app tests alembic`: one older finding in `tests/uploads/test_quota.py` (not touched); new files formatted.
* **Portal, new (58):** `phase15.test.tsx` (contrast of every theme in light and dark, classic changes nothing, accent darkening, fonts load once and have fallbacks, hero layouts, featured order, the guest home following the design, the collection-scoped notice, menu rules, draft preview wording, collection pages and the layout switch, slideshow timing and take-over, Share button gating, the editor's save / publish / discard / restore / draft-preview / unsaved-warning / refused-save flows, the collections page including private and delete warnings and collaborator limits, the Photo Drive Collection dialog, the Sharing collection option, Galleries and New gallery, the control centre and shell for galleries). **Older portal tests updated (3):** the Phase 8 menu test (Galleries is a link now), the Phase 9 collaborator tab list (Collections), the Phase 11 preview request (it now sends nothing extra unless the draft is asked for).
* **Run:** phase 15, 5, 8, 9, 10, 11, 13, 14, guest, sharing, routing, trash, account: all passed (the last full set of ten files, 197 tests, after the final edits). `tsc -b` clean; one `pnpm build` clean (fonts become separate files; only the old one-big-chunk notice); `oxlint` exit 0 (warnings of the kinds that already existed).
* **Whole backend and whole portal: not run** (rule: after Phase 18).

## 6. Security and privacy

* **Private collections are enforced where photos are chosen, in SQL**, not in the portal; the matrix test covers every route that returns, counts, exports, downloads, favourites, reports or searches photos, and the answer to "does this exist?" is 404 for a link that cannot see it.
* **A design cannot carry code**: strict schema, allow-listed fonts and layouts, `#rrggbb` colours, plain-text strings; the guest page writes them only as CSS variables and text, never as HTML.
* **Draft isolation**: the live guest reads only `published`; the draft is read only by a preview session created by a writer; a corrupt stored design falls back to classic instead of failing the gallery.
* **Permissions**: design needs `settings.manage`; collections need `albums.write` except the private-collection operations (writers only); other workspaces get 404.
* **Audit and register**: design and collection audit rows hold ids and counts, never titles, descriptions or tags; deleting a collection records the ended links in the deletion register.
* No new biometric data. Selfies are still never stored, embeddings stay event-local, YuNet + SFace only. Fonts come from the portal's own origin; no third-party request.
* **Known limits**: Hiding the Share button is a convenience, **not** protection: a guest who may download can still save a photo, and anyone can take a screenshot (the setting says so). A tag collection follows tag edits immediately, by design.

## 7. Defects found and fixed during this phase

1. Multi-row `INSERT ... ON CONFLICT` reported `rowcount = -1`, so "added N" was wrong; add and remove now count the returned rows.
2. Deleting a collection raised a stale-data error (the revoked link rows were removed by the database cascade before the unit of work flushed them); the revoke is flushed first.
3. The old exact-shape tests of the guest `access` object and the menus needed the new fields (updated, section 5).
4. Dark themes would have broken two patterns that assumed a dark ink (`bg-ink` with white text, and `var(--color-ink)` for always-dark bars); a dedicated "text on ink" variable and a fixed dark colour fix them.
5. Walkthrough findings (section 4): the editor needed a single column up to 1536 px with a sticky action bar (single row, static on phones); the draft preview bar had ".. "; centred and minimal covers did not centre date and place; the preview screen sits on a neutral desk and is centred; the app shell now treats a standalone gallery as a Gallery (breadcrumb and current menu item).
6. Slips caught while building: `events.list` had to stay argument-free for existing callers (a separate `listKind` was added); Photo Drive `BulkAction` needed verb entries; a dead CSS rule was removed.

## 8. Decisions made without explicit guidance, and what is not built

* Four themes plus the classic look, five fonts, the scale 3 to 10 s for the slideshow, up to 6 featured collections, 50 collections per event, 1500-character description: all constants, easy to change.
* Classic stays the default for every existing gallery (nothing changes for anyone until a design is published).
* The first publish keeps the built-in look as its "previous", so it can be undone.
* **Not built (stated, in the backlog):** watermark position / opacity choices (the existing text watermark is unchanged and is a live event setting, not part of the draft; P15-1); saved per-event **poster** designs and uploaded poster backgrounds (P13-2, re-phased); an in-app "unsaved changes" blocker (only the browser's leave-page warning; P15-3); a collection **cover picker** in the portal (the first visible photo is used; the API accepts an explicit cover; P15-5); fonts for scripts outside Latin, Latin Extended, Cyrillic and Vietnamese (Greek too for Source Serif) (Devanagari falls back to the system font; P15-2); downloading a whole public collection as one ZIP from a wide link (P15-6); social link previews (private links have no public preview; P15-7).

## 9. Known limitations

P15-1 to P15-9 in the backlog (watermark options, fonts and scripts, unsaved-change blocker, standalone gallery is an event record, cover picker, collection ZIP, no link previews, previews are drawn by shared components not by the real page, no real-phone or print check). P10-7 and P13-2 are reduced as stated there; P10-1 is closed.

## 10. State left running

* `afm` at **0011 (head)**; backup file above (keep it until you have reviewed Phase 15).
* The dev API (8000, launcher PID in `backups\run\api.pid`) and worker (`worker.pid`) were restarted on the final Phase 15 code with your normal settings. ClamAV container `afm_clamav` runs. Your Vite on 5173 was not touched.
* **Committed locally as `7ac6ce1` on 2026-12-16 at the owner's word (53 modified and 23 new files) and pushed the same day (`origin/main` = `6dbeec2`).** `main` was `663c551` before it.

## 11. Reminders

**D10 choose the SMTP provider and sending domain** - **D11 `.env.local` sets `AFM_MATCH_THRESHOLD=0.45`, overriding your 0.40** - **D12 (new): the four web fonts are open-licence (SIL OFL 1.1) and bundled; please confirm you are happy with that, and whether galleries for Devanagari or other scripts matter** - D3 legal review - D5 tus - D6 selfie camera **and a printed poster** on a real phone (now also: how the themes look on a real phone) - backup retention period - register custody - ClamAV needs a managed production setup - live cloud certification not authorised - confirm the Groq Free plan (P9-2) - `D:\tmp_p9_final.txt` is still there for you to delete.

STOP AFTER PHASE 15 - PROVIDE THE COMPLETION REPORT.
