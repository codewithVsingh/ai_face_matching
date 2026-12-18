# Phase 22.7 completion report: the backlog sweep

Date: 2026-12-18. Seventh phase of the deferred-work programme. One additive migration, `0029_backlog_platform` (`afm` is now at `0029`; backed up first, rehearsed on a scratch copy with upgrade, downgrade and upgrade again, model differences: 0).

## Built

| Area | What | Items |
|---|---|---|
| Fonts | Devanagari type in galleries, and in the watermark (shaped with HarfBuzz, since Pillow here has no complex-script layout); Noto Sans and Noto Sans Devanagari bundled (OFL) | D12, P15-2 |
| Portal speed | routes load on demand (main script 563 kB to 475 kB), unsaved-changes guard, collection cover picker | P15-3, P15-5, P10-3 |
| Collections | a collection downloads as one ZIP | P15-6 |
| Team | bulk and time-limited assignment, worker-health alerts, per-field guest visibility, name history, push-browser list | P8-12, P9-4, P11-3, P10-5 |
| Proofing | one shared selection for a couple, "preview as the client", earlier rounds kept | P16-3, P16-4, P16-8 |
| Invitations | guest list, personal links, plus-ones, "No" when full, a log of reminders sent | P17-2, P17-4, P17-10 |
| CRM links | optional password and end date on client document links (password never in the URL; rate-limited unlock; a locked document answers 404 everywhere but its page) | P19-7 |
| CRM documents | a real PDF made on the server (Noto Sans, rupee sign as text, Devanagari lines as shaped images) | P19-9 |
| CRM money | accounting CSV (invoices, payments, expenses; spreadsheet formulas neutralised); expense receipts (JPEG, PNG, WebP, PDF, up to 3 MB) | P19-10, P19-11 |
| CRM planning | calendar address a phone calendar can subscribe to (replaceable, off by default until you switch it on); drag-and-drop lead board | P19-12, P19-7 |
| Portfolio | captions as alt text, optional watermark, address changes keep working (old addresses redirect, last five kept), search and share previews rendered by the server | P21-1, P21-5, P21-11 |
| Reports | report links with a password, end date, and a weekly or monthly summary e-mail to chosen team members | P18-9 |
| Guest preview | the page now says in words how a revoked, ended, password-protected or code-protected link behaves | P11-2 (partly) |

New libraries (all checked and logged in `THIRD_PARTY_NOTICES.md`): reportlab (BSD), chardet 7 (0BSD), uharfbuzz (Apache-2.0), fontTools (MIT); fonts under OFL.

## Checks

| Check | Result |
|---|---|
| New backend tests | 56 in six files (`test_phase22_7a` to `7f`): permissions, expiry, wrong password, rate limits, CSV neutralisation, receipt type and size, feed replacement, redirects, watermark failing closed, scheduled mail windows |
| New portal tests | 8 in `phase22_7d.test.tsx`; the whole portal suite ran: 633 tests, one old test needed the new `companions` field and was corrected |
| Migration | `afm` backup, scratch rehearsal, downgrade and upgrade clean, zero model differences |
| `tsc -b`, `vite build`, `ruff`, `oxlint` | clean (oxlint: warnings only) |
| Chromium walkthrough | document password gate and unlock (Devanagari and rupee sign render), receipt column and accounting buttons, calendar address served as `text/calendar`, lead card dragged between columns |
| PDF | looked at page by page after rendering; checked on a synthetic invoice only |

## Not verified or not built, honestly

* **Portfolio server pages** (P21-1) only go live when the production proxy sends `/p/*` to the server and `AFM_PORTAL_INDEX_PATH` points at the built portal. Phase 23 sets that up; until then the portfolio still works in the portal, just without server-written previews.
* **Scheduled report e-mail** is tested against the simulated mail provider only; nothing is marked sent when no mail server is set up.
* **Receipts are stored in the database** (not the photo store, whose keys are per event). Fine at 3 MB each; revisit if studios store thousands.
* **P19-8** (client-restricted staff access) is not built: it needs a design decision from you (is it per client, per job, or per tag?).
* **P10-2 and P16-7** (very large galleries, masonry): unchanged; they are measured in the Phase 23 load test.
* **P11-2** only partly: link states are described in words, not shown in a live preview.
* Not built: per-event custom roles, freelancer payroll, a PDF of the analytics report.
* The weekly or monthly report window and the 12-hour link "pass" were tested with fixed clocks, not over real days.

Everything in this phase is committed locally and not pushed.
