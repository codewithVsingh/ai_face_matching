# Phase 22 - Subscription, billing and platform administration: completion report

Date: 2026-12-17. Built, focused-tested, walked through in Chromium, then put through the **full backend and portal regression** (the last gate, as you asked). **Commit is local; push happens only on the owner's word.** Nothing was deployed. **No payment was made or attempted, no payment-provider call was made, no real e-mail was sent and no live cloud call was made.** All walkthrough data was synthetic (`@example.com`, generated images); the owner's pictures were not read or copied.

Backlog: `docs/roadmap/MASTER_PENDING_ITEMS.md` (**P8-6, P11-8, P12-5, P13-2, P14-2 and P21-8 closed; P19-4 stays open**; new limits P22-1 to P22-15). Decisions: `docs/OPEN_DECISIONS.md` (**D19 new**). Contract: `docs/architecture/BILLING_CONTRACT.md` (new); `API_CONTRACTS.md`, `DATABASE_SCHEMA.md`, `PLATFORM_ARCHITECTURE.md` and the privacy draft have Phase 22 sections.

## Verdicts (given separately)

| Area | Verdict |
|---|---|
| Implementation | **COMPLETE for the agreed scope** (section 1): plans and Frames, enforced limits, Event Passes, add-ons, GST invoices and credit notes, the subscription lifecycle, a gateway layer, the platform administration console, e-mail confirmation and password reset, the upload approval queue, automatic re-scan, poster designs. Deviations and gaps are in section 7. |
| Local integration | **PASS.** Migration **0022** applied to `afm` after a verified backup and a scratch rehearsal (section 3). Chromium walkthrough on a disposable stack (section 4) covered registration, the Pinhole limits, a simulated purchase, the invoice, a pass, the whole administration console, password reset and e-mail confirmation through a local mail catcher, the approval queue, automatic re-scan, the poster designer and a 300-photo portfolio. It found **four defects** the automated tests had not, all fixed with tests (section 6). |
| Focused testing | **PASS** (section 5): 71 new backend tests and 30 new portal tests plus adjacent suites. |
| Full regression | **PASS after two test-only fixes.** One full backend session, alone: **1,415 tests, 1,413 passed, 2 failed** (35 minutes). Both failures were in `test_phase14_mail.py` and were caused by this phase's intended behaviour, not by a product bug: (1) the e-mail preference list now has a **billing** category (expected value updated); (2) registration now queues a confirmation mail, and the outbox sends five messages per pass, so a test that delivered once no longer reached the "team joined" mail (the test now drains the queue). `test_phase14_mail.py` re-run in isolation: **32 passed**. No application code changed after the full run. Portal: **27 files, 583 tests, all passed** (`--maxWorkers=4`), `tsc -b` clean, `pnpm build` ok, `oxlint` warnings only (as before). Desktop suite: 43 passed. `ruff check app` clean; `ruff check tests` reports 3 findings in older test files this phase did not touch (Phase 8, Phase 18 and quota tests). |
| Security and privacy | **PASS with open owner decisions (D19).** The administrator flag is set only from the server command line, opens `/api/admin/*` and nothing else (a test asserts membership checks are unchanged), shows counts only and needs a recorded reason for every change, which the owner sees as "Platform support". Webhooks are verified by signature before anything is read and are idempotent; amounts must match; no card data exists anywhere. Reset and confirmation links are signed, expire, are bound (to the address and to the current password) and a reset works once; the forgot-password answer is identical for every address. Billing mail goes only to a confirmed address. Pending uploads are hidden from every guest route. The simulated gateway is refused in production. |
| Payments | **LIVE NOT RUN.** The Razorpay adapter is written to the documented API and has only ever been exercised against a fake gateway and signed test webhooks. The first real payment needs your own test keys and your authorisation (Phase 23). |
| Production readiness | **NOT READY for charging money.** All prices, plan limits and GST wording are drafts (D19); invoices are not tax-certified (P22-3); no recurring payments (P22-6); only three limits are enforced (P22-4); live payments are untested (P22-1). As an internal tool for plans and limits with hand-recorded payments it works today. |

## 1. What was built

**Server (migration 0022, additive).** Tables `plan`, `subscription`, `event_pass`, `billing_profile`, `platform_setting`, `billing_invoice`, `payment_event`; columns on `app_user` (`email_verified_at`, `is_platform_admin`), `organization` (`suspended_at`, `suspended_reason`), `event` (`review_new_uploads`, `poster_design`), `media_asset` (`review_state`, `reviewed_by`, `reviewed_at`, `face_index_gate`). Code: `app/billing/` (catalogue, entitlements, gateway, invoices, lifecycle, service), `app/api/{billing,admin,account_mail,event_review}.py`, `app/rescan.py`, `app/review.py`, permissions `billing.view` / `billing.manage` / `uploads.review`, worker steps for the billing sweep and the re-scan sweep, server command `python -m app.cli admin grant|revoke|list`.

**Commercial model (drafts, D19).** The billing unit is a **Frame** (one live photo). Plans: Pinhole (free: 2,000 Frames, 2 live events, 1 seat), Lens 20,000, Prime 50,000, Zoom 1,50,000, Wide 3,00,000, Panorama 6,00,000, Darkroom (by arrangement) and Founders (legacy, unlimited). Cycles monthly, quarterly -10%, half-yearly -20%, annual -30%. Event Passes (single, packs of 5, 15, 40, Plus) and two add-ons (Extra Frames, Studio seat). GST 18%, prices before GST.

**Existing and new workspaces.** A workspace with no subscription row is a **founding workspace with no limits** (every workspace that existed before the migration, including the two on `afm`). A new workspace starts on Pinhole.

**Enforcement.** Frames at every upload entry (browser, direct, desktop uploader), live events at event creation and restore, seats at invitation and acceptance, each with a stable `402 plan_limit` and a plain message; a suspended workspace gets `423` on the same writes and its public portfolio goes offline. **Billing never deletes or hides data.**

**Invoices.** Numbered only when paid (`EL/INV/2026-27/000001`, credit notes `EL/CN/...`), CGST + SGST inside the supplier's state, IGST otherwise, frozen once issued, a printable page, marked as a layout draft until the supplier's details are set and as simulated when no money moved.

**Platform administration console** (`/admin`, only for the flag): workspaces and detail, change plan, set limits, extend a period, grant passes, record an offline payment, suspend and restore, mark an order paid, credit notes, plan and price editor, platform settings, payment event log.

**Portal.** Subscription page rebuilt (plan, meters, plan cards with a cycle switch, passes, add-ons, invoices, billing details, honest gateway states), invoice page, limit notices in the event, team and upload paths, admin console, forgot, reset and confirm pages, an unconfirmed-address banner, "Needs approval" tab and the event setting, AI Delivery "being scanned again" note, activity labels, and QR Studio's three new designs, bundled fonts, background photo, saved design and story JPEG.

## 2. Decisions the owner made

Full billing engine with the **gateway not live** (fake gateway and signed test webhooks only; no provider call ever); existing workspaces on a no-limits Founders footing and new ones on Pinhole with limits enforced; e-mail confirmation and password reset built, billing mail only to confirmed addresses, delivery waiting for an SMTP provider (D10); a separate administration console with the flag granted only from the server command line. "Shift regression after this phase": the full regression ran last (section 5).

## 3. Migration

`0022` (additive). Backup `backups/afm_20261217_1618_rev0021_pre0022.dump` (503 entries, verified with `pg_restore --list`), restored into a scratch database first; 0022 applied there, downgraded to 0021 and applied again; then applied to `afm`, which is now at **0022** with eight seeded plans and **no subscription rows** (both existing workspaces are founding workspaces, unchanged). Scratch databases dropped.

## 4. How it was verified in a browser (disposable stack, then removed)

Disposable database, its own API (8022) with `AFM_BILLING_PROVIDER=fake` and a throw-away S3 bucket, a worker, a Vite dev server on 5522 (`--bypass-lock`), a local mail catcher; all stopped by process id and removed afterwards (database, bucket, container). Screenshots: `backups/p22_screenshots/`.

* **Register** as a studio -> Pinhole, banner asking to confirm the address -> "Send the link" -> the mail arrives -> link confirms the address (token removed from the address bar).
* **Limits**: a third event answered with the plan-limit message; a Frame override of 8 stopped the uploader with "Your Lens plan holds 8 photos and they are all in use" per file.
* **Billing**: saved billing details (a checksum-valid synthetic GST number gave the state), a simulated failed payment changed nothing, a simulated successful one made Lens active with a numbered, printable invoice (IGST, "SIMULATED"); after the supplier's details were set a second purchase split into CGST and SGST; a single Event Pass was bought, started on an event and moved that event's photos off the plan meter (9 -> 3); an add-on raised Frames to 30,000.
* **Administration** (flag granted from the command line): overview totals matched the invoices; supplier settings; limits override; suspend (owner sees the banner, event creation answered 423, the public portfolio answered 404 and left the sitemap) and restore; record a payment on a waiting order; credit note (own CN number, original shown as credited); plans, invoices and payment-event pages; every change appeared in the owner's Activity as "Platform support".
* **Account mail**: forgot password (same answer for known and unknown addresses), reset through the mailed link, old password refused, new one accepted.
* **Approval queue**: a collaborator's three uploads waited with thumbnails and the uploader's name; one rejected, one approved, one left; the tab badge followed.
* **Automatic re-scan**: with face matching on, the worker indexed 6 photos with YuNet + SFace; marking them as indexed under an older quality gate produced the "being scanned again" note, and the worker's sweep re-indexed all six and wrote one `event.ai.auto_rescan` audit row.
* **Posters**: Framed, Colour stripe and Minimal designs, bundled fonts, a background from the event's own photos, the story size as a 1080 x 1920 JPEG, a saved design that came back after closing and reopening and holds no link secret.
* **P21-8**: a published 300-photo portfolio loaded in a fresh browser (no cookies) in 1.2 s to the load event and 2.9 s to network idle, 32 images first and the rest lazily on scroll, 1.5 MB before scrolling (development server, localhost; not a real network).

## 5. Tests

* **New backend**: `test_phase22_billing` (35), `test_phase22_admin` (13), `test_phase22_account_mail` (9), `test_phase22_review_rescan` (13), `test_migration_0022` (1). Existing suites were adjusted only where behaviour changed on purpose (migration list, public-route list, preferences).
* **New portal**: `phase22.test.tsx` (30).
* Focused runs, adjacent suites, `ruff check`, `tsc -b`, `oxlint` (warnings only, as before) and `pnpm build`: clean.
* **Full regression, run last**: backend 1,413 of 1,415 passed in the one full run, then the 2 failures (above) were fixed in the tests and `test_phase14_mail.py` re-run alone (32 passed); portal 583 of 583 passed; desktop 43 passed. New baselines for the next phase: **backend 1,415 tests, portal 583 tests, desktop 43 tests.**

## 6. Found only by the browser walkthrough (fixed, with a test)

1. **The Subscription page went blank as soon as one invoice existed.** The invoice list sends light rows (no line items) but the panel read `lines[0]`. Every automated test had used an empty list. Fixed: the list now carries a one-line `description`, the row type says so, and both a backend and a portal test use the real row shape.
2. **Receipts were silently dropped.** Notification e-mail is limited to one per person per category per minute; four payments inside a minute produced two receipts. Billing e-mail is now exempt (each receipt names its own invoice); a test pays twice in a row.
3. **A limit override still printed "Includes 10,000 extra Frames from add-ons"** although an override is the whole limit. The reported add-on figure is now zero when the limit is overridden; a test covers it.
4. **"One moment." stayed on the confirmation page** after the address was confirmed. Fixed; the test asserts it.

(The browser upload also needed the throw-away bucket to allow the portal's origin; that was my setup, not a product defect.)

## 7. Decisions I made without guidance, and what is not built

Made by me: new workspaces start on **Pinhole** and a studio may hold up to 10 (D19 h); an administrator override is the whole limit; an Event Pass may be started within 12 months of purchase and then lasts 90 days; billing e-mail ignores the one-mail-a-minute gap; a credit note is only a record (it does not change the plan or return money); rejecting an upload goes to Trash without a confirmation and restoring it returns it to the queue; the administrator console shows the owner's e-mail address (needed to find a workspace) and counts, never content.

**Not built** (all in the backlog): any live payment, recurring mandates, gateway refunds, gating of the feature ladder, Original Vault / Keepsake Extension / Sponsor Strip / own domain / Darkroom ordering, studio-to-client online payment (P19-4), server-made invoice PDFs, certified GST invoicing, dunning beyond one reminder, hiding galleries when a pass ends, an administrator re-authentication prompt.

## 8. Carry-overs

Closed here: **P8-6, P11-8, P12-5, P13-2, P14-2, P21-8.** Still open and moved on: P19-4 (needs each studio's own gateway account), live payments (P22-1, Phase 23), cloud certification items (P6-B01, P6-B02, P6-B27, P7-2, P18-2 -> Phase 23). Open owner decisions to revisit: D1, D3, D5, D6, D10, D11, D12 to D18, **D19**, backup retention, register custody, ClamAV in production, the Groq plan, `D:\tmp_p9_final.txt`.

## 9. Process notes

Backup verified before touching `afm`; migration proved on a scratch database first; the website directory hash is unchanged (`44236a66...f1819`, 77 files); I stopped only the processes I started, by id (your Vite on 5173, API on 8000 and dev worker were not touched). No secret, token or webhook secret was written to a document; the few links I handled in the disposable walkthrough belonged to throw-away data that no longer exists. **STOP AFTER PHASE 22.**
