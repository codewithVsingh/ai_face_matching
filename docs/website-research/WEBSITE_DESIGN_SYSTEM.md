# Proposed website design system

> Implementation update, 14 December 2026: Gate 1 is approved and the local P0 site is implemented. This document preserves the accepted discovery proposal. See the [implementation report](WEBSITE_IMPLEMENTATION_REPORT.md) and [final QA report](WEBSITE_PERFORMANCE_AND_QA_REPORT.md) for delivered behaviour, measurements and remaining limits. Gate 2 is pending.

14 December 2026 · Concept C proposal · No source tokens changed

## Colour and surfaces

| Token | Value | Role |
|---|---|---|
| Paper | `#FAF8F5` | Main warm canvas |
| Surface | `#FFFFFF` | Product frames and occasional panels |
| Ink | `#1C1917` | Headings, body, dark closing band |
| Muted | `#625B52` | Secondary body/captions, never lowered with opacity |
| Ember | `#C2410C` | Primary action and focus |
| Ember hover | `#9A3412` | Action hover/active text links |
| Sage | `#2F6B45` on `#EEF6F0` | Factual product status only, with text label |
| Fine rule | `#E7E2DA` | Decorative separators; not sufficient alone for essential control boundaries |
| Strong control line | `#82796C` | Essential outlined control boundaries where needed |
| Caution | `#8A5A00` on `#FFF8E6` | Product limit/review note; no alarming default warning aesthetic |

Use at most one strong accent in a section. Dark sections retain white text and a white primary action. No rainbow gallery placeholders, ambient gradients or faux compliance badges. Real photo colour provides richness. Text on images is avoided; where later necessary, contrast must be checked against the actual crop/scrim, not a nominal palette.

Contrast verification is recorded in the testing/evidence package. Aim ≥4.5:1 normal text, ≥3:1 large text and essential non-text boundaries/states; evaluate final component states too. Do not assume a decorative pale border meets a control boundary requirement.

## Type and spacing

Use existing local font stacks: system sans for body/UI; Georgia/Palatino-compatible serif for editorial headings. No external font requests or new font asset is required. Display differences across operating systems are accepted and must be visually checked.

| Style | Desktop | Mobile | Rules |
|---|---|---|---|
| H1 | 64–72px / 1.05, 600–700 | 40–44px / 1.10; 38px at 320px | Max 14–18ch; no fixed line breaks forced at every width |
| H2 | 40–48px / 1.12 | 30–34px / 1.16 | Serif, max ~22ch |
| H3 | 24–28px / 1.25 | 22–24px / 1.25 | Serif or sans according to hierarchy |
| Lead | 19px / 1.65 | 17–18px / 1.65 | Max ~52ch |
| Body | 17px / 1.65 | 16–17px / 1.65 | Reading width 60–70ch |
| Caption | 14px / 1.5 | 14px / 1.5 | Muted still full contrast |
| Eyebrow | 12–13px / 1.4, 600 | 12px / 1.4 | Small uppercase label, modest tracking; never long sentences |
| Button/nav | 15–16px / 1.2, 600 | 15–16px | Visible and legible at 200% zoom |

Spacing scale: 4, 8, 12, 16, 20, 24, 32, 40, 48, 64, 80, 104px. Typical section padding: 80–104px desktop, 48–64px mobile; related subsections 32–48px. A small contact page does not need empty full-screen sections. Hero height follows content; no minimum 100vh.

## Grid and breakpoints

Maximum content 1200px; long-form 760px; compact text/forms 640px. Wide visual figures may reach 1320px only where image budget and reading alignment justify it. At 1440px the main margin is 120px. Desktop 12-column grid, gaps 24px; tablet 6 columns/20px; mobile 1 column/16–20px gutters. Do not expose a literal 12-column grid in product UI.

Behavioural breakpoints: 640px supporting content may use two columns; 768px tablet treatment; 1024px eligible split hero; 1100px desktop navigation; 1280px full editorial composition. Layout follows content fit, not device brand. Test 320, 360, 390, 430, 768, 1024, 1280, 1440 and 1920px. Container children use `min-width:0`; buttons can wrap; no fixed-width caption overflow. At 200%/400% zoom navigation collapses and text reflows.

## Controls, links and panels

Buttons are semantic links for navigation. Primary: ember/white; secondary: white or paper with ink text and strong border; text action: underline or arrow plus a meaningful label. 44–48px height, 16–24px inline padding, radius 8px, no forced `white-space:nowrap` at narrow widths. Avoid fake disabled links.

Links in prose are underlined by default; current navigation uses `aria-current=page` plus shape/weight rather than colour alone. Focus: ≥3px ember outline, 3px offset on light backgrounds; white outline on dark backgrounds. Never remove native summary/button focus. Hover effects must not be the only way to discover a link.

Panel variants: plain border for a product capture; quiet paper block for a precise control detail; open rule-separated list for trust/FAQ; large editorial figure without a box. Radius 12px for product frames, 8px for small images/controls, 0–4px for editorial photography. Shadow only for a single overlapping hero capture: e.g. `0 12px 32px rgb(28 25 23 / 10%)`; no multiple floating-card shadows.

## Photography, iconography and motion

Hero photograph 4:5 desktop and independently approved 4:3 mobile crop; supporting editorial 3:2 or 4:3; product captures keep their native aspect. Define intrinsic width/height plus responsive `sizes/srcset`. Do not crop away permission labels that explain behaviour. All captures use sample data with no active QR/grant, email or biometric crop. Decorative abstract connecting lines are original SVG and aria-hidden.

Icons: original simple strokes, 20–24px viewbox and ~1.5px stroke; use only beside meaningful labels. Existing logo is placeholder, not a newly approved identity. No third-party icon pack is required.

Motion duration 120ms controls / 160ms imagery; easing `cubic-bezier(.2,.6,.2,1)`. Tiny optional hover scale only for `(hover:hover) and (pointer:fine)`; no essential reveal. Reduced-motion removes transforms, transitions and smooth scrolling. No continuously moving lines/dots, parallax, WebGL or pointer-following effects.

## Reusable Astro contracts

| Component | Props/content | Constraints |
|---|---|---|
| Base layout | Title, description, canonical path, indexing decision, OG image | Head metadata and landmarks once; build-time configuration only |
| Header/Footer | Route list and conditional contact; existing helper for portal CTAs | No user/session detection; nav changes do not touch portal |
| Hero | Eyebrow/H1/body/actions; optional figure | Exactly one H1; mobile order from DOM |
| SectionHeading | Level, heading, optional intro | Correct level by page context, no headings chosen for appearance only |
| EditorialSection | Text/figure plus layout variant | Reading order remains meaningful without CSS |
| PhotographyFigure | Image metadata, alt, caption, source-register ID | Local authorised assets, width/height, responsive variants |
| ProductScreenshot | Capture, alt, caption, current/simulation label | Existing controls only; no fabricated interactive behaviour |
| Workflow | Ordered stages and optional figures | No hidden/JS-only stage |
| FeatureComposition | One main story + 2 supporting details | Not a universal template for every page |
| TrustSummary/FAQ | Factual claim list / question-answer entries | Central data can be reused, full text not repeated on every page |
| CTA | Primary link, optional secondary | Portal helper and real contact switch only |
| Breadcrumbs | Ordered route items | Visible text; current page distinguished |

This is a website design system. Existing comments about synchronising portal design tokens do not authorise editing portal styles. Record any visual divergence in the future implementation report and leave a separate portal alignment decision to its own scope.
