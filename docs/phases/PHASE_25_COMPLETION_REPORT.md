# Phase 25 completion report: gallery access controls

Date: 2026-12-19. First phase of the competitor-gap programme (plan: gap analysis of SnapShare, Kwikpic and QuickPik, same day). One additive migration, `0031_gallery_access` (`afm` is now at `0031`; backed up first as `D:\qa_learning\Event_Photo_Platform\backups\afm_20261219_0208_rev0030_pre0031.dump`, 90 data tables listed on restore check; the migration was also proved on an empty database by the test run, which upgrades from nothing to head).

**Numbering note:** "Phase 24" is still the public website and stays last (owner decision). The competitor-gap phases are numbered 25 onward but are product work and are built before the website.

## Built

| Area | What | Gap id |
|---|---|---|
| PIN to open | A studio can give a gallery a 4 to 8 digit PIN. A guest types it after opening the link (and its password, if the link has one). Wrong tries are counted per visitor address and per gallery; past 5 wrong tries per visitor (or 40 per gallery) in 15 minutes the prompt answers 429, even for the right PIN | A1 |
| PIN to download | A second PIN asked once, before the first download or ZIP. Looking at photos never needs it. It is remembered for that guest session only | A1 |
| Gallery expiry | One closing date per gallery (the end of the chosen day). Afterwards guests get "this gallery has expired" (410) on entry and on every later request; the studio keeps every photo and sees the gallery as before; a later date opens it again | A2 |
| View only | One switch that turns every download off for every link (single download, ZIP, download buttons, the proofing page) and makes photos harder to save (no right-click or long-press menu on photos, no selecting or dragging). **It cannot stop a screenshot and the card says so** | A3 |
| Studio controls | New "Access controls" card on the event's Sharing tab (random PIN button, copy, remove, closing day, view-only switch), shown to members who may switch downloads (`links.download_toggle`) | A1-A3 |
| Gallery list | Each gallery card shows the closing date (or "Expired"), "View only", and the PINs with a copy button (to members who may see them; others only see "PIN set") | A8 |
| Guest pages | PIN prompt on entry (also on the e-mail "return" link), "gallery has expired" page, download-PIN dialog in the viewer and on the ZIP buttons | - |

Design points: PINs are stored **encrypted** (`app.secretbox`), not hashed, because the studio must read them back to tell its clients; a database copy alone does not reveal them. The audit trail records that access settings changed and which ones, never a PIN. `view_only` is an event setting, not a feature flag, and default values change nothing for any existing gallery.

Files: `backend/app/gallery_access.py` (rules), `backend/app/api/gallery_access.py` (studio read/write), changes in `api/guest.py`, `guest_deps.py`, `guest_exports.py`, `guest_proofing.py`, `guest_extras.py`, `api/events.py`, `models.py`, migration `0031`; portal `features/sharing/AccessControlsCard.tsx`, `features/events/AccessChips.tsx`, `features/guest/DownloadPin.tsx`, `pages/guest/GuestEnter.tsx`, `lib/session.tsx`, `components/layout/GuestLayout.tsx`, `pages/app/Galleries.tsx`, `pages/app/EventSharing.tsx`.

## Checks

| Check | Result |
|---|---|
| New backend tests | 20 in `tests/test_phase25_access.py`: defaults change nothing; PINs encrypted at rest; 4 to 8 digits only; clearing; past or zone-less expiry refused; audit never holds a PIN; outsiders refused; PIN needed at the door and on top of a password link; lock after wrong tries (even the right PIN waits); studio preview needs no PIN; download PIN gates single download and ZIP, once per session; new session asks again; download PIN does nothing on a no-download link; view only blocks every download route and removes download addresses; expiry closes guests and spares the studio |
| Adjacent backend tests | guest access, downloads, Phase 11 guest, Phase 16 exports and proofing, Phase 9 events, Phase 14 guest, Phase 18 analytics: 247 passed together with the new file (6 min 30 s) |
| New portal tests | 13 in `phase25.test.tsx` (PIN prompt, wrong PIN, expired page, 429, download-PIN dialog, studio card saves only what changed, short PIN refused, honest wording, date helpers, chips) |
| Adjacent portal tests | `guest`, `sharing`, `phase11`, `phase14`, `phase16`: 115 passed together with the new file |
| `tsc`, `ruff`, `oxlint` | clean (oxlint: warnings of the kind the project already has) |
| Migration | applied to `afm`; API and worker restarted on the new code (new process ids; owner's Vite server untouched) |

## Not verified or not built, honestly

* **No browser walkthrough was done this phase.** The backend is tested against a real database, the portal against mocked replies; the two were checked against each other by matching request and response shapes in code, not by clicking through. Earlier phases found defects this way that mocks missed (Phase 18 lesson). Please try it once: Sharing tab > Access controls, then open the link in a private window.
* **A PIN is a deterrent, not strong security.** 4 to 8 digits; an attacker with many addresses is limited by the per-gallery limit (40 wrong tries in 15 minutes), which makes guessing a 4-digit PIN take many hours but not impossible. Use a password link for real protection.
* **Existing guest sessions are not thrown out when a PIN is added or changed, and an unlocked download session stays unlocked** until that session ends (a few hours). Revoke or replace the link to cut them off at once.
* **Per-folder and per-photo PINs are not built** (SnapShare has them); the PINs here cover the whole gallery.
* **View only cannot stop screenshots, nor someone who opens the photo's own address in the browser** (previews are web-size and stamped with the studio watermark, if one is set).
* **A5 (quick share link per photo, staff side) is not built**; **B4-lite (watermark step in the upload flow) moves to Phase 26** where watermark presets are built. **A7 (dashboard widgets) stays in Phase 28.**
* PIN chips are on the Galleries page only; the Events list does not show them yet.
* The proofing (client selection) links also ask for the gallery PIN, because they use the same door. If a studio does not want that, leave the PIN empty and use link passwords.
* Wording on the new guest screens and the card is my draft (D22).
