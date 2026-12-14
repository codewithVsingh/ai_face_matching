# Website implementation report

14 December 2026 · Gate 1 approved · Concept C · Local implementation for Gate 2 review

The complete P0 website is implemented: nine responsive pages, editorial synthetic photography, genuine current-portal captures, native navigation and FAQ disclosures, and an explicit build-time indexing switch. The normal build remains `noindex, nofollow`. Nothing was pushed, deployed or submitted for indexing.

Review the working site at **http://127.0.0.1:4322/**. [Visual review](WEBSITE_VISUAL_REVIEW.html) contains before/after views, full-page screenshots and all page links. [QA and performance](WEBSITE_PERFORMANCE_AND_QA_REPORT.md) records measured results and limitations. [Release readiness](WEBSITE_RELEASE_READINESS_REPORT.md) separates local completion from public-launch decisions.

## What changed

The old abstract phone composition and repeated promise grids have been replaced by a connected story: photography → preparation → controlled sharing → guest discovery → permitted downloads. The home hero layers an adult celebration portrait, professional-event companion photograph and a genuine guest-gallery capture. Thin SVG curves, stage connectors, staggered audience photographs and an asymmetric sharing/watermark/download composition provide visual variety without a client runtime.

The existing EventLens name and mark remain a working identity. No customer logos, testimonials, user counts, recognition statistics, demo booking or pricing were fabricated. The copy describes a product in development and keeps the conditional enquiry channel honest.

## Page-by-page implementation

| Route | Result and purpose |
|---|---|
| `/` | Layered editorial hero; six-stage workflow; actual gallery; sharing-control detail; text watermark and permitted ZIP story; photographer/organiser routes; compact trust explanation; native FAQ; portal CTA |
| `/how-it-works/` | Connected six-stage overview followed by separate five-step photographer and guest journeys. Current gallery/guest captures sit beside live, readable explanations. Matching versus access is explicit |
| `/features/` | Five anchored chapters covering upload/process, organisation, sharing, discovery and downloads. Definition lists make controls and their limits scannable. Formats, exact duplication, originals, favourites and lifecycle are qualified |
| `/for-photographers/` | Professional photography context, albums/folders, genuine gallery capture, audience/presentation/delivery choices, a pre-share checklist and focused questions. No unsupported studio-management claims |
| `/for-event-organisers/` | Passes the conditional editorial gate: a before/during/after coordination plan, sample attendee wording, QR context and a question-routing guide. Explicitly states that no dedicated organiser dashboard, event check-in, sponsor analytics or messaging automation exists |
| `/privacy/` | Preserved canonical route. Seven anchored sections explain access, owner-controlled event indexing versus guest selfie consent, retained data, withdrawal/removal, archive/delete, static website behaviour and unresolved limits |
| `/faq/` | Four navigable groups and native disclosures for guest access, preparation/sharing, consent/privacy and devices/availability. Answers qualify accuracy, format support, session favourites, pricing and readiness |
| `/contact/` | Genuine configured mailto only when `PUBLIC_CONTACT_EMAIL` exists. Empty state provides useful workflow and guest/request routing; no form or pretend enquiry channel |
| `/404.html` | Original editorial error composition, two useful recovery links and guest guidance. Always noindex, no canonical. Unknown requests return actual HTTP 404 in tested local static servers |

No wedding, corporate-industry, standalone demo, pricing, resources or other P1 page was added. Shared layout, audience navigation and content components can accommodate later approved pages.

## Components and design system

| Implementation | Responsibility |
|---|---|
| `layouts/Marketing.astro` | Semantic shell, skip link, local CSS, unique metadata, canonical, robots control, Open Graph image and Twitter card |
| `Header.astro` / `Footer.astro` | Native Product/For menus, differentiated portal actions, mobile normal-flow menu, current page cues, working-title/synthetic disclosure |
| `Photo.astro` | Local AVIF/WebP responsive variants, correct source ratios, intrinsic dimensions, explicit alt text, eager/lazy loading and priority |
| `Workflow.astro` | Ordered Upload → Process → Organise → Share → Discover → Download stages, live text and dashed connectors |
| `FaqList.astro` | Native keyboard-operable details/summary questions without hydration |
| `Breadcrumbs.astro` | Visible inner-page breadcrumbs with conservative BreadcrumbList microdata; no executable or JSON-LD script |
| `CtaSection.astro` / `Icon.astro` | Shared portal/contact actions and original SVG icons; no copied component source |
| `styles/editorial.css` | Website-only tokens and responsive compositions; existing Tailwind remains installed. No portal styles changed |

Paper `#faf8f5`, ink `#1c1917`, muted `#625b52`, warm ember action `#c2410c`, neutral surfaces and deep green sections implement Concept C. Georgia supplies the display voice; Segoe UI/system fallbacks supply body text. No font download/service was added. Layouts use a bounded reading width, fluid headings, restrained borders, small corner radii and original SVG/CSS details. Navigation switches to mobile below 1100px; other composition breakpoints cover tablet and narrow phones. Focus is explicit; reduced motion removes transitions and smooth scrolling.

React Bits, Magic UI and Aceternity remained design references. The resulting code is original Astro, HTML, CSS and SVG. No React island, animation package, external component implementation or licence exception was adopted.

## Deliberate refinement and visual evidence

The [initial captures](evidence/implementation/initial/) were reviewed before a second pass. The final [desktop](evidence/implementation/review-board-1440.jpg), [tablet](evidence/implementation/review-board-768.jpg) and [mobile](evidence/implementation/review-board-390.jpg) boards include all nine actual full-page captures. Full-resolution files remain under [final evidence](evidence/implementation/final/).

Changes after rendering:

- Adjusted hero headline width to avoid an unintended isolated-word/four-line desktop heading.
- Bounded hero art and moved the asset caption below the photograph for predictable contrast and spacing.
- Bounded the share-dialog detail so it no longer stretches the two adjacent Bento stories; retained the genuine controls and a visible sample caption.
- Corrected screenshot dimensions to match the optimised files, avoiding intrinsic-ratio mistakes.
- Reworked mobile header placement so Menu and the brand occupy a clear row and the open menu flows beneath them.
- Added the missing workflow section heading, darkened the 404 number and improved decorative watermark contrast after the first accessibility scan.
- Bounded the privacy reading column for long-form readability.

Desktop review checked composition, chapter alignment and page rhythm; tablet review checked stacked images, two/three-column stage changes and navigation; mobile review checked text wrapping, image crops, normal-flow menus, stacked captions, FAQ disclosure rhythm and long privacy content. The result retains more negative space on editorial pages and uses tighter operational detail on Features and Privacy. Small product imagery is supported by live adjacent copy; it is not expected to act as an interactive demo.

## Assets and product evidence

Three fictional-adult photographs were generated with the available built-in `image_gen.imagegen` tool under the explicit local-use authorisation. No paid service or competitor/customer photograph was procured. Originals, generation briefs, derivatives, hashes, crop decisions and approval status appear in the updated [asset register](WEBSITE_ASSET_AND_LICENCE_REGISTER.md).

Product images come from the unchanged local portal with read-only synthetic network fixtures. They show current gallery, share controls and guest gallery states. No matching was run. Requests that could mutate product data were aborted, and the share form was never submitted. No active grant, QR, real event, token or biometric dataset appears in an asset. Captions identify sample data and current interface captures. Source PNGs stay outside `public/`; optimised local variants are served.

## Content corrections

The implementation follows the source-evidenced inventory in the audit. It removes universal discovery and accuracy promises; separates event-photo indexing from guest selfie agreement; explains that consent records contain event/organisation identifiers and a temporary session reference; distinguishes withdrawal from event-face removal; describes matching as ranking within existing permission; and qualifies manual archive/deletion and retrying cleanup. It does not imply privacy-policy approval, verified identity, guaranteed security or regulatory certification.

Commercial pricing/availability, phone camera validation, recognition/grouping evaluation and model provenance remain unresolved. No portal/backend changes were made to support marketing wording.

## Running and reproducing

From `website/`, existing commands remain `pnpm dev`, `pnpm build`, and `pnpm preview --host 127.0.0.1 --port 4322`. The final ordinary build is staged with indexing disabled. Existing `PUBLIC_SITE_URL`, `PUBLIC_PORTAL_URL`, `PUBLIC_CONTACT_EMAIL` and the `portalUrl()` contract are preserved. `SITE_INDEXING_ENABLED=false` is the new default; only an explicitly opted-in build emits the sitemap and omits normal-page noindex. The 404 always retains noindex.

QA scripts under `website/scripts/` use already available Playwright, axe, Lighthouse and Sharp tooling; they add no project dependency. Browser tool locations are supplied through environment variables and documented in the QA report. They are engineering tools, never client assets.

## Scope and further improvements

Only `website/` and `docs/website-research/` are deliverables. Existing package manifests/lockfiles, portal, backend, authentication, database and open-decision files remain unchanged; see the [scope evidence](evidence/implementation/scope-verification.json). There was no push, deployment, public indexing or new infrastructure.

Next useful website work, after owner review: approve the final identity/domain and enquiry address; decide whether to retain synthetic imagery or commission rights-cleared photographs; replace sample captures as product UI changes; arrange assistive-technology and real-device review; and revisit P1 audience/demo pages only when scope and supporting content are approved. No additional runtime dependency is currently needed.
