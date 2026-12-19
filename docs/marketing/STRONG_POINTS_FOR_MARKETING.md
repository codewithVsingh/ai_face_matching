# EventLens - strong points for marketing, advertising and building trust

**Status of this sheet: WORKING VERSION (started 2026-12-19). To be re-checked and issued as the FINAL VERSION after all planned phases are complete.**

Purpose: one place for every honest, provable reason a photographer, a studio, an event host or a guest should choose EventLens over the other apps (SnapShare, Kwikpic, QuickPik and similar). Source of the comparison: the owner's competitor screenshots and the gap analysis of 2026-12-19.

How to use it
- Only use a claim marked **Built**. A claim marked **Planned** may be used only after its phase is finished and verified, and only in future wording ("coming").
- Each claim names where it is proved (code or report), so marketing, the website (Phase 24) and sales can be checked against it.
- The `website/` stays frozen until Phase 24; nothing here changes the site by itself.
- Never copy a competitor's name, wording, theme names or images.

---

## 1. Trust and privacy (our strongest story)

| # | Claim (plain words) | Status | Proof | Competitor position |
|---|---|---|---|---|
| T1 | **Your guests' selfie is never stored.** It is used once to find their photos, then thrown away. | Built | Phase 11/12; guardrail in `CLAUDE.md`; `backend/app/faces/` | Competitors keep accounts or selfies |
| T2 | **Face data stays inside one event.** Faces from one wedding are never mixed with another event or sold or used to train anything. | Built | event-local embeddings, `FaceEmbedding` per event | Not stated by competitors |
| T3 | **Face matching is OFF unless the photographer turns it on for that event.** | Built | `Event.face_search_enabled` (default false) | - |
| T4 | **Guests can ask for a photo to be removed** and the studio is notified and must answer. | Built | Phase 14 removal requests | Rare |
| T5 | **Commercially licensed face models only** (YuNet + SFace). No non-commercial or AGPL model in the product. | Built | `docs/THIRD_PARTY_NOTICES.md`, guardrails | Unknown for competitors |
| T6 | **Deleted means deleted, and we can prove it**: deletion register, tombstones, backups reconcile with deletions. | Built | Phase 7 (D8), `tombstones.py`, `retention.py` | Not visible |
| T7 | **Malware scanning of every upload** (ClamAV, required mode). | Built | P7-1, Phase 7 | Not visible |
| T8 | **Built for India's privacy law (DPDP)**: consent notice with version, guest privacy requests, purpose-limited lead capture, retention periods. Legal review (D3) is still pending, so say "designed for", not "certified". | Built, wording pending legal review | Phases 11, 14, 18, 22.2 | - |
| T9 | **No guest account needed.** A guest opens a link or scans a QR; nothing to install or sign up for (an optional web-app install is available). | Built | Phase 11 guest portal, PWA | Kwikpic offers it as a toggle; we do it by default |
| T10 | **Studio controls what guests see about the studio** (hide website or social links). | Built | 22.7 `guest_hidden` | - |
| T11 | **Audit trail**: who did what to a gallery, kept and exportable. | Built | `audit.py`, Activity pages | Not visible |

## 2. Value and fair pricing

| # | Claim | Status | Proof | Note |
|---|---|---|---|---|
| V1 | **Unlimited face matching for guests. No AI credits.** Guests search as often as they like. | Built | Frames model (`billing/catalog.py`) charges delivered photos, not searches | SnapShare charges an AI credit per photo; Kwikpic charges per liveness check and per notification |
| V2 | **Photo allowance in "Frames"** with plain plans (Pinhole free, Lens, Prime, Zoom, Wide, Panorama, Darkroom) plus one-off Event Passes for occasional shooters. | Built; prices are drafts (D19), payments not live | `billing/catalog.py` | Easy to compare; no hidden credit maths |
| V3 | **GST invoices, credit notes and offline payments (UPI, bank, cash, cheque)** handled for the studio's own clients too. | Built | Phase 22, 22.x | India-ready |
| V4 | **Original photos are kept intact**; guests get web-size or original as the studio decides, with metadata stripped. | Built | `AccessGrant.download_quality`, `mediastrip.py` | - |
| V5 | **Keepsake window**: a gallery stays reachable for a clear period, extendable. | Built | 22.5 | - |
| V6 | **Quarterly, half-yearly and annual billing** with discounts. | Built | `BILLING_CYCLES` | QuickPik has the same ladder |

## 3. Everything a studio needs in one place

| # | Claim | Status | Proof | Competitor position |
|---|---|---|---|---|
| S1 | **Studio CRM with real accounting**: leads, contacts, jobs, calendar, quotations, contracts, GST invoices, payments, expenses, equipment and bookings, reports, public enquiry form. | Built | Phase 19 | SnapShare's Workspace is Beta and thinner; Kwikpic has none |
| S2 | **Client proofing**: client marks Selected / Maybe / Rejected with minimum, maximum and a deadline; export CSV and a Lightroom file-name list. | Built (Lightroom list not yet tried in real Lightroom, D13) | Phase 16 | SnapShare: hearts only; Kwikpic: favourites |
| S3 | **Digital invitations with RSVP** and reminders. | Built (wording pending D14) | Phase 17 | Kwikpic has none |
| S4 | **Premium gallery designs**: themes, cover layouts, grid / masonry / editorial, bundled open-licence fonts, accent colour, light / dark, slideshow, draft and publish with one-step undo. | Built | Phase 15 | - |
| S5 | **Desktop uploader with local AI culling and resume**: queue, auto-resume, picks the best shots on the photographer's own computer, signed Windows installer. | Built (thresholds untuned, D17; certificate to buy) | Phase 20 | SnapShare: uploader; Kwikpic: FTP |
| S6 | **Portfolio builder with your own domain** and automatic certificate. | Built (live domain not yet tested on a real server) | Phase 21, 23 | SnapShare: sub-domain only |
| S7 | **QR Studio**: designed posters and table cards as print-ready PDFs. | Built (printed scan on a real phone, D6, pending) | Phase 13 | Plain QR elsewhere |
| S8 | **Team with per-member permissions**, per-event assignment, and an **approval queue** for helpers' uploads. | Built | Phase 8, 22 | Kwikpic: all-or-some groups |
| S9 | **Event analytics and corporate tools**: engagement, sponsors, consented lead capture, pause guest access, printable report link. | Built | Phase 18 | Counters only |
| S10 | **Guest e-mail alerts** when new photos arrive - free of per-message credits. | Built (needs the e-mail provider to be set up, D10) | Phase 14 | Kwikpic: 0.2 credit per mail, 1 credit per WhatsApp |
| S11 | **Platform operations**: admin console, health checks, backups with a restore drill, load test, CI pipeline. | Built; not yet deployed | Phase 22, 23 | Not visible |

## 3b. Added in the competitor-gap programme

| # | Claim | Status | Proof | Note |
|---|---|---|---|---|
| S12 | **Gallery access controls**: a PIN to open a gallery, a separate PIN to download, one closing date for the whole gallery, and a "view only" switch. Wrong PINs are counted and locked out. | Built (Phase 25), awaiting the owner's browser check | `docs/phases/PHASE_25_COMPLETION_REPORT.md` | Say "deters casual sharing"; never "secure" or "stops screenshots" |
| S13 | **Reusable looks and watermarks**: save a gallery look as a template and apply it to the next event in one click; keep named watermark presets, set one as the default for every new event; twelve themes, seven cover styles, eleven heading fonts, adjustable photo size and spacing; watermark text on any of nine spots or a bottom strip with adjustable distance from the edge. | Built (Phase 26), browser-checked on the main paths (see P26-1) | `docs/phases/PHASE_26_COMPLETION_REPORT.md` | Say "deters casual reuse"; never "prevents screenshots"; originals are never stamped (true, tested) |
| S14 | **See what guests loved**: an anonymous count of hearts and downloads for every photo, a "most loved" board and a file of file names to paste into your catalogue. Nobody is named or followed. | Built (Phase 27), browser-checked on one photo | `docs/phases/PHASE_27_COMPLETION_REPORT.md` | Do not say hearts are tied to people: they are not |
| S15 | **Register-to-view, kept apart from marketing**: ask guests for their e-mail before the gallery opens, with "contact me" as a separate unticked box. The list shows who agreed to be contacted. | Built (Phase 27), browser-checked; wording is a draft (D24) | `docs/phases/PHASE_27_COMPLETION_REPORT.md` | Say it is optional per event; do not promise legal compliance |
| S16 | **Guest photos, approved by you first**: switch on "add photos" for a link and guests can send their own shots; nothing shows, and no face is scanned, until you approve it. The photo remembers the link, never the person. | Built (Phase 27.1), browser-checked; wording is a draft (D25) | `docs/phases/PHASE_27_1_COMPLETION_REPORT.md` | Say it is per link and always moderated |
| S17 | **Favourites sent to the guest, shared only if they say so**: guests e-mail themselves their hearted photos; a separate, unticked box offers the list to you, and it only reaches you after they confirm on the page in the mail. Withdrawable any time. | Built (Phase 27.2), browser-checked with a test mail server; wording is a draft (D26) | `docs/phases/PHASE_27_2_COMPLETION_REPORT.md` | Needs working e-mail; do not promise legal compliance |

## 4. Accuracy and speed (use numbers only as shown)

- Labelled test (Phase 12 follow-up): 21 people, 210 faces. At the chosen threshold **0.40**: about **2.7% of same-person pairs missed** and **0.84% of different-person pairs wrongly matched**. The set is small and has look-alike bias (D1), so quote it as "internal test, 21 people", never as a general accuracy guarantee.
- Load test (one development PC): roughly 80 to 100 requests per second before saturating; 10,001-photo gallery stays smooth in grid and list. Quote only with "on one development machine".

## 5. Planned strengths (use only after the phase is done and checked)

| # | Planned claim | Phase (proposed) |
|---|---|---|
| P1 | Short PIN to view or download a gallery, one expiry date per gallery, "view only" mode | 25 - **built 2026-12-19** (see S12 below); move to Built after the owner's click-through (P25-1) |
| P2 | Reusable design templates and watermark presets, more fonts and cover styles, watermark step when uploading | 26 - **built 2026-12-19** (see S13); move to Built after the owner's own click-through (P26-1) |
| P3 | Studio sees which photos guests favourited; optional "leave your contact" card (built, S14 and S15); guest uploads with approval (built, S16); "email me my favourites" with an optional share to the studio (built, S17) | 27 |
| P4 | Services and prices on the portfolio, several brand profiles, a studio sub-domain, richer dashboard | 28 |

## 6. Say NOT (until proven)

- "100% accurate" or any single accuracy number without the test description.
- "Blocks screenshots". A view-only mode only deters casual saving.
- "Live payments", "WhatsApp automation", "SMS codes": simulated until the keys step and the SMTP / provider decisions (D10).
- "Liveness / anti-spoof detection": not built and no approved model.
- "DPDP certified": only "designed for", until the legal review (D3).
- "Production hosted / tested at scale": Phase 23 is built but not deployed.
- Any statement about competitors' prices: SnapShare's own screen showed Rs 420 / 780 / 1,560 / 2,340 per month while its public documents list Rs 700 / 1,300 / 2,600 / 3,900; verify first.

## 7. Short taglines the facts support (drafts for the owner)

- "Find your photos in seconds. We never keep your selfie."
- "Unlimited face search. No credits. No surprises."
- "From enquiry to invoice to gallery, in one studio app."
- "Your faces, your event, nowhere else."

---

### Update log
- 2026-12-19 (Phase 27): S14 photo counts and S15 register-to-view added.
- 2026-12-19 (Phase 27.1): S16 guest photos with approval added.
- 2026-12-19 (Phase 27.2): S17 favourites by e-mail added.
- 2026-12-19 (later): S12 gallery access controls added after Phase 25.
- 2026-12-19: first version, written from the gap analysis and the code as of Phase 23. Planned items (section 5) to be moved to Built as phases 25 to 28 finish, then this sheet issued as the final version.
- 2026-12-19 (Phase 26): S13 reusable looks and watermark presets added; P2 marked built.
