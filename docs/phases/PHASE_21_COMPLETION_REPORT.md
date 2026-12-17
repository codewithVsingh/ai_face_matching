# Phase 21 - Photographer Portfolio Builder: completion report

Date: 2026-12-17. Built, focused-tested and walked through in Chromium locally. **Commit is local; push happens only on the owner's word.** Nothing was deployed, no real e-mail was sent and no live cloud call was made. All walkthrough data was synthetic (`@example.com`, generated images); the owner's pictures were not read or copied.

Backlog: `docs/roadmap/MASTER_PENDING_ITEMS.md` (**P11-8, P12-5 and P13-2 re-phased to Phase 22**; new limits P21-1 to P21-12). Decisions: `docs/OPEN_DECISIONS.md` (**D18 new**; D10 and D12 notes). Contract: `docs/architecture/PORTFOLIO_CONTRACT.md` (new); `API_CONTRACTS.md`, `DATABASE_SCHEMA.md`, `PLATFORM_ARCHITECTURE.md` and the privacy draft have Phase 21 sections.

## Verdicts (given separately)

| Area | Verdict |
|---|---|
| Implementation | **COMPLETE for the agreed scope** (section 1), with the deviations in section 7: the page is a React page (not server-rendered) and a custom domain is only recorded. |
| Local integration | **PASS.** Migration **0021** applied to `afm` after a verified backup and a scratch rehearsal (section 3). Chromium walkthrough on a disposable stack at 1440, 1280, 820 and 390 px: build, preview, publish, public page in a fresh browser, enquiry into the CRM, search-engine switch and sitemap, trash a photo, switch off (section 4). It found two real defects the tests had not, both fixed (section 6). |
| Focused testing | **PASS** (section 5). Browser performance with a full 300-photo portfolio was **not** measured (P21-8). |
| Security and privacy | **PASS with open owner decisions (D18).** Only chosen, still-allowed photos are served, web size, re-checked on every request; no face data, cookies, analytics or third-party request on the page; staff routes need a permission that event-scoped roles can never hold; uniform 404; audit holds ids and counts only. The authorization and testimonial wording is my draft, not legal text. |
| Production readiness | **NOT READY as a search-visible site.** Crawlers and link previews that do not run script see only the app's generic HTML with its static `noindex` (P21-1); a custom domain does nothing yet (P21-2). Both need the production host (Phase 23). As a link a studio can send to clients, it works today. |

## 1. What was built

**Server (migration 0021, additive).** `portfolio` table (one per workspace), `crm_lead.source` gains `portfolio`, permission **`portfolio.manage`** (owner by default; grantable to admin and photographer; never to collaborator or organizer), `app/portfolio.py` (strict content model, address and domain rules, photo eligibility, publish snapshot), `app/api/portfolio.py` (staff and public routes), the CRM's lead creation moved into `crm/intake.create_enquiry_lead` so the studio's own form and the portfolio form share one code path, rate limits, audit actions and activity labels. Full contract: `PORTFOLIO_CONTRACT.md`.

**Portal.** *Portfolio* in the Management navigation (shown only to someone who may manage it): sections **Studio and bio** (headline, cover photo, biography, team cards), **Galleries** (up to 8 galleries and 300 photos chosen from the studio's own events and galleries; reorder, remove, "no longer available" markers), **Services**, **Testimonials** (permission tick per person), **Contact** (opt-in e-mail, phone, website, social links, location words, maps link, enquiry wording), **Look** (the Phase 15 themes and bundled fonts), **Address and search** (address with live availability check, search-engine switch **off by default**, enquiry switch, custom domain as "Waiting for DNS", SEO title, description and share picture). A **live preview at 390 / 820 / 1280 px** uses the same component as the public page. Save draft, Publish (dialog with the ticked statement), Switch off, Discard. The public page `/p/<address>` has the hero, selected work with a lightbox, about and team, services, kind words, contact and the enquiry form. Fonts are bundled; nothing is loaded from another site.

## 2. Decisions the owner made

React page (title and tags set in the browser, `sitemap.xml`, robots rules; crawler-visible tags wait for the production host); custom domain = record and instructions, not live; one portfolio per workspace (owner-first, new permission, text-only team cards); search engines off until chosen; Phase 21 is the portfolio only, and **P11-8, P12-5 and P13-2 are re-phased to Phase 22**.

## 3. Migration

`0021` (additive: `portfolio`; the lead-source check gains `portfolio`). Backup `backups/afm_20261217_1458_rev0020_pre0021.dump` (494 entries, verified with `pg_restore --list`), restored into a scratch database first; 0021 applied there, downgraded to 0020 and applied again; then applied to `afm`, which is now at **0021**; scratch dropped. `afm` holds no portfolio (the walkthrough used a disposable database).

## 4. How it was verified in a browser (disposable stack, then removed)

Disposable database `afm_p21_walk` at 0021, my own API (8021) with `AFM_STORAGE_DEFAULT_PROVIDER=local_s3` and a throw-away bucket, worker, Vite (5192, `--bypass-lock`), one studio account (`@example.com`), 16 generated photos in three events. Flow walked in the portal:

1. Opened Portfolio: empty draft with a live preview. Typed headline, tagline, name and biography; chose a cover photo, added a team member, two galleries (6 and 4 photos) through the photo picker, three services, a testimonial with the permission tick, opt-in e-mail, phone and Instagram, a location, and the Wedding Editorial theme.
2. **Save draft**, then **Publish**: the button in the dialog stays disabled until the statement is ticked; published as version 1.
3. **Address**: typed "Rao Light", saw "rao-light is available", switched to it; saved a custom domain: **"Waiting for DNS"** and "Not active yet" with the plain wording that nothing is served.
4. **Public page in a fresh browser context** (no cookies): 1280, 820 and 390 px full-page screenshots; **no horizontal overflow**; one robots tag (`noindex, nofollow`), canonical, JSON-LD with only the ticked details; requests went to **one host only** (the portal's own); **no cookie set**; no console error. Lightbox opens with the arrow keys and Esc.
5. **Enquiry from the public page** (consent tick required): thank-you shown; in the CRM the lead appears in New with source **Portfolio** and the studio got a notification.
6. **Search engines**: sitemap did not list the page; after ticking the switch the sitemap lists it, the response loses `X-Robots-Tag` and the page's robots tag becomes `index, follow`.
7. **Trashed a chosen photo** (through the Photo Drive route): the public page dropped it from 6 to 5 photos and its photo address answered 404 at once; the editor showed "1 chosen photo is hidden, in the trash or removed ... Remove it below to publish again", and Publish stayed off until it was removed and the draft saved.
8. **Switched the page off**: the page API, a photo address and the sitemap all answered "not there"; the public page said "This page is not available".

About 14 screenshots are kept outside the repository (`D:\qa_learning\Event_Photo_Platform\backups\p21_screenshots\`). My API, worker and Vite were stopped by PID, the database and bucket dropped. **Your Vite (5173) and the API on 8000 were not touched.**

Not walked in the browser: a portfolio with hundreds of photos, dark theme variants other than the one chosen, a screen reader, a real phone, a real search engine or link preview (they cannot work locally, see P21-1).

## 5. Tests

* **Backend (26 new)**: `test_phase21_portfolio` (25: permission matrix for owner / admin / photographer / collaborator / organizer / another workspace / signed out, a granted member, event-scoped roles never; first-visit address; address rules (reserved, shape, availability, taken); custom domain validation and "waiting"; content bounds, unknown keys, https-only map link, testimonial permission; only this workspace's ready photos can be chosen; 300-photo limit and a single query for 300 ids; publish needs the ticked current version and a headline, re-confirmed at each publish; a photo no longer allowed blocks publishing; unpublish and republish; unknown, draft and unpublished answer identically; the public page holds only what was chosen and confirmed (no event name or id, no hidden contact); contact details are a snapshot at publish; the photo route serves only chosen web-size copies, never `original`; **hide, trash and delete each take the photo off the page and the route at once, and restoring brings it back**; empty galleries disappear; staff preview serves eligible photos only; search engines off until chosen, sitemap follows; an enquiry becomes a `portfolio` lead with consent, notice-version 409, honeypot, address and rate limits; the form can be switched off; notice wording follows the CRM settings; audit rows hold ids and counts only), `test_migration_0021` (up, down, up; the lead source check; `portfolio` leads rewritten to `other` on downgrade; models equal migrations). `test_migration_0004` revision list and the isolation test's list of public routes updated.
* **Portal (24 new)**: `phase21.test.tsx` (draft checks, tidy, public page meta and robots, a single robots tag, structured data without hidden contacts, uniform "not available", enquiry gating and request body, form switched off, lightbox, photo picker never asks for photos before an event is known and offers only showable ones, navigation and permission gating, draft save, previews at three widths, publish dialog gating and request body, missing-photo banner, custom domain as waiting, address check and the search switch, contact and social choices, activity wording).
* **Run (focused)**: backend 26 new plus 107 adjacent (`test_phase19_contacts_leads`, `test_phase19_reports_privacy`, `test_phase7_isolation`, `test_migration_0004`, `test_phase8_workspace`, `test_activity_and_freshness`, `test_phase20_devices`) pass. Portal: 24 new plus 214 adjacent (`phase8`, `phase15`, `phase17`, `phase19`, `phase20`, `account`, `routing`) pass; `tsc -b` clean; oxlint no new findings beyond the existing "set state in effect" pattern that `EventInvitation` also has; one `pnpm build` passes; `ruff check app` and the new tests are clean. Full regression is not due until after Phase 22 (owner rule).

## 6. Found only by the browser walkthrough (fixed, with a test)

1. **Two robots tags**: the app's own `index.html` carries `noindex` and the page added a second tag, so a studio that chose "let search engines list this page" would still have been told not to (the stricter tag wins). The page now changes the one tag and puts it back on leaving. Test added. The Address tab now also says plainly that the static tag still applies until the production host exists.
2. **A request for `/api/events//assets`** (404) fired by the photo picker before the event list had loaded. The grid now exists only once an event is chosen. Test added.

Also fixed while looking at screenshots: headings had no space under them (a more specific global rule removed the margin), and the editor now sits beside the preview from 1280 px instead of 1536 px.

## 7. Decisions I made without guidance, and what is not built

Decisions to confirm or change (D18): the **publish statement** and the **testimonial permission tick** wording; that the statement is asked again at every publish; that **contact details are copied at publish** rather than live; that a **gallery left with no showable photo is hidden** rather than shown empty; a service's price is **plain text**, not a number; the maps link is a **link only** (no embed); address words reserved (`app`, `api`, `p`, `invite` and so on); the **team** section is text only (no photos of people); **no visit counter** (it would be tracking).

**Not built** (so it is not mistaken for working): server-rendered HTML and crawler-visible tags (Phase 23); custom-domain DNS records, verification, certificate and serving by Host (Phase 23); a blog, online booking or payment, client login from the portfolio, video, per-member portfolios, testimonials imported from review sites, embedded maps, a visit or search analytics, an e-mail to the studio on a new enquiry (in-app notification only; D10), per-photo captions or alt text.

**Competitor screenshots.** The folders in `Snapshare_All_39_Screenshots` (photographer portal, guest portal, QR posters and onboarding) contain **no portfolio or website-builder screens**, so nothing in this phase is modelled on a competitor. The look follows the Phase 15 gallery themes.

## 8. Carry-overs, and a correction about Phase 20

**P11-8** (upload approval queue), **P12-5** (automatic re-scan when the model or gate changes) and **P13-2** (poster designs) are re-phased to **Phase 22** by your decision. **Disclosure:** P11-8 and P12-5 were targeted at Phase 20 in the backlog, and Phase 20 neither built nor mentioned them; I should have said so at the time. The Phase 20 report now carries that correction.

## 9. Process notes

* Standing rules kept: focused tests only; no default-off flags (the portfolio is simply off until published, not a flag); website hash unchanged (`44236a66...f1819`, 77 files); no secrets printed (the walkthrough password goes to you in chat only); no real e-mail; no live cloud calls; no history rewrite; the owner's pictures untouched; no tracking and no face data on the public page.
* **Open owner decisions to remember**: D1, D3, D5, D6, D10, D11 (`.env.local` sets `AFM_MATCH_THRESHOLD=0.45`, overriding the chosen 0.40), D12, D13, D14, D15, D16, D17, **D18 (new)**, backup retention, register custody, ClamAV in production, Groq plan, `D:\tmp_p9_final.txt`.

**STOP AFTER PHASE 21**
