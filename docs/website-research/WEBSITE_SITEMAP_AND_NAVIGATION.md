# Sitemap and navigation proposal

14 December 2026 · Routes are proposals pending Approval Gate 1

## Recommended route scope

| Route | Priority / decision | Reason and content boundary |
|---|---|---|
| `/` | P0 redesign existing | Acquisition overview; photographer controls plus guest discovery |
| `/how-it-works/` | P0 preserve | Complete dual journey; processing, optional consent and download permissions |
| `/features/` | P0 add | Capability reference grouped by real delivery jobs; enough distinct content |
| `/for-photographers/` | P0 add | Upload/organise/control/deliver job narrative; no studio CRM promise |
| `/for-event-organisers/` | Conditional P0 | Publish only with distinct preparation/QR/attendee communication content; no dedicated organiser role claim. Otherwise use a home section and workflow anchors |
| `/privacy/` | P0 preserve canonical | Product trust explanation; not a legally approved privacy policy |
| `/faq/` | P0 preserve | Task-oriented questions, limits, compatibility and undecided pricing |
| `/contact/` | P0 preserve | Real environment email or honest fallback; guest support routed to photographer |
| `/404.html` | P0 preserve static artifact | Friendly recovery; remain noindex and excluded from sitemap; host must return 404 |
| `/solutions/weddings/` | P1 conditional | Only after rights-cleared examples and specific function/album guidance |
| `/solutions/corporate-events/` | P1 conditional | Only after distinct attendee/album/access instructions and audience validation |
| `/demo/` | P1 conditional | Static labelled sample journey; no camera/file input, no biometric collection, no fake live results |
| `/solutions/sports-events/` | Defer from P1 | Need action/helmet accuracy, scale and identifier-search fit; no BIB feature today |
| `/solutions/festivals/` | Defer from P1 | Crowds/low-light/volume evidence and rights absent |
| `/solutions/education/` | Hold | Minors and specialised safeguards/legal requirements unresolved |
| `/solutions/agencies/` | P2 | Team invites, branding and agency workflows absent |
| `/resources/` | Future | Publish only with an editorial owner and original useful articles |
| `/pricing/` | Await owner commercial decision | No fabricated price/free trial/tier; current FAQ answers “undecided” |
| `/about/` | Await facts | Needs approved company story/identity; no invented team |
| `/privacy-policy/`, `/terms/` | Await legal approval | Do not turn descriptive product-trust content into legal promises |

Trailing slashes follow existing Astro configuration. No existing marketing route needs changing, so **no redirect is required for the recommended P0 scope**. Do not create `/privacy-and-trust/` as a duplicate. If an owner later requests a rename, specify a permanent host-level redirect from `/privacy/` and update canonical/internal/sitemap links together; the chosen static host determines supported redirect syntax.

## Navigation model

Desktop from approximately 1100px, validated on actual content:

```text
Existing brand   Product ▾   For ▾   How it works   Privacy   Contact   Sign in   [Get started]
```

Product: Features, How it works; add Sample walkthrough only if `/demo/` is approved and exists. For: Photographers, Event organisers only if its page passes the content gate. Do not expose empty Solutions/Resources headings. FAQ is reachable in the footer, contact, workflow and home FAQ section. If content exceeds the header width, collapse earlier rather than shrinking text.

Native `<details><summary>` disclosures use ordinary link lists, not application `role=menu`. Click/Enter/Space opens the summary; Tab traverses visible links. No hover-only operation. Native details does not guarantee outside-click or Escape-to-close behaviour: do not promise it. No focus trap or modal appearance is needed. Ensure panels do not overlap one another at allowed positions; a simple inline-expanding desktop fallback is acceptable if layering cannot be robust without JS.

## Mobile/tablet navigation

Header: brand plus a 44px Menu control; Get started appears first inside the expanded navigation and in the hero. Expanded native menu participates in normal flow, is width-bounded and contains grouped lists. Avoid absolute-position menus whose contents can exceed a short viewport or cover focused controls. No body-scroll lock, checkbox hack or hidden navigation links that require JS.

In-page links use stable section IDs and `scroll-margin-top` if any sticky header is later approved. Prefer a non-sticky header initially. Browser-native back behaviour and visible link destinations remain intact. Header, footer and breadcrumb regions have distinct accessible names.

## Conversion destinations

Get started → `portalUrl('/register')`; Sign in → `portalUrl('/login')`. No path concatenation or duplicate hardcoded portal domains. Existing environment-based contact remains a `mailto:` only when configured. Guests are directed to the link their photographer supplied; the marketing website cannot retrieve or regenerate it.

Footer: brief working-title statement, Product links, Help/trust/contact, Portal links. Add social links only for owner-provided genuine accounts. Copyright ownership/year only after owner/entity confirmation; do not invent a business name. Keep footer to a few purposeful groups.
