# UI component research and recommendations

14 December 2026 · References only; no library installed in the website

## Selection principle

Recommend original Astro/HTML/CSS components for the selected design. The current [React Bits catalogue](https://reactbits.dev/c/components) and each linked component page below were accessible. Pages confirm React-oriented JavaScript/TypeScript and CSS/Tailwind variants. Interactive previews/source controls require JavaScript; per-component animation dependencies and minified bundle sizes were not exhaustively audited. **No upstream runtime import is recommended or approved.** A native recreation is an independent implementation of a general layout idea, not a code port.

In the table, “Yes → No” means the reference interaction uses JavaScript but our recommended static alternative does not. Risk is qualitative for the original effect; all alternatives must still budget images and CSS. No measured imported bundle sizes are claimed.

| Reference | Intended page/section and visual purpose | Native/static recommendation | JS original → ours | Performance risk | Mobile behaviour | Accessibility |
|---|---|---|---|---|---|---|
| [Magic Bento](https://reactbits.dev/components/magic-bento) | Home capabilities, one asymmetric composition | CSS Grid: wide sharing story, small watermark/download details; no pointer light/click waves | Yes → No | Medium/high effect work | One column; DOM order preserved | Plain headings/links, no clickable non-buttons |
| [Accordion Gallery](https://reactbits.dev/components/accordion-gallery) | Later adult event-context imagery | Static two/three-image gallery with visible captions; no hover expansion | Yes → No | Medium image/layout | Stacked figures | Captions visible to touch/keyboard; no hover-only content |
| [Masonry](https://reactbits.dev/components/masonry) | Product gallery story | Explicit CSS Grid aspect ratios; do not use visual reordering or experimental masonry for essentials | Yes → No | Medium image/layout | Two columns then one if captions need width | Logical reading order, meaningful alt text |
| [Card Swap](https://reactbits.dev/components/card-swap) | How-it-works scene sequence | Three separate figures in numbered order; no auto-swapping deck | Yes → No | Medium animation | Vertical sequence | No hidden essential steps; no timer/drag dependence |
| [Spotlight Card](https://reactbits.dev/components/spotlight-card) | One trust/control emphasis | Static ink border and focus/hover colour; no tracking spotlight | Yes → No | Medium pointer repaint | Same content | Focus indicator independent of decoration |
| [Pill Nav](https://reactbits.dev/components/pill-nav) | Header active-route treatment | Plain links with a modest current-page pill; native details for grouped links | Yes → No | Low/medium | Mobile details menu | `aria-current`; no animated label duplication |
| [Card Nav](https://reactbits.dev/components/card-nav) | Product/For grouped links | Native details + list of links; simple bounded panel | Yes → No | Medium spring/layout | Inline stacked list, not viewport overlay | Real summary; no ARIA menu-role emulation |
| [Stepper](https://reactbits.dev/components/stepper) | How it works / home journey | Ordered list + decorative CSS line or original SVG; all steps visible | Yes → No | Medium transition | Vertical ordered list | Numbers and labels in text; connectors aria-hidden |
| [Bounce Cards](https://reactbits.dev/components/bounce-cards) | Hero photo composition | One photo + one small capture; optional fixed overlap desktop | Yes → No | Medium transforms | Remove overlap/rotation | Don't cover faces/text; no focusable decoration |
| [Tilted Card](https://reactbits.dev/components/tilted-card) | Selected product figure | Flat figure with border; no cursor tilt/glare/flip | Yes → No | Medium pointer updates | Flat | Caption stays readable, image not pseudo-control |
| [Chroma Grid](https://reactbits.dev/components/chroma-grid) | Use-context photos | Colour photographs with captions; skip spotlight/desaturation | Yes → No | Medium filters | Normal grid | Information not encoded solely by colour |
| [Border Glow](https://reactbits.dev/components/border-glow) | Primary conversion emphasis considered | Use solid high-contrast button and focus ring; omit glow | Yes → No | Medium repaint | Same button | Contrast and focus, no flashing boundaries |
| [Carousel](https://reactbits.dev/components/carousel) | Example scenes considered | Prefer visible grid; optional native horizontal overflow list with no required hidden content | Yes → No | Medium images/transitions | Vertical gallery preferred | No autoplay, no drag-only navigation |
| [Scroll Stack](https://reactbits.dev/components/scroll-stack) | Sequential product storytelling | Normal document-flow editorial sections | Yes → No | High scroll work | Linear flow | No pinned reading trap or obscured focus |
| [Depth Carousel](https://reactbits.dev/components/depth-carousel) — newer catalogue candidate | Photography showcase considered | Reject depth/autoplay; keep static gallery | Yes → No | High 3D/images | Avoid constrained 3D scene | Reading/keyboard order must remain explicit |

Holo Card, Morph Slider, Fluid Glass, camera-reflection effects and 3D/infinite galleries appear in the current catalogue but have no demonstrated marketing need here. They add rendering cost or privacy/motion complexity without explaining a verified capability. They are excluded from the recommended scope.

## Other libraries reviewed

| Source | Current observed stack / role | Licence evidence and limits | Recommendation |
|---|---|---|---|
| [Magic UI](https://magicui.design/) | React, TypeScript, Tailwind and Motion animated components | Repository [licence](https://github.com/magicuidesign/magicui/blob/main/LICENSE) / [official organisation listing](https://github.com/magicuidesign) identify MIT. Paid Pro content is separate; not assumed covered | Use composition ideas only; a CSS grid/list can communicate the same content |
| [Aceternity UI](https://ui.aceternity.com/) | React, Tailwind and Motion; components, blocks, templates | Current [Aceternity License](https://ui.aceternity.com/licence) permits end products but restricts source/stock redistribution and marketplace derivatives; third-party items may differ. Do not label the whole catalogue MIT | No copied code/template; original section patterns only |
| [Motion Primitives](https://motion-primitives.com/) | Hosted docs unavailable in reader; official [CLI README](https://github.com/ibelick/motion-primitives/blob/main/cli/README.md) describes React components, most requiring Motion | [LICENCE.md](https://github.com/ibelick/motion-primitives/blob/main/LICENCE.md) is MIT, copyright ibelick | Native details for FAQ; no animation dependency |
| [shadcn/ui](https://ui.shadcn.com/) | Composable accessible component source; React ecosystem, backend primitives depend on chosen component | [MIT licence](https://raw.githubusercontent.com/shadcn-ui/ui/main/LICENSE.md); preserve copyright/permission notice if copied. Defaults do not certify final accessibility | Borrow principles, use native elements in Astro; no library import |

React Bits is **MIT + Commons Clause License Condition v1.0**, copyright 2026 David Haz, per the [current licence](https://github.com/DavidHDev/react-bits/blob/main/LICENSE.md). It permits use within a website/product and requires copyright/permission notices for copied substantial portions; redistribution/sale of the components themselves, including ports, is restricted. Do not assume plain MIT or treat “rewritten in Astro” as automatic escape from copied-code obligations. This proposal copies no source, sounds or exported assets. If later copying is desired, inspect the exact artifact/commit and terms before inclusion and update `docs/THIRD_PARTY_NOTICES.md`.

## Recommended reusable native components

| Component | Contract / purpose | Verification |
|---|---|---|
| Header / MobileNav | Native details, grouped lists, current-route state; no authentication awareness | Touch/keyboard, 320–1920px, enlarged text; mobile links stay inside viewport |
| SectionHeading / EditorialSection | Eyebrow optional, heading, short body, flexible image/text alignment | Correct heading levels and DOM order |
| PhotographyFigure / ProductScreenshot | Explicit dimensions, responsive source, alt, caption, source ID, simulation label | Rights register, no secrets/guest IDs, no distortion |
| WorkflowDiagram | Semantic ordered list with optional hidden connector artwork | All steps readable with CSS/JS disabled |
| FeatureComposition | One large narrative and small details, not repeated uniform feature cards | Stacks in source order; links identifiable |
| TrustSummary | Three short factual statements and detailed privacy link | Distinguish selfie consent from event-photo processing |
| FaqAccordion | Native details/summary; content in HTML | Enter/Space toggles; focus visible; no JS |
| CtaSection | Configurable primary link from portal helper; enquiry conditional on channel | No empty/fake enquiry action |
| Breadcrumbs / Footer | Small semantic route lists | `aria-current`, appropriate labels, no duplicate-name confusion |

## Motion and approval rule

Default all essential content visible. Proposed CSS micro-interactions use 120–160ms colour/opacity and, on hover-capable devices only, a tiny image scale. `prefers-reduced-motion: reduce` removes animation/transforms and smooth scrolling. Normal scroll remains native.

No client JavaScript, hydration, runtime package or paid service is needed for the proposal. Any later exception requires explicit owner approval describing purpose, exact dependencies/licences, compressed transfer size, loading strategy, no-JS fallback, keyboard/screen-reader behaviour and measured performance. No such exception is requested at this gate.
