# Privacy and consent requirements - DRAFT (Phase 7)

> **Status: engineering draft. Not legal advice and not legally certified.** Decision **D3** (legal
> review of the consent wording and of the places the product will operate) is still open. Nothing here
> may be quoted to customers or guests as a compliance claim until counsel has reviewed it.

This document turns the privacy rules the platform already follows into written requirements, marks
which are **implemented and tested locally**, which are **partly implemented**, and which are **future
work**. It does not add any biometric capability.

## 1. What is processed and why

| Data | Purpose | Kept | Where |
|---|---|---|---|
| Event photographs | delivering the photographer's work to guests | until the owner deletes (R1: manual) | storage provider, never public |
| Face embeddings (YuNet + SFace) of photographs | *rank* the photos of one event for a guest who asked to find themselves | per event, until face data/photo/event is deleted or event archived | database, event-local |
| Guest selfie | one-time query vector for that search | **never stored** (embedding is computed in memory and discarded) | - |
| Guest match list | show the guest "my photos" | until the guest session ends or consent is withdrawn | database |
| Consent record | proof the guest agreed to the notice version | until the owner deletes the event; a withdrawal is recorded on the row (`withdrawn_at`) and as an id-only fact in the deletion register | database + register |
| Deletion / revocation register (D8) | keep deletions deleted after a restore | indefinitely, *ids and storage keys only* - no names, e-mail, faces or photos | external register directory |
| Guest alert e-mail address (Phase 14, optional) | tell this guest when more photos are added to **this one event** | until the guest unsubscribes, the gallery link is switched off or replaced or expires, the event is archived or deleted; an unconfirmed sign-up is deleted after 48 hours; **never used for another event, never linked to a selfie or face data** | database (`guest_subscription`, readable because it is needed to send) |
| Guest photo-removal request (Phase 14) | let a guest ask the studio to hide or remove one photo | until the studio decides, then 30 days; **anonymous** (no name or contact asked; optional reason up to 300 characters) | database (`photo_removal_request`) |
| Outgoing e-mail (Phase 14) | invitations, notifications, alert confirmations and digests | the message body and any link in it are wiped as soon as it is sent or has failed; finished rows are deleted after 14 days; only a failure code is kept | database (`outbound_message`) |
| RSVP reply (Phase 17, optional for the guest) | tell the hosts who is coming to one event: **name (<= 100 characters), answer, number of people, optional note (<= 300)**; no account, no selfie, no face data | until the host deletes the reply (one or all), the guest withdraws it, or the event is deleted; **there is no automatic expiry of the reply itself yet (decision with R1 / D3)** | database (`rsvp_response`); the studio sees it, an assigned collaborator sees it **without the e-mail address**; included in the host's CSV export, which is built on download and never stored |
| RSVP e-mail address (Phase 17, optional, double opt-in) | send **one confirmation, one automatic reminder and any reminder the host sends by hand**, for this one event only | a guest can unsubscribe or withdraw at any time (the address is deleted at once); an unconfirmed address is deleted after 48 hours; **every address is deleted 14 days after the event ends** and when the event is archived or deleted; a queued unsent message is cancelled with the address; the page shows only `m***@example.com` back and answers identically for any address | database (`rsvp_response.email`), outgoing mail as above |
| Invitation content and photos (Phase 17) | the host's own text, times, venue and chosen photographs, shown to anyone holding the invitation link (and password, if set) | until the host changes, unpublishes or deletes it; photos are served at web size, **not watermarked**, never as originals, and the invitation never opens the gallery | database (`invitation`), storage provider |
| Event analytics (Phase 18) | tell the host and, through the read-only report link, a client or sponsor how many guests visited, searched, downloaded or shared | computed on request from audit rows (kept) and tables that exist anyway; **totals only**: no visitor id, network address, user agent, fingerprint or per-person row is stored or shown, and **face data is never used** | database |
| Daily e-mail counters (Phase 18) | keep delivery numbers after the outbox deletes finished messages | one whole number per event, UTC day and kind; never an address | database |
| Sponsor names and logos (Phase 18) | thank sponsors on the gallery and stamp their logo on guest-visible photos | until the host removes them or the event is deleted | database |
| Consent-based lead (Phase 18, optional for the guest) | let a guest who **ticked an unticked box** hear from the host (and one named sponsor): optional name, company and **e-mail**, with the exact words ticked | unconfirmed: 48 hours; all: **90 days after the event** (or on archive, or when the guest withdraws, or the host deletes it); **not linked to any session, search, photo or face**; nothing is sent to a sponsor automatically | database; the host's own CSV download |
| Guest e-mail code (post-Phase 18, optional per link) | ask a guest for an address and a 6-digit code before the gallery opens | **the address is not stored**; only that a code was checked and when, on the guest session. Sending is not built, so in test mode the code is shown on screen and **proves nothing about the person**; outside test mode the option cannot be switched on | database (`guest_session`) |
| Sponsor logo fetch (post-Phase 18, staff action) | copy a logo from the sponsor's own website | the re-encoded image, like an uploaded logo; the request goes to the sponsor's site (no third-party icon service) and carries no guest or account data | database |

## 2. Requirements

| # | Requirement | Status |
|---|---|---|
| P1 | **Biometric purpose limitation** - face vectors are used only to rank photos inside the event that produced them. No cross-event or global identity index. | Implemented, tested (event-local queries; standing rule) |
| P2 | **Explicit consent before any selfie is processed** - a selfie search is refused (`consent_required`) unless the guest accepted the current notice version for *this event*. | Implemented, tested (Phase 5) |
| P3 | **Event-specific authorisation** - a facial match only *orders* photos the guest's link already allows; it never grants access. | Implemented, tested (`visible_asset_filter`, isolation sweep) |
| P4 | **Minimisation** - no selfie retained; embeddings not exposed through any API; register holds ids only; rate-limit counters hold a keyed hash, never an IP or e-mail; audit logs hold ids, not content. | Implemented, tested (`test_rate_limit_counters_store_no_identity`, register minimality test) |
| P5 | **Withdrawal** - a guest can withdraw consent at any time; their match list is deleted, the consent row is marked withdrawn, and the withdrawal is written to the D8 register so a restored older database cannot revive it. | Implemented, tested (including restore scenario in `phase07_d8_recovery.py`) |
| P6 | **Selfie handling** - request body size limited; the image is decoded, embedded and dropped; it is not written to disk or storage; no copy in logs. | Implemented; storage-side absence tested in earlier phases |
| P7 | **Separate retention for photographs and biometric data** - archiving an event deletes its embeddings and ZIPs while keeping the photographs; deleting a person's face data does not delete the photo. | Implemented (Phase 5) |
| P8 | **Backup retention** - backups of the database and objects keep deleted material until the backup itself is rotated. The *duration* is an owner/legal decision (D8 note). | **Open decision** - not chosen. Restores are safe (register), but retention length is unset |
| P9 | **Permanent deletion** - owner-only, typed-name confirmation; removes rows and every object (original, thumbnail, preview, watermarked, ZIP, face index). Cannot be undone by a restore (register). | Implemented, tested |
| P10 | **Guest privacy requests** - a guest can withdraw consent and end their session (deletes favourites, matches, ZIPs); requests about *other people's* appearance go through the photographer (D2: photographer-mediated removal). | Implemented for withdrawal/exit; access/erasure *requests workflow* (verification, SLA, log) **not built** |
| P11 | **Children** - no age detection; the product must not be used with minors' faces until policy and legal review. Test data uses adults who consented. | **Open** (D3) - policy only, no technical control |
| P12 | **Third-party selfies** - a guest could upload someone else's selfie. The notice states the guest must be the person pictured; the match only ranks photos already visible to that link, so impact is limited to ordering. | Notice text draft; no technical identity verification (not feasible) |
| P13 | **Transactional notifications** - service e-mails (login, password reset, "your photos are ready") are allowed; no e-mail sending exists yet (Phase 8+). | Future |
| P14 | **Marketing consent separate** - no marketing mail without a separate, unticked opt-in; never bundled with the biometric consent. | Future (no marketing mail exists) |
| P15 | **Guest rights summary** - the notice must tell guests: what is processed, for how long, that they can withdraw, how to ask the photographer, and who the controller is. | Draft text in `backend/app/consent.py` (version `2026-12-v1`) - needs legal review |
| P16 | **Biometric expansion is out of scope** - no new models, no face clustering across events, no demographic inference, no competitor photos as biometric data. | Standing rule |
| P17 | **Analytics are aggregates, never tracking** (Phase 18) - statistics must not identify, follow or profile an attendee. No persistent visitor id, no network address or user agent, no fingerprint, no drill-down from a number to a person, and face data (embeddings, matches, selfies) is never an input. "Unique visitors" is an honest estimate that can only be too high. | Implemented, tested (`test_phase18_privacy.py`: stored audit keys, responses, CSV and report checked for ids and addresses; `app/analytics.py` is checked not to touch face tables) |
| P18 | **Lead capture is separate, specific consent** (Phase 18) - an unticked box, the exact recipient (host, and a sponsor only if named) and purpose in the sentence, never a condition for seeing or downloading photos, never bundled with the biometric consent, withdrawable by one button, deleted on a schedule, and **never linked to which photos a person saw or searched for**. The words ticked are stored with the answer; changing them starts a new version. | Implemented, tested (`test_phase18_leads.py`); the wording and the 90-day period are drafts (**D15**, part of D3) |
| P19 | **Overlays and sponsor branding do not touch originals** (Phase 18) - only guest-visible web-size photos and guest ZIPs are stamped; the stamp is not a security feature (a determined person can remove it). | Implemented, tested |

## 3. What must happen before this can be called compliant

1. Counsel reviews the consent text and the controller/processor roles for each jurisdiction (India DPDP, GDPR, others) - **D3**.
2. Owner chooses backup retention durations (P8) and the document/age policy (P11).
3. A guest-request workflow (P10) is designed (identity check, deadline, audit).
4. Independent security review / penetration test of the deployed system (not done in Phase 7).

## 4. Verification pointers

`backend/tests/test_phase7_register.py` (withdrawal and revocation survive restore),
`backend/tests/test_phase7_isolation.py` (a guest/staff of one event or workspace cannot reach another),
`backend/scripts/phase07_d8_recovery.py` (end-to-end recovery with consents), existing Phase 5 tests for
consent-gated search and selfie non-retention.

## Phase 19 addendum: Studio CRM (clients' personal data)

* **What is held**: a studio's own clients and enquirers: name, e-mail, phone, address, tax number, notes, enquiry messages, the quotations, contracts and invoices addressed to them and the payments against them. This is the studio's business record about its clients and is **separate from guest data**: the CRM never reads or joins face, guest-session, search or photo data. The only bridge is the host choosing "Add to CRM" for a *confirmed* guest lead (Phase 18), which copies name, e-mail and company.
* **Enquiry form**: a person who fills it in must tick the notice; the notice version is stored with the enquiry; the form has no tracking and sets no cookie; a hidden field and rate limits stop spam. The wording is a draft (**D16**).
* **Access**: workspace-wide CRM keys (`crm.view`, `crm.manage`, `finance.view`, `finance.manage`) held by the owner and by members the owner grants them; collaborators and organizers can never hold them. Amounts of invoices and payments need the finance keys.
* **Retention**: there is no automatic period (D16 asks the owner to decide). A client can be **erased** by the studio: contact details, notes, enquiry details, the client details copied onto events, appointments and draft documents are removed; jobs are renamed; **issued documents and payments are kept exactly as issued** (accounting records) and event names are not rewritten, so a client's name can remain on documents and in text the studio typed. A guest lead copied into the CRM follows CRM retention, not the 90 days of Phase 18.
* **Client links**: anyone holding a document link can read that document; links are derived from the server key, never stored or logged, and can be replaced. A contract agreement stores a typed name, a time and a fingerprint of the text; **no IP address and no device information**; it is not a certified e-signature.
* **Audit**: CRM audit rows carry ids and counts only (no names, addresses, messages or amounts); a test checks this. Exports (CSV, calendar file) are built on request and never stored.

* **Desktop uploader and local culling (Phase 20)**: the app runs on the photographer's own computer and **reads** the photos there. Culling (blur, duplicates, bursts, exposure, resolution, "possible closed eyes") is done **locally with YuNet face boxes and eye points only**; **no selfie, no embedding and no face data is created, sent or stored beyond numbers in the app's own local database**, and nothing about faces reaches the server. The server sees only the photos the photographer chooses to upload, through the same pipeline as the browser. The app keeps a local upload history (file names and results), a thumbnail and converted-copy cache and a link key in its private folder; removing a computer in the portal makes the key useless at once. The app never deletes, moves or renames an original. Culling suggestions are about photo quality, not about people: no report or export identifies or profiles anyone.

* **Photographer portfolio (Phase 21)**: a studio may publish a public page of its own work. **Only photographs the studio chose one by one appear**, as web-size copies, and only while they are still allowed (a hidden, trashed or deleted photo disappears at once). Publishing needs a ticked statement that the studio has the right to show the photos and that recognisable people agreed where needed; who confirmed it, when and for how many photos is recorded. Testimonials need a tick that the person agreed to be quoted. The page uses **no face data, guest session, cookie, analytics, visit counter, map embed or third-party request**, and shows only the contact details the studio ticked. An enquiry through the page is an ordinary CRM lead with its consent tick, notice version and retention (D3, D16). Search engines are asked not to list a page until the studio chooses otherwise. The wording of the statement and the testimonial tick are drafts for review (D18).
