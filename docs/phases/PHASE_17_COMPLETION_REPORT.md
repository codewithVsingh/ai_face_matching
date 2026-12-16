# Phase 17 - Digital invitations and RSVP: completion report

Date: 2026-12-16. Built and tested locally. **Committed and pushed to `origin/main` at the owner's word on 2026-12-16** (one commit on top of `6d5dd45`; its hash is in `git log` and is not written here, so that no docs-only follow-up commit is needed). Nothing was deployed and no real e-mail was sent: the browser walkthrough used a disposable database, synthetic photos with no faces, `@example.com` addresses and a local Mailpit catcher.
Backlog: `docs/roadmap/MASTER_PENDING_ITEMS.md` (new limits P17-1 to P17-12; P13-2, P15-1 and P11-8 re-phased again by your decision). Decisions: `docs/OPEN_DECISIONS.md` (**D14** new; D10 and D3 extended). Contracts: `docs/architecture/API_CONTRACTS.md` and `DATABASE_SCHEMA.md` (Phase 17 sections); privacy: `docs/privacy/PRIVACY_AND_CONSENT_REQUIREMENTS_DRAFT.md` (RSVP data).

## Verdicts (given separately)

| Area | Verdict |
|---|---|
| Implementation | **COMPLETE for the agreed scope**: four templates, custom event photographs, date / time / zone, venue and maps link, schedule, hosts, details, one shared invitation link with optional password, RSVP (Yes / Maybe / No, guest count, note, deadline, capacity), change and withdraw, calendar file, double opt-in e-mail confirmation and reminders (automatic and manual), WhatsApp text, QR through QR Studio, replies dashboard, CSV export. Not built: section 8. |
| Local integration | **PASS.** Migration **0013** applied to `afm` after a verified backup (section 3); the dev API (8000) and worker were restarted on the final backend code. Chromium walkthrough on a disposable stack at 390 and 1280 px (section 4). |
| Focused testing | **PASS.** 117 new backend tests and 93 new portal tests, plus the adjacent suites (section 5). |
| Full regression | **NOT RUN, by your rule** (next after Phase 18). |
| Security and privacy | **PASS for what can be tested here** (section 6): the draft is never public, a reply can only be changed with its own token, the link is derived (nothing secret stored), CSV cells cannot run as formulas, e-mail is double opt-in and never confirms or denies an address, no face or selfie data is involved. |
| Real mail | **NOT VERIFIED with a real provider** (D10): every e-mail was caught by a local Mailpit. |
| Visual quality | **PASS in a desktop Chromium at 1280 px and a touch-emulated 390 px phone for all four templates (light and dark) and all three cover layouts; a real phone is not checked** (D6). The calendar file was checked by its content, not by importing it into a calendar app. |
| Production readiness | **NOT production-ready.** Unchanged blockers: no real mail provider (so no reminder reaches a real guest), ClamAV is a local container only, cloud unverified, no pen or load test, D3 / D14 legal review, register custody. |

## 1. Phase 16 checkpoint

`main` = `6d5dd45` = `origin/main` (Phase 16 `8f52f28` plus the docs commit), tree clean at the start; `afm` at 0012; website hash `44236a66...f1819` (re-checked at the end: **unchanged**, 77 files).

## 2. What was delivered

**Owner decisions that shaped it** (asked before building, recommended options taken): (1) **one shared invitation link per event** (optional password, RSVP deadline, capacity; replaceable); (2) **separate links, shared event identity**: the invitation carries the event's name and look but opening it never shows a photo; (3) **reminders by e-mail through the existing outbox** (double opt-in, an honest "not set up" until SMTP / D10) **plus copy-text for WhatsApp**; (4) **no carry-overs**: poster designs (P13-2), watermark position and opacity (P15-1) and the upload approval queue (P11-8) are re-phased again, not built here.

**Data (migration 0013, additive)**: `invitation` (one per event: draft and published content, live switch, link version, password hash, RSVP rules, reminder timing) and `rsvp_response` (section 3). The invitation link is **derived** (`HMAC(secret, "invite:<event>:<link version>")`), never stored; **Replace link** bumps the version and the old link answers 404.

**Studio (event tab "Invitation", hidden for standalone galleries)**
* **Template and look**: Wedding, Birthday and celebration, Corporate, Conference (palette, display font, light or dark, accent), cover layout Full photo / Split / Minimal.
* **Details**: title, line under it, message, hosts (up to 4), start and optional end **as the clock at the venue plus an IANA time zone**, venue, address, **maps link** (https, Google / Apple / OpenStreetMap hosts only), schedule (up to 12 lines), "good to know" notes (up to 4, for example dress code), contact line.
* **Photos**: a cover and up to 6 photos chosen from the event's ready, non-trashed photos (checked when saved and again when served).
* **Preview** at 390 / 820 / 1280 px drawn by the same `InvitationView` guests get (the reply card in it is a sample).
* **Draft, then publish** (as in Phase 15): Save draft, Publish changes (confirm), Switch the link off, Discard changes; guests only ever read the published copy.
* **Reply rules (live at once, not part of the draft)**: collect replies on/off, reply-by deadline, places (capacity), most people in one reply (1 to 10), reminder timing (none, on the day, 1 to 14 days before), password (set, change, remove).
* **Share card**: copy link, copy message, WhatsApp, e-mail, **QR code and card through QR Studio** (headline "Scan to open the invitation"), **Replace the link** (confirm: old copies and QR codes stop at once, replies are kept), open as a guest.
* **Replies page** (`/invitation/replies`): totals (replies, people coming, maybe, no, places left), filter Yes / Maybe / No, search by name, table (name, answer, people, note, e-mail state, time), delete one reply, **Delete all replies** (confirm), **Export CSV** (built on download, never stored), **Send a reminder now** (confirm, goes to confirmed Yes / Maybe addresses, once per 12 hours, with a plain reason when disabled: mail not set up, nobody confirmed, sent a little while ago, event over, not published) and a **copyable WhatsApp reminder text**.
* Bell: notification category **RSVP replies** ("New RSVP replies" with the event name, no guest name, in-app only by default, at most one unread per event per hour). Activity page labels for every invitation action; audit rows hold ids and counts only.
* Permissions: owner, admin, photographer and **organizer manage**; an assigned **collaborator can look but not change, cannot see guests' e-mail addresses, cannot export the CSV and does not receive the link**; other workspaces get 404.

**Guest (standalone shell at `/i/<link>`, no sign-in, no cookie)**
* Hero in the chosen layout, when and where card (date and time **in the venue's zone**, "Add to calendar" `.ics`, "Open in maps" with `rel="noopener noreferrer"`; **no embedded map and no third-party request**), message, schedule, good to know, photos, **reply card**: name, Yes / Maybe / No, how many people (stepper, "up to N"), note, an optional "e-mail me a confirmation and one reminder" box shown **only when the server can send mail**, one-line privacy note.
* After replying: summary, **Change my reply** and **Withdraw my reply** (with confirm) from the edit token kept on that device, "We sent a message to m***@example.com" (the page never shows the full address back).
* States: password gate, deadline passed, no places left, replies switched off, event over, link replaced or switched off ("This invitation is not available").
* Mail pages `/i/mail/confirm` and `/i/mail/unsubscribe` (a button to press, so a mail scanner opening the link changes nothing); RFC 8058 one-click unsubscribe header.

**E-mail (needs `AFM_SMTP_*`, otherwise honestly absent)**: one confirmation mail per address (reply summary, **confirm button link, change-reply link, unsubscribe link**); the address becomes active only after the guest confirms; an unconfirmed address is deleted after 48 hours; **one automatic reminder** (worker sweep every 5 minutes) when "days before" has been reached, tracked per reply so a manual reminder is not repeated; every address is deleted **14 days after the event ends** and when the event is archived; a guest can unsubscribe at any time (the address is deleted, the reply stays). A queued, unsent mail for an address is **cancelled** when that address is withdrawn, replaced or deleted.

**Server rules**: capacity and the cap of 2,000 replies are checked **under a row lock on the invitation** (threaded test); RSVP rules apply immediately while text and look go through draft and publish; replies keep working after a republish; RSVP closes by itself when the event is over (end time, or start plus 12 hours when there is no end); the answer of the e-mail step is identical for any address (no probing); rate limits `invite.view`, `invite.file`, `invite.rsvp` (per IP and per invitation), `invite.reply`, `invite.rsvp_address` (3 a day per address), `invite.remind`.

## 3. Migration

**0013 (additive)**: two new tables, `invitation` (primary key `event_id`, composite foreign key to `event(id, org_id)` with cascade, checks for ranges and "live needs published") and `rsvp_response` (foreign keys to the event and the invitation, cascade; checks `attending_valid`, guests range by answer, `email_state_valid`, `email_matches_state`; index on `(event_id, created_at)`), no change to existing tables. Proven first (`tests/test_migration_0013.py`: up from 0012, down, up again, models equal migrations). Then applied to `afm`:
* backup `D:\qa_learning\Event_Photo_Platform\backups\afm_20261216-051819_rev0012_pre0013.dump` (156 KB), **restored into a scratch database** (revision 0012, 43 tables), 0013 applied there: **45 tables, no existing table's row count changed**, new tables empty; scratch database dropped;
* `alembic upgrade head` on `afm` -> **0013 (head)**; 43 to 45 tables, no row count changed. `afm` holds no invitation (everything below ran on a disposable database).

## 4. How it was verified in a browser (disposable stack, then removed)

Disposable database `afm_p17wt` at 0013, my own API (8014), worker, Vite (5197, started with `--bypass-lock` because yours holds the Vite lock on 5173), own storage / register folders, 8 synthetic face-free photos, Mailpit container (SMTP 11025, UI 18025), a studio account (`@example.com`). Observed:
1. **Studio**: empty state, every section filled, Save draft ("Draft, not published"), preview with the real photos at 390 and 1280, Publish (confirm: "Anyone with the link sees this invitation."), share card with the link.
2. **Guest, fresh browser with no cookies, 390 and 1280 px**: titled "Asha and Rohan"; hero, when / where, schedule, good to know, photos, reply card, contact line; no console errors, **no horizontal overflow**.
3. **Reply with e-mail**: Yes, 2 people, note, e-mail box ticked -> "You are on the list" and "We sent a message to m***@example.com"; the reply was remembered after a reload (edit token in `localStorage` only, nothing in `sessionStorage`); the confirmation mail arrived in Mailpit with the confirm, change-reply and unsubscribe links and the one-click headers.
4. **Mail links**: the **change-reply link opened on a fresh device** found the reply (and then removed the token from the address bar; this was a defect, section 7); Change my reply -> Maybe saved; the **confirm page** needs a button press ("Send me a reminder?" -> "Reminder is on").
5. **Replies page**: totals, filter (No: 2 rows), search ("meer" -> Meera), delete one (dialog), a guest **withdrawing** their own reply (the remembered token was cleared), **Delete all** (dialog states "All 5 replies ... cannot be undone"); a guest name beginning `=HYPERLINK(...)` shows as plain text.
6. **CSV** (fetched with the studio session): attachment, `no-store`, CRLF, header row, and the cells read **`'=HYPERLINK(...)`** and **`'+1 cmd note`** (neutralised). **Calendar file**: 18:30 to 23:00 Asia/Kolkata written as 13:00Z to 17:30Z, commas escaped, no personal data.
7. **Reminders**: **Send a reminder now** went only to the confirmed address (not to the unconfirmed one) and then said "sent a little while ago, next one possible after ..."; **the worker sweep sent the automatic reminder** to a second guest after they confirmed (it took the 5-minute sweep) and **did not send a second one to the guest already reminded by hand**; the reminder carries the change-reply and unsubscribe links; **unsubscribe** (a button; a second use is harmless) deleted the address and kept the reply.
8. **Rules**: places 4 -> "Yes" refused with `full` (left 0) while "No" is still accepted; 6 places -> 2 left, 3 people refused ("There is no room for that many", left 2), 2 accepted; the guest page said "This event is full: there are no places left."; a deadline in the past -> `deadline_passed` and the page said "The deadline for replies has passed."; **password**: the page showed a gate, a wrong password was refused, the right one opened it and **the photos loaded behind the password** (blob fetches with the pass header), the pass is kept for the tab only; removing the password through the checkbox worked.
9. **Replace the link**: dialog text as built; the old link answered 404 and the guest page said "This invitation is not available"; the new link worked and **all replies were kept**.
10. **Templates**: Wedding, Birthday and celebration, Corporate (light) and Conference (dark by default) published and opened as a guest at 390 and 1280 px, plus Wedding dark with the Split cover and Corporate dark with the Minimal cover: every image loaded, **no overflow, no console warning**; the editor preview was also measured for overflow in each template and each mode (light / dark) at both widths (I looked at the guest-page captures, not at every preview capture).
11. **Console** across the whole session: one error, the expected 401 from the sign-in check before logging in (and the browser's own line for the deliberate wrong-password 403).

45 screenshots are kept outside the repository in `D:\qa_learning\Event_Photo_Platform\backups\p17_screenshots\`. My processes were stopped by PID (API, worker, Vite), the disposable database dropped, the Mailpit container removed and the scratch folder (photos, register) deleted. **Your Vite (5173) and your dev API / worker were not touched until the restart in section 10.**

**Checked after the walkthrough by tests, `tsc` and `pnpm build` only (no second browser pass):** the confirmation dialog on "Send a reminder now" (section 7, item 8).

## 5. Tests (actual results)

* **Backend, new (117):** `test_phase17_invitations.py` **64** (permission matrix: managers, read-only collaborator without link / e-mail / export, other workspace 404, anonymous 401; content validation: maps host allow-list, https only, time zone, schedule and host limits, foreign or trashed photo 422; draft never public; publish needs a title and a start; live, unpublish, replace link, password, password pass; archived and deleted events answer 404; the public payload leaks nothing internal; the photo endpoint serves only the chosen photos at web size; ICS escaping; notification without a name and coalescing; audit rows without personal data; cascade on event delete; the link is derived and forged or old links answer the same 404), `test_phase17_rsvp.py` **52** (validation, deadline, capacity **under two threads**, the 2,000 cap, edit and withdraw only with the reply's own token, another reply's or another invitation's token refused, replies after republish, closed when the event is over; e-mail: not configured, pending -> confirm -> active, identical answers for any address, 3 a day per address, one-click unsubscribe, manual reminder only to confirmed Yes / Maybe and once per 12 hours, the sweep sends once, purges unconfirmed after 48 hours and every address 14 days after the event, **queued mail cancelled when an address is dropped**; CSV neutralisation read back with `csv.reader`, nothing stored), `test_migration_0013.py` **1**.
* **Older tests updated (4):** `test_migration_0004.py` (knows 0013), `test_phase8_workspace.py` and `test_phase14_mail.py` (the exact notification categories and defaults now include `rsvp`), `test_phase7_isolation.py` (the eleven public `/api/invite/*` routes are listed as public on purpose: the link is the credential).
* **Run (final):** the seven files `test_phase17_invitations`, `test_phase17_rsvp`, `test_migration_0013`, `test_migration_0004`, `test_phase7_isolation`, `test_phase8_workspace`, `test_phase14_mail` together: **193 passed**. Earlier a second session of the other adjacent suites (`test_phase7_web_security`, `test_phase11_guest`, `test_phase13_qr`, `test_phase15_collections`, `test_phase16_proofing`, and the isolation test) gave 136 passed and 1 failed (the isolation test, fixed by listing the new public routes; it passed on rerun). `ruff check app tests`: **all checks passed except one finding that was already there**: `tests/uploads/test_quota.py:241` BLE001 (blind `except Exception`, a Phase 7 file I did not touch).
* **Portal, new (93):** `phase17.test.tsx` (times shown as the venue's clock, wall-clock helpers, the four templates and their palettes, invitation text and share messages, storage helpers that never throw, the guest page: reply with and without e-mail box, remembered reply, change and withdraw with the edit token, the mail link `?e=` kept and removed from the address, a deleted reply forgotten, deadline and full states, password gate including a rejected stored pass, calendar download; the studio editor: sections, save and publish, preview, rules, replace link and password; the replies page: totals, filter, search, delete, delete all, reminder confirm and the disabled reasons, read-only collaborator; the mail confirm and unsubscribe pages; the Activity labels).
* **Run:** `phase17` with phase 8, 13, 14, 15, 16, guest, sharing and routing suites (9 files) **266 passed** (before the last two small edits); after them `phase17` alone **93 passed**. `pnpm exec tsc -b` clean; `pnpm build` succeeded (only the old chunk-size notice; run again after the last edit, the reminder-confirm dialog); `oxlint` on the new files shows **warnings only** (the same `set-state-in-effect` pattern the older files have).
* **Whole backend and whole portal: not run** (rule: after Phase 18).

## 6. Security and privacy

* **The draft never leaves the studio**: guests read a published snapshot; the public payload has no internal notes, client details or organisation data. Unknown, forged, replaced, switched-off, archived and deleted all answer the same 404.
* **Nothing secret is stored for the link** (derived HMAC); the link is shown only to the studio inside the app (a collaborator does not receive it) and I never printed one. Audit rows and logs hold ids and counts only (never names, notes, addresses, tokens or links).
* **A reply can only be read, changed or withdrawn with its own edit token** (sent in a header, bound to that reply and that invitation; another reply's or another invitation's token is refused). The token is independent of the link version.
* **Password**: hashed (argon2); a short-lived signed pass (12 hours) goes in a header; wrong passwords are counted by the existing failure limiter; photos behind a password are fetched with the header (an `<img>` cannot send one).
* **E-mail**: double opt-in; confirm and unsubscribe are buttons (POST), so a scanner cannot act; the answer is identical for any address; 3 mails a day per address; **the address is deleted** on unsubscribe, withdraw, replace, 48 hours unconfirmed, 14 days after the event and on archive; a queued unsent mail is cancelled with it. The page shows only `m***@example.com` back.
* **CSV formula injection**: cells starting with `= + - @`, tab or carriage return are prefixed with `'`; verified on a real export (names and notes are untrusted text opened in a spreadsheet). The file is built on download, never stored.
* **Photos**: only the cover and chosen photos, web size, never originals; not watermarked (the host chose them for sharing); the invitation never opens the gallery.
* **No third-party requests** from the guest page (no embedded map, fonts are the bundled ones). No selfie, face or biometric data is involved.
* **Known limits**: anyone holding the link can reply, repeatedly and under any name (it is a shared link, as you chose; a password and the limits are the guards); the guest's name, note and optional e-mail address are personal data, so **D3 / D14** cover the wording and the retention.

## 7. Defects found and fixed during this phase

1. **Stale refetch (real bug, found by the portal tests)**: after a reply the form refetched with an outdated closure and sent a **null edit token**; it now invalidates the reply query instead.
2. The password box flashed away and back when a stored pass was rejected (previous answer is now kept while the new one loads).
3. "1 replys" on the Activity page (the shared `plural()` helper): now written out.
4. `test_phase7_isolation` failed because the new public routes were not listed as public (listed).
5. **A queued, unsent e-mail for an address that was withdrawn, replaced or deleted was still sent** (found in review): now cancelled.
6. **A collaborator received the invitation link** (found in review): now only managers do; the test asserts it.
7. **The "change your reply" link in the mail carried the edit token as `?e=` but the page ignored it**, so on another device it showed an empty form (found in the walkthrough): the page now keeps the token and removes it from the address bar; tested.
8. **"Send a reminder now" mailed guests on one click** (found in the walkthrough): it now asks first and says how many guests will get it (tests, `tsc` and a build; no second browser pass).
9. `tzdata` was not declared as a backend dependency (it arrived only through `psycopg` on Windows); it is declared in `pyproject.toml` now (invitation times use IANA zones).
10. Lint findings in my own new code (literal control characters in tests, a re-imported fixture, a state update in an effect, a re-export): fixed or restructured.
11. Process note, not a defect: a second Vite dev server is refused while yours runs ("Found another Vite dev process"); the walkthrough used `--bypass-lock`.

## 8. Decisions made without explicit guidance, and what is not built

* **Roles**: the organizer manages, a collaborator is read-only (cannot see addresses, cannot export, does not get the link); the CSV needs `invitation.manage`.
* **Events only**: invitations belong to events; the tab is hidden for standalone galleries and the API answers 409.
* **RSVP rules apply immediately**; look and text go draft -> publish; replies keep working after a republish.
* **No per-guest list**; photos on the page are not watermarked and web size only; a maps **link** only; at most 6 photos, 4 hosts, 12 schedule lines, 4 notes, a message of 1,500 characters.
* **Addresses are deleted 14 days after the event**; the replies themselves stay until the host deletes them (policy to be decided with D3 / R1).
* **RSVP closes by itself** when the event is over (end time, or start plus 12 hours without an end).
* Reminders are tracked per reply (`reminded_at`), so a manual reminder is not repeated by the automatic one; a manual one is allowed once per 12 hours after a confirmation; the columns are `email_requested_at` and `last_manual_reminder_at` (not the `reminder_sent_at` in the plan); "Delete all replies" exists in addition to deleting one.
* The reply cap is 2,000 per invitation; capacity 1 to 5,000; most people per reply 1 to 10.
* **Not built (stated, in the backlog):** a personal link per guest, a guest list or import, plus-one names, meal choices, seating; a button from the invitation into the gallery (your decision 2); WhatsApp Business API and SMS; recurring and multi-day events; **poster designs (P13-2), watermark position and opacity (P15-1) and the upload approval queue (P11-8)**: re-phased again by your decision (the target phases in the backlog are my proposal).

## 9. Known limitations

P17-1 to P17-12 in the backlog. The ones to know first: **no reminder can reach a real guest until D10**; the shared link means **anyone with it can reply, more than once**; after **Replace link** the old "change your reply" links in earlier e-mails stop working and a guest who opens the new link on the same device sees an empty form; **when the event is full the page hides the reply form**, although the server would still accept a "No"; the e-mail and privacy wording is a draft (D14); checked in a desktop Chromium and a touch-emulated phone, not on a real phone, and the calendar file was not imported into a calendar app.

## 10. State left running

* `afm` at **0013 (head)**; backup file above (keep it until you have reviewed Phase 17).
* The dev API (8000, `backups\run\api.pid` = 44564) and worker (`worker.pid` = 14136) were **restarted on the final Phase 17 backend code** (the previous ones, started by me in earlier phases, were stopped by PID). `/healthz` answers, the worker logged its start and a public invitation route answers a uniform 404 for an unknown link. ClamAV container `afm_clamav` runs. Your Vite on 5173 was not touched (it serves the portal changes as you edit).
* **Committed and pushed in one commit on top of `6d5dd45`** (owner's word, 2026-12-16). At hand-over the working tree held Phase 17 only: 25 modified code and test paths (including `pyproject.toml`), 14 new code and test paths (the invitation backend and tests, the migration, the portal `features/invitation`, `pages/invite`, two studio pages, `invite.css`, `phase17.test.tsx`), plus the docs (modified: open decisions, handoff, API contracts, database schema, privacy draft, backlog; this report is new). Before the push `main` and `origin/main` were both `6d5dd45`.

## 11. Reminders

**D14 (new): the wording of the invitation's e-mails and privacy notes (part of the D3 review)** - D10 choose the SMTP provider and sending domain (**invitation reminders and confirmations reach no real guest until then**) - **D11 `.env.local` sets `AFM_MATCH_THRESHOLD=0.45`, overriding your 0.40** - D12 fonts - D13 try the Lightroom list - D1 accuracy test - D3 legal review (now also the invitation wording) - D5 tus - D6 selfie camera, a printed poster, **and now an invitation (and its calendar file) on a real phone** - backup retention period - register custody - ClamAV needs a managed production setup - live cloud certification not authorised - confirm the Groq Free plan (P9-2) - `D:\tmp_p9_final.txt` is still there for you to delete.

STOP AFTER PHASE 17 - PROVIDE THE COMPLETION REPORT.
