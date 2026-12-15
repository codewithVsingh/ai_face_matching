# Phase 14 - E-mail delivery, notifications, guest photo-removal requests and event-local alerts: completion report

Date: 2026-12-15. Built and tested locally; **committed as `e970bd3` and pushed to `origin/main` (`35e6201`)**. Nothing was deployed and **no e-mail was sent to any real address**: the browser walkthrough used a throw-away local mail catcher and `@example.com` addresses only.
Backlog: `docs/roadmap/MASTER_PENDING_ITEMS.md` (closed: P11-1, P8-4, P9-3; reduced: P8-5, P8-1, P7-4, P8-11, P9-4; new limits P14-1 to P14-12). Decisions: `docs/OPEN_DECISIONS.md` (D3 extended, **D10** and **D11** new).

## Verdicts (given separately)

| Area | Verdict |
|---|---|
| Implementation | **COMPLETE for the agreed scope**: SMTP e-mail with a retrying outbox and an honest "not set up" state; invitation e-mails; optional e-mail copy of notifications; guest photo-removal requests with a studio inbox; event-local guest e-mail alerts (double opt-in, one-click unsubscribe, return link); a "new photos" banner for guests. Limits in section 8. |
| Local integration | **PASS.** Migration **0010** applied to `afm` after a verified backup (section 3); API (8000) and worker restarted on the final code. Chromium walkthrough (desktop 1280x800 and phone 390x844) with a local mail catcher: test e-mail, invitation, alert confirmation, digest, removal notice all arrived and their links worked; an outage of the mail server was reported honestly and recovered by itself. |
| Focused testing | **PASS.** 61 new backend tests, 25 new portal tests (section 5). |
| Full regression | **PASS.** Backend: the whole suite, run alone, **824 passed, 0 failed** (14 min). Portal: **19 files / 264 tests passed**; `tsc -b` clean; one `pnpm build` clean (only the existing one-big-chunk notice); `ruff check app` clean; oxlint shows no warning in any file Phase 14 touched (the remaining ones are older). The first full runs found **10 failing tests with 5 causes**, all fixed (section 7): an old migration helper, a route list, a preference payload, and two tests that read your `.env.local`. One later run was discarded because I started a second test session on the same test database; the reported run was done alone. |
| Security and privacy | **PASS for what can be tested here** (section 6). No new biometric data; guest e-mail addresses live for one event only; mail links carry no stored secret; nothing is hidden or removed automatically. |
| Mail deliverability | **NOT VERIFIED.** Nothing was sent through a real provider. SPF/DKIM/DMARC, inbox placement, bounces and how Gmail/Outlook/Apple Mail draw the messages are untested and are your provider choice (D10). |
| Production readiness | **NOT production-ready.** Unchanged blockers: no real mail provider, ClamAV is a local container only, cloud unverified, no pen/load test, D3 legal review, register custody. |

## 1. Phase 13 checkpoint

`main` = `origin/main` = `30442bb` at the start, tree clean; `afm` at 0009; ClamAV, API and worker running; website hash `44236a66...f1819` (re-checked at the end: unchanged).

## 2. What was delivered

**E-mail subsystem (backend)**
* `app/mailer.py` (standard-library `smtplib`; no new dependency). Settings `AFM_SMTP_HOST/PORT/USERNAME/PASSWORD/SECURITY` (`starttls`, `ssl`, or `none` only for a local/private host), `AFM_MAIL_FROM_ADDRESS/NAME`; `AFM_SUPPORT_EMAIL` becomes the Reply-To. E-mail is "configured" only when a host and a valid from-address exist; there is no on/off flag. Header-injection safe, plain text plus a minimal HTML copy, **no tracking pixels or link rewriting**, fixed templates only (`app/mailtext.py`).
* **Outbox** (`app/outbox.py`, table `outbound_message`): requests only **queue**; the worker sends (claim with `FOR UPDATE SKIP LOCKED`, send outside the transaction, record the outcome). Retries after 1, 5, 30 and 120 minutes, 5 attempts; a refused recipient fails at once; a connection failure pauses sending for a minute without using up attempts; a stuck message is reclaimed after 10 minutes; **the body and unsubscribe link are wiped when a message is sent or has failed**; only a failure *code* is kept; finished rows are deleted after 14 days. Caps: 20 invitation e-mails per workspace per day; a message that is already waiting is never queued twice; minimum gaps per kind (a confirmation to the same address at most once per 15 minutes, a notification once per person and category per minute, a test e-mail once per 10 seconds).
* **Honest status** (`GET /api/workspaces/{org}/email`, owners and admins): configured or not, why not, waiting / sent / failed in 24 h, and **Send a test e-mail to me**, which goes through the same queue and reports what the worker really did ("delivered to the mail server", "waiting to retry - the mail server could not be reached", ...). When e-mail is not set up the card says so, names the settings, and every dependent screen behaves accordingly (invitation links are copied by hand, guests are not offered alerts).

**Photographer side**
* **Invitation e-mail (P8-4)**: the copy-link flow is unchanged; if mail is set up an invitation e-mail is also queued and the invite dialog says exactly what happened (queued / no mail server / daily limit).
* **Notification e-mail copy (P8-5)**: each category has *In the app* and *By e-mail* choices (new category **Guest requests**; defaults: on for team, system and guests, off for uploads). In-app off means no e-mail; one e-mail per person and category per minute. Account e-mails are **not verified** (P14-2), so the mail text is minimal: no photo, no guest reason, no name.
* **P9-3**: the activity log "Team" category now includes event assignment and removal. **P7-4 (part)**: quarantine and processing failures are now audited. **P8-11**: notification polling pauses in a hidden tab and refreshes on focus. **P8-1**: the support address is the Reply-To of every mail.

**Guest photo-removal request (P11-1)**
* In the photo viewer: "Ask the studio to remove this photo" (optional reason up to 300 characters; no name or contact is asked). One open request per guest per photo; limits per guest and per address; refused for a photographer's preview. **Nothing is hidden automatically** (anyone with a link could otherwise remove other people's photos).
* Studio side: **Requests** tab in the event control center (badge with the number waiting; *Waiting* / *Decided*); per photo **Hide from guests**, **Move to trash** or **Keep it**, using the existing hide and trash code, audited. The first request for a photo notifies owners, admins and the event creator (bell and, if chosen, e-mail); resolved requests are forgotten after 30 days.

**Guest e-mail alerts (event-local; no accounts, no biometrics)**
* Offered on the guest home **only when mail is set up**: "Get an e-mail when more photos are added". Double opt-in (a confirmation e-mail; the confirm step is a button on a page, so mail scanners that open links change nothing); the answer is the same whether or not the address is already known. Limits: per guest session, per IP, 3 per address per day, 500 per event; unconfirmed sign-ups are deleted after 48 hours.
* The worker sends **one digest** ("3 new photos in <event>") after a 10-minute quiet period, at most one per 6 hours and 10 per subscription, based on a count watermark (not on timestamps). Every e-mail has a visible unsubscribe link and RFC 8058 `List-Unsubscribe` / `List-Unsubscribe-Post` headers. The address is **deleted** on unsubscribe, link switch-off or replacement, link expiry, event archive and event deletion.
* The mail's **"Open the gallery"** link (`/g/r/<token>`) starts a new guest session for the same link through the same rules as the original (revoked, expired, archived, password, rate limits). Tokens are derived on demand (`HMAC-SHA256`), **nothing secret is stored**. To find new photos of themselves, a guest searches again with a selfie: **no face data or selfie is kept**.
* Guests with the gallery open see **"N new photos were added" - Show them / Later** (checked every 60 seconds while the tab is visible).

## 3. Migration

**0010 (additive)**: tables `outbound_message`, `photo_removal_request`, `guest_subscription` (+ indexes). Proven first on a disposable database (up, down, up, data survives, models equal migrations; `tests/test_migration_0010.py`). Then applied to `afm`:
* backup `D:\qa_learning\Event_Photo_Platform\backups\afm_20261215-223716_rev0009_pre0010.dump` (102,570 bytes); **restored into a scratch database: 33 tables, row counts identical in every table, revision 0009**; scratch database dropped;
* `alembic upgrade head` -> **0010 (head)**; the three new tables are empty. No existing row was touched.

## 4. How it was verified in a browser (disposable stack, then removed)

Disposable database `afm_p14wt` at 0010, my own API (8012), worker and Vite (5199), a local Mailpit container on loopback ports (a copy of the image the Supabase CLI already had on this PC; MIT, dev-only, listed in `docs/THIRD_PARTY_NOTICES.md`), nine synthetic photos with no faces. Observed in Mailpit and the database:
1. Settings > Notifications with **no mail server**: the card says "not set up", names the settings and the test button is disabled. With the mail server set: **test e-mail** queued -> worker -> delivered; the card changed to "delivered to the mail server" by itself. The e-mail carried the support address as Reply-To and an `Auto-Submitted` header.
2. **Invitation** e-mail delivered; its link, opened in a fresh browser, shows the invitation (address masked).
3. Guest signs up for alerts -> **confirmation e-mail** -> link opens a page with a button -> "Alerts are on". Three more photos uploaded -> after the quiet period (made to pass by moving a timestamp in the disposable database, the way the tests do; no switch exists in the product) **"3 new photos in Priya and Dev - Wedding"** arrived with the unsubscribe link and the one-click headers.
4. The digest's **gallery link** opened the gallery in a fresh browser (9 photos, no console errors). The **unsubscribe link** on a phone-sized screen deleted the address (**0 rows left**).
5. A second guest subscribed and confirmed; the studio **switched the link off** -> the subscription row was deleted (1 -> 0).
6. Guest **removal request** with a reason -> the studio got a bell notification and an e-mail ("A guest asked to remove a photo", no photo and no reason in it), the Requests tab showed the photo, reason and count; **Hide from guests** -> the guest gallery went from 9 to 8 photos; the request moved to *Decided*.
7. "N new photos" banner: 2 photos uploaded while a guest gallery was open -> the banner appeared within the minute; *Show them* took the gallery from 8 to 10 photos.
8. **Mail server stopped**: a test e-mail showed "waiting to retry - the mail server could not be reached" (not success); after the server came back the same message was delivered by itself.
9. Outbox rows of every sent message had their body wiped (`body IS NULL`). Phone-sized screens (390x844) had no horizontal overflow. Browser console errors: none besides the expected 401 before sign-in.

Screenshots (18) are kept outside the repository in `D:\qa_learning\Event_Photo_Platform\backups\p14_screenshots\`. My processes were stopped by PID, the mail container and the database `afm_p14wt` removed, the scratch folder deleted. Your Vite (5173) was not touched.

## 5. Tests (actual results)

* **Backend, new (61):** `test_phase14_mail.py` **32** (mail settings and what counts as configured, header-injection strings, no secret in logs or results, outbox claim / retry / back-off / permanent refusal / connection pause / stuck message / body wipe / purge / two workers never sending the same message, invitation e-mail and daily cap, notification e-mail preferences and defaults, one mail per minute, the test e-mail and its status, who may see it); `test_phase14_guest.py` **28** (removal requests: only visible photos, preview refused, one-line short reasons, limits, hide / trash / dismiss and who may decide, purge after 30 days, a request outliving its session; alerts: offered only when mail works, double opt-in, same answer for known and unknown addresses, forged / expired / wrong-purpose links do nothing, unsubscribe by page and by one-click, digest watermark with quiet period, 6-hour gap and caps, album-scoped links, falling counts, cleanup on revoke / replace / expiry / archive / event delete, return link incl. password / revoked / expired / archived / preview, the pulse endpoint); `test_migration_0010.py` **1** (up, down, up with data kept, models equal migrations, constraints).
* **Older tests updated (4 files + test setup):** `test_migration_0004.py` (knows 0010; one mid-test check moved to head), `test_phase7_isolation.py` (four token-only guest routes listed as public), `test_phase8_workspace.py` (new category), `tests/conftest.py` (a no-real-mail guard for every test, a `mailbox` fixture, and the `.env.local` pins).
* **Whole backend:** **824 passed, 0 failed.** `ruff check app` clean; new files formatted (`guest.py`, `test_migration_0004.py` and the generated migration style were already unformatted before this phase and were left alone).
* **Portal, new (25):** `phase14.test.tsx` (notification choices and the e-mail card in all states, test e-mail reporting what the worker did, invitation messages for queued / no mail server / daily limit, the Requests inbox and its three actions, the removal dialog and its confirmation, alert sign-up shown only when mail works, confirm and unsubscribe pages, the return link, the new-photos banner, Help wording). Fixtures in `phase8` and `phase11` tests were corrected (the real `categories` shape; new session fields). **Whole portal: 19 files / 264 passed.**
* **Browser:** section 4.

## 6. Security and privacy

* **Selfies are still never stored**, embeddings stay event-local, and Phase 14 adds **no biometric data**. A guest's e-mail address is stored only for the event they chose, is never used for another event, is not connected to any face data, and is deleted on unsubscribe, link switch-off or replacement, expiry, archive and event deletion (and unconfirmed sign-ups after 48 hours).
* Mail links hold no stored secret (derived HMAC tokens, recomputed on use; a forged or wrong-purpose token does nothing). Opening a link never changes anything: confirm and unsubscribe are buttons (POST). Unsubscribe always answers the same way, and so does sign-up, so nobody can find out who is subscribed.
* The SMTP password is never logged, returned or stored in the outbox; failures are stored as codes, not provider text; message bodies are wiped once sent. Subject, addresses and the removal reason are stripped of line breaks (header injection), templates are fixed.
* Abuse limits: invitation e-mails per workspace per day, minimum gaps between mails of the same kind to the same address (section 2), guest sign-up per session / IP / address / event, removal requests per guest and per IP, test e-mail 5 per hour. Removal requests are anonymous and never act on their own.
* **Known limits** (P14-1 to P14-12): account e-mails unverified; no bounce handling; an older database restored from backup could bring back an unsubscribed address (needs a register entry, left for Phase 23 with D8); the return link is as sensitive as the gallery link; rotating `AFM_SECRET_KEY` invalidates mailed links; alert addresses are readable in the database (needed to send).

## 7. Defects found and fixed during this phase

1. **The notification settings page crashed against the real API and had since Phase 8**: the API has always returned `categories` as an object, the portal expected a list, and the mocked tests copied the wrong shape. Only the browser walkthrough found it. Fixed; the fixtures now use the real shape and a backend test pins it.
2. Layout slips seen in the walkthrough and fixed: checkboxes of the notification rows wrapped differently per row; on a phone the sender address ran into the "Waiting" count; a stray separator in the Requests card; the alert confirm/unsubscribe pages had no `main` landmark; the "delivered to the mail server" footnote showed even when mail was not set up.
3. **The full test run depended on your `.env.local`** (`AFM_MATCH_THRESHOLD=0.45`, ClamAV `required`) and failed two tests that expect the defaults. The test setup now pins 0.40 and scanning off. **See D11: your file still overrides the threshold you chose.**
4. Four older tests assumed the old state and were updated: the migration helper did not know 0010; the route-isolation test did not list the four token-only guest routes; the Phase 8 preference test did not know the new category; a mid-test migration check that only held while 0009 was the head.
5. Slips caught by tests while building: a response field that clashed with an existing one (renamed `email_delivery`), a keyword clash in the audit call, a default argument bound too early so tests could not replace the sender, and a one-click unsubscribe that must not parse a form body (now its own query-only endpoint).

## 8. Decisions made without explicit guidance

* Digest timing: 10-minute quiet period, one per 6 hours, 10 per subscription, 500 subscriptions per event (all constants, easy to change).
* The e-mail copy of the "uploads" category is off by default (noisy); the others are on.
* A removal request is per guest session, not per person (guests are anonymous); several guests asking for the same photo show as one card with a count.
* No audit row for rate-limit denials or gate closures (an attacker could flood the log): they stay in the logs only (P7-4).
* Mail text is plain English only (no translation system exists yet).

## 9. Known limitations

P14-1 (no real provider: **you choose**), P14-2 (unverified account e-mails, no password reset by e-mail), P14-3 (no bounce handling), P14-4 (restore could resurrect an unsubscribed address), P14-5 to P14-12 (return link is a bearer secret, key rotation, WhatsApp API/SMS/push not built, mail rendering unchecked in real clients, polling not push, no per-message failure list, plain-text addresses). P10-5, P11-3 and P13-6 stay open as stated in the backlog.

## 10. State left running

* `afm` at **0010 (head)**; backup file above (keep it until you have reviewed Phase 14).
* API (8000, launcher PID in `backups\run\api.pid`) and worker (`worker.pid`) restarted on the final Phase 14 code with your normal settings: **no mail server is configured there**, so the portal there shows "not set up" and sends nothing. ClamAV container `afm_clamav` runs. Your Vite on 5173 was not touched.
* Committed as `e970bd3` (on top of `30442bb`) and pushed with the docs commit `35e6201`.

## 11. Reminders

**D10 (new): choose the SMTP provider and sending domain, set the `AFM_SMTP_*` settings, publish SPF/DKIM/DMARC, then use "Send a test e-mail to me"** - **D11 (new): `.env.local` sets `AFM_MATCH_THRESHOLD=0.45`, overriding your 0.40** - D3 legal review (now also the alert, unsubscribe and removal-request wording) - D5 tus - D6 selfie camera on a real phone and a **printed poster scanned with a real phone** - backup retention period - register custody - ClamAV needs a managed production setup - live cloud certification not authorised - confirm the Groq Free plan (P9-2) - `D:\tmp_p9_final.txt` is still there (yours to delete). The next full regression is due after Phase 18.

STOP AFTER PHASE 14 - PROVIDE THE COMPLETION REPORT.
