# Master pending items

One backlog for everything that is unfinished, deferred or waiting for a decision. Created in Phase 08 (2026-12-15) by carrying forward the items of the Phase 06, 06.5 and 07
reports. **Each item has a future phase.** Update this file at the end of every phase instead of writing a new pending-items document.
Severity = impact on the roadmap: **High** blocks a claim you will want to make, **Med** should be solved before real users, **Low** polish or measurement.

Phase numbers follow the revised roadmap: 09 events/assignment, 10 Photo Drive (done), 11 guest portal (done), 12 AI delivery and accuracy (done, D1 labelling pending), 14 e-mail, notifications, removal requests and guest alerts (done), 15 premium galleries and event customization (done), 16 client proofing and album selection (done), 17 invitations (done), 18 event analytics and corporate solutions (done), 19 studio CRM (now also event agency management), 22 billing, 23 final certification and production, 24 website.

## A. Waiting for the owner

| ID | Item | Sev | Phase |
|---|---|---|---|
| D1 | **Accuracy test - labelled run done (Phase 12 follow-up, 2026-12-15)**: 21 people, 210 faces. At the current threshold (about 0.36) roughly 1.4% of same-person pairs are missed and 2.9% of different-person pairs are wrongly matched; 0.40 gives 2.7% / 0.84%, 0.45 gives 6.2% / 0.18%. **Owner chose 0.40 (applied, was 0.363); `people_threshold` and the quality gate remain untuned.** Small set, look-alike bias (P12-2) | High | owner, now |
| D12 | **Web fonts for gallery design (Phase 15).** Four open-licence (SIL OFL 1.1) font families are bundled and self-hosted (Playfair Display, Cormorant Garamond, Oswald, Source Serif 4; Inter was already there). Please confirm you are happy with that, and say whether galleries in Devanagari or other scripts matter (the bundled files cover Latin, Latin Extended, Cyrillic and Vietnamese (Greek too for Source Serif); other scripts fall back to the phone's own font) | Low | owner, before 23 |
| D3 | Legal review of the consent notice (draft `2026-12-v1`) **and, since Phase 14, the short wording for e-mail alert sign-up, unsubscribe and photo-removal requests** (guest pages and Help) **and, since Phase 17, the invitation page, its e-mails and the RSVP notes (D14)** | High | before any commercial use; 23 |
| D5 | Is provider multipart enough, or is tus wanted? (Phase 10 kept multipart + classic fallback; no tus, no desktop sync) | Low | 23 |
| D6 | Selfie camera on a real phone (HTTPS or localhost) **and a printed QR poster scanned by a real phone** (Phase 13) | Med | owner |
| D7 | Accept the provisional EventLens look, name and photos | Low | 24 |
| D8-P7 | Backup retention period to state publicly; where the deletion register lives in production (separate/object-lock volume) and who holds its key **Phase 23:** backups keep 30 days (`BACKUP_RETENTION_DAYS`, newest 7 always kept) and the register is copied with each backup; **still open: state the period publicly, decide where the register lives in production and who holds `AFM_REGISTER_KEY`.** | High | owner |
| P7-1 | **ClamAV installed locally 2026-12-15** (docker `afm_clamav`, 127.0.0.1:3310, signatures 28212) and `AFM_MALWARE_SCAN_MODE=required` set in `.env.local`; detection verified with the EICAR test string. Still to do for production: run it as a managed service with signature updates and monitoring, and record the DB version when certifying | Med | 23 |
| P6-B01/B02/B27 | **Partially closed (B2 live-tested 2026-12-17)**: Backblaze B2 (`photolens`, `us-west-004`) passed 11/11 certification checks (`PHASE_06_CLOUD_PROVIDER_VALIDATION.md`, `cert-b2.json`) and is active locally as `b2`. **This bucket is for testing only; production gets its own separate B2 plan (owner, 2026-12-18).** IDrive e2 still needs live certification and production primary/backup/retention decisions remain for Phase 23 | High | 23 |
| P6-B26/R1 | Retention: studios can now choose periods (22.2); no default period is set | Med | with D3 |
| P8-1 | Support e-mail address (`AFM_SUPPORT_EMAIL`): **Phase 14 uses it as the Reply-To of every system e-mail (verified locally)**; the owner still has to set it for the real installation. Until set, Help & Support says honestly that no contact is configured | Low | owner |
| P14-1 | **Choose the SMTP provider and sending domain, set `AFM_SMTP_*` + `AFM_MAIL_FROM_ADDRESS`, publish SPF/DKIM/DMARC.** Until then e-mail is honestly shown as "not set up" and nothing is sent. Phase 14 was verified against a local test mail server only (never a real provider, never a real address). **Since Phase 17 this also decides whether invitation confirmations and reminders reach anyone** | High for commercial | owner, before 23 |
| D13 | **Try the Lightroom file-name list in your own Lightroom (Phase 16, new).** The proofing export can write the chosen photos as one line (`IMG_0001, IMG_0002, ...`, no extension by default) for Lightroom Classic's Library Filter > Text > File Name > **Contains**. It follows what Adobe Community posts describe; **no Lightroom is installed here, so it has not been tried**. Please paste a real list into your Lightroom and tell me whether it selects the right photos (and with or without the extension) | Med | owner |
| D14 | **Wording of the invitation (Phase 17, new).** The invitation page, its reply card and privacy line, the confirmation and reminder e-mails (`backend/app/mailtext.py`, `portal/src/features/invitation/`, `portal/src/pages/invite/`) and the notes about what happens to a guest's name, note and e-mail address (kept until the host deletes the reply; the address is deleted 14 days after the event) are drafts. Part of the D3 legal review | Med | with D3; before any commercial use |
| D15 | **Lead-capture wording and retention (Phase 18, new).** The sentence a guest ticks, the lead card, the confirmation e-mail and the withdraw page are drafts; leads are deleted 48 hours after if unconfirmed and **90 days after the event** otherwise (my choice, not a legal one). See `docs/OPEN_DECISIONS.md` | Med | with D3 |
| D16 | **Studio CRM wording, tax and retention (Phase 19).** Enquiry notice, client document and agreement wording, invoice layout and numbering, how long client details are kept. See `docs/OPEN_DECISIONS.md` | High for commercial | with D3 |
| D17 | **Desktop uploader and culling (Phase 20).** Culling thresholds untuned; HEIC decoder licence; `keyring`; no installer | High | owner |
| D18 | **Portfolio wording and defaults (Phase 21).** Publish statement, testimonial tick, search-engine default | Med | with D3 |
| D19 | **Plans, prices, GST and invoice wording, grace days, pass expiry, feature gating (Phase 22).** All drafts | High for commercial | before the first real payment |
| D20 | **Platform administration and test storage (post-Phase 22).** Should people be told when an administrator disables them or changes their account type; may the photos moved to the test B2 bucket stay there. See `docs/OPEN_DECISIONS.md` | Med | owner, before real users |
| D22 | **Gallery access wording and limits (Phase 25).** Draft texts on the PIN prompt, expiry page, download-PIN dialog and the Access controls card; PIN length 4 to 8; lock limits (5 per visitor, 40 per gallery, 15 min); closing date ends 23:59 studio time; proofing links also ask for the PIN. Also verify SnapShare's real prices (screen Rs 420 vs documents Rs 700 a month) before comparing | Low | with D3 |
| D23 | **Design templates and watermark presets wording and sharing rules (Phase 26).** Workspace-wide, 30 each; template apply = draft only; default preset applied to new events; draft texts on the Templates card, Presets card and the Photo Drive watermark line; our own names for six new themes (Linen, Noir, Botanical, Terracotta, Harbour, Festival) | Low | with D3 |
| P14-9 | **Closed 2026-12-18**: the threshold in effect on this PC is 0.40, the value you chose (it was 0.45 from `.env.local` when found in Phase 14) | closed | - |

## B. Engineering follow-ups

| ID | Item | Sev | Phase |
|---|---|---|---|
| P9-2 | **Groq un-parked 2026-12-15 on the owner's approval** (key line active in `.env.local`; one small synthetic request succeeded). The Free-plan status itself is the owner's statement; budgets stay at the Free-plan limits (8/min, 80/day, 6,000 tokens/min, 150,000 tokens/day, 10/day per workspace, 2/min per user). Two unplanned generic requests were made in Phase 09 and two small test requests on 2026-12-15 | Low | owner |
| P9-4 | **Closed in 22.7**: bulk assignment (many people to many events) and an end date on an assignment are built; per-event custom roles are still not built. (Was: No bulk assignment, per-event custom roles, time-limited assignment (assignment notices now also have an optional e-mail copy, Phase 14)) | closed | - |
| P8-5 | **Partly done in Phase 14**: notifications have an optional e-mail copy per category (in-app + e-mail only). No WhatsApp, SMS, digest or push (decided: not built) | Low | - |
| P8-6 | **Closed in Phase 22** (billing engine with a simulated gateway only; see P22-1 to P22-15 for what is left: no live payment, ladder not gated, add-ons limited) | closed | - |
| P8-7 | **Closed in Phase 19**: Galleries (Phase 15) and the Studio CRM (Phase 19) are real modules; no disabled "Soon" item remains in the sidebar | closed | - |
| P8-8 | **Closed in 22.7**: the workspace's earlier names are kept and shown on the Brand page (list of old names, newest first). (Was: Workspace rename history is not kept (deletion and ownership transfer were built in 22.2; create is limited to 10 owned workspaces)) | closed | - |
| P8-10 | Studio logo is stored in the database (<= 512 px). Fine for a profile image; move to object storage if logos are reused in galleries or invitations | Low | 11 |
| P8-11 | Notifications poll every 60 s (Phase 14: paused while the tab is hidden, refreshed on focus); no push/websocket; sessions list has no location/IP (on purpose) | Low | - |
| P8-12 | **Closed in 22.7**: pages load on demand (lazy routes), so the first screen no longer carries the whole app. (Was: Portal bundle is one 563 kB chunk (no code splitting); lint shows only "fast refresh" style warnings) | closed | - |
| P8-13 | Session check for staff skips (with a warning) when the register is unreadable, so staff keep working during a register outage (guests stay gated) | Low | 23 |
| P7-2 | Cloud security properties. **Partly checked on B2 (2026-12-17)**: anonymous read and listing denied, signed links expire, versioning on, CORS set for `http://localhost:5173` only. **Not verified:** least-privilege key, bucket policy, server-side encryption, production CORS origin | High | 23 |
| P7-3 | Presigned staff links cannot be revoked before their 120 s TTL | Low | 23 |
| P7-4 | Audit gaps: **Phase 14 now audits quarantine and processing failure** (`asset.quarantined`, `asset.processing_failed`). Rate-limit denials and gate closures stay un-audited on purpose (an attacker could flood the audit log); they are logged only | Low | 23 |
| P7-5 | Quota-style 429s (search limit per link, active ZIP caps) keep their own response shape without `Retry-After` | Low | 11 |
| P7-6 | Per-IP ceiling is per process; behind a proxy `AFM_TRUST_FORWARDED_FOR` must be right **Phase 23:** the production compose sets `AFM_TRUST_FORWARDED_FOR=true` behind Caddy (the last `X-Forwarded-For` entry is the one Caddy appended) and a startup check refuses unsafe settings; verified in the container run (limits per client address). The per-IP ceiling is still per process (2 API workers share the database-backed limits, the ceiling itself is not shared). | Low | - |
| P7-7 | Register limits: forgeable with directory + key; a record deleted before the DB applied it is undetectable; archive state is not registered | Med | 23 |
| P7-8 | No load/abuse-at-scale test; no independent penetration test **Phase 23:** a load test exists (`deploy/loadtest/loadtest.py`, results in `docs/runbooks/PHASE_23_LOAD_TEST.md`; one development PC, about 80 to 100 requests per second saturation) and an internal security review is in the completion report; **no independent penetration test yet (owner: commission one before real customers)**. | High | owner |
| P7-9 | Children policy and e-mail consent text (the guest privacy-request workflow was built in 22.2) | High | D3 (lawyer) |
| P6-B03 | **Closed in Phase 20, as scoped (see C-11 and D17).** The server still accepts only JPEG, PNG and WebP and still refuses HEIC/RAW (the message now points to the desktop app). The desktop app prepares them on the photographer's computer: RAW uploads its embedded preview JPEG; HEIC is converted only if a decoder is already installed (`pillow-heif` is still not adopted, GPLv2 wheel, so nothing is bundled). What remains is the licence choice in D17(b) and full-size RAW decode (P20-4) | Med | D17 |
| P6-B04 | Dropping a *directory* onto the page keeps its hierarchy only where the browser exposes `webkitGetAsEntry`; the picker ("Upload folder") is the supported path and is built. Trash is rich now (Phase 10) | Low | 23 |
| P6-B16 | Quota policy beyond originals (derivatives, trash) | Low | 22 |
| P6-B17/B23 | Egress/CPU/memory instrumentation; no run above 1000 files; one-machine benchmark | Med | 23 |
| P6-B18 | Direct upload slower than classic POST on one machine (unchanged by Phase 10) | Med | 23 |
| P6-B29 | **Closed locally (2026-12-17)**: all 228 local objects (`358,616,118` bytes) were migrated from `local` to `b2` (`photolens`) via `afm storage migrate` (`afm_20261217_2055_pre_b2_migrate.dump`); `afm storage migrate` remains available for future production migrations | Low | 23 |
| P6-B10/B12/B13 | WebP/AVIF derivatives; provider composite checksums; fairness cap off by default | Low | later / 23 |
| Phase-7 lint | 12 pre-existing ruff findings in Phase 6.x scripts/tests left alone | Low | any |

## B2. New in Phase 10 (known limits)

| ID | Item | Sev | Phase |
|---|---|---|---|
| P10-2 | Masonry layout is not virtualised (grid and list are); fine for a few thousand thumbnails, measure before 10,000+. The guest grid/masonry (Phase 11) is not virtualised either: it relies on `content-visibility` and 60-photo pages **22.7:** left as it was on purpose; it is measured in the Phase 23 load test and only changed if that shows a problem. **Phase 23, measured (10,001 photos):** grid and list stay smooth (about 650 to 700 DOM nodes, p95 25 to 42 ms); masonry is janky beyond about 2,000 photos loaded; `content-visibility: auto` on tiles roughly halves the cost (p95 133 ms to 83 ms at 2,400 to 3,000 loaded) but masonry is still not virtualised. | Low | later |
| P10-3 | **Closed in 22.7**: a database unique index on album and folder names (generated lower-case key columns); the migration renames existing duplicates. (Was: Album/folder name uniqueness is enforced by the application (under an advisory lock), not by a database unique index) | closed | - |
| P10-4 | The trash list and "Trash" count are for the workspace roles that may trash (owner, admin, photographer); collaborators and organisers get 403 and no count | Low | - |
| P10-5 | **Closed in 22.7**: the worker heartbeat is watched; the platform admin is alerted when it stops and again when it is back (`ops_health.py`). (Was: Worker "alive" means a heartbeat within 45 s; there is one heartbeat table, not per-worker health or alerts) | closed | - |
| P10-6 | Bulk actions are capped at 2,000 photos per request (the portal says "Narrow the filters"); purge needs the exact count typed back | Low | 23 |
| P10-7 | Tags are free text (<= 30 characters, 20 per photo). **Phase 15 reduced this:** a tag collection shows the tagged photos to guests, but the tag text itself is never shown to guests. Suggestions are still local templates, no AI | Low | - |
| P10-8 | Classic (local-disk) uploads keep the folder hierarchy via the new `relative_path` field; older portal builds that omit it upload flat | Low | - |

## B3. New in Phase 11 (known limits)

| ID | Item | Sev | Phase |
|---|---|---|---|
| P11-2 | Preview cannot show expired, revoked or password-entry states (it imitates a live link); test those with a real link in a private window **22.7 (partly):** the Guest preview page now lists, in words, what a guest sees at each of the event's switched-off, ended, password and one-time-code links. The preview itself still always shows a working gallery. | Low | 13 |
| P11-3 | **Closed in 22.7**: each studio detail (website, each social link, e-mail, phone) has a 'show to guests' choice on the Brand page. (Was: Studio social links and website are all shown on the event page; there is no per-field "show to guests" setting; contact e-mail/phone are never shown) | closed | - |
| P11-4 | PWA: icons, name and colours are placeholders; install tested only in desktop Chromium; the worker scope is `/` (it caches only hashed `/assets/` and `/icons/` files, never `/api` or pages) | Low | D6 / 24 |
| P11-5 | Real-phone test of the guest portal, selfie camera and install is not done (D6) | Med | owner |
| P11-6 | Highlights are limited to 60, managed by workspace writers only (not collaborators or organisers) | Low | - |
| P11-7 | Face discovery was not exercised with real faces in the browser walkthrough (synthetic photos have none); backend discovery tests unchanged. **Still true in Phase 12** (see P12-1) | Low | 13 |
| P11-8 | **Closed in Phase 22**: per-event "Approve new uploads first"; collaborator and organizer uploads wait hidden in **Needs approval** (approve, reject to Trash; restoring a rejected photo returns it to the queue, never live). Needs `uploads.review` (grant-based; owner by default) | closed | - |
| P11-9 | HEIC/RAW: **done in Phase 20 as scoped** (see P6-B03 and C-11). Groq stays optional and parked (P9-2) | - | - |

## B4. New in Phase 12 (known limits)

| ID | Item | Sev | Phase |
|---|---|---|---|
| P12-1 | The browser walkthroughs use synthetic photos, which contain no faces, so scanned / partial / no-clear-face states and real discovery were checked only with the scripted face engine in tests, never with real faces in the browser. A walkthrough with consented real photos on a disposable database was not done (owner's pictures stay on disk) | Low | 13 / owner |
| P12-2 | **Labelled accuracy is a small, biased sample**: 21 people / 210 faces, labelled from automatic groups (so same-person misses are under-counted) and nothing from large-scale photos below 80 px (so the `min_face_px` comparison is empty); thresholds (`match_threshold` 0.363, `people_threshold` 0.45, quality gate) stay unchanged until you decide. Findings to review once labelled: head-turn and low-confidence rules drop more faces than the size rule; only 48% of faces were kept in the densest event | High | owner |
| P12-3 | 371 HEIC files (87% of one event folder) and one video were not evaluated. **Phase 20:** the desktop app can read HEIC only with a locally installed decoder (D17b); none is installed here, so that folder is still not evaluated, and video is not handled | Med | D17 |
| P12-4 | Thresholds are shown read-only in AI Delivery; there is no per-event tuning and none is planned until D1 is labelled | Low | after D1 |
| P12-5 | **Closed in Phase 22**: the worker re-scans photos indexed with other models or another quality gate (100 per event per pass, audited, AI Delivery says "being scanned again"). Photos indexed before Phase 22 carry no gate fingerprint and are not treated as stale until next scanned (P22-9) | closed | - |
| P12-6 | **Closed in Phase 18** (date range and per-link numbers are on the Analytics tab; staff previews no longer count). Still true: excluding from face matching is one photo at a time on the AI Delivery page (the Photo Drive remains the place for bulk work) | Low | done |
| P12-7 | **Closed in Phase 18**: the hint now needs at least 20 real searches (`enough_data`), shows the measured share and links to Analytics. It is still advisory, not an accuracy measure (D1) | Low | done |
| P12-8 | Evaluation scripts are run by hand; their outputs (`data/eval/`) contain embeddings and file paths of real people's photos and are gitignored: keep them on this PC | Med | owner |

## B5. New in Phase 13 (known limits)

| ID | Item | Sev | Phase |
|---|---|---|---|
| P13-1 | **A QR code cannot be made for an old link** (the secret is hashed and shown once, by design). The photographer uses *Replace & QR*, which ends the old link and signs its guests out. Revisit only if reprinting proves painful (an encrypted-secret option was considered and rejected for now) | Low | - |
| P13-2 | **Closed in Phase 22**: three more poster designs (Framed, Colour stripe, Minimal), the bundled fonts, a background from the event's own photos, a saved design per event and a JPEG for the phone-story size. Still no uploaded backgrounds or logo variants | closed | - |
| P13-3 | **Printed poster not scanned with a real phone**; print colour and size on paper unverified (QR decodes in software from every design and size) | Med | owner (D6) |
| P13-4 | **Partly closed in Phase 18**: each link's visits, searches and downloads are now durable and a QR scan is told apart from a pasted link (`?s=qr` inside the QR). Still true: one link printed many times counts together; use a separate link (and QR) per place | Low | with P18-3 |
| P13-5 | The QR holds the full-length link (dense at small sizes); a short-link redirect service would need a new public route and is not planned | Low | - |
| P13-6 | The share kit opens WhatsApp or the mail app with a prefilled text; there is no in-app sending of gallery links (decided in Phase 14: it would be a spam relay and the link is shown once). WhatsApp Business API is not built | Low | - |
| P13-7 | A replaced password link keeps the old password; the photographer must tell guests the new link, not the password (the old link answers "unavailable") | Low | - |

## B6. New in Phase 14 (known limits)

| ID | Item | Sev | Phase |
|---|---|---|---|
| P14-2 | **Closed in Phase 22**: e-mail confirmation and password reset (signed, expiring, single-use links; same answer for every address; reset signs out everywhere). Billing mail goes only to confirmed addresses. Delivery still needs an SMTP provider (D10) | closed | - |
| P14-3 | **Closed in 22.3 for Brevo** (delivery and bounce webhooks, suppression list). Plain SMTP still only records a refused recipient. Webhooks are tested with sample payloads, never with Brevo itself | Low | keys step |
| P14-5 | The return link in an alert e-mail is as sensitive as the gallery link itself (anyone who gets the e-mail can open the gallery); a password-protected link still asks for the password. The guest page says so | Low | - |
| P14-6 | Rotating `AFM_SECRET_KEY` invalidates every confirm, unsubscribe and return link already mailed (tokens are derived, not stored) | Low | 23 |
| P14-7 | WhatsApp Business API, SMS and push are not built (WhatsApp stays click-to-chat). "Tell me when photos of ME appear" needs retained face templates and was rejected | Low | - |
| P14-8 | Mail templates are plain text with a minimal HTML copy; not checked in real Gmail / Outlook / Apple Mail or on a phone. No open or click tracking, by design | Low | 23 |
| P14-10 | The guest "new photos" banner polls every 60 s while the tab is visible (no SSE/WebSocket). Alert digests: one per 6 hours at most, 10 per subscription, 500 subscriptions per event, after a 10-minute quiet period; a photo added and another hidden in the same period cancel out | Low | - |
| P14-11 | **Closed in 22.3**: list of messages that did not arrive, addresses shortened, under Settings > Notifications | - | done |
| P14-12 | Alert addresses are stored readable (needed to send) and are deleted by the rules above; no encryption at rest on top of the database | Low | 23 |

## B7. New in Phase 15 (known limits)

| ID | Item | Sev | Phase |
|---|---|---|---|
| P15-1 | **Watermark position and opacity are not built.** The existing text watermark stays an event setting that applies to guest images immediately; it is not part of the draft/publish design. **CLOSED in Phase 18**: position and strength of the text, and a sponsor or workspace logo, are on the Sponsors & branding tab with a live preview | Low | done |
| P15-2 | **Closed in 22.7**: Devanagari (Hindi, Marathi) works in galleries, the portal, watermarks and PDFs (Noto Sans Devanagari, OFL; shaped with HarfBuzz); other Indic scripts are still not covered. (Was: The bundled fonts cover Latin, Latin Extended, Cyrillic and Vietnamese (Greek too for Source Serif) only; Devanagari and other scripts use the phone's own font. Licence check is yours (D12)) | closed | - |
| P15-3 | **Closed in 22.7**: the design editor warns before you leave with unsaved changes, inside the app as well as on closing the tab. (Was: The unsaved-changes guard in the design editor is the browser's leave-page warning only; there is no in-app blocker when you click another tab of the portal) | closed | - |
| P15-4 | A **standalone gallery is an event record** (`kind = gallery`) with the same storage, links and guest portal. It has no separate delivery model, no face search (turning it on answers 409) and no AI Delivery tab. **Proofing works for galleries since Phase 16** | Low | - |
| P15-5 | **Closed in 22.7**: a collection cover picker in the design editor. (Was: No collection **cover picker** in the portal (the first visible photo is used). The API already accepts `cover_asset_id`) | closed | - |
| P15-6 | **Closed in 22.7**: 'Download this collection as ZIP' on a public collection, from an event-wide link. (Was: No ZIP of a whole *public collection* from an event-wide link (a collection-scoped link can use "download all")) | closed | - |
| P15-7 | **No social link previews** (links are private, so there is no public preview page), and hiding the Share button is not protection: anyone who can see a photo can still copy it or its link. The editor says so | Low | - |
| P15-8 | The editor preview draws the shared components in a scaled frame; it is not the real guest page (that page cannot be framed: `frame-ancestors 'none'`). Use *Open draft as a guest* for the real thing | Low | - |
| P15-9 | The themes were checked in a desktop browser at 390 / 820 / 1280 px, not on a real phone or on paper (D6) | Med | owner (D6) |

## B8. New in Phase 16 (known limits)

| ID | Item | Sev | Phase |
|---|---|---|---|
| P16-1 | **Built in 22.3**: invitation and reminder by e-mail, SMS or WhatsApp from the client row, and an optional automatic reminder two days before the deadline. Nothing has reached a real inbox or phone yet | Med | keys step |
| P16-2 | **Lightroom list not verified in Lightroom (D13).** The one-line list and its how-to follow Adobe Community descriptions. Very long lists (over 300 names) are flagged because Lightroom can stall; Lightroom matches partially, so the extension setting and the studio's own file names matter | Med | owner (D13) |
| P16-3 | **Closed in 22.7**: two people can share one selection (a couple or family): the second sees and changes the same marks; at most 3 people per selection. (Was: Selections are **separate per client**. There is no shared single selection for a couple or a family (the studio's review shows all clients together and "chosen by everyone")) | closed | - |
| P16-4 | **Closed in 22.7**: 'Preview as this client': a read-only view of that client's page from the proofing screen. (Was: No "Preview as this client" (the studio sees a client's marks on the Review page, and the gallery itself in Guest preview). A photographer's guest preview cannot change a selection (403)) | closed | - |
| P16-5 | No album page-spread / layout design, no print sales or payments, no automatic Lightroom collection or catalogue write-back | Low | - |
| P16-6 | **Closed in 22.3**: the workspace's managers are told when a deadline passes with clients unfinished | - | done |
| P16-7 | The proofing grid is a fixed grid (not the gallery's masonry / editorial layout), and the filters other than All load every photo in the browser (fine for hundreds of photos, not tuned for thousands) **22.7:** not changed (no evidence yet that it is needed); measured in Phase 23. **Phase 23:** the 10,001-photo measurement above covers the Drive; the proofing grid itself was not separately measured. | Low | - |
| P16-8 | **Closed in 22.7**: 'Earlier rounds' lists each submitted round for a client. (Was: Each submitted round is stored as a frozen list (used for the "file name changed since submission" and "no longer available" flags), but there is no page that lists earlier rounds) | closed | - |
| P16-9 | Checked in a desktop Chromium at 1280 px and a touch-emulated 390 px phone, not on a real phone and not with a screen reader (D6) | Med | owner (D6) |

## B10. New in Phase 18 (known limits)

| ID | Item | Sev | Phase |
|---|---|---|---|
| P18-1 | **"Unique visitors" is an estimate that can only be too high**: it counts visits that arrived without a valid guest cookie, so a cleared cookie, a new device or a private window counts again. No identifier is added to improve it (by the privacy rule). Visits recorded before Phase 18 carry no such mark | Low | by design |
| P18-2 | Analytics are **computed live** from the audit log and a few tables; there is no pre-aggregation and no load test with millions of rows. The window is capped at 400 days (hourly: 31 days) | Med | 22/23 |
| P18-3 | **Source tracking**: only a QR made in QR Studio after Phase 18 carries `?s=qr`; older printed codes, pasted links and links opened from an alert e-mail count as "link" or "alert e-mail". No per-poster tracking beyond one link per place (P13-4) | Low | - |
| P18-4 | **Shares and downloads are what the app can see**: only a successful phone share-sheet call counts as a share (copying a link, screenshots and "save image" are invisible) | Low | by design |
| P18-5 | E-mail delivery numbers start with Phase 18 (plus finished rows that still existed at migration) and were verified only against the local Mailpit catcher (D10) | Med | with D10 |
| P18-6 | **Lead capture** sends nothing to a sponsor or any CRM: the host exports a CSV. Wording and the 90-day keep are drafts (**D15**); without mail set up a lead is stored "not verified"; at most 5,000 per event | Med | with D15 / D3 |
| P18-7 | **Overlay**: only web-size guest photos and guest ZIPs are stamped, never originals; a stamp is deterrence, not protection (it can be cropped); one overlay per event | Low | - |
| P18-8 | **Pause**: one reversible switch for the whole event (no schedule, no per-link pause, no automatic slow-down); a page already open may show an ordinary error until its next check | Low | - |
| P18-9 | **Closed in 22.7**: the report link can have a password and an end date, and a summary can be e-mailed weekly or monthly to chosen team members; a server-made PDF of the report is still not built (use Print > Save as PDF). (Was: **Report link**: one per event, no password or expiry; anyone holding it sees the engagement totals; no scheduled or e-mailed reports; no server-made PDF (use the browser's Print > Save as PDF)) | closed | - |
| P18-10 | **Closed in Phase 19** as a **client account view** on a company or person contact (jobs, events, documents, billed / paid / owed). Per-client branding and client-restricted staff access were not built (P19-8) | closed | - |
| P18-11 | **Multiple photographers**: uploads are attributed and totalled per team member; no per-photographer permission, shift or payout view | Low | - |
| P18-12 | **Closed in Phase 19** for the business side: the Studio CRM dashboard and Reports pages (sales, money, operations; tables and CSV). The event-engagement numbers across events remain the API and the home-page line | closed | - |
| P18-13 | "Browsing now" counts unexpired guest sessions (not live presence); the operations panel refreshes every 10 seconds (no websockets) | Low | - |
| P18-14 | The conference "Sessions" layout groups by album and only photos already loaded | Low | - |
| P18-15 | Charts are hand-drawn SVG with a table alternative; checked in desktop Chromium at 1280 and a touch-emulated 390 px phone, **not with a screen reader or on a real phone** (D6) | Med | owner (D6) |

## B9. New in Phase 17 (known limits)

| ID | Item | Sev | Phase |
|---|---|---|---|
| P17-1 | **No invitation e-mail reaches a real guest until D10.** The confirmation, the automatic reminder and the manual reminder use the Phase 14 outbox and were verified only against a local Mailpit (never a real provider or address). WhatsApp is copy-text / click-to-chat; no WhatsApp Business API and no SMS | High for commercial | owner (D10) |
| P17-2 | **Closed in 22.7**: a guest list with a personal link per guest, CSV import, plus-one names, and reminder messages by e-mail, SMS or WhatsApp; the shared link still exists for open invitations. (Was: **One shared link: anyone holding it can reply, more than once, under any name.** There is no personal link per guest, no guest list or import, no plus-one names, meal choices or seating. The password, the deadline, the capacity and the rate limits are the guards; the host deletes duplicates) | closed | - |
| P17-3 | **After Replace link** the "change your reply" links in earlier e-mails stop working, and a guest who opens the new link on the same device sees an empty form (their remembered reply belongs to the old link), so they may reply twice | Low | - |
| P17-4 | **Closed in 22.7**: when the invitation is full the guest page offers 'No' (and only 'No') instead of hiding the form. (Was: **When the event is full the guest page hides the reply form**, although the server still accepts a "No": a guest cannot tell the hosts they cannot come once the places are gone) | closed | - |
| P17-5 | The invitation and the gallery stay separate **by your decision**: no "see the photos" button from the invitation after the event and no shared access | Low | by decision |
| P17-6 | Photos on the invitation: a cover and up to 6 chosen photos, web size, **not watermarked**, no face search; anyone with the link (and password) can save them | Low | - |
| P17-7 | Maps: a link only (Google, Apple and OpenStreetMap hosts); no embedded map and no address lookup | Low | - |
| P17-8 | Replies stay until the host deletes them or the event is deleted; only e-mail addresses are removed by themselves (14 days after the event, 48 hours if unconfirmed). A retention rule for replies belongs with D3 / R1 | Med | with D3 |
| P17-9 | Times are the clock at the venue in one IANA zone and the calendar file is written in UTC; no recurring or multi-day series, no per-guest time zone; the page is English only | Low | - |
| P17-10 | **Closed in 22.7**: every reminder, automatic or manual, is listed in a log on the Replies page. (Was: The manual reminder can be sent once per 12 hours and the automatic one once per reply; there is no page that lists reminders already sent (only the Activity entry and the notification)) | closed | - |
| P17-11 | Checked in a desktop Chromium at 390 and 1280 px and a touch-emulated phone, **not on a real phone, not with a screen reader, and the calendar file was not imported into a real calendar app** (D6) | Med | owner (D6) |
| P17-12 | The confirmation dialog on "Send a reminder now" was added after the browser walkthrough and was checked by tests, `tsc` and a build only, not in the browser | Low | next walkthrough |

## B11. Post-Phase 18 changes (known limits)

| ID | Item | Sev | Phase |
|---|---|---|---|
| X-1 | **Built in 22.3**: guest codes by e-mail or SMS/WhatsApp (single use, 5 tries, rate limited); the revoke / replace code by e-mail. They still show on screen in dev/test while no channel is set up. The notice wording waits for D3 | Med | keys step |
| X-2 | Workspace creation is limited by the account type **the person picked at sign-up**; there is no billing behind the "upgrade your subscription" wording | Med | with subscriptions |
| X-3 | Share link secrets are derived from the server key, so authorised staff can show a link again; whoever holds that key and the link ids could rebuild them | Med | 23 |
| X-4 | Activity rows written before the review fix still hold staff names, e-mail addresses and reasons (the audit log is not rewritten; development data only) | Low | - |

## B12. New in Phase 19 (known limits)

| ID | Item | Sev | Phase |
|---|---|---|---|
| P19-1 | **Documents are records, not tax invoices.** No statutory invoice fields, no tax-return export, numbering is gapless per workspace but unchecked against any national rule. Needs an accountant (**D16**) | High for commercial | before launch |
| P19-2 | A contract "agreement" is a typed name, a time and a SHA-256 of the exact text; **not a certified e-signature** (no identity check, no IP or device kept by design) | Med | by design; D16 |
| P19-3 | **Nothing is e-mailed**: documents, reminders and follow-ups are shared by copying the link or message (D10). Follow-up and overdue reminders are in-app notifications | Med | with D10 |
| P19-4 | **Closed in 22.4**: a studio connects its own Razorpay and clients pay invoices online, with refunds; not yet run against real keys (P224-1) | closed | - |
| P19-5 | One currency per workspace, locked once a document or expense exists; no conversion, no recurring or multi-currency invoices | Low | - |
| P19-6 | After **Erase details**, issued documents and payments keep the client's name as issued (and any name typed into a title); **event names are not rewritten**; the erase cannot be undone | Med | D16 |
| P19-7 | **Closed in 22.7**: a document link can have a password and an end date (a new password ends every open page); the enquiry link stays open on purpose, it is the studio's public form. (Was: A document or enquiry link has no password or expiry: anyone holding it can open it. Replace link switches the old one off. Links are derived from the server key (as share links, X-3)) | closed | - |
| P19-8 | **Agency**: client account view only; no per-client branding and no client-restricted staff access **22.7:** looked at and not built: it needs a new permission model (staff limited to some clients), which is a design decision for the owner. | Low | - |
| P19-9 | **Closed in 22.7**: a server-made PDF of a quotation, contract or invoice (for the studio and the client) and CSV exports of invoices, payments and expenses for an accountant (Tally, Zoho Books and QuickBooks can import CSV). (Was: No server-made PDF (browser Print > Save as PDF) and no accounting export (Tally, QuickBooks)) | closed | - |
| P19-10 | **Closed in 22.7**: a receipt (JPEG, PNG, WebP or PDF, 3 MB) can be attached to an expense; payroll or payout for freelancers is still not built. (Was: Expenses have no receipt upload; freelancer fees are recorded on a job but there is no payroll or payout flow, and freelancers have no login) | closed | - |
| P19-11 | **Closed in 22.7**: a calendar subscription address (Google, Apple, Outlook) with an optional invoice-due-date layer and a 'make a new address' button; it is read-only, there is no two-way sync. (Was: Calendar: one month view and a day list; the `.ics` file is a one-way download built on request (no Google or Outlook sync); invoice due dates are on the in-app calendar only) | closed | - |
| P19-12 | **Closed in 22.7**: cards on the lead board can be dragged to another column (the menu stays for keyboard use), and follow-ups made on an enquiry appear on the client's timeline after converting (a test pins it). (Was: Lead board changes stage with a select (accessible), not drag-and-drop; **follow-ups attached to a lead are not shown on the client account timeline** (only notes on the contact)) | closed | - |
| P19-13 | Enquiry form: one per studio, spam protection is rate limits and a hidden field only (no CAPTCHA); the notice text is a draft (**D16**) | Med | D16 |
| P19-14 | A guest lead copied into the CRM follows **CRM retention** (kept until the host deletes or erases it), not the 90 days of Phase 18; there is no automatic CRM retention period (**D16**) | Med | D16 |
| P19-15 | Reports are computed live (no pre-aggregation, no load test on large data); "profit per job" counts jobs by shoot date; checked in desktop Chromium at 1280 and 390 px, **not with a screen reader or a real phone** (D6). The staff portal has no dark mode | Med | owner |
| P19-16 | The "Add to CRM" button, Templates and Packages pages, the Team dialogs hiding the CRM group and Replace link buttons were verified by tests and type-checking, not in the browser walkthrough | Low | - |

## B13. New in Phase 20 (known limits)

| # | Limit | Sev | Phase |
|---|---|---|---|
| P20-1 | **All culling thresholds are untuned** and were checked on synthetic images only; no accuracy claim for real photos (D17a). The closed-eye check is a heuristic on YuNet eye points, labelled "possible closed eyes", never run on a real face in the walkthrough | High | D17 |
| P20-2 | **Partly closed in 22.6**: a PyInstaller build, tray icon, start with Windows and signed auto-update exist; the program was built and run. **The installer script was not compiled** (Inno Setup is not on the development computer) and **the program is not code-signed** (certificate needed). Limits in B21 | Med | owner |
| P20-3 | The watcher polls the folder (default every few seconds, files must stop changing for 5 s); not tested on network drives or cloud-synced folders | Low | - |
| P20-4 | **Closed in 22.6 for RAW**: full-size development with `rawpy` when installed (falls back to the embedded preview; **not yet run on a real camera RAW file**, see P226-3). HEIC still needs a decoder that is not bundled (GPL); video is not handled; the server stays JPEG/PNG/WebP | Low | D17 |
| P20-5 | The desktop screens are plain HTML and JavaScript, not Vite and React: no `tsc` or `vitest` for them. They are covered by API tests, a static safety test and the Chromium walkthrough; no screen-reader check (D6) | Low | - |
| P20-6 | **Closed in 22.6**: Windows Credential Manager via `keyring` (verified in the built program); an older file key moves there and is deleted | closed | D17c |
| P20-7 | Direct uploads need an S3-compatible provider; on the old disk store the app shows the server's "direct uploads are not enabled" sentence for every file | Low | - |
| P20-8 | Speed was measured on a synthetic folder only (section 5 of the report); 10,000 photos was **not** measured | Low | - |
| P20-9 | **Closed in 22.6**: counts are by path and event | closed | - |
| P20-10 | Several computers uploading the same event rely on the server's duplicate detection only; there is no conflict resolution beyond that | Low | - |
| P20-11 | "Fewer to upload" on the cull summary counts every photo not kept (rejected and undecided); it is a computed number for the chosen settings, not a promise such as "70% fewer" | Low | - |

## B14. New in Phase 21 (known limits)

| # | Limit | Sev | Phase |
|---|---|---|---|
| P21-1 | **The portfolio is a client-rendered React page.** Crawlers and link previews (WhatsApp, Facebook) that do not run script see only the app's generic HTML, which carries a static `noindex`; the page's title, description, share picture, canonical and "listed" choice are written in the browser. The portal says so in the Address tab. Real search visibility needs the production host to serve proper HTML (server rendering or pre-rendering) **22.7 (built; needs Phase 23 to be live):** the server now writes each portfolio page's title, description, share picture, canonical address, listed-or-not choice, structured data and the page text into the HTML it serves at `/p/<address>` (`app/portfolio_shell.py`, setting `AFM_PORTAL_INDEX_PATH`). It reaches crawlers only when the production proxy sends `/p/*` to the server (Caddy, Phase 23); a development copy served by Vite does not. **Phase 23 (done in the stack):** Caddy sends `/p/*` to the API and the API image carries the built portal's `index.html` (`AFM_PORTAL_INDEX_PATH`); checked in the container run (HTML with canonical, title and `/p/<slug>` served, rendered without console errors under the production CSP). Link previews were checked as HTML only, not in WhatsApp or Facebook. | High | - |
| P21-2 | **A custom domain is only recorded** ("Waiting for DNS"): no DNS record is shown (there is no hosting target), no lookup, no certificate, nothing is served by Host header **Phase 23 (built):** the plan feature `own_domain` gates it; the portal shows the DNS record to create (a CNAME to `AFM_CUSTOM_DOMAIN_TARGET`) and the states Not set up, Plan does not include it, Waiting for DNS and Live (60-second DNS check); Caddy requests a certificate only after the API approves the host (`/internal/domain-ok`, token-protected) and serves only the portfolio on it. **Verified in the container stack with a locally trusted certificate and `extra_hosts`; NOT tested with real DNS, a real Let's Encrypt certificate, a CDN in front, or in a browser on the own domain.** | Med | owner |
| P21-3 | One portfolio per workspace; no portfolio per member; the team section is text-only cards | Low | - |
| P21-4 | The publish statement and the testimonial permission tick are my draft wording (D18), not legal text; for testimonials the tick is the studio's own assertion and no proof is kept | Med | D18 |
| P21-5 | **Closed in 22.7**: a caption (also the photo's alt text) per photo, and an optional stamp of the studio name on every photo shown on the page. (Was: Photos are shown as web-size copies with **no watermark** and no per-photo caption or alt text (screen readers hear "Title, photo 3 of 6")) | closed | - |
| P21-6 | There is deliberately **no visit counter or analytics** on the page (it would be tracking); the studio cannot see how many people looked | Low | - |
| P21-7 | A new enquiry reaches the studio as a CRM lead and an in-app notification only; no e-mail is sent (D10) | Med | D10 |
| P21-8 | **Closed in Phase 22** (measured on a development server): a 300-photo portfolio (6 galleries of 50) loaded in a fresh browser in 1.2 s to the load event and 2.9 s to network idle, 32 images first and the rest lazily on scroll, 1.5 MB before scrolling, no cookies. Not measured over a real network or from the production host | closed | - |
| P21-9 | The sitemap builds its addresses from the host the request came to; behind a proxy it needs the correct forwarded host **Phase 23 (fixed):** outside development the platform addresses in the sitemap and canonical links come from `AFM_PUBLIC_URL`; a test pins it behind a proxy. | Low | - |
| P21-10 | The server checks that a chosen photo belongs to the workspace and may be shown, **not that the member who chose it can open its event** (the picker only lists events the member can open). Only the owner and members the owner granted `portfolio.manage` can choose | Low | - |
| P21-11 | **Closed in 22.7**: the old address redirects (301) to the new one; it is kept for the studio and cannot be taken by another studio (the last 5 are kept). (Was: Changing the address stops the old one at once (no redirect); a studio that already shared it must send the new one) | closed | - |
| P21-12 | The enquiry form is the CRM's plain form (no spam service beyond the hidden field and rate limits) | Low | - |

## B15. New in Phase 22 (known limits)

| # | Limit | Sev | Phase |
|---|---|---|---|
| P22-1 | **No payment has ever been made.** Checkout window, recurring payments, refunds and studio client payments are built and tested with the practice gateway and signed test webhooks; **live: NOT RUN, waits for the owner's Razorpay test keys**. The default provider is `none`; `fake` is refused in production | High for commercial | keys step |
| P22-2 | **The plan ladder, prices, cycle discounts, pass sizes, add-on prices, GST 18% and the 7 grace days are drafts** from the market-research file, not settled terms (**D19**) | High for commercial | D19 |
| P22-3 | **Invoices are not tax-certified.** Layout draft; not reviewed by a chartered accountant; supplier details are empty until the owner sets them in the admin console; no server-made PDF (print from the browser); no e-invoicing (IRN) | High for commercial | D19 |
| P22-4 | **Closed in 22.5**: each plan carries a list of features (editable in the admin console) and the server refuses what the plan lacks (402 `plan_feature`); locked screens say so and link to the plans. Founders and workspaces without a plan keep everything; losing a feature makes it read-only, never deletes. Limits in B20 | closed | - |
| P22-5 | **Partly closed in 22.5**: Keepsake Extension and Sponsor Strip are sold per event; the Darkroom enquiry form exists. **Not built: Original Vault** (originals are kept on every plan today; selling it would mean expiring originals, which conflicts with never deleting) and **own domain** (needs the domain routing of Phase 23; hidden from customers until then) | Med | D19, 23 |
| P22-6 | **Closed in 22.4**: automatic payment (cards, UPI autopay) with cancel, retries and reminders; limits in B19 | closed | - |
| P22-7 | **Closed in 22.4**: full and part refunds through the gateway with a credit note. A refund still does not change the plan | closed | - |
| P22-8 | **Changed in 22.5**: new Pinhole and Event Pass galleries close to guests after 60 / 90 days and a subscription keeps them open; the studio keeps every photo and can buy a 12-month extension. Existing events are unaffected | closed | D19e |
| P22-9 | Photos indexed before Phase 22 have no quality-gate fingerprint and are **not** treated as stale (nothing to compare); they get one the next time they are scanned. The re-scan sweep runs every 10 minutes | Low | - |
| P22-10 | **Closed in 22.5**: free Pinhole workspaces per account are limited (platform setting, default 2) | closed | D19h |
| P22-11 | **Abandoned uploads hold Frames until they expire** (upload sessions in flight count); a failed browser upload frees its place when the session expires, not at once | Low | - |
| P22-12 | The administrator console has no second approver (re-authentication and one-time codes were added in 22.2); admins are granted from the server command line only | Low | 23 |
| P22-13 | Billing and account mail is delivered only when a mail provider is configured (**D10**); until then the portal says so and the in-app bell is the only notice (22.4 added the reminders during grace) | Med | D10 |
| P22-14 | An administrator override replaces the whole limit (add-ons are not added on top); the console labels it "Set limits". The monthly revenue figure in the admin overview is an estimate from catalogue prices, not accounting | Low | - |
| P22-15 | The approval queue covers collaborator and organizer uploads only (photographers and admins publish directly); rejecting needs no confirmation (it goes to Trash and can be restored, into the queue). Pending photos still count as Frames | Low | - |

## B16. New after Phase 22 (B2 storage, admin console, offline payments, pagination)

| # | Limit | Sev | Phase |
|---|---|---|---|
| P22A-4 | **The B2 test bucket holds the only copy of the development photos**: local copies were removed after the move, and database dumps taken before it point at files that no longer exist | Med | 23 |
| P22A-5 | **Production storage is not set up**: a separate B2 plan, bucket, restricted key, CORS origin and certification run are needed **Phase 23:** the production stack and `.env.production.example` take the production bucket settings and a separate off-site backup bucket; **the plan, bucket, restricted key, CORS rule and certification run are still the owner's to do.** | High | owner |
| P22A-7 | Offline payments are recorded by hand; the platform does not check them against a bank or UPI statement | Med | by design; D19 |

Added in 22.1:

| # | Limit | Sev | Phase |
|---|---|---|---|
| P221-1 | A storage cap still refuses nothing; platform administrators are warned (console, and e-mail when a mail server is set up) | Low | by design |
| P221-2 | **Closed in 22.7**: the admin tables turn into cards on a phone. (Was: Several admin tables scroll sideways inside their card on a phone) | closed | - |

## C-15. Closed in 22.2

- **P8-9** change the account e-mail and delete the account; **P8-8** (most of it) delete a workspace and hand it to someone else.
- **P7-9** (the workflow) guest privacy requests, including "remove my face" with a confirmed address.
- **P14-4** unsubscriptions survive a restore.
- **P22-12** (most of it) and **P22A-2 / D20(a)**: password again for risky administrator actions, one-time codes, and the person is told when an administrator changes their account.

## B17. New in 22.2 (known limits)

| Id | Item | Sev | Phase |
|---|---|---|---|
| P222-1 | "Remove my face" covers only photos matched by the guest's own selfie search in that visit (at most 200); other photos still need the People tab | Med | with D2 |
| P222-2 | The confirmation mails (address change, privacy request) need a mail server; without one the address cannot be changed and guests are shown the studio's contact instead | Med | keys step |
| P222-3 | An administrator without one-time codes is refused by the whole console outside development: the first one must be set up under My sign-in | Low | 23 (go-live list) |
| P222-4 | **Closed in 22.4**: a workspace deletion stops its automatic payment | closed | - |

## C-14. Closed in 22.1

- **P22A-1** full backend and portal regression, a browser walkthrough of the admin screens and a report (`docs/phases/PHASE_22_1_COMPLETION_REPORT.md`).
- **P22A-3** `admin create` asks for the password at a prompt.
- **P22A-6** administrators are warned when storage is nearly full (the cap remains advisory, P221-1).
- **P22A-8** the per-user storage list is paged in the database.

## C-13. Closed in Phase 22

- **Subscription, billing and platform administration**: plans and Frames, enforced limits (Frames, live events, seats), Event Passes, add-ons, GST invoices and credit notes, a simulated gateway with signed webhooks, the subscription lifecycle, a platform administration console with audit, suspension and offline payment records, e-mail confirmation and password reset (see `docs/architecture/BILLING_CONTRACT.md`).
- **P8-6, P11-8, P12-5, P13-2, P14-2, P21-8** closed as described in their rows. **P19-4 stays open.** Migration **0022** applied to `afm`.

## C-12. Closed in Phase 21

- **Photographer portfolio**: studio profile, biography, themes, selected photographs and galleries (only photos chosen one by one, re-checked on every request), services, enquiry form into the CRM (source Portfolio), contact and social links (opt-in, snapshotted at publish), testimonials (permission tick), team cards, location, SEO settings, address with availability check, custom domain recorded (not live), draft and publish with a ticked versioned statement, responsive preview at 390 / 820 / 1280. Migration **0021** (additive) applied to `afm` on 2026-12-17 after a verified backup and a scratch rehearsal.
- **Re-phased by your decision**: **P11-8**, **P12-5** and **P13-2** to Phase 22 (P11-8 and P12-5 had been targeted at Phase 20, which did not build or mention them).

## C-11. Closed in Phase 20

- **Desktop uploader (20.1)**: pairing, watched folders, queue, pause and resume, bandwidth cap and active hours, offline recovery, upload history, duplicate detection and a reconcile report, event and album assignment.
- **Local culling (20.2)**: blur, exact and near duplicates, bursts, exposure, low resolution, possible closed eyes; adjustable settings, compare side by side, manual overrides with undo, export selected, upload selected; non-destructive.
- **P6-B03, P11-9 and P12-3 closed as scoped** (see the rows above); **D5** gets a note (multipart kept, tus not built).

## C-10. Closed in Phase 19

- **Studio CRM**: leads, contacts, jobs, calendar, quotations, contracts, invoices, payments, expenses, templates and packages, assets, team allocation, reports, settings, connected to events (create or link an event from a job; assignments copied; progress read from real records).
- **P18-10, P18-12 and P8-7 closed** (see the rows above).

## C-9. Closed in Phase 18

- **Event analytics** (visits, unique-visitor estimate, QR / link / alert-e-mail sources, funnel, hourly / daily / monthly series, registrations kept apart, found / found nothing, downloads and shares, per-link numbers, processing, storage, e-mail delivery, uploads per photographer), CSV, printable report and a read-only report link; **large-event operations** (live numbers, pause and resume guests); **sponsors and branded overlays**; **consent-based lead capture** with double opt-in; **conference theme and sessions layout**. Migration **0014** (additive).
- **P12-6, P12-7, P15-1 closed; P13-4 partly closed.** The Sharing tab's per-link counts no longer shrink when guest sessions are purged.
- **Re-phased by your decision**: event agency management -> Phase 19 (CRM).

## C-8. Closed in Phase 17

- **Digital invitations and RSVP**: an invitation per event with four templates (wedding, birthday and celebration, corporate, conference), three cover layouts, your photos, date and time in the venue's zone, venue and maps link, schedule, hosts and notes; **one shared link** (optional password, deadline, capacity, replaceable) with draft and publish; RSVP (Yes / Maybe / No, guest count, note, change and withdraw), calendar file, double opt-in e-mail confirmation and reminders (automatic and manual) through the existing outbox, WhatsApp reminder text, QR through QR Studio, a replies dashboard and CSV export. Separate link from the gallery (your decision). Migration **0013** (additive) applied to `afm` on 2026-12-16 after a verified backup (restored into a scratch database first).
- **Re-phased again by your decision (no carry-overs)**: **P13-2** poster designs, **P15-1** watermark position and opacity, **P11-8** upload approval queue. The target phases (20 and 21) are my proposal; you can move them.
- Found and fixed on the way: a stale refetch that sent no edit token after a reply; unsent mail for a removed address was still sent; a collaborator received the invitation link; the mail's change-reply link was ignored by the page; the reminder button sent on one click (now asks); `tzdata` declared as a dependency. One finding that was already there: `ruff check tests` reports BLE001 in `tests/uploads/test_quota.py` (Phase 7).

## C-7. Closed in Phase 16

- **Client proofing and album selection**: a proofing per event or gallery (whole event, one album or one collection), one private link per client (optional password, expiry, download rule), min / max, deadline, per-client selection with Selected / Maybe / Rejected, favourites and notes tied to the canonical photo id, progress ("186 / 250 selected, 64 more selections required") and **Submit final selection**, approve / reopen with a note (rounds), Replace link keeps the selection, studio notification, review per client or combined with filters, and exports (CSV, file names, Lightroom one-line list). Closes the proofing part of **P15-4**. Migration **0012** (additive) applied to `afm` on 2026-12-16 after a verified backup (restored into a scratch database first). **P15-1** and **P11-8** are re-phased to 17.
- Found and fixed on the way: the replace-link response lacked the proofing fields; two older tests asserted the exact notification categories; tile buttons were 41 px wide on a phone (now 44 px); the progress read "5 / 3 selected" once the minimum was passed (now counts towards the maximum); review tiles cut file names at 1280 px; `grant.replace` was missing from the Activity labels.

## C-6. Closed in Phase 15

- **P10-1** collections: a photo can be in many collections (manual or by tag), with featured and private collections and collection-only links. Albums keep their one-folder behaviour on purpose.
- New: gallery design (four themes plus Classic, cover layouts, grid / masonry / editorial, typography, brand colour, light/dark, slideshow, sharing switch, descriptions), **draft and published versions** (guests only ever see the published one; restore previous version), mobile / tablet / desktop previews, standalone galleries, Photo Drive "Add to collection".
- **P10-7 reduced** (tag collections), **P8-7 reduced** (Galleries is real), **P13-2 re-phased** to 17.
- Migration **0011** (additive) applied to `afm` on 2026-12-16 after a verified backup (restored into a scratch database first).
- Found and fixed on the way: the shell showed a gallery as an "Event" with Events highlighted; a doubled full stop in the draft preview bar; centred hero text left-aligned.

## C-5. Closed in Phase 14

- **P11-1** guests can ask the studio to remove one photo (anonymous, one request per guest per photo, studio decides: hide / move to trash / keep; in-app notification + optional e-mail; **Requests** tab in the event control center).
- **P8-4** invitation e-mails (queued through the outbox, sent by the worker, copy-link flow unchanged; daily cap per workspace).
- **P9-3** activity log "Team" now includes event assignment and removal.
- **P8-5 (partly), P8-11 (reduced), P7-4 (reduced), P9-4 (reduced), P8-1 (reduced)** as stated in their rows.
- New: e-mail delivery subsystem (SMTP, outbox with retries, honest "not set up" status and a real test e-mail), event-local guest e-mail alerts (double opt-in, one-click unsubscribe, return link), guest "new photos" banner. Migration **0010** (additive) is proven on a disposable database; see the Phase 14 report for whether it has been applied to `afm`.
- **Found and fixed on the way:** the notification settings page crashed against the real API since Phase 8 (the portal expected a list of categories, the API has always returned an object; the mocked tests had copied the wrong shape).

## C-4. Closed in Phase 13

- QR Studio (designs, sizes, PNG/PDF), share kit, Replace link, per-link usage counts. No migration (`afm` stays at 0009).

## C-3. Closed in Phase 12

- AI Delivery control center (overview, needs attention, re-scan, exclude, guest-result totals, thresholds shown read-only), delivery endpoints, shared scan queueing, offline evaluation tooling and the first unlabelled yield measurement. No migration (`afm` stays at 0009).

## C-2. Closed in Phase 11

- Guest event home, shell, albums/folders, highlights, viewer, selected-photo and ZIP downloads, help/privacy, private-access page, photographer guest preview (closes **P9-5**), optional PWA.
- **Publication bypass fixed**: collaborators could unhide (publish) hidden photos through Photo Drive bulk actions and `PATCH /api/assets`; now workspace writers only.
- Migration **0009** applied to `afm` after a verified backup.

## C. Closed in Phase 10

- Photo Drive, advanced upload with upload center, albums/folders with covers/counts/reorder, organisation (favourites, tags, filters, sorts, bulk actions with per-photo outcomes), viewer, processing center with worker heartbeat, richer trash, Groq budget corrections.
- Migration **0008** applied to `afm` after a verified backup (see the Phase 10 report).

## C-1. Closed in Phase 09

- **P9-1** migration 0007 applied to `afm` after a verified backup (2026-12-15); API and worker restarted on Phase 9 code.
- **P8-3** event assignment for collaborators and organisers: done and enforced server-side (see the Phase 09 report).
- Status corrections from existing evidence (`PHASE_06_5_PENDING_ITEMS.md`, `PHASE_06_5_RECOVERY_REPORT.md`): **P6-B19** classic S3 uploads already use managed `v1/` keys (DONE in 6.5, `test_key_compat.py`); **P6-B20** duplicate-file rows already guarded (DONE in 6.5); **P6-B21** `afm storage adopt-orphans` already exists (DONE in 6.5; a live-provider run is still not done). They were listed as open here by mistake.

## D. Closed in Phase 08

- The synthetic walkthrough users, workspaces and event were deleted from `afm` on the owner's instruction (their audit rows remain; the audit log is append-only).
- Persistent database migrated to **0005** (backup verified first) and then **0006**; `afm` now at head.
- Phase 07 checkpoint concerns: quota-reservation lock covered by a deterministic test (mutation caught); register-outage window closed by a local spool; revoked sessions refused before reconciliation; `localhost`/`127.0.0.1` dev origins accepted.
- D9 (apply 0004) was closed earlier. P6-B28 (commit the Phase 6 source) was closed in earlier commits.

## B18. New in 22.3 (known limits)

| Id | Item | Sev | Phase |
|---|---|---|---|
| P223-1 | No message has ever been sent through Brevo: the e-mail and SMS calls follow its documentation; the WhatsApp template parameters and WhatsApp delivery events are **unverified** | High | keys step |
| P223-2 | SMS to Indian numbers needs DLT registration and approved templates; WhatsApp needs an approved sender and templates | High | owner |
| P223-3 | **Closed in 22.7**: guests on the guest list can be invited and reminded by SMS or WhatsApp once they have given a number. (Was: Invitation guests are not messaged by SMS or WhatsApp (there is no guest list yet)) | closed | - |
| P223-4 | Push was tested against the published encryption example and a stand-in push service, not a real browser push service | Med | 23 / owner |
| P223-5 | Quiet hours use one time zone for the whole platform | Low | - |
| P223-6 | **Closed in 22.7**: the account page lists a person's push browsers and removes one. (Was: Staff push covers one browser per sign-up; there is no list of a person's browsers to remove one remotely) | closed | - |
| P223-7 | Replies such as STOP by SMS or WhatsApp are not read; opting out is by the link (the WhatsApp template must include it) | Med | keys step |

## B19. New in 22.4 (known limits)

| # | Item | Severity | When |
|---|---|---|---|
| P224-1 | Razorpay has never been called: order, subscription, refund and webhook shapes follow its documentation; the webhook header names (`X-Razorpay-Signature`, `x-razorpay-event-id`) and the subscription signature order were not confirmed from the pages read | High for commercial | keys step |
| P224-2 | An automatic payment keeps the amount agreed when it was set up: add-ons bought later, or a price or GST change, do not alter it; turn it off and on to take them in | Med | D19 |
| P224-3 | Resuming a plan after "do not renew" does not bring automatic payment back; it must be turned on again | Low | - |
| P224-4 | Above Rs 15,000 every automatic charge needs the bank's approval and UPI autopay is refused | Low | - |
| P224-5 | Client payments are INR only and always for the whole balance; no part payment online | Low | - |
| P224-6 | Phase 23's security headers must allow `checkout.razorpay.com` **Phase 23 (done):** Caddy's content security policy allows `checkout.razorpay.com`; checked in the header of the container run, not with a live checkout (needs the keys step). | Med | - |

## B20. New in 22.5 (known limits)

| # | Item | Severity | When |
|---|---|---|---|
| P225-1 | **Original Vault is not sold.** Originals are never expired, so there is nothing to buy; decide whether a paid storage tier should exist | Low | D19 |
| P225-2 | **Own domain is in the catalogue but not delivered**: no plan card or customer screen offers it; the admin editor marks it. Phase 23 builds the domain routing **Phase 23 (done):** domain routing, plan gating and the customer screen are built (see P21-2). | Med | - |
| P225-3 | The cull quota is a **meter**: only culls of a linked computer are counted, an unlinked or offline desktop is not | Low | - |
| P225-4 | Analytics tiers follow the approved plan (basic Zoom, full Wide); the market-research table said basic Prime, full Zoom. Editable in the admin console | Low | D19f |
| P225-5 | `no_badge` removes the EventLens bar at the top of guest pages only; the help and privacy pages and e-mails to guests were not changed and may still name the product | Low | - |
| P225-6 | A lapsed subscription closes galleries 30 days after the period ends, never earlier than the free window; a paid Event Pass keeps its event open until the pass ends | Low | D19e |

## B21. New in 22.6 (known limits)

| # | Item | Severity | When |
|---|---|---|---|
| P226-1 | **2026-12-18 (installer compiled and tried):** Inno Setup 6.7.3 installed with the owner's go-ahead; `installer.iss` compiles (`EventLensDesktop-0.2.0-setup.exe`); a silent install into a scratch folder, first start and silent uninstall all worked (nothing left behind, Start-menu entry removed). **Not tried:** the visible wizard, "start when I sign in", a silent upgrade over a running copy, a clean Windows PC without Python | Med | owner: try it on another PC |
| P226-2 | **No code-signing certificate**: Windows warns "unknown publisher" on the installer and the program; some antivirus products distrust unsigned PyInstaller programs | High for release | owner |
| P226-3 | Full RAW development was tested with the decoder replaced by a stand-in and in the built program only for "decoder present"; **no real camera RAW file was decoded** (the owner's photos are private and were not read). Colour and speed are unmeasured; large RAWs make large JPEGs | Med | D17, owner sample file |
| P226-4 | The release signing key lives on this computer (`~/.eventlens-release`); losing it ends updates for installed apps. **2026-12-18: a second copy was made in `Event_Photo_Platform/backups/release_key/` (outside the repository, hash checked). It is on the same PC, so it does not survive losing the PC: also copy it to a USB stick or a password manager** | High | owner: keep one copy off this PC |
| P226-5 | Nothing hosts `<server>/desktop-updates/` yet; Phase 23's web server must serve those three files (read-only) **Phase 23 (done):** Caddy serves `latest.json`, `latest.json.sig` and `EventLens-*.exe` from the `desktop_updates` volume, read-only; any other name returns 404; checked (unknown file 404). Uploading a release is a manual copy (`deploy/README.md`). | Med | - |
| P226-6 | An update replaces the program only after the person presses Install; there is no automatic rollback if a new version fails to start (the old installer must be run again) | Low | - |
| P226-7 | Windows only; the tray, autostart and single-instance code paths for other systems exist but were not run | Low | - |
| P226-8 | The tray icon was not looked at on a screen (it runs; its menu is tested as text) | Low | - |

## B22. New in Phase 23 (known limits)

| ID | Item | Sev | Phase |
|---|---|---|---|
| P23-1 | **Nothing has run on a real server.** The stack was run end to end on one development PC (Docker Desktop, locally trusted certificates). Real Let's Encrypt issuance, real DNS, the firewall, server sizing and real storage speed are untested | High | owner |
| P23-2 | **The CI workflow (`.github/workflows/ci.yml`) has never run on a CI runner**; only its syntax and the commands inside it were checked locally | Med | after push |
| P23-3 | **Off-site backup upload was only run against a local S3 stand-in**, never a real second bucket. Without `BACKUP_S3_*`, backups live on the same machine as the data | High | owner |
| P23-4 | **Guest photo list counts**: every list call runs `count(*)` for the total and `count(distinct album_id)` with the private-collection exclusion (about 25 to 50 ms and 15 to 30 ms at 10,000 photos). Skip the exclusion when an event has no private collection, or cache the counts | Med | later |
| P23-5 | **Throughput**: on the test PC the API saturates at about 80 to 100 requests per second (API about 255 % CPU, database about 170 %); real-server numbers are unknown. Repeat `deploy/loadtest/loadtest.py` on the real server | Med | owner |
| P23-6 | Masonry layouts are not virtualised and are janky beyond about 2,000 loaded photos (see P10-2) | Low | later |
| P23-7 | **Own domain not tested in a browser or with real DNS** (see P21-2); behind a CDN or proxy the DNS check cannot confirm a studio's record; Let's Encrypt's per-week certificate limits apply when many domains are added | Med | owner |
| P23-8 | **Independent penetration test not done**; the internal review is in the completion report | High | owner |
| P23-9 | One-server design: no second node, managed database, CDN or web application firewall; the database and ClamAV share the machine with the API | Med | later |
| P23-10 | Accessibility: automated scan (axe-core, WCAG 2.0/2.1 A and AA) of 22 views is clean after fixes; **no screen-reader or keyboard-only walkthrough was done by a person**, and automated tools find only part of the problems | Med | later |
| P23-11 | The app's page is served by Caddy from the web image and the API image carries its own copy of `index.html`; both must be built from the same commit (the compose build does this) | Low | - |
| P23-12 | `ruff check app tests` reports 3 findings in old files (`test_phase18_sponsors_overlay.py` import order, `test_phase8_workspace.py` unused variable, `tests/uploads/test_quota.py` broad except); none in Phase 23 code | Low | later |

## B23. New in Phase 25 (known limits; competitor-gap programme, first phase)

| ID | Item | Sev | Phase |
|---|---|---|---|
| P25-1 | **No browser walkthrough** was done (backend tested on a real database, portal against mocked replies): click through Sharing > Access controls and a private-window guest visit once | Med | owner / next phase |
| P25-2 | A PIN is a deterrent (4 to 8 digits, attempt-limited), not strong security; a distributed attacker is held to 40 wrong tries per gallery per 15 minutes | Low | - |
| P25-3 | Existing guest sessions stay valid when a PIN is added or changed, and an unlocked download session stays unlocked until it ends; replace or revoke the link to cut access at once | Low | later |
| P25-4 | Per-folder and per-photo PINs (SnapShare has them) are not built | Low | later |
| P25-5 | View only cannot stop screenshots or opening a preview's own address; no promise is made to the studio or guest | Low | - |
| P25-6 | A5 quick share link per photo: **built in Phase 26.1**; B4-lite watermark step built in Phase 26; A7 dashboard widgets stay in Phase 28 | Low | 28 |
| P25-7 | PIN and closing-date chips are on the Galleries page only, not the Events list | Low | 28 |
| P25-8 | Competitor-gap programme still to build (proposed, not approved in detail): 26 design templates + watermark presets, 27 guest engagement and photographer insight, 28 studio presence. Open owner questions are in the gap-analysis plan (contact gate, guest uploads, video, flipbook, liveness, FTP, refer-and-earn, WhatsApp credits) | - | owner |

## B24. New in Phase 26 (known limits; competitor-gap programme, part 2)

| ID | Item | Sev | Phase |
|---|---|---|---|
| P26-1 | Browser walkthrough done (Chrome, 1400 and 390 wide): new theme and banner cover on a real guest page, size and gap reaching the guest, template save and apply, presets saved, applied from the Photo Drive line and as the new-event default, text on a grid spot with padding, the band. **Not clicked through:** rename and delete in the manage lists, the "include my text" box, every one of the 12 themes in light and dark (all 24 palettes pass the contrast test), the stacked cover on a phone | Low | owner |
| P26-2 | Templates and presets are **copies**: editing or deleting one never changes galleries that already used it (by design) | - | - |
| P26-3 | A preset cannot carry a sponsor's logo (a sponsor belongs to one event); only "no logo" or the workspace logo | Low | - |
| P26-4 | No drag-to-place watermark editor and no per-photo watermark; placement is a 3x3 grid plus a distance slider and a bottom strip | Low | later |
| P26-5 | A text-only preset shows nothing on an event with no watermark text (the Photo Drive line says so); text watermarks still need the Prime plan | Low | - |
| P26-6 | Templates carry the look only: not the cover photo and framing, headline, description or featured sets | - | - |
| P26-7 | Folder cover from any view and the quick-share link per photo: **built in Phase 26.1** (report addendum); download switch and PIN event only tested, not clicked | Low | done |
| P26-8 | Six new fonts add download weight only for galleries that choose them (loaded on demand); the portal bundle gained 7 font packages | Low | 23 |
| P26-9 | A gallery published with a Phase 26 value falls back to the classic look if the code is rolled back (`parse()` returns the default); no data is lost | Low | - |
| P26-10 | Programme still to build (proposed): 27 guest engagement and photographer insight (**built, see B25**), 28 studio presence | - | owner |

## B25. New in Phase 27 (known limits; competitor-gap programme, part 3)

| ID | Item | Sev | Phase |
|---|---|---|---|
| P27-1 | Browser walkthrough done (gate form, opening, heart, analytics card, both CSV files); not clicked: marketing box ticked with mail on, Most downloaded, phone width, gate together with a PIN gallery | Low | owner |
| P27-2 | Guest uploads were built afterwards as Phase 27.1 (see B26); video, flipbook, liveness, FTP, refer-and-earn, WhatsApp credits still undecided | - | owner |
| P27-3 | Hearts are anonymous per-photo counts; they are not tied to an e-mail or person (by design, keeps the Phase 18 rule). Hearts before Phase 27 were not counted | - | - |
| P27-4 | The gate does not remember a person across devices or a fresh visit; they are asked again | Low | later |
| P27-5 | Draft wording of the gate form and the two boxes is mine (D24); photo counts outlive guest sessions (confirm in D24) | Med | owner |
| P27-6 | Phase 28 (studio presence: dashboard widgets, chips on the Events list, etc.) is still proposed only | - | owner |
| P27-8 | Hearts plus e-mail was built afterwards as Phase 27.2 (see B27) | - | - |

## B26. New in Phase 27.1 (guest uploads)

| ID | Item | Sev | Phase |
|---|---|---|---|
| P271-1 | Browser walkthrough done (link with the box, guest sends two photos, approve and reject); not clicked: phone width, a PIN gallery together with uploads, a photo with real faces | Low | owner |
| P271-2 | Wording of the guest sentence and the limits (25 MB, 20 a visit, 500 an event) are my drafts (D25) | Med | owner |
| P271-3 | No "my uploads" list for the guest, no bulk remove by link, no contributor album yet (the link id is stored for it) | Low | later |
| P271-4 | Storage is charged on arrival, not on approval; a rare approval during processing can miss the face scan (the scan-faces list finds it) | Low | later |
| P271-5 | Hearts plus e-mail was built as Phase 27.2 (see B27; D26 covers its wording) | - | - |

## B27. New in Phase 27.2 (favourites by e-mail)

| ID | Item | Sev | Phase |
|---|---|---|---|
| P272-1 | Browser walkthrough done with a local test mail server (mail, page, yes, studio card, CSV, delete); not clicked: phone width, a real mail provider (D10), the "No, delete" button | Low | owner |
| P272-2 | Wording of the share sentence, the mail and the page are my drafts (D26); the list link lasts about 30 days and is refused on PIN galleries | Med | owner |
| P272-3 | A list is a snapshot of the hearts when sent; no "Add to CRM" button and no studio mailing to these addresses yet | Low | later |
| P272-4 | Anyone the guest forwards the mail to sees the watermarked previews (and, for a shared list, can say yes or delete) | Low | - |
| P272-5 | Phase 28 (studio presence) is still proposed only | - | owner |
