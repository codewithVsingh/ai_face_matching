# Implementation roadmap and approval decisions

> Implementation update, 14 December 2026: Gate 1 is approved and the local P0 site is implemented. This document preserves the accepted discovery proposal. See the [implementation report](WEBSITE_IMPLEMENTATION_REPORT.md) and [final QA report](WEBSITE_PERFORMANCE_AND_QA_REPORT.md) for delivered behaviour, measurements and remaining limits. Gate 2 is pending.

14 December 2026 · Proposed backlog; **Stage 3 has not started**

## Gate 1 decision packet

Recommended direction: [Concept C](WEBSITE_DESIGN_CONCEPTS.md), using the [proposed system](WEBSITE_DESIGN_SYSTEM.md), [route scope](WEBSITE_SITEMAP_AND_NAVIGATION.md) and [content plan](WEBSITE_PAGE_BY_PAGE_CONTENT_PLAN.md). No React, runtime packages or client JavaScript. No product feature work. Current EventLens title/mark remain placeholders pending owner decision.

Approve a local website-only P0 implementation covering the existing six pages plus Features and For photographers; organiser page conditional on distinct content. P1 pages are not automatically included in P0 approval. Retain `/privacy/`, URL helper, existing public environment variables and independent static deployment.

The supplied brief's Approval Gate 1 explicitly states: “Do not proceed with substantial source-code changes until the owner approves the proposed direction.” This is why the current deliverable is research/design documentation rather than a source redesign. The brief also requires permission before creating an isolated local visual prototype; none has been created.

## Ordered implementation backlog

Effort S/M/L is relative website effort, not a promised schedule. Work proceeds only after the relevant approval. No parallel agents or delegated work were used.

| ID | Priority / effort | Task and purpose | Dependencies | Reviewable acceptance criteria |
|---|---|---|---|---|
| W01 | P0/S | Freeze approved content claims and route scope | Gate 1 | Every feature statement maps to current source; D1/D3/D5/D6 remain open |
| W02 | P0/M | Approve/select image set and redacted current-product captures | Owner rights/asset direction | Register records source/rights/consent/attribution; no active tokens, biometric crops or customer data |
| W03 | P0/M | Implement website tokens and shared primitives | W01/design choice | Typography, buttons, focus, grid and reduced motion meet selected specification; portal files untouched |
| W04 | P0/M | Header/mobile navigation/footer | Route list/W03 | Native disclosures work by keyboard/touch with JS off, no overlap/overflow; portal links use helper |
| W05 | P0/L | Homepage photographic/product story | W02–04 | Clear category/benefit/action, four-stage journey, evidence-led features, compact trust and FAQ; no fabricated proof |
| W06 | P0/M | How-it-works rewrite/visual walkthrough | W01/W02 | Optional search and consent boundaries correct; full guest/photographer journeys readable without images |
| W07 | P0/M | Features and photographer pages | W03/W06 | Distinct content, actual capabilities, current limits; meaningful links and approved captures |
| W08 | Conditional P0/M | Organiser page or anchored section | Content gate/owner scope | Concrete planning/communication guidance; no dedicated product-role claims; route omitted if thin |
| W09 | P0/M | Privacy, FAQ, contact and 404 refinement | Claims/legal status/contact config | Precise lifecycle/withdrawal; empty contact honest; no unofficial legal policy; noindex 404 |
| W10 | P0/M | Metadata, OG image, breadcrumbs, sitemap and indexing switch | Domain/brand direction | Defaults noindex; local production-equivalent assertions; no portal/secret/draft URLs; no invented schema |
| W11 | P0/M | Responsive image generation/transfer optimisation | W02/W05–09 | Dimensions/sizes/srcset, prioritised hero, lazy lower content, no third-party runtime requests |
| W12 | P0/L | Responsive/accessibility/functional/performance QA | W04–11 | Actual results across required widths/pages; unresolved failures recorded and addressed within website scope |
| W13 | P0/S | Implementation/QA/release reports and owner review | W12 | Before/after screenshots, evidence, exact limitations and source diff; Gate 2 requested |
| W14 | P1/M | Wedding/corporate solution pages | Separate scope, rights-cleared examples, audience evidence | Original useful content and qualified capability claims; no thin template clones |
| W15 | P1/M | Static sample demo | Separate scope/assets | Labelled sample narrative, no visitor camera/file input, no backend dependency |
| W16 | Future | Resources/about/pricing/legal pages | Editorial/business/legal inputs | Publish only approved factual content, with explicit release approval |

Do not turn feature-opportunity priorities into website tasks: resumable uploads, multi-photographer roles, storage adapters, notifications, proofing and commerce are separate product initiatives and are excluded.

## Scope controls during implementation

Before editing, inspect live git status and protect new owner changes. Limit tracked source changes to `website/` plus authorised documentation. Do not upgrade dependencies or align portal tokens. Native CSS/HTML solves proposed interactions; if a new JS/runtime need appears, document it and stop that specific dependent action for explicit approval while continuing independent work.

No marketing form backend, authentication, analytics, cookies, paid services, subscriptions, databases, infrastructure, cloud storage or biometric demo collection. Images must be local/approved; use build-time optimisation within existing supported tooling where feasible. Never embed a real secret grant in an image or QR.

If no authorised image set is available after Gate 1, prepare the remaining implementation and keep placeholders clearly labelled for review. Do not call the photo-driven redesign release-ready or quietly substitute unlicensed imagery. Approval for synthetic asset generation/selection can be included in Gate 1; no synthetic photographs have been generated at this stage.

## Open decisions and launch dependencies

| Decision | Proposed handling | Blocking effect |
|---|---|---|
| Design direction | Recommend C; A/B remain alternatives | Blocks substantial source redesign |
| Final brand/name/logo/tagline | Keep existing working title, draft copy only | Public brand launch blocked until approved |
| Production site/portal origins | Preserve environment names/helper; owner supplies final URLs | Public links/canonical/indexing release blocked |
| Contact/demo channel | Preserve `PUBLIC_CONTACT_EMAIL` switch; do not invent one | Enquiry conversion/demo booking blocked while empty |
| Asset rights | Synthetic or specifically authorised samples; licence register | Public photography/captures blocked without clearance |
| Commercial availability/pricing | No invented trial/benefits/prices | Pricing page and commercial availability claims blocked |
| Policies/company identity | Separate legal/owner approval | Terms/formal policy/about/certain schema blocked |
| D1 | Consented-photo accuracy and people-grouping evaluation remains open | No accuracy/coverage/speed assurance; real-guest readiness separate |
| D3 | Draft consent notice requires legal review | No compliance claims; commercial biometric launch remains separate |
| D5 | Resumable upload deferred | No resume claims or new uploader implementation |
| D6 | Real-phone selfie-camera test remains open | No all-device camera assurance |
| D2 / retention / model provenance / security | Preserve remaining limits from OPEN_DECISIONS | Do not equate marketing improvements with product readiness |

This roadmap does not restate old legal effective dates as current legal advice. Obtain qualified, jurisdiction-specific review in the product's existing launch process. No legal rules or product decisions are silently closed by website work.

## Gate 2 and reporting

After approved implementation, create `WEBSITE_IMPLEMENTATION_REPORT.md`, `WEBSITE_PERFORMANCE_AND_QA_REPORT.md` and `WEBSITE_RELEASE_READINESS_REPORT.md`; update the asset register with actual adopted files. They should explain what changed, why, actual tests, before/after images and unresolved launch blockers. They do not exist now because no redesign has been implemented; the baseline belongs to this discovery package.

Gate 2 presents a working local site and documented QA. Owner review of design is separate from explicit approval to push, deploy, publish or enable indexing. This assignment performs none of those actions. Continue the existing product open-decisions process independently.
