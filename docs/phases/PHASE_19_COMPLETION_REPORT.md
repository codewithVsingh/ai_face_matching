# Phase 19 - Studio workspace and CRM: completion report

Date: 2026-12-17. Built, focused-tested and walked through in Chromium locally. **Commit is local; push happens only on the owner's word.** Nothing was deployed and no real e-mail was sent (the CRM sends no e-mail at all, see section 7). All walkthrough data was synthetic (`@example.com`); the owner's pictures were not used.

Backlog: `docs/roadmap/MASTER_PENDING_ITEMS.md` (**P18-10, P18-12 and P8-7 closed**; new limits P19-1 to P19-16). Decisions: `docs/OPEN_DECISIONS.md` (**D16 new**; D10 and D3 extended). Contracts: `docs/architecture/API_CONTRACTS.md` and `DATABASE_SCHEMA.md` (Phase 19 sections); privacy: `docs/privacy/PRIVACY_AND_CONSENT_REQUIREMENTS_DRAFT.md`.

## Verdicts (given separately)

| Area | Verdict |
|---|---|
| Implementation | **COMPLETE for the agreed scope** (section 1). The "not built" list in section 7 is deliberate and stated. |
| Local integration | **PASS.** Migration **0019** applied to `afm` after a verified backup (section 3). Chromium walkthrough on a disposable stack, 1280 and 390 px (section 4); it found six real defects the tests had not, all fixed (section 6). |
| Focused testing | **PASS.** 89 new backend tests and 17 new portal tests (section 5); the adjacent suites pass. The full backend and portal regression is not due until after Phase 22 (owner rule). |
| Security and privacy | **PASS with open owner decisions.** The CRM holds clients' personal data and money; it never reads face, guest-session or search data (a test greps the CRM code for those tables). Owner-first permissions, workspace-wide, event-scoped roles can never hold them. Client links are derived HMAC links (not stored, replaceable). **D16** (wording, tax and retention review by an accountant and a lawyer) is open. |
| Production readiness | **NOT READY for commercial use.** No payment gateway (Phase 22), no tax or statutory-invoice compliance claim, agreement is a typed-name record and **not a certified e-signature**, nothing is e-mailed (D10 open), D16 open. Fine for a studio's own bookkeeping and for sharing documents by link. |

## 1. What was built

One studio workspace for the business side, connected to the event side so nobody types the same client or event twice. Tabs under **Studio CRM** (`/app/crm`): Dashboard, Leads, Contacts, Jobs, Calendar, Quotations, Contracts, Invoices, Payments, Expenses, Assets, Templates, Reports, Settings.

* **Enquiry form** (`/enquire/<secret>`, one per studio): public, rate-limited, honeypot field, consent tick, notice text with a version that is recorded on each enquiry, same answer for every outcome. Every enquiry becomes a lead tagged "Enquiry form" plus an in-app notification (new category `crm`). Replace link switches the old one off.
* **Leads**: board and list, stage by a select (accessible; no drag-and-drop), source tracking, follow-ups (a note with a due date, reminder notification once), lost needs a reason, "Make this a client" copies the details once. A confirmed Phase 18 guest lead can be added to the CRM by the host ("Add to CRM" on the event Leads page).
* **Contacts**: person, company, vendor, freelancer; archive; **client account view** (all jobs, events, documents, billed / paid / owed) which is how the P18-10 agency need is met (a company contact includes its people). **Erase details** anonymises a client (section 7).
* **Jobs**: dates, venue, delivery due, team allocation (members or freelancers with role and fee), equipment reservations (overlaps refused under a row lock), notes, and the **nine-step progress** (enquiry, lead and follow-up, quotation and agreement, booking, team, event, upload and delivery, proofing, invoice and payment) **read from real records**, nothing to keep in sync. **Create the event** from a job fills the event (name, dates, venue, client details) and copies the allocation into event assignments (collaborators then see only that event); **Link an existing event** and Unlink; the event overview shows a "Studio job" line for people with CRM access.
* **Documents**: quotations, contracts, invoices on one engine. Totals are computed on the server (integer minor units, tax per line, discount per line, one half-away-from-zero rounding per line); the portal previews with the same arithmetic (a test pins the same vectors). Issue freezes the document and gives it a gapless number from a per-workspace counter under a row lock; void and reissue to change. Template variables resolve at issue. Packages and templates. Invoice from an accepted quotation; job from an accepted quotation. A private **client link** per document (copy link, copy message, Replace link, Mark as sent). The client can view, **accept or decline** a quotation (confirm tick), **agree to a contract** by typing their name (typed name, time and a SHA-256 of the exact text; no IP, no device), and view or print an invoice. Print uses the browser's Save as PDF.
* **Payments and expenses**: hand-recorded payments and refunds (invoice status paid / part paid / overdue is derived, never stored), expenses with category, optional job, billable flag. One currency per workspace (locked once a document or expense exists).
* **Calendar**: appointments, shoot days, delivery due dates, invoice due dates and follow-ups in one month view and a day list; a `.ics` download built on request (dates and titles only, never money).
* **Reports and dashboard**: sales (pipeline, sources, conversion), money (by month, receivables ageing, expenses by category, profit per job), operations (jobs per team member, job states); every chart has a table beside it and a CSV (formula-safe, never stored). Closes P18-12 for the business side.
* **Permissions**: new group "Studio CRM & Finance": `crm.view`, `crm.manage`, `finance.view`, `finance.manage`. Owner-first: nobody but the owner has them until granted. Collaborator and organizer can never hold them (the Team dialogs do not offer the group to those roles). Quotation amounts need `crm.view`; invoice amounts, payments, expenses and money reports need `finance.view`.
* **Activity page** has a new "Studio CRM" filter; every CRM audit action has a plain-English label.

## 2. Decisions the owner made

Client account view (no per-client branding or restricted staff access); a private link per document; one public enquiry form per studio; hand-recorded money in one currency per workspace.

## 3. Migration

`0019` (additive: 14 tables `crm_settings`, `contact`, `crm_lead`, `crm_note`, `job`, `job_assignment`, `appointment`, `crm_package`, `crm_template`, `crm_doc`, `payment`, `expense`, `equipment`, `equipment_booking`). Backup `backups/afm_20261217_111638_rev0018_pre0019.dump` (restored into a scratch database first; 0019 applied there; scratch dropped). `afm` is at **0019**. The dev API on port 8000 (not started by me) reloaded onto the new code; my dev worker was restarted on the new code. `afm` holds no CRM data (the walkthrough ran on a disposable database).

*Disclosure*: I meant to apply 0019 to the scratch database first and then to `afm`; a stray `alembic upgrade head` I ran to check the command syntax (with `-x url=x`, which this project's `env.py` ignores) upgraded `afm` itself a few minutes before the scratch run. The backup had just been taken and verified, the migration is additive and the scratch run went through identically, so nothing was lost, but the order was not the one I promised.

## 4. How it was verified in a browser (disposable stack, then removed)

Disposable database `afm_p19wt` at 0019, my own API (8019), worker, Vite (5199, `--bypass-lock`), own storage and register folders, a studio account and two members (`@example.com`), six synthetic face-free photos processed by the real worker. Flow walked: enquiry form (public, fresh browser context) -> lead appears -> make client -> follow-up -> stage -> quotation with two lines (18% tax, total checked by hand) -> issue -> client opens the link and accepts -> contract issued, client agrees with a typed name at 390 px -> book job from the quotation -> shoot dates -> allocate two members -> create event (event name, date, venue, client name present; the collaborator and the photographer each see **only** that event and get 403 on the CRM) -> six photos ready (progress "6 of 6 photos ready") -> invoice from quotation -> part payment, refund -> overdue (due date set in the disposable database) -> dashboard overdue tile -> equipment reservation, clash on an overlapping second job refused with a plain message -> calendar (month, `.ics` checked) -> expense -> money report and its CSV -> client account page -> **erase** (dialog, typed word, result) -> print preview of the invoice (only the document prints). 1280 and 390 px. About 35 screenshots are kept outside the repository in `D:\qa_learning\Event_Photo_Platform\backups\p19_screenshots\`. My processes were stopped by PID, the database dropped and the scratch folder deleted. **Your Vite (5173) and the API on 8000 were not touched.** The staff portal has no dark mode (it never had), so only light was checked; the public pages are light by design.

Not walked in the browser (covered by tests only): the "Add to CRM" button on the event Leads page (backend tests cover the rules; the portal change is type-checked), the Templates and Packages pages, Replace link for the enquiry and document links, and the Team dialogs hiding the CRM group.

## 5. Tests

* **Backend (89 new)**: `test_migration_0019` (up, down, up; models equal migrations), `test_phase19_money` (rounding vectors, zero-decimal currencies, closed variable list), `test_phase19_contacts_leads` (20: permission matrix across owner, admin, photographer, collaborator, organizer and another workspace; owner-first; enquiry form incl. honeypot, rate limit, replaced link, identical answers; guest-lead import only for confirmed leads), `test_phase19_jobs` (create-event copies fields and assignments, one event per job, progress derivation, unlink, calendar union, `.ics`, equipment overlap), `test_phase19_documents` (23: numbering under concurrent issue, freeze, void, accept / decline / agree once, forged or replaced links, invoice from quotation, derived status, refund limits, overdue sweep, permissions, two first requests not colliding), `test_phase19_reports_privacy` (16: report numbers against a fixture, CSV formula safety and rate limit, audit rows hold no names, addresses or amounts, erase, account view, follow-up sweep, activity filter, no guest or face tables referenced in CRM code). Existing tests updated: `test_migration_0004` (revision list), `test_phase7_isolation` (the six new public routes are listed as public), `test_phase8_workspace` and `test_phase14_mail` (new `crm` notification category).
* **Portal (17 new)**: `src/test/phase19.test.tsx` (money arithmetic parity with the server, parsing, lines editor totals, public document page accept and agree, invoice view, enquiry form gating and the request it sends, nav gating, activity wording); `phase8.test.tsx` updated (Studio CRM is a real link for owners, absent without permission).
* **Run (focused)**: 168 backend tests (Phase 19 suites, isolation, migrations, activity, Phase 18 leads, post-18) and the portal suites that render the shell, events, team or activity (327) all pass; `ruff check app` clean; `tsc -b` clean; oxlint no new errors (the same kind of fast-refresh warnings as elsewhere); one `pnpm build` passes.

## 6. Found only by the browser walkthrough (fixed, with a test where possible)

1. **500 on first use of the settings page**: the settings and the enquiry form both create the settings row on first read; two requests together collided. Now an idempotent insert (test: four parallel first requests).
2. **A contract without prices could not be saved**: the editor sends an empty list of lines and the server refused it. Fixed on the server (a quotation still needs lines). Test added.
3. **Job progress said "No proofing" when a proofing existed but had no client yet.** Now "A proofing is set up; no client has been invited yet". Test added.
4. **Mobile overflow at 390 px** on the dashboard, the invoice page and the client account page (grid columns sized by their content, three money tiles in a row). Fixed (single column on small screens).
5. **Staff print of an issued invoice lacked the client's address and tax number and, after an erase, said "Erased contact"** while the client's link showed the issued text. The API now returns the client block as issued and the staff view uses it (test added).
6. Form limits in the settings page (payment instructions, terms, notice) were longer than the server accepts; aligned.

## 7. Decisions I made without guidance, and what is not built

Decisions to confirm or change:

* **CRM is workspace-wide**, not per event; only owner, admin and photographer roles can ever hold CRM permissions; owner-first (nobody has them until granted); collaborator and organizer never (server-enforced).
* **Contacts are clients' personal data, not guest data.** The CRM never joins face, guest-session, search or photo data. The only bridge is the host adding a *confirmed* Phase 18 lead; the CRM copy then follows CRM retention (it is not deleted at 90 days).
* **Issued documents are frozen** (void and reissue). A contract "agreement" is a typed name, a time and a SHA-256 of the exact text; no IP, no user agent; the page says it is not a certified e-signature.
* **Invoice numbers** come from a per-workspace counter under a row lock, gapless for issued documents, counters only move forward; **no tax-compliance claim** (D16).
* **Erase details** anonymises the contact (name, e-mail, phone, address, tax number, notes), the details on their enquiries, the client details copied onto their events, deletes their appointments and draft documents, and renames their jobs to "Job of an erased contact" with notes cleared. **Issued documents and payments are kept exactly as issued** (accounting records), so the client's name still appears on those documents, in their titles if you put it there, and **event names are not rewritten**.
* Currency is locked once a document or expense exists; amounts are never converted.
* Quotation amounts are visible with `crm.view`; invoice amounts, payments, expenses and money reports need `finance.view`.
* The operations report names team members (workload), which is staff data; the default range looks 60 days ahead.
* Notification category `crm` is on for e-mail by default (nothing is e-mailed until D10).

**Not built** (stated so it is not mistaken for working): payment gateway and any online payment (Phase 22); tax or statutory invoice compliance; certified e-signatures; e-mailing documents or reminders (D10; copy link or message only); server-made PDF (browser Save as PDF); accounting export; recurring or multi-currency invoices; expense receipt uploads; Google or Outlook calendar sync; per-client branding and client-restricted staff access; freelancer logins; payroll and payouts; automatic portfolio leads (Phase 21); drag-and-drop on the lead board; follow-ups attached to a lead are not shown in the client account timeline (only notes attached to the contact are).

## 8. Process notes

* Standing rules kept: focused tests only; no default-off flags; website `website/` hash unchanged (`44236a66...f1819`, 77 files); no secrets printed; no real e-mail; no live cloud calls; no history rewrite.
* **Open owner decisions to remember**: D1, D3, D5, D6, D10, D11 (`.env.local` sets `AFM_MATCH_THRESHOLD=0.45`, overriding the chosen 0.40), D12, D13, D14, D15, **D16 (new)**, backup retention, register custody, ClamAV in production, Groq plan, `D:\tmp_p9_final.txt`.

**STOP AFTER PHASE 19**
