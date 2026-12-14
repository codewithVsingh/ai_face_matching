# Website current-state audit

14 December 2026 · Baseline `844b913` · Read-only discovery

## Architecture and inspection

Read the root README, `docs/PROGRESS.md`, `docs/OPEN_DECISIONS.md`, third-party notices, all website pages/components/layout/configuration, relevant portal routes/tests and backend access/search/upload/worker/people/download implementations. Also reviewed the sibling research project's `SYSTEM_ARCHITECTURE.md`, `FINAL_TECHNOLOGY_RECOMMENDATION.md` and `COMPETITOR_AND_MARKET_RESEARCH.md`. Those documents contain proposed future architecture; source code governs present-tense marketing.

No applicable `AGENTS.md` was found in the repository scan or ancestor directories through `D:\`. Initial `git status --short` was empty. `.env` contents and stored guest/photo data were not inspected or copied.

| Boundary | Current evidence | Consequence for redesign |
|---|---|---|
| Website | Astro 7.5.1 as installed; TypeScript 6; Tailwind 4; `output: static` build | Keep separate package and build; no React islands |
| Portal links | `website/src/lib/site.ts`: `portalUrl('/login')`, `portalUrl('/register')` | All product CTAs use the existing helper |
| Environment | `PUBLIC_SITE_URL`, `PUBLIC_PORTAL_URL`, `PUBLIC_CONTACT_EMAIL` in `.env.example` | Preserve names and precedence; no personal address |
| Website state | Six HTML pages; no emitted JavaScript | No session detection, API, upload or authentication on marketing pages |
| Portal | React/Vite; `portal/index.html` has `noindex, nofollow`; auth layout uses `VITE_SITE_URL` | Read-only integration verification; no portal changes |
| Backend | FastAPI plus worker; event-scoped access then matching | Product details may inform copy; implementation out of scope |
| Contact | No website `.env` present; built page shows contact-details-before-launch text | Enquiry conversion is blocked until a real address is configured |

An Astro dev server already existed at `http://localhost:4321` (PID reported by Astro). A second dev-start attempt correctly refused to replace it; it was left running. A separate static preview was started on `http://127.0.0.1:4322/` for baseline work.

## Findings and priorities

| Priority | Finding and evidence | Proposed correction and value |
|---|---|---|
| P0 | `index.astro`: “Every guest finds their own photos with one selfie.” D1 is unvalidated | “Event galleries. A simpler way to find your photos.” Explain missed/incorrect matches; remove a universal promise |
| P0 | `content.ts`: “Nothing is processed until the guest agrees” | Scope to the guest's selfie. Event-photo face indexing can happen before that guest visits; explain bystanders separately |
| P0 | Privacy copy says consent evidence has “no name or other identifier,” but `ConsentRecord` stores event/org IDs and a nullable guest-session reference | Explain version/purpose/time and temporary session linkage; no blanket anonymity claim. Session rows are swept after a seven-day grace period; this is not a change to retention policy |
| P0 | Current `robots.txt.ts` always allows crawling; normal pages lack staging `noindex` | Propose explicit non-production exclusion and separately approved production indexing; no config changed now |
| P0 | Empty contact configuration; no approved brand/domain/policies | Keep honest fallback; no fake demo form or mail address |
| P1 | Hero is a rotated phone frame with coloured gradient squares, no photography | A licensed event image and genuine, redacted product capture communicate both emotion and operation |
| P1 | Homepage only has hero, three workflow cards, six privacy items and CTA | Add a visual product story and differentiated photographer/organiser benefits |
| P1 | Upload, albums, watermarks, quality choices and ZIP capabilities are buried on How it works | A focused features page and contextual capture captions improve discoverability |
| P1 | Privacy dominates home and repeats through `PromiseGrid` on Privacy | Home should show three short assurances; Privacy should explain lifecycle, limits and requests in depth |
| P1 | “Consent-based” alone can imply all bystanders gave consent | Explain separately owner enablement, guest selfie consent and people present in uploaded photographs |
| P1 | Privacy copy says “every face” gets a template, despite detection/quality gates | Say qualifying detected faces may be indexed, including bystanders; do not imply complete face coverage |
| P1 | No Open Graph image, Twitter image or structured data | Add owned social image and conservative factual schema after brand/domain confirmation |
| P1 | Desktop nav switches on at 768px despite six links/actions and brand | Validate fit around 768–1024; recommend desktop nav from 1100px |
| P1 | CTA labels vary: Start an event / Get started / Create an account | Standardise Get started; label the portal handoff clearly in supporting copy |
| P2 | Small header actions/menu use 36px height | Prefer 44px touch controls; assess spacing and WCAG target-size exceptions rather than claiming automatic failure |
| P2 | How it works is two long prose lists; Privacy is long text after repeated grid | Use numbered visual stages and anchored lifecycle content |
| P2 | System serif/sans pairing already coherent | Refine scale and line lengths; avoid a font service or unnecessary font dependency |

Whitespace, cropping and overflow findings require rendered evidence; source review alone does not establish a visual defect. Existing `.playwright-mcp/site-home.png` and `site-mobile-menu.png` predate this audit and are historical references, not new test passes. They contain no real event photographs and show Astro's dev toolbar, which is absent from the audited production build. Current Lighthouse captures were inspected at 1350px desktop, 768px tablet and 412px mobile: headline wrapping/narrow cards at tablet width and the tall placeholder composition on mobile support the proposed layout changes. Navigation fits the 768px capture; no current nav overflow is asserted. See [testing](WEBSITE_TESTING_STRATEGY.md) for evidence and limits.

## Product capability inventory

Status definitions: **V** implemented and verified by source plus an exercised test/build for the stated layer; **T** implemented but not sufficiently tested end-to-end; **P** partial; **L** planned in repository; **O** proposed by this research; **N** not supported in the inspected implementation; **C** requires owner confirmation. Unit tests with mocked APIs verify UI behaviour, not live backend behaviour or recognition accuracy. Existing backend test files are evidence of intended coverage; they were not rerun in this website audit.

| Capability | Status / evidence | Eligible public language and limits |
|---|---|---|
| Static independent marketing site | V: successful `pnpm build`; generated HTML/CSS inspection | Explain product without calling backend |
| Account registration/sign-in, events and event creation | V for portal UI tested layer; T for live service: `Auth.tsx`, `Events.tsx`, `auth.test.tsx`, `routing.test.tsx` | Describe account/event workflow; no launch availability guarantee |
| Multi-file upload, progress, concurrency and retry | V for upload-manager tests; T for live upload: `uploadManager.ts`, `test_uploads.py` | “Upload JPEG, PNG and WebP with progress and retry”; not resumable |
| Exact duplicate detection within an event | T: SHA-256 path in `api/assets.py`, `test_uploads.py` | “Identical uploaded files are deduplicated within an event”; not similar-image detection |
| Albums, nested folders, hide/move/delete | T: `api/albums.py`, `api/assets.py`, `EventAlbums.tsx`, `EventPhotos.tsx` | Describe existing controls without claiming automatic curation |
| Thumbnails, previews and processing status | T: `worker.py`, events processing API; portal freshness UI tests | “Photos are processed before appearing”; no latency/scale promises |
| QR generation and downloadable QR | T: `EventSharing.tsx`, `QRCodeCanvas`, sharing tests | “Share a link or its QR code”; not guest identity verification |
| Invite/password links, album scope, expiry/revocation | V for tested sharing UI; T for live authorisation: `api/grants.py`, `guest_deps.py`, `test_guest_access.py` | “Control what the link permits”; link holders can share their credentials |
| Browser guest gallery without app/account | V for guest entry UI tests; T for live guest flow: `GuestEnter.tsx`, `GuestGallery.tsx` | No guest installation/account; browser/device validation still needed |
| Selfie upload, consent and results UI | V for portal tests; T for real matching: `GuestFind.tsx`, `api/guest.py`, `test_guest_search.py` | Optional search inside authorised event photos; may miss or misidentify |
| Front-camera capture | T: `SelfieCamera.tsx`; D6 open | Do not claim verified compatibility on all phones |
| Event-only face comparison and visibility filtering | T: `api/guest.py`, `visible_asset_filter`; backend tests inspected | Matching never grants additional access; no global person lookup |
| Multi-face detection and quality gate | T: `faces/engine.py`, `faces/quality.py`; D1 open | Explain technical limits; not full-gallery blur/culling AI |
| Face matching off by default | T: event defaults and worker rechecks | Describe optional enablement; not proof of lawful attendee consent |
| In-memory selfie handling | T: raw request body in `api/guest.py` | Product does not persist the submitted selfie; do not claim no biometric processing |
| Match-list withdrawal and expiry cleanup | T: guest API/retention tests | Withdrawal clears the guest match list; does not remove faces in event photos |
| Photographer People grouping/removal | V for tested UI; T for actual grouping: `people.py`, `test_people.py`; D1/D2 | Photographer-mediated requests, untuned grouping; no verified self-service deletion |
| Favourites | V for tested UI; T for persisted API: `GuestFavorites.tsx` | Saved for current visit; lost at expiry |
| Single downloads and ZIP preparation | V for ZIP UI tests; T for server pipeline: `exports.py`, `test_downloads.py` | Only when link allows; ZIP prepared in background with expiry/limits |
| Web/original quality choice | V for UI tests; T for media stripping | Photographer chooses per link; guest does not freely select any quality |
| Text watermark | V for settings UI; T for image processing: `watermark.py` | Text on guest derivatives/web downloads; Latin-character limits; originals unwatermarked |
| Activity log and anonymous visit counts | V for UI log tests; T for service: `api/activity.py` | Limited operational counts; not marketing attribution or revenue analytics |
| Archive/delete with retrying file deletion | V for UI tests; T for lifecycle: `tombstones.py`, `test_event_lifecycle.py` | Manual owner actions; no immediate universal deletion promise |
| Organisation roles | P: membership model and access logic; no team-invite management UI | No team collaboration/team-seat marketing |
| Resumable uploads | L: D5 | Internal opportunity only |
| Storage adapters / NAS / Drive / S3 | L: next phase in README; shipped storage is local | No BYOS/integration claims |
| EXIF extraction/search metadata | P: image dimensions/format processing and metadata stripping; no EXIF catalogue | Metadata removal is not metadata management |
| RAW, HEIC, video delivery | N: accepted JPEG/PNG/WebP only | Explicit format FAQ |
| White label, custom domain, gallery logo branding | N | A text watermark does not establish these features |
| Proofing, client album approval, sales, invoices, subscriptions | N | Favourites are not a professional approval workflow |
| Notifications, WhatsApp automation, guest uploads, multilingual galleries | N | Manual sharing of a link is not automated delivery |
| Natural-language search, AI culling, semantic search, near duplicates | O | Internal research only |
| Accuracy/speed/SLA/customer proof | C: D1, no commercial evidence | No numbers, logos, testimonials or guarantees |
| Final name, prices, launch availability, contact and policies | C | Preserve working-title and undecided statements |

No feature marked V implies production certification. Revisit this inventory whenever product code changes; give every public claim a source and owner review before release.

## Privacy-copy corrections to carry into implementation

Draft replacement for the home assurance: “A guest agrees to the notice before their selfie is used for matching. If the owner enables face matching, faces in uploaded event photos are indexed separately.” Link to the bystander section.

Draft replacement for withdrawal: “Withdraw selfie-search consent to clear your saved matches. To request removal of face data or photos from the event, contact the photographer.” Explain D2's per-photo suppression limits on the trust page.

Consent evidence needs separate precision: `models.py:ConsentRecord` stores event/organisation IDs, purpose, version, granted/withdrawn times and a nullable guest-session ID. `retention.py` keeps ended sessions for a seven-day grace period before deleting them and nulling that relation; consent records survive until the event is removed. Neither a source comment calling this identifier-free nor the absence of a person's name establishes anonymity. Describe those fields without making a legal anonymisation assertion.

Avoid “only you can see your photos”: guests can browse all photos permitted by their link, including other people. Describe matching as finding likely matches within the permitted gallery. Avoid implying a selfie authenticates identity.

## Baseline and outstanding work

Build passed: 18 Astro files, zero errors/warnings/hints; six static pages. Generated build contains zero `.js` files and no script elements or runtime API references. HTML is about 5.8–13KB per page; shared CSS 25,181 bytes uncompressed. No photographic image payload exists yet, so future image budgets matter more than a flattering empty-media baseline.

Source review confirms skip link, language, semantic landmarks, native details/summary FAQ/mobile menu, focus styling and reduced-motion handling. It does not certify screen-reader, keyboard or WCAG conformance. Current site defaults permit indexing even in a staging build; localhost is not a substitute for a staging exclusion policy. See testing report for measured results and unsuccessful tooling attempts.
