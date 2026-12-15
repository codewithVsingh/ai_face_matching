# Phase 16 - Client proofing and album selection: completion report

Date: 2026-12-16. Built and tested locally, then **committed as `8f52f28` and pushed to `origin/main` at the owner's word on 2026-12-16** (this line and section 10 were corrected in a later docs-only commit; the report as handed over said "not committed"). Nothing was deployed and no e-mail was sent; the browser walkthrough used a disposable database, synthetic photos with no faces and `@example.com` only.
Backlog: `docs/roadmap/MASTER_PENDING_ITEMS.md` (closed: the proofing part of P15-4; P15-1 and P11-8 re-phased to 17; new limits P16-1 to P16-9). Decisions: `docs/OPEN_DECISIONS.md` (**D13** new). Contracts: `docs/architecture/API_CONTRACTS.md` and `DATABASE_SCHEMA.md` (Phase 16 sections).

## Verdicts (given separately)

| Area | Verdict |
|---|---|
| Implementation | **COMPLETE for the agreed scope**: proofings per event or standalone gallery, one private link per client, minimum / maximum, deadline, completion %, per-client Selected / Maybe / Rejected, favourites and notes tied to the canonical photo id, progress and Submit final selection, approve / reopen with a note, studio review per client or combined, CSV / file-name / Lightroom exports. Not built: section 8. |
| Local integration | **PASS.** Migration **0012** applied to `afm` after a verified backup (section 3); the dev API (8000) and worker were restarted on the final backend code. Chromium walkthrough on a disposable stack at 390 and 1280 px (section 4). |
| Focused testing | **PASS.** 69 new backend tests and 34 new portal tests, plus the adjacent suites (section 5). |
| Full regression | **NOT RUN, by your rule** (next after Phase 18). |
| Security and privacy | **PASS for what can be tested here** (section 6): a client can only ever reach their own selection, the maximum holds under concurrency, CSV cells cannot run as formulas, nothing is e-mailed, no biometric data is involved. |
| Lightroom export | **NOT VERIFIED.** The list is written from what Adobe Community posts describe; no Lightroom is installed here (**D13**, yours). |
| Visual quality | **PASS in a desktop browser at 1280 px and a touch-emulated 390 px phone; a real phone is not checked** (D6). |
| Production readiness | **NOT production-ready.** Unchanged blockers: no real mail provider (so nothing is mailed to clients), ClamAV is a local container only, cloud unverified, no pen or load test, D3 legal review, register custody. |

## 1. Phase 15 checkpoint

`main` = `777cb6e` (docs-only; it was already on `origin/main` when Phase 16 was pushed) on top of `6dbeec2` (Phase 15, pushed). Tree clean at the start; `afm` at 0011; website hash `44236a66...f1819` (re-checked at the end: **unchanged**, 77 files).

## 2. What was delivered

**Owner decisions that shaped it** (asked before building): a client is authorised by **a private link of their own** (optional password) sent through the existing share kit, **nothing is e-mailed from the platform**; selections are **separate per client**, and the studio also gets a combined view.

**Data (migration 0012, additive)**: `proofing`, `proof_client`, `proof_selection`, `proof_submission` (section 3). **A selection is keyed by the canonical photo id (`media_asset.id`), never by file name**, so a rename or a re-upload cannot silently detach an approval; each submit freezes `[{asset_id, filename, note}]`, and the review page compares it with the live photo and flags **"File name changed since submission"** and **"No longer available"** instead of losing anything quietly.

**Studio (event tab "Proofing")**
* List of proofings (title, what the clients choose from, clients, completion %, deadline) and a create dialog: title, instructions, whole event / one album / one collection, minimum, maximum, deadline, download rule, link expiry. Up to 20 proofings per event and 20 clients per proofing.
* Detail page: settings card, and one card per client with a state chip (**Not opened / In progress / Reopened / Submitted / Approved**), progress ("5 / 5 selected - Maximum reached", "0 / 3 selected - 3 more selections required"), counts (maybe, rejected, favourites, notes), last activity, the client's own submit message, and **Review, Approve, Reopen, Replace link, Remove**.
* **Add client**: name, an optional e-mail ("nothing is ever sent to it"), link type invite or password. The link is shown **once** (copy, WhatsApp click-to-chat, mail app, QR); the platform sends nothing. **Replace link** gives a lost link a new secret, ends the old one and **keeps the client's selection**.
* **Approve** (only a submitted selection) locks it; **Reopen** (from submitted or approved) starts a new round with an optional note the client sees at the top of their page. The submitted version of each round is saved.
* **Review page**: pick a client or "All clients together"; filter chips (Selected, Maybe, Rejected, Favourites, With notes, Everything marked, Chosen by everyone, No longer available) with counts for one client; file-name search; each tile shows the file name, album and each client's choice, favourite and note.
* **Export** (built when you download, **never stored**, audited with counts only): **CSV** (client, state, choice, favourite, file name, photo id, album, folder, note, still available, captured, marked), **file names** one per line, and a **Lightroom one-line list** (`IMG_001, IMG_002, ...`, extension off by default). A check runs first and warns about duplicate names, spaces, commas, line breaks, a very long list and photos no longer available; the page has a short how-to and says plainly that **it has not been tried in Lightroom here**.
* Sharing tab: client links carry a "Proofing: title - client" badge and keep Replace / Revoke. Activity page: proofing events appear under Sharing with plain labels. Notification category **Client selections** (in-app and e-mail copy, on by default, switchable): "A client submitted their photo selection" (no client name in the title).
* Permissions: owner, admin, photographer and organizer manage; assigned collaborators can look and export (read-only); other workspaces get 404.

**Client (guest shell; Phase 15 themes apply)**
* A client link lands on **My selection** (`/guest/proofing`); the usual Favourites and Albums pages are hidden for these links (the heart is the persistent proofing favourite).
* Sticky progress and **Submit final selection**: "**186 / 250 selected - 64 more selections required**" (counts towards the minimum, then towards the maximum, so "4 / 5", never "5 / 3"), "Ready to submit", "Maximum reached (5)"; Submit stays disabled until the rules are met and asks first, with an optional message.
* Each tile: Select / Maybe / Reject (56 x 44 px) and a heart on the photo (44 x 44 px). Full-screen viewer with the same controls, a note box (saved when you leave it) and keys **S / M / X / F** (not while typing in the note). Filters (All, Selected, Maybe, Rejected, Favourites, With notes, Not chosen yet) with counts.
* After submit: read-only with a plain banner; reopened: banner with the studio's note; approved or past the deadline: read-only with a plain reason. A refused change (for example a sixth photo when the maximum is five) is explained and the photo stays unchanged.
* Downloads reuse the existing per-link permission (the studio's download rule is applied to every client link).

**Server rules**: the client is found **from the session's own link** (never from a request field); every write goes through the guest visibility rule (hidden, trashed, private-collection photos are 404 and leave the count); the **maximum is enforced under a row lock** so two tabs cannot exceed it; the minimum, maximum and "at least one" are re-checked on submit over photos still visible; a photographer's guest preview can look but not mark (403).

## 3. Migration

**0012 (additive)**: four new tables (`proofing`, `proof_client`, `proof_selection`, `proof_submission`), no change to existing tables. Proven first (`tests/test_migration_0012.py`: up from 0011 with data, down, up again, models equal migrations, constraints). Then applied to `afm`:
* backup `D:\qa_learning\Event_Photo_Platform\backups\afm_20261216-025232_rev0011_pre0012.dump` (141 KB, 295 entries in `pg_restore -l`), **restored into a scratch database** (revision 0011, 2 events, 24 photos), 0012 applied there (four empty tables, data intact), scratch database dropped;
* `alembic upgrade head` on `afm` -> **0012 (head)**; the four tables exist and are empty; no existing row was touched.

## 4. How it was verified in a browser (disposable stack, then removed)

Disposable database `afm_p16wt` at 0012, my own API (8013), worker and Vite (5198), own storage / register folders, 24 synthetic face-free photos, album "Ceremony" (the first 8), a studio account (`@example.com`). Observed:
1. **Studio**: Proofing tab -> create "Album selection" (3 to 5, instructions, whole event) -> two clients (Asha, Bimal) -> each link shown **once** in a dialog (never printed by me), both "Not opened" at 0 / 3.
2. **Client at 390 px (touch)**: the link landed on My selection; "0 / 3 selected - 3 more selections required", Submit disabled; two selected -> "1 more selection required"; Maybe, Reject and heart worked and **survived a reload**; at five "Maximum reached (5)" and a **sixth was refused with a plain message** and left unpressed (the browser console shows only that expected 409); target sizes measured 44 x 44 (heart) and 56 x 44 (choices); **no horizontal overflow**.
3. **Viewer**: S, M, X and F changed the photo's state (a refused S left it rejected); typing "six sexy" in the note did not trigger shortcuts; a note beginning `=HYPERLINK("http://evil.example","x")` was saved on leaving the box. Filters matched the counts (5 selected, 1 maybe, 2 rejected, 2 favourites, 1 note).
4. **Submit**: dialog ("5 photos... you cannot change your choices... the studio can reopen it") with a message -> "Submitted", every control disabled. Studio: the bell showed **"A client submitted their photo selection"** (no name), the card showed Submitted with the client's message.
5. **Review** (1280 px): combined view and filters (Maybe 1, Rejected 2, Favourites 2, With notes 1, Everything marked 9, Chosen by everyone none); file names complete.
6. **Exports** (fetched with the studio session, contents checked): CSV has the UTF-8 BOM and CRLF, a row per mark with the photo id and album, and the note cell reads **`'=HYPERLINK(...)`** (neutralised); the file-name list is `IMG_001.jpg` ... one per line; the Lightroom line is `IMG_001, IMG_002, IMG_006, IMG_007, IMG_008`. Each download is audited ("Exported a client's selection", three entries).
7. **Reopen** with a note -> the client page showed "The studio reopened your selection. 'Please pick one more photo of the family.'" and was editable (round 2); Asha swapped one photo and **submitted round 2**; **Approve** -> the client page said "approved" with no Submit button.
8. **Replace link** on the approved client: the new link opened on the same selection and state (5 selected, Approved); the **old link's page now said "Your visit has ended"**.
9. **Deadline**: set in the past -> Bimal's page said "The selection deadline has passed" with the controls disabled ("Closed"); extended to January -> editable again with "30 days left", a new selection counted.
10. **Isolation**: Bimal's marks list was empty while Asha had nine; the combined review showed each client's own choices.
11. **Sharing and Activity**: client links show the proofing badge (replaced ones show Revoked); Activity lists created, invited, submitted (twice), reopened, approved, exported (three) and settings changes.
12. **1280 px client view**: six tiles per row, sticky progress card, no overflow. **Console**: no errors or warnings in the walkthrough (apart from the expected 409 above).

**Defects found by the walkthrough and fixed** (section 7). Screenshots (16) are kept outside the repository in `D:\qa_learning\Event_Photo_Platform\backups\p16_screenshots\`. My processes were stopped by PID (API, worker and Vite with their child processes), the disposable database dropped and the scratch folder (photos, register, links) deleted. Your Vite (5173), the dev API (8000) and worker were not touched.

## 5. Tests (actual results)

* **Backend, new (69):** `test_phase16_proofing.py` **48** (permission matrix: managers, read-only collaborators, other workspace 404, anonymous 401; creation rules and the 20 / 20 caps; one-time client links and password links; the client's view of its photos; an ordinary link is not a proofing; marks: choices, favourites, notes (plain text, 500 characters), partial updates; **the maximum, and two tabs racing to pass it (threads)**; only photos the link may see; hidden or trashed photos leave the count; album and collection scopes and the private-collection rule; an album or collection in use cannot be deleted; preview cannot mark; submit rules (minimum, maximum, nothing selected); frozen after submit; frozen snapshot with ids and names; approve; reopen rounds with the note; the state the studio sees; deadline closes and extends; **client isolation** and "a client cannot name another client"; Replace link keeps the selection; revoke keeps the choices; remove and delete cascades; review filters and the combined view; **renamed and removed photos are flagged**; notification without the client's name and the category switch; audit rows without content; Activity grouping; database integrity), `test_phase16_exports.py` **20** (CSV formula neutralisation for each trigger character, BOM and CRLF, quoting, commas, line breaks, duplicates, spaces, the long-list warning, the Lightroom line, extension on and off, unavailable photos, slug, nothing stored), `test_migration_0012.py` **1**.
* **Older tests updated (3):** `test_migration_0004.py` (knows 0012), `test_phase8_workspace.py` and `test_phase14_mail.py` (the exact notification categories and e-mail defaults now include `proofing`).
* **Run (final, after the last code edit):** the nine files `test_phase16_proofing`, `test_phase16_exports`, `test_migration_0012`, `test_migration_0004`, `test_phase7_isolation`, `test_phase8_workspace`, `test_phase14_mail`, `test_phase11_guest`, `test_phase15_collections` together: **183 passed**. Earlier a wider adjacent session (also guest access, phase 13 QR, phase 14 guest, phase 15 design and galleries, migrations 0010 / 0011, account) gave 332 passed and 1 failed (the exact mail-defaults assertion, fixed; it passes in the run above). `ruff check app` and the new tests and migration: **all checks passed** (the existing code is not formatted with `ruff format`, so I did not format).
* **Portal, new (34):** `phase16.test.tsx` (the wording of progress ("186 / 250", "64 more selections required", "Maximum reached", "4 / 5"), locks and deadlines, time left, the deadline box round trip, the Activity labels without client or photo names, the client menu and landing, the client page (marks sent as partial updates, pressing again clears, the maximum message and rollback, filters, submit dialog and read-only result, reopened banner and closed deadline), the viewer (S, M, X, F, typing a note, locked state), the studio list and create dialog, client cards and states, Approve, Reopen with a note, Add client with the one-time link and the password rule, Replace link and Remove, read-only buttons, the review marks with renamed / unavailable flags, the export panel (download address, Lightroom caveat, warnings, CSV) and the Sharing badge).
* **Run:** `phase16` with phase 5, 8, 9, 10, 11, 13, 14, 15, guest and sharing after the last edits: **all passed** (81 + 170 tests in two runs). `pnpm exec tsc -b` clean; `oxlint` on the new files clean (the repository's older warnings remain); `pnpm build` was run once during the phase and succeeded (only the old chunk-size notice); the last four small edits (progress wording, review grid columns, a dialog title, an activity label) were checked by tests and `tsc`, not by a second build.
* **Whole backend and whole portal: not run** (rule: after Phase 18).

## 6. Security and privacy

* **One client can never reach another's selection**: the client row is found from the session's grant; no request field names a client or a proofing. Tested across clients of one proofing and of different proofings.
* **Visibility is the guest rule, not a copy of it**: marks and counts use `visible_filter` / `load_visible_asset`; a photo hidden, trashed or in a private collection the link cannot open answers 404 and drops out of the count.
* **The maximum cannot be beaten by two tabs** (row lock, threaded test); a locked selection (submitted, approved, past the deadline) refuses writes on the server, not only in the page.
* **CSV formula injection**: cells starting with `= + - @`, a tab or a carriage return are prefixed with `'` (a client's note is untrusted text opened in a spreadsheet). Verified on a real export. List exports flag names with line breaks and commas.
* **Nothing is sent**: no e-mail goes to a client; the client e-mail field is only the studio's note. No selfie or face data is involved. Audit rows hold ids and counts only (never notes, file names or client names).
* **Secrets**: client links are shown once to the studio and stored as a fingerprint (the existing grant model); I never printed one.
* Permissions as in section 2; other workspaces get 404; collaborators are read-only.
* **Known limits**: the studio's e-mail note about a client is stored readable (it is the studio's own data); a client who knows the one link can act as that client (that is what a private link is: use a password link for more).

## 7. Defects found and fixed during this phase

1. The Replace-link response did not carry the proofing fields the Sharing tab needs (filled in).
2. Two older tests asserted the exact notification categories (updated to include `proofing`).
3. Chromium at 390 px: the heart beside the choice buttons measured 41 px wide; it now sits on the photo at 44 x 44 px.
4. The progress read **"5 / 3 selected"** once the minimum was passed with a larger maximum; it now counts towards the minimum until it is met and then towards the maximum.
5. At 1280 px the review tiles cut file names ("IMG_001..."): two columns now, three only on very wide screens.
6. The Replace-link dialog title read "Replace Asha Mehta link?" (now "Replace Asha Mehta's link?").
7. `grant.replace` showed raw on the Activity page (it has a label now: "Replaced a share link"; the action itself is older than this phase).
8. Lint findings in my own new code: a state update inside an effect in the note box (redesigned: the text is kept as a draft and saved when you leave the box or close the viewer) and a re-export (import changed); `ruff` simplifications (SIM) in the new backend files.

## 8. Decisions made without explicit guidance, and what is not built

* **Only "Selected" counts** towards the minimum and maximum (Maybe, Rejected and favourites never do); the percentage is measured against the minimum.
* **After the deadline** a client is read-only (the studio extends the deadline or reopens the client); changing a deadline to a past time closes selection now; a past deadline on create is refused.
* **Collaborators are read-only** (`proofing.view`); the organizer can view and manage.
* **Proofing also works for standalone galleries** (closes the proofing part of P15-4).
* Replacing an ended client link is allowed (the existing replace behaviour) and re-links the same client with the selection intact.
* Limits: 20 proofings per event, 20 clients per proofing, 5,000 marked photos per client, notes of 500 characters, a submit message of 1,000, a reopen note of 300.
* The Lightroom list has no extension by default (catalogues usually hold RAW files); the file-name list has it on.
* **Not built (stated, in the backlog):** e-mailed invitations, reminders and deadline e-mails (P16-1, needs D10); a shared selection for a couple (P16-3); "Preview as this client" (P16-4); album page-spread design, print sales, payments and automatic Lightroom collections (P16-5); a notice when a deadline passes (P16-6); the gallery's masonry / editorial layouts inside the proofing grid and server-side filtering for thousands of photos (P16-7); a page listing earlier rounds (P16-8). **P15-1** (watermark position and opacity) and **P11-8** (upload approval queue) are re-phased to 17.

## 9. Known limitations

P16-1 to P16-9 in the backlog; the Lightroom list is **unverified** (D13); no real phone or screen reader check (D6); nothing is e-mailed.

## 10. State left running

* `afm` at **0012 (head)**; backup file above (keep it until you have reviewed Phase 16).
* The dev API (8000, `backups\run\api.pid`) and worker (`worker.pid`) run on the final Phase 16 backend code (started after the last backend edit). ClamAV container `afm_clamav` runs. Your Vite on 5173 was not touched (it serves the portal changes as you edit).
* **Committed as `8f52f28` and pushed (53 files, on top of `777cb6e`).** At hand-over nothing was committed and the working tree held Phase 16 only: 26 modified and 14 new code and test paths, plus the docs (5 modified: open decisions, handoff, API contracts, database schema, backlog; this report is new). Before the push `main` and `origin/main` were both `777cb6e`.

## 11. Reminders

**D13 (new): try the Lightroom file-name list in your Lightroom** - D10 choose the SMTP provider and sending domain (clients are not e-mailed until then) - **D11 `.env.local` sets `AFM_MATCH_THRESHOLD=0.45`, overriding your 0.40** - D12 fonts - D1 accuracy test - D3 legal review (now also the proofing wording for clients) - D5 tus - D6 selfie camera **and a printed poster** on a real phone (now also: proofing on a real phone) - backup retention period - register custody - ClamAV needs a managed production setup - live cloud certification not authorised - confirm the Groq Free plan (P9-2) - `D:\tmp_p9_final.txt` is still there for you to delete - (`777cb6e` is no longer pending: it was already on `origin/main`.)

STOP AFTER PHASE 16 - PROVIDE THE COMPLETION REPORT.
