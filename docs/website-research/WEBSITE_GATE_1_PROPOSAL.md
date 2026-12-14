# Website research and design review

14 December 2026 · Stages 1–2 · **Proposal for Approval Gate 1; implementation not authorised**

## Recommended decision

Choose **Concept C: Human moments meet intelligent technology**. Use warm editorial photography, restrained product captures and a clearly explained photographer-to-guest journey. Keep Astro, static HTML, native disclosures and zero client JavaScript. EventLens remains the existing working title; proposed headlines are copy options, not an approved tagline.

The current product supports a more useful story than selfie search alone: event organisation, uploads, albums, controlled sharing, optional event-specific matching and permitted downloads. Do not position it as an already complete studio-management ecosystem.

## Findings that drive the proposal

- Current homepage uses abstract coloured tiles rather than photography or actual product evidence; the tablet hero and mobile placeholder deserve a new composition.
- Three claims need attention: universal photo-finding, consent before *all* processing, and identifier-free consent records. Source evidence supports narrower, clearer language.
- Selfie/QR delivery already appears across direct competitors; explain photographer controls and an honest guest workflow instead of claiming a unique AI feature.
- Production indexing is not yet an explicit build gate; empty contact configuration also blocks a real enquiry path.
- Baseline build passes and the serial portal run passes 91 tests. Home Lighthouse performance is 65–70 across captured runs, below target; automated accessibility/best-practices/SEO are 100, with lab/tool limitations documented. This is not release certification.

## Review package

| Read | Document | Contents |
|---|---|---|
| 1 | [Current state audit](WEBSITE_CURRENT_STATE_AUDIT.md) | Architecture, source evidence, capability inventory, claims, baseline and gaps |
| 2 | [Competitor research](WEBSITE_COMPETITOR_RESEARCH.md) | Dated official sources, comparative matrices, inspiration and evidence limits |
| 3 | [Feature opportunities](WEBSITE_FEATURE_OPPORTUNITY_MATRIX.md) | Internal-only product opportunities, cost/privacy implications and marketing eligibility |
| 4 | [Positioning](WEBSITE_BRAND_POSITIONING_STRATEGY.md) | Audiences, promise, proof, voice and segment priorities |
| 5 | [Three design concepts](WEBSITE_DESIGN_CONCEPTS.md) | Text moodboards, desktop/mobile homepage visual specifications and tradeoffs |
| 6 | [Component research](WEBSITE_UI_COMPONENT_RESEARCH.md) | References, native alternatives, dependencies, accessibility and licensing |
| 7 | [Sitemap and navigation](WEBSITE_SITEMAP_AND_NAVIGATION.md) | Routes, page gates and navigation behaviour |
| 8 | [Page content plan](WEBSITE_PAGE_BY_PAGE_CONTENT_PLAN.md) | Section plans, copy drafts, evidence and CTAs |
| 9 | [Design system](WEBSITE_DESIGN_SYSTEM.md) | Proposed tokens, typography, layouts and component contracts |
| 10 | [SEO and conversion](WEBSITE_SEO_AND_CONVERSION_STRATEGY.md) | Search intent, metadata, release indexing, enquiries and acquisition |
| 11 | [Implementation roadmap](WEBSITE_IMPLEMENTATION_ROADMAP.md) | Ordered backlog, acceptance criteria, decisions and approval boundaries |
| 12 | [Testing strategy and baseline](WEBSITE_TESTING_STRATEGY.md) | Actual observations, tool limitations, repeatable future QA and evidence links |
| 13 | [Asset and licence register](WEBSITE_ASSET_AND_LICENCE_REGISTER.md) | Existing assets, research references and proposed procurement rules |

## Scope and evidence

Repository baseline: `844b913` (`Add Astro marketing website, separate from the portal`); initial working tree clean. Research dated 14 December 2026, Asia/Calcutta. Sources were inspected read-only. Only this documentation package and research evidence are deliverables at this stage. No website/portal/backend source, configuration, dependencies, migrations or open decisions are changed. Local build artefacts and tool caches are incidental, not a redesign.

External findings mean **observed public documentation or vendor claims**, not independently verified service performance. Missing evidence means unknown, not an absent feature. No accounts were created, demos submitted, selfies processed or enquiries sent. Competitor responsive behaviour and conversion rates were not measured. See the audit/testing reports for browser and baseline limitations.

The three concepts below are written visual specifications inside the authorised design documentation. No executable prototype, new logo, purchased imagery or public website has been created. A separate isolated prototype still needs the approval requested by the brief.

## Owner review requested

Approval Gate 1 in the supplied brief explicitly says: “Do not proceed with substantial source-code changes until the owner approves the proposed direction.”

Approve or amend this concrete scope:

1. Concept C and the proposed website-only tokens; retain EventLens as a working title pending a brand decision.
2. P0: redesign the existing six pages; add `/features/` and `/for-photographers/`. Add `/for-event-organisers/` only if its distinct content passes the editorial gate. Preserve `/privacy/`.
3. Zero client JavaScript, no new runtime dependencies, no tracking, no marketing form backend. Native menus/FAQ; static, visibly labelled sample walkthroughs.
4. Use approved synthetic or specifically authorised imagery; preserve the contact-email environment switch and portal helper. No promise of demo booking until a real channel exists.
5. Local implementation and QA only. Push, deployment and indexing require later explicit approval.

Required launch inputs remain: final brand/domain, authorised imagery, contact channel, commercial availability and pricing position, policy approval, product/legal/security readiness. D1, D3, D5 and D6 remain open in [OPEN_DECISIONS](../OPEN_DECISIONS.md); this report does not resolve them.
