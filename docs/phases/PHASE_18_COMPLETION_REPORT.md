# Phase 18 - Event analytics and corporate solutions: completion report

Date: 2026-12-16. Built, tested (full backend and portal regression) and walked through in Chromium locally. **Commit and push happen only on the owner's word** (this report is committed in the same commit as the code, so its hash is not written here; `git log` tells you whether that has happened). Nothing was deployed and no real e-mail was sent: every e-mail in the walkthrough was caught by a local Mailpit.
Backlog: `docs/roadmap/MASTER_PENDING_ITEMS.md` (new limits P18-1 to P18-15; **P12-6, P12-7, P15-1 closed, P13-4 partly closed**). Decisions: `docs/OPEN_DECISIONS.md` (**D15** new; D10 and D3 extended). Contracts: `docs/architecture/API_CONTRACTS.md` and `DATABASE_SCHEMA.md` (Phase 18 sections); privacy: `docs/privacy/PRIVACY_AND_CONSENT_REQUIREMENTS_DRAFT.md` (four new data-inventory rows, requirements P17-P19). Handoff: `docs/SESSION_HANDOFF.md`.

## Verdicts (given separately)

| Area | Verdict |
|---|---|
| Implementation | **COMPLETE for the agreed scope**: event analytics (CSV, printable report, read-only report link), large-event operations (live numbers, pause and resume), sponsors and branded overlays, consent-based lead capture, conference theme and Sessions layout, per-photographer upload totals. **Event agency management is NOT built, by your decision (re-phased to Phase 19).** |
| Local integration | **PASS.** Migration **0014** applied to `afm` after a verified backup restored into a scratch database first (section 3); the dev API (8000) and worker run the final code. Chromium walkthrough on a disposable stack at 1280 and 390 px (section 4); it found four real defects the mocked tests could not (section 7), all fixed. |
| Focused testing | **PASS.** 111 new backend tests and 38 new portal tests (section 5). |
| Full regression | **PASS with two honest notes (section 5).** Backend: 1,182 tests, 1,180 passed in the one full run; of the 2 that failed, one was an older test that needed the new audit field (updated) and one passes alone and in its own file (storage-recovery test, not touched by this phase). Portal: **489 / 489 passed** in 23 files with 4 workers; with the default worker count three older timing-sensitive tests can time out under CPU load. |
| Security and privacy | **PASS for what can be tested here** (section 6): no number, export or report names, lists or follows a person; face data is never used for statistics; the report link shows aggregates only; leads are double opt-in and are not linked to any session, photo or search; CSV cells cannot run as formulas; originals are never stamped. Static tests prove the analytics, lead and overlay code never touches the face or embedding tables. |
| Real mail | **NOT VERIFIED with a real provider** (D10): the lead confirmation and every other mail was caught by a local Mailpit. |
| Visual quality | **PASS in a desktop Chromium at 1280 px and a touch-emulated 390 px phone; a real phone, a screen reader and a printer are not checked** (D6). The "PDF" was made by Chromium's own print-to-PDF (5 A4 pages, no studio chrome); nobody printed it on paper. |
| Production readiness | **NOT production-ready.** Unchanged blockers: no real mail provider, ClamAV is a local container only, cloud unverified, no pen or load test (analytics are computed live from the audit log, P18-2), D3 / D14 / D15 legal review, register custody. |

## 1. Phase 17 checkpoint

`main` = `bd4f566` (Phase 17) = `origin/main`, tree clean at the start; `afm` at 0013; website hash `44236a66...f1819` (re-checked at the end: **unchanged**, 77 files).

## 2. What was delivered

**Owner decisions that shaped it** (asked before building, recommended options taken): corporate scope = sponsor branding and branded overlays, consent-based lead capture, conference theme and Sessions layout, multiple-photographer attribution; reporting and operations = organiser dashboard with a read-only report link, large-event operations panel; **event agency management not built**; report format = CSV plus a print-friendly page (browser "Save as PDF"), no server PDF library.

**Binding rule from the roadmap, kept**: analytics are privacy-conscious aggregates; face data is never used for tracking, profiling or identifying anyone. No identifier, IP, user agent or fingerprint was added anywhere.

**Analytics tab** (capability `analytics.view`: collaborator, organiser and the full-access roles)
* Date presets (7 / 30 / 90 days, custom), grain (automatic, hourly, daily, monthly), time zone (workspace default, this device, UTC); hourly is limited to 31 days and the window to 400 days.
* Tiles: visits, **unique visitors (an estimate that can only be too high)**, searches (found / found nothing), downloads (single / ZIP). Activity over time (SVG chart with a data-table alternative), funnel (visited, agreed to face matching, searched, found, downloaded, counted per visit inside the database and returned as five totals), source split (QR / link / alert e-mail), registrations kept apart (consents, alert sign-ups, active subscribers, RSVP replies, leads), finding and downloads, per-link table, photo processing, storage, e-mail delivery, uploads per photographer, "What these numbers mean".
* **Export CSV** (BOM, CRLF, formula-neutralised, built on download, never stored) and **Printable report** (`/analytics/report`, browser Print > Save as PDF).
* **Report link** (`analytics.manage`): one derived link per event (`/r/:token`), no login, aggregates only, replace it and the old one answers 404, turn off; the public page is read-only.
* **Operations card** (`analytics.manage`): guests browsing now, visits and searches in the last 15 minutes, queue and failure numbers, mail waiting; refreshes every 10 s. **Pause guest access** (confirm, optional note) answers every guest request with a clear "paused" page and `Retry-After`; **Let guests back in** restores it; a banner shows on every tab of that event; the staff guest preview is exempt.
* Fixed on the way: the Sharing tab's per-link numbers came from guest sessions that are purged about 7 days after expiry, so they shrank; they now come from durable audit rows. The AI Delivery "found nothing" hint now needs at least 20 real searches and shows the measured share (P12-7).
* New audit facts (ids and counts only): `guest.enter` {grant, returning, src, via}, `guest.download`, `guest.share`, and `grant` / `preview` on the other guest actions; a visit through QR Studio's QR carries `?s=qr` inside the code only.

**Sponsors and branding** (`sponsors.manage`, full-access roles): up to 6 sponsors (name, https link, logo re-encoded to a metadata-free PNG <= 256 px), "Show on the gallery", "Use its logo on photos"; the guest page shows "Presented by" with the logos (links `rel="noopener noreferrer sponsored"`). **Photo overlay** (closes P15-1): text position (tiled / centre / four corners) and strength, a sponsor or workspace logo with a 3x3 position grid, strength and size, with a **live preview on a made-up picture**. Applied to web-size guest images and guest ZIPs only; **originals and the studio's own views are never stamped**; the cache key includes the whole spec and the logo hash, so a change is immediate and a stale stamp cannot be served.

**Lead capture** (`leads.manage`: organiser and full-access roles): a card on the guest home page that is **never a gate** (viewing, searching and downloading never depend on it). The host sets headline, who will contact them, why, optional sponsor and whether to ask name and company; the **exact sentence the guest ticks is generated from those settings and saved with each answer** (notice version); any change starts a new version. Double opt-in e-mail (confirm and withdraw are buttons, so a mail scanner opening the link changes nothing; RFC 8058 one-click header), withdraw deletes the row, same answer for any address (no probing), unconfirmed leads deleted after 48 h, all leads **90 days after the event**, on archive and with the event, cap 5,000 per event. The host sees a list, can delete one and export a CSV. **Nothing is sent to a sponsor or any CRM automatically** (P18-6).

**Conference** gallery theme (palette contrast-tested like the other themes) and **Sessions** photo layout (photos grouped under album headings in album order, unfiled photos last).

**Multiple photographers**: uploads are attributed and totalled per team member (names only of current members; a member who left shows as "Former or unknown member").

## 3. Migration

**0014 (additive)**: six tables (`event_metric_day` durable daily mail counters, `event_sponsor`, `event_overlay`, `lead_capture`, `lead`, `event_report_link`), two columns on `event` (`guest_paused_at`, `guest_pause_note`) with a length check, and a back-fill of the mail counters from the outbox rows that still exist.
* backup `D:\qa_learning\Event_Photo_Platform\backups\afm_20261216-114721_rev0013_pre0014.dump` (163 KB, 339 entries), **restored into a scratch database** (revision 0013, 45 tables), 0014 applied there: **51 tables, the row counts I compared (organisations 2, events 2, outbox 0, audit 125) unchanged**; scratch database dropped;
* `alembic upgrade head` on `afm` -> **0014 (head)**. `afm` holds no sponsor, overlay, lead or report link (everything below ran on a disposable database).
* `test_migration_0014` proves up, down, up, models == migrations, and the back-fill with seeded outbox rows.

## 4. How it was verified in a browser (disposable stack, then removed)

Disposable database `afm_p18wt` at 0014, my own API (8018), worker, Vite (5198, started with `--bypass-lock` because yours holds the Vite lock on 5173), own storage / register folders, 8 synthetic face-free photos in two albums, Mailpit container (SMTP 11025, UI 18025), a studio account (`@example.com`). **Guest traffic was real HTTP calls** (37 visits across three links, 18 of them through `?s=qr`, 8 returning with the same cookie, 15 downloads, 8 shares). **The 16 face searches and consents were inserted as audit rows**, because a real search needs a real face and I will not use your pictures; the funnel's "agreed / searched / found" numbers are therefore seeded, everything else is observed. Observed:
1. **Analytics at 1280 px**: every tile and card matches the traffic I generated (37 visits, 29 unique, 16 searches with 13 found and 3 nothing, 15 downloads, 18 QR / 19 link, 8 shares, per-link 4 / 7 / 26 visits, 8 photos ready). The "found nothing" share correctly stays hidden below 20 searches.
2. **Range, grain, time zone**: Last 7 days + Hourly (7 days, 169 rows in the table view), Monthly, Last 30 days + Daily in "This device (Asia/Calcutta)". **This is where two defects showed up** (section 7).
3. **CSV**: BOM present, CRLF, a link labelled `=HYPERLINK("http://example.com","click")` comes out as `'=HYPERLINK(...)` in every row; 181 lines, no per-person rows.
4. **Printable report**: Chromium's print-to-PDF gave 5 A4 pages with no studio chrome, the full daily table, cards not split. (The first run printed the whole shell: section 7.)
5. **Report link**: created, opened in a fresh browser context with no cookies (aggregates only: no link labels, no names, no e-mail addresses, `noindex`), **Make a new link** (confirm text "The current link stops working at once") -> old link 404, new link 200.
6. **390 px phone**: Analytics, no horizontal scroll; the per-link table first lost its numeric columns (fixed: state moves under the label).
7. **Sponsors and overlay**: sponsor added, logo uploaded (first failed: section 7), both ticks on, overlay set (bottom right, logo from the sponsor), preview shows the stamp. **A guest's web-quality download has the logo pixels in the corner (1,191 matching pixels); the same photo through an original-quality link has 0.** The guest page shows the logo and name, "Presented by", `rel="noopener noreferrer sponsored"`.
8. **Conference theme and Sessions layout** designed, saved as draft and published in the editor; the guest "All photos" page shows Keynote (4), Workshops (3), More photos (1).
9. **Leads**: card configured (sponsor named in the sentence; notice version 2), guest at 390 px ticked and sent -> "We sent a message to ..."; Mailpit held one mail with the exact agreed wording, a confirm link, a withdraw link and `List-Unsubscribe` + `List-Unsubscribe-Post: List-Unsubscribe=One-Click`; opening the link did nothing until the button was pressed (one `POST /api/lead/mail/confirm`); the host list showed "1 confirmed"; withdraw (button) -> "Your details are deleted", list 0. No lead row carries a session, photo or search reference (keys: id, name, e-mail, company, state, notice_version, created_at, confirmed_at).
10. **Pause and resume**: Pause guest access (note "Back in 10 minutes") -> an existing guest session got 503 `guest_paused` with `Retry-After: 60`, the guest page showed "The gallery is paused for a moment ... checks again by itself every half minute", the studio banner appeared on the Albums tab; **Let guests back in** -> the same session answered 200 and the gallery loaded.
11. **Console**: all errors accounted for: the report link's expected 404 after replacing it, the logo 422 (the defect, fixed), and two 422s from my own mis-shaped staff-preview probes (not a product error).

**Not checked in a browser**: that the staff guest preview still works while paused (covered by a backend test only), the hourly view across a clock change (backend test only), the report on a real printer, a real phone, any screen reader.
About 40 screenshots, the downloaded CSV and the PDF are kept outside the repository in `D:\qa_learning\Event_Photo_Platform\backups\p18_screenshots\`. My processes were stopped by PID (API, worker, Vite), the disposable database dropped, the Mailpit container removed and the scratch folder deleted. **Your Vite (5173) was not touched.**
*Disclosure*: while checking, a report-link and a lead-mail token of the disposable database appeared once in my tool output. They belonged to the disposable stack (now dropped) and are worthless elsewhere, but I flag it because the rule is never to print tokens.

## 5. Tests

* **New backend (111)**: `test_phase18_analytics` 21, `test_phase18_sponsors_overlay` 38, `test_phase18_leads` 41, `test_phase18_privacy` 10, `test_migration_0014` 1. They cover the permission matrix for every new route, aggregates against a seeded fixture, unique / returning, sources, funnel, found / nothing, date and zone rules (including a clock change and renamed zone names), purge-proof per-link numbers, mail rollup and back-fill, report link (replace, archived, aggregates only), overlay spec and cache key, originals never stamped, sponsor logo re-encode, lead consent / double opt-in / withdraw / retention / cap / CSV, pause, and the privacy rules (allowed audit keys per action, forbidden keys, no analytics code touches face tables).
* **New portal (38)**: `src/test/phase18.test.tsx` (model helpers, charts, Engagement, Analytics tab with pause confirm, report page, lead card, sponsor band, paused page, mail pages, conference / Sessions, activity labels, event tabs and the paused banner, `?s=qr`, **and two new tests that pin the request shapes the walkthrough found wrong**).
* **Older tests updated because Phase 18 legitimately changed behaviour**: `test_downloads` (the export audit row now has `session` and `grant` too), `test_phase12_ai_delivery` (`enough_data`), `test_phase7_isolation` (the new public routes), `test_migration_0004` (revision 0014), `test_guest_search` (the search audit row now carries the link id, still no session, face or selfie), and the portal `phase15` theme list (now includes `conference`).
* **Full backend regression** (run once, alone): 1,182 tests, **1,180 passed, 2 failed in 27 min 9 s**. `test_the_selfie_is_never_stored_anywhere` expected the old audit meta (updated, passes). `test_adoption_skips_what_must_not_come_back` (Phase 6 storage recovery, depends on the local S3 substitute's state and timing) **passes alone and together with its own file (42 passed with `test_guest_search`)**; I could not reproduce the failure and nothing in Phase 18 touches that code. Treat it as a flaky test, not as proof it is fine.
* **Full portal**: 489 / 489 passed in 23 files (`--maxWorkers=4`, 85 s). With the default worker count the first two runs had 6 and then 3 timeouts in unrelated older tests (account, phase 8, 9, 14, 17) from CPU contention across 23 jsdom environments; each passes in a smaller group. This is a test-infrastructure limit, not a product failure, but the full suite is now heavy enough that `--maxWorkers=4` is the safe way to run it.
* `tsc -b` clean, `pnpm build` clean, `oxlint` shows only warnings that were already there (none in Phase 18 files), `ruff check app tests/test_phase18_*.py tests/test_migration_0014.py tests/test_guest_search.py` clean.

## 6. Security and privacy

* **No person is named, listed or followed.** Analytics read audit rows and totals; the funnel is computed per visit inside SQL and only five totals leave it; nothing in a response, CSV, report or audit row holds a session id, token, address or per-person row (tests enforce the allowed audit keys). Unique visitors uses only whether a valid cookie existed; no identifier was added to improve it.
* **Face data is not used.** A static test fails if analytics, leads, metrics or overlay code mentions the embedding or face tables. Searches are counted as "found / found nothing" only.
* **Report link**: derived HMAC token (nothing secret stored), one per event, replace invalidates the old one, same 404 for unknown / replaced / archived, rate limited, `noindex`, aggregates only.
* **Leads**: consent must be ticked, the guest sees who and why, the saved sentence is the one they ticked, double opt-in, same answer for any address, withdraw deletes, retention 48 h / 90 days, deleted with the event, never linked to a session, photo or search, never a gate; staff-only list; collaborators cannot see them.
* **Pause** needs `analytics.manage`; the note is kept out of the audit row.
* **Overlay**: never on originals or staff views; the logo is re-encoded (metadata stripped), https-only sponsor links, `rel="noopener noreferrer sponsored"`.
* **Uploaded logo**: refused unless it decodes as PNG / JPEG / WebP, capped at 2 MB.
* Still open: D15 and D3 (wording and retention are drafts, not legal advice); a stamp is deterrence, not protection (P18-7).

## 7. Defects found (and fixed)

Found by tests while building: (a) `leads.clean_line` dropped newlines ("Line one" + newline + "Line two" became "Line oneLine two"); fixed; (b) three adjacent suites and one portal suite needed updating for the legitimate changes listed in section 5.
**Found only because the browser walkthrough used the real client against the real server** (the mocked portal tests could not see them):
1. **The chosen date range was silently ignored.** The portal sent `first` and `last`; the API reads `from` and `to`, so every view, CSV and report showed the last 30 days. Fixed in the client; a test now pins the query names.
2. **Sponsor logo upload failed with 422.** The portal sent the raw file; the API reads a multipart form with a `file` field (as the workspace logo does). Fixed; a test pins it.
3. **`Asia/Calcutta` made the analytics call return 500.** Chromium reports that name; Python accepts it, current PostgreSQL does not. Now deprecated names are renamed to the current one (`Asia/Kolkata`, `Europe/Kyiv` and eight more), and any zone the database lacks answers 422, never 500. A backend test covers it.
4. **The printable report printed the whole studio** (sidebar, tabs, buttons): `no-print` was used but no print stylesheet existed, and a scroll box would have cut the daily table. Added `@media print`; verified with a real PDF.
5. On a 390 px phone the per-link table pushed its number columns out of view; the state now sits under the link name on small screens.
Also noted, not a defect: the report page adds a second `robots noindex` meta tag, redundant because the whole portal already has one (harmless).

## 8. Not built (stated, not hidden)

* **Event agency management** (several client events and billing under one agency, per-client branding and access): your decision, re-phased to Phase 19 (P18-10).
* Automatic transmission of leads to a sponsor or CRM; page-view tracking, heat maps, cross-event or cross-guest recognition (deliberately never); server-generated PDF; scheduled or e-mailed reports; websockets (the operations panel polls); a dedicated workspace analytics page (the API and a 30-day line on Home exist, P18-12); per-poster scan tracking beyond one link per place (P13-4); A/B tests; per-photographer permissions or payouts.
* No load test of the live-computed analytics (P18-2).

## 9. Decisions I made without guidance

* Capabilities: `analytics.view` = collaborator, organiser and full-access roles; `leads.manage` = organiser and full-access; `analytics.manage` (report link, pause) and `sponsors.manage` = full-access roles only.
* Analytics are **computed live** from the audit log and durable tables; only mail outcomes get a daily counter table (the outbox deletes finished rows after 14 days).
* Visits exclude the staff preview; a visit is a guest session started; "unique visitors" is the lower-friction, honest estimate described above.
* Lead retention 48 h unconfirmed, **90 days after the event** (D15), a cap of 5,000 per event; the lead card is optional and never gates anything.
* Pause is a whole-event switch with an optional note, not a schedule.
* QR scans are told apart with `?s=qr` placed only inside the encoded QR (older printed codes count as "link").
* The Sessions layout groups by album and only photos already loaded (P18-14).

## 10. State and restart

* `afm` at **0014 (head)**; backup `D:\qa_learning\Event_Photo_Platform\backups\afm_20261216-114721_rev0013_pre0014.dump` (keep it until you have reviewed Phase 18).
* The dev API (8000, `backups\run\api.pid`) and worker (`worker.pid`) were **restarted on the final Phase 18 backend code**; the pid files now hold the real Python process ids (earlier phases stored launcher ids). `/healthz` answers. ClamAV and the S3 substitute containers run. Your Vite (5173) was not touched.
* Website hash `44236a66...f1819`, 77 files: **unchanged**.
* The working tree holds the Phase 18 changes uncommitted; commit and push only on your word (never rewriting history).

**Open decisions to remember**: **D15 (new) lead wording and the 90-day keep (part of D3)** - D14 invitation wording - D13 try the Lightroom list - D12 fonts - **D11 `.env.local` sets `AFM_MATCH_THRESHOLD=0.45`, overriding your 0.40** - D10 SMTP provider and sending domain (**lead confirmations, invitation reminders and alert mail reach no real guest until then**) - D6 selfie camera on a real phone, a printed QR poster, an invitation, and now **the analytics screens on a real phone and with a screen reader** - D5 tus - D3 legal review - D1 accuracy test - backup retention period - register custody - ClamAV production - the Groq plan - `D:\tmp_p9_final.txt`.

STOP AFTER PHASE 18
