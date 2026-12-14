# Website research, implementation and review

> **Superseded 2026-12-14.** The website now uses the EventLens V4 design (see `../website-eventlens-v4.md`). This folder documents the earlier "Concept C" editorial design, which is preserved on branch `website/editorial-redesign-snapshot`. The research (competitors, SEO, testing strategy) is still useful; the page-by-page plans and screenshots describe the old design.

14 December 2026 · **Gate 1 approved; P0 local implementation complete for Gate 2 review**

Concept C is implemented across all nine approved pages. The working site is **http://127.0.0.1:4322/**. Photography is synthetic; product captures show the current portal with synthetic sample data. The default build remains noindex. No push, deployment or public indexing has occurred.

> **Evidence is not in the repository.** The screenshots, Lighthouse reports/traces and competitor reference captures this research produced (`evidence/`, `WEBSITE_VISUAL_REVIEW.html`) were deliberately left out of the published history: they are large, and some are captures of other companies' sites. They stay on the author's disk (git-ignored) and in the local branch `website/editorial-redesign-snapshot`. Links to `evidence/` inside the notes below will not resolve on GitHub.

## Start the review here

| Deliverable | Contents |
|---|---|
| Actual visual review (`WEBSITE_VISUAL_REVIEW.html`, **not in the repo**) | Before/after comparisons of the six original pages; three new pages; desktop/tablet/mobile captures |
| [Implementation report](WEBSITE_IMPLEMENTATION_REPORT.md) | Page-by-page work, components/tokens, deliberate refinement, content corrections and scope |
| [Performance and QA report](WEBSITE_PERFORMANCE_AND_QA_REPORT.md) | Baseline investigation, all final measurements/medians, responsive/accessibility/configuration/regression evidence, failures and limits |
| [Release readiness](WEBSITE_RELEASE_READINESS_REPORT.md) | Gate 2, remaining owner inputs and unchanged product/legal/security decisions |
| [Updated asset register](WEBSITE_ASSET_AND_LICENCE_REGISTER.md) | Generation/capture provenance, briefs, paths, hashes, crops, metadata removal and approval status |
| Implementation evidence index (`evidence/`, **not in the repo**) | Raw reports, traces, screenshots and reproduction tools |

The organiser page passed the conditional content gate with a distinct coordination plan, attendee wording and question-routing guidance. No P1 industry, demo, pricing or resources page was added. The existing name and logo remain a working identity.

## Accepted discovery package

The following documents are **historical research/design proposals accepted at Gate 1**, rather than claims about the final source or current approval status. Final implementation and measured outcomes are in the reports above. Preserve the feature opportunity matrix for a separate future product-planning phase.

| Document | Purpose |
|---|---|
| [Current state audit](WEBSITE_CURRENT_STATE_AUDIT.md) | Original architecture, capability evidence, misleading claims and baseline |
| [Competitor research](WEBSITE_COMPETITOR_RESEARCH.md) | Dated official references and documented research limits |
| [Feature opportunities](WEBSITE_FEATURE_OPPORTUNITY_MATRIX.md) | Internal product opportunities, costs/privacy implications and marketing eligibility |
| [Positioning](WEBSITE_BRAND_POSITIONING_STRATEGY.md) | Audiences, promise, proof, voice and priorities |
| [Design concepts](WEBSITE_DESIGN_CONCEPTS.md) | Three concepts and proposed desktop/mobile compositions; Concept C selected |
| [Component research](WEBSITE_UI_COMPONENT_RESEARCH.md) | Visual references, native equivalents, licensing and dependency choices |
| [Sitemap/navigation proposal](WEBSITE_SITEMAP_AND_NAVIGATION.md) | Page gates and navigation model |
| [Page content plan](WEBSITE_PAGE_BY_PAGE_CONTENT_PLAN.md) | Proposed sections, copy and CTAs |
| [Design system proposal](WEBSITE_DESIGN_SYSTEM.md) | Starting tokens and component contracts; final implementation described above |
| [SEO/conversion strategy](WEBSITE_SEO_AND_CONVERSION_STRATEGY.md) | Search intent, indexing gate and enquiry model |
| [Implementation roadmap](WEBSITE_IMPLEMENTATION_ROADMAP.md) | Accepted Stage 3–4 work and boundaries |
| [Testing strategy/discovery baseline](WEBSITE_TESTING_STRATEGY.md) | Original findings, including intermittent portal failures |
| [Original Gate 1 review proposal](WEBSITE_GATE_1_PROPOSAL.md) | Archived review state before the user's implementation approval |

## Approval and scope

The supplied user approval authorises the complete P0 implementation and local QA in one workflow. It preserves a static Astro architecture, zero executable client JavaScript, no new runtime dependencies, no tracking, and website-only changes. The [scope verification](evidence/implementation/scope-verification.json) records final changed paths. Portal/backend/database/authentication, package manifests/lockfiles and [OPEN_DECISIONS](../OPEN_DECISIONS.md) are unchanged.

Gate 2 remains pending owner review of this concrete result. Final identity/domain, enquiry channel, commercial stance, public-use asset approval, policies and product/legal/security readiness remain launch inputs. D1, D2, D3, D5, D6 and the other existing limits are preserved. Local design acceptance is not permission to push, publish or enable public indexing.
