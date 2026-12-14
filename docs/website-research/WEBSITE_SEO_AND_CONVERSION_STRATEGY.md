# SEO and conversion strategy

> Implementation update, 14 December 2026: Gate 1 is approved and the local P0 site is implemented. This document preserves the accepted discovery proposal. See the [implementation report](WEBSITE_IMPLEMENTATION_REPORT.md) and [final QA report](WEBSITE_PERFORMANCE_AND_QA_REPORT.md) for delivered behaviour, measurements and remaining limits. Gate 2 is pending.

14 December 2026 · Proposed, not deployed or indexed

## Search intent and page ownership

Desk research queried “AI photo sharing selfie event gallery photographers”, “photo delivery software photographers wedding gallery” and “QR code photo sharing wedding guests” on 14 December 2026. Results showed both professional delivery products and guest-contribution wedding services. This is a qualitative intent check, not volume/ranking research; location/personalisation and competition are uncontrolled. No traffic, difficulty, demand or conversion estimates are invented.

[PhotoDay](https://www.photoday.com/features) distinguishes gallery/search workflows; [Wedibox's QR help](https://app.wedibox.com/help/how-qr-code-photo-sharing-works) describes a QR opening a wedding page with enabled guest features. That difference matters: our current product delivers photographer uploads and does not offer guest contributions, RSVP or guestbooks. Avoid attracting those queries with misleading promises.

| Intent / keyword family | Owning route | Content angle / boundary |
|---|---|---|
| AI photo sharing; event photo sharing; AI event galleries | `/` | Event-gallery platform; optional matching, not AI image generation |
| Face-recognition photo sharing; selfie-based photo discovery | `/how-it-works/` | Exact optional search journey, permitted scope and limits |
| Event photography software; photography management software | `/features/` | Narrow to implemented event organisation/delivery; no whole-studio CRM promise |
| Photo delivery for photographers | `/for-photographers/` | Upload/organise/share/download workflow |
| QR event photo sharing | `/for-event-organisers/` if approved, otherwise How-it-works anchor | Official link/QR access; not guest-upload collection |
| Photo-sharing privacy; event face-matching data | `/privacy/` | Actual processing lifecycle and request routes; not a legal-compliance claim |
| How to find my event photos / guest questions | `/faq/` | Link needed; site cannot look up people/events |
| Wedding photo-sharing software | Conditional `/solutions/weddings/` | Professional delivery by functions/albums, not wedding-planning features |
| Corporate event photo sharing | Conditional `/solutions/corporate-events/` | Guest instructions/access scope; no enterprise integrations |
| Sports event photo discovery | Deferred sports page | Do not compete with BIB/sales/helmet claims until validated |

Each page gets one primary intent with natural related language. Keep How it works procedural, Features factual and Photographer content job-focused; do not repeat identical paragraphs or title every page “AI photo sharing.” No standalone page for every synonym.

## Metadata and internal links

Draft titles (working brand remains conditional):

| Page | Title | Description focus |
|---|---|---|
| Home | Event galleries & optional selfie search · EventLens | Organise event photos, share controlled galleries and help guests find likely matches in photos their link permits |
| How it works | How event photo delivery works · EventLens | Photographer setup, supported uploads, private link/QR, guest browsing, optional selfie search and allowed downloads |
| Features | Event photo gallery features · EventLens | Current albums, upload progress, sharing controls, text watermarks, optional matching and permitted downloads |
| Photographers | Event photo delivery for photographers · EventLens | A practical upload-to-gallery workflow with album, link and download controls |
| Organisers | Photo access for event attendees · EventLens | Coordinate the official event link/QR and explain guest access with the photographer |
| Privacy | Privacy and trust · EventLens | Explain event-photo indexing, guest selfies, access scope, withdrawal and photographer-mediated requests |
| FAQ | Event gallery and selfie-search questions · EventLens | Honest guest/photographer answers, file formats, matching limits and undecided availability/pricing |
| Contact | Contact · EventLens | Product enquiries and guest-support routing; no fictitious contact details |

Preserve single H1, logical H2/H3, semantic main/nav/footer and `lang=en`. Canonicals use approved `PUBLIC_SITE_URL`, canonical trailing-slash paths and no query/fragment; do not emit a canonical for 404. Existing localhost canonicals are local defaults, not production configuration. Keep self-links and breadcrumbs coherent. Home links to feature/workflow/audience/trust/FAQ; detailed pages link to each other where they answer the next question.

Use unique descriptive image alternatives, not repeated SEO keywords. Decorative imagery has empty alt; important product controls are also explained in live text. The sitemap contains only approved canonical marketing routes, excludes 404/noindex/draft pages and never contains the portal or secret guest links. Production robots points to the configured sitemap. Do not expose private portal URLs through schema or sample links.

Open Graph: title, description, type, site name, URL and local approved 1200×630 share image with dimensions/alt. Twitter uses a large-image card once that image exists. The social image should combine owned photography and simple product wording, with no unapproved final logo or customer claim.

## Structured data

Use visible, truthful WebSite/WebPage semantics and BreadcrumbList for nested pages where useful. Google supports inline formats including Microdata, so those can avoid all script elements; no runtime package is needed. [Structured-data introduction](https://developers.google.com/search/docs/appearance/structured-data/intro-structured-data), [breadcrumb guidance](https://developers.google.com/search/docs/appearance/structured-data/breadcrumb).

Do not fabricate Organization legal identity, address/social accounts, SoftwareApplication prices, AggregateRating, reviews, customer numbers or Offer values. An event-themed example is not an Event listing. Do not add FAQ markup for a promised rich result: Google's May 2026 update says the FAQ rich result stopped appearing on 7 May 2026, and June's update records removal of its documentation. Keep FAQs for their usefulness. [Google's dated documentation updates](https://developers.google.com/search/updates#may-2026).

Any JSON-LD later chosen is inert structured data rather than executable client JavaScript, but Microdata avoids ambiguity with the current zero-script-output check. Validate the chosen markup without publishing; do not submit local/private staging content to a public service automatically.

## Explicit indexing release control

Current audit issue: robots allows every page and normal HTML has no staging exclusion. Proposed build-time control, pending implementation approval: a non-public `SITE_INDEXING_ENABLED` value defaults false; only an owner-approved production build may set it true with the real site origin. Preserve the three existing public environment names and helper behaviour. No change is made at this stage.

| Build | Proposed behaviour |
|---|---|
| Local/staging/default | All HTML noindex; no submission or advertised production sitemap; keep access restrictions at the host if available |
| Local production-equivalent QA | Use a reserved example origin and explicit test build output; never deploy it; verify what an indexable artifact would contain |
| Approved production | Public marketing routes indexable, absolute canonicals, only eligible routes in sitemap; contact/domain/policies checked; 404 always noindex |
| Portal | Existing `noindex,nofollow` preserved; no product source edits |

Do not rely on `robots.txt Disallow` alone to remove URLs from search. A crawler must fetch a page to read its noindex directive; blocking that fetch can defeat that mechanism. Noindex is also not authentication or a privacy control. [Google noindex guidance](https://developers.google.com/search/docs/crawling-indexing/block-indexing).

## Conversion strategy

| Page | Primary action | Secondary action |
|---|---|---|
| Home | Get started via existing portal helper | How it works; demo enquiry only after contact/availability approval |
| How it works | Get started for photographers | Features / Privacy; guests use supplied link |
| Features | Get started | Photographer workflow |
| For photographers | Get started | Configured email enquiry |
| For organisers | Configured enquiry; otherwise workflow | Photographer page |
| Privacy | Understand guest workflow | Configured contact/request guidance |
| FAQ | Contextual next step | Contact/Privacy |
| Contact | Real configured mailto | FAQ / workflow |
| P1 solutions | Relevant workflow / Get started | Configured enquiry |
| Demo if approved | Get started after labelled tour | Privacy |
| 404 | Home | How it works |

Place primary action in header, hero and after the visitor has seen useful evidence. Avoid a CTA after every paragraph. On mobile, keep actions in normal flow and easy to tap; no persistent bar covering content. Sign in is secondary and distinct from guest access. Portal outage must not break the informational site; do not add a health API call or pretend an outbound destination is available.

No fake form, demo calendar, free trial, price, guarantee or response-time claim. Contact fallback remains honest until `PUBLIC_CONTACT_EMAIL` is configured. Mailto is a direct channel, not automatic lead capture or proof of delivered email. Pricing can remain undecided without obstructing product education.

## Acquisition experiments for later owner approval

Start with useful upload/share/download guidance and the two audience narratives. Later publish original wedding and corporate workflow examples with permission. A printable guest-instruction sheet could be a non-gated lead magnet after legal copy review; no email collection required. Proposed partnerships: photographer communities, event planners, workshops and direct studio referrals. Validate willingness/fit through interviews; no outreach is sent by this assignment.

WhatsApp could begin as an owner-approved manual contact link if a genuine business number and servicing plan are supplied; no automation/vendor integration is assumed. Referral incentives, paid campaigns, analytics, pixels, cookies, CRM and scheduled marketing remain separate approvals. No A/B runtime is introduced.

Measurement proposal after launch approval: owner-maintained enquiry counts/source notes and optional Search Console after ownership/setup approval. Define a qualified enquiry as a photographer/organiser with an identifiable event-delivery need, not any visit. Conversion-rate metrics require an approved denominator/measurement system; do not invent them from mailto clicks or this lab audit.
