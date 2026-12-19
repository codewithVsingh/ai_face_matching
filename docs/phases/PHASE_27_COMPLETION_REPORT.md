# Phase 27 completion report: guest engagement and photographer insight

Date: 2026-12-19. Third phase of the competitor-gap programme. One additive migration, `0034_photo_interest_gate` (`afm` is now at `0034`; backed up first as `D:\qa_learning\Event_Photo_Platform\backups\afm_20261219_1120_rev0033_pre0034.dump`, 92 data tables listed on restore check; every test run also upgrades an empty database to head). `website/` was not touched. Phase 24 (the public website) stays last.

**Owner answers used (2026-12-19):** the contact gate is **optional, the studio's choice** (off by default); guest uploads are **not in this phase**.

## Built

| Area | What | Gap id |
|---|---|---|
| Hearts and downloads per photo | Every guest heart and every download (single photo or each photo in a ZIP) adds to an anonymous counter for that photo (`asset_tally`: photo, event, hearts, downloads, nothing else). A guest who takes a heart back takes it off the count. A staff preview is never counted. The counters outlive guest sessions, so the numbers stay after visitors' sessions are cleaned up | C1 |
| "Photos guests loved" | A card on the event's Analytics tab: most hearted or most downloaded photos with thumbnails and counts, totals, and **Export photo list (CSV)** (file name, hearts, downloads: paste into a catalogue search). Needs `analytics.view`; the file needs the plan's full analytics, like the other analytics export | C1 |
| Ask before the gallery opens (optional) | On the Leads page the studio can switch on "Ask before the gallery opens". Guests then see a form (e-mail, name if asked) instead of the gallery until they give details. **Opening the gallery and being contacted are two separate boxes**: the first sentence ("I give my name and e-mail address to open this gallery...") must be ticked, the second ("... may contact me ...") starts unticked and may stay that way. Photos, previews, search, downloads and favourites are all shut until the details are given | C2 |
| Registrations table and file | The existing leads table now shows **who may be contacted** (a gate registration without the second box says "No (gave details to open the gallery)"), and the CSV gained `may_contact` and `given_for` columns | C3 |

## How the gate stays honest and private

* Off by default; it can only be on while the card is on. Switching it changes the wording version, so earlier answers stay tied to the words that were shown.
* Never asked: the photographer's own previews and a proofing client's own link. A guest whose address was already given gets in again on any visit; a full list never locks a guest out (the gallery opens and nothing more is kept).
* Marketing consent is never a condition of seeing photos. Details given for access only carry `marketing_ok = false`; the studio sees that in the list and the file. A "may contact me" tick works as in Phase 18 (double opt-in by mail when mail is set up; unconfirmed addresses are deleted after 48 hours).
* The visit is flagged "details given" (`guest_session.lead_gate_passed_at`) but the lead row has **no link back to the session**, so a registration still cannot be joined to what a guest looked at, searched for or hearted. The hearts and downloads counters hold no person at all.
* Until the details are given the guest's session answer hides the cover photo; the form shows only the studio and event names.

## Checks

* Backend: `test_phase27_interest_gate.py` 12 tests (hearts counted, unhearted, twice-hearted; counts survive leaving; table has no person column; single and ZIP downloads; staff preview never counted or gated; list and file permissions; trashed photo drops out; gate shuts every route until details are given; marketing separate and recorded; ticked and versioned; proofing links and a switched-off card never gated; returning address and full list never lock a guest out). 284 backend tests in the adjacent suites (leads, analytics, privacy, guest access, access controls, quick share, proofing, downloads, guest) pass; two older tests were updated for the new fields (the leads CSV header, the guest `access` block).
* Portal: `phase27.test.tsx` 4 tests (card with counts, re-sort, file link, empty state; gate setting saved; guest gate form with separate unticked marketing box and opens after sending). 8 adjacent portal test files pass (the Analytics test needed the new link renamed); `tsc` and `ruff` clean, `oxlint` shows only the old warnings.
* Migration: upgrade proven by every test run; applied to `afm` after the backup. Dev API (56528) and worker (21092) restarted on this code.
* **Real browser** (Chrome): turned on the card with the gate on "Source wedding"; opened a guest link: the form showed in place of the gallery; filled the e-mail and the first box only, pressed Open the gallery, the photo appeared; hearted it; the Analytics tab showed "1 hearts and 0 downloads across 1 photos" with the thumbnail; the leads list and both CSV files had the right rows (`opening the gallery`, may contact: no).
* Not clicked: the marketing box ticked with mail on (covered by tests with the mail stand-in), Most downloaded in the browser, a phone width, the gate together with a PIN-protected gallery.

## Not built or limits (honest)

* **Guest uploads are not built** (owner chose a later phase). Video, flipbook, liveness, FTP, refer-and-earn and WhatsApp credits are still undecided.
* **Hearts are not tied to any person or e-mail.** I deliberately did not link favourites to the e-mail of a registrant: a lead has no link to a visit by design (Phase 18) and the owner's "consented e-mail" idea would break that. Counts per photo only.
* The count means "hearts given and not taken back during the same visit". When a guest leaves or a session is cleaned up the heart stays counted (the heart list itself is deleted). Hearts from before this phase were not counted retroactively.
* A guest who returns on a new link visit is asked again unless their session is the same; the gate does not remember a person across devices.
* A one-photo quick-share link (Phase 26.1) is gated like any other link when the gate is on.
* Draft wording (the gate sentences, the form, the card text) is mine: new decision **D24**.
* My synthetic workspace (`walk26@example.com`) was moved from `prime` to `wide` by hand in `afm` to see analytics, and "Source wedding" there has the gate switched on; both are throwaway and can be reset or deleted.

STOP AFTER PHASE 27
