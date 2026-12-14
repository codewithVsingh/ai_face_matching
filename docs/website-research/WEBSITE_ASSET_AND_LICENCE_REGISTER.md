# Visual asset and licence register

14 December 2026 · Discovery register with approved local implementation additions below

Gate 1 subsequently authorised synthetic demonstration photographs and genuine current-portal captures with synthetic data for local review. The discovery tables remain a historical record; the adopted assets are registered below. Public release still awaits Gate 2 and launch decisions.

## Existing and research artefacts

| ID | File/source | Provenance / rights status | Usage and limitations |
|---|---|---|---|
| E01 | `website/public/favicon.svg`, `src/components/Logo.astro` | Existing repository placeholder mark; final brand/ownership approval not independently established | Retain as working identity; no new logo created |
| E02 | `website/src/components/HeroVisual.astro` | Existing abstract CSS/SVG-like composition; no customer photo | Current baseline only; not a genuine portal screenshot. Decorative `aria-hidden` does not visibly tell visitors it is illustrative |
| E03 | `.playwright-mcp/site-home.png`, `site-mobile-menu.png` | Existing local screenshots predating this audit | Historical visual context; not current test evidence or approved marketing imagery |
| R01 | `evidence/baseline-*.jpg` | Captured from local static site by Lighthouse, extracted without image editing | Research before-state evidence; no guest photographs/biometric data; not the redesigned site |
| R02 | `evidence/baseline-*.report.json`, `.report.html` | Lighthouse 13.8.0 lab outputs; local URLs | Engineering evidence, not field performance or certification |
| R03 | `evidence/portal-tests.json` | Existing portal Vitest suite run against mocked APIs | Audit evidence; not live-product screenshots or face accuracy validation |
| R04 | Linked competitor/reference sites | Third-party copyright/trademarks remain with their owners | Reference-only links and concise paraphrases; no copied photos/logos/code |
| R05 | Three concept text moodboards/wireframes | Original written specifications in this package | Design review only; no executable prototype or final identity |
| R06 | `evidence/reference-pictime-desktop-full.jpg` and reference Lighthouse reports | Screenshot of a public third-party site for internal comparative research; all depicted photo/brand rights remain third-party | Not adopted as website imagery; do not move to public assets or infer redistribution permission. Samaro's report is an unsuccessful render, not a screenshot of the product |

## Proposed asset slots — not cleared for publication yet

| Slot | Desired asset | Approved sourcing route | Requirements |
|---|---|---|---|
| H01 | Adult celebration/wedding candid | Owner-authorised original or approved synthetic scene | Written rights/model consent where applicable; no assumed client relationship; mobile crop permission |
| H02 | Adult corporate gathering | Same | No real sponsor/client logo implying partnership |
| P01 | Gallery/album product capture | Current local portal with synthetic/sample data | Visible “Sample event” caption, no live link/QR, email, session identifier or private event |
| P02 | Sharing settings capture | Current implementation only | Use dummy values; remove token entirely, not a reversible blur; show real permission controls |
| P03 | Guest search/results scene | Authorised synthetic or specifically consented samples | Never use real biometric test data by default; no public visitor input; static walkthrough label |
| S01 | OG/share artwork | Composite of approved H/P assets or original abstract artwork | 1200×630, local file, alt text, final wording/name approved |

No stock subscription, asset purchase, generation service or font purchase is approved or used. If the owner chooses a stock source, verify each asset's actual licence and identifiable-person/model-release rights; a platform name or “royalty free” label is not sufficient. Avoid editorial-only stock for commercial endorsements. Synthetic scenes must not impersonate actual clients or be presented as customer events.

Record for every adopted asset: stable ID, source URL/file, creator, licence/version, acquisition date, permission receipt/location, model/property release if applicable, allowed uses, required attribution, original and generated file paths, content hash, crop approval, synthetic/current-product label, alt/caption, intended pages, and approving owner/date. Add licence documents/notices as required. Do not store private release documents in a public asset directory.

## Optimisation specification

Generate AVIF/WebP variants using existing supported build tooling; retain appropriate fallbacks. Candidate widths 480/768/1200/1600 only where used; do not generate every size for every small capture. Define intrinsic dimensions and accurate `sizes`. Hero: eager/high priority where beneficial; below fold: lazy. UI captures need enough quality for legible controls and live-text captions. Avoid heavy screenshots of empty desktop chrome.

Strip metadata from public imagery. Source crop/focal-point metadata must be non-sensitive. Hero media transfer target ≤300KB mobile / ≤450KB desktop for the proposed composition; other page media should fit a stated total budget after selection. These are engineering targets, not completed measurements.

Use empty alt for pure decoration and descriptive text for meaningful photos. Do not mention a real customer's name without permission. Do not use a face bounding box or selfie portrait to suggest verified identity. Active guest QR codes are secrets; static diagrams should use an obviously nonfunctional QR placeholder, preferably plain instructions instead.

## Code and font licences

No external component code was copied. [React Bits](https://github.com/DavidHDev/react-bits/blob/main/LICENSE.md) has MIT plus Commons Clause conditions; [Aceternity](https://ui.aceternity.com/licence) has its own end-product/re-distribution terms. [Magic UI](https://github.com/magicuidesign), [Motion Primitives](https://github.com/ibelick/motion-primitives/blob/main/LICENCE.md) and [shadcn/ui](https://raw.githubusercontent.com/shadcn-ui/ui/main/LICENSE.md) have MIT evidence described in the component report; Pro items and third-party dependencies need separate checks. No licence grants are inferred for competitor assets.

System fonts remain local font-stack references, not bundled font files. Tailwind and existing dependency notices remain in the project; no framework/package upgrade is included. If future external source is adapted, pin the artifact/commit and log required notice before commit in `docs/THIRD_PARTY_NOTICES.md`, following existing repository convention.

## Adopted for local implementation — 14 December 2026

Owner authorisation: the supplied **Approval Gate 1 — Approved: Concept C and P0 Website Implementation**, section 5. This permits local synthetic imagery and synthetic-data product captures. It is not a public-release approval. No competitor image, customer photograph, stock purchase, paid generation API or external font was used. People are fictional adults, with no customer endorsement implied. There are no real model/property release documents because these scenes were generated; final owner and legal suitability review remains pending.

| ID | Original retained under `website/assets/source/` | Creator / provenance | Public derivatives and use |
|---|---|---|---|
| H01 | `celebration.png` (1122×1402) | OpenAI built-in `image_gen.imagegen`; fictional adult celebration, generated this session | `public/images/celebration-{240,480,768,1200}.{avif,webp}`; Home main portrait and synthetic sample gallery |
| H02 | `conference.png` (1536×1024) | Same tool; fictional adult professional reception | `conference-{240,480,768,1200}.{avif,webp}`; Home companion/audience, Features, Organisers, synthetic sample gallery |
| H03 | `photographer.png` (1536×1024) | Same tool; fictional adult professional with a camera | `photographer-{240,480,768,1200}.{avif,webp}`; Home audience, Photographers, synthetic sample gallery |
| P01 | `portal-gallery.png` (1085×795) | Existing local portal interface; browser interception supplies three synthetic photos and sample event/album data | `portal-gallery.webp` (1000×733, 42,072 bytes); Home, How it works, Photographers. Visible current-portal/sample-data captions |
| P02 | `portal-sharing.png` (513×680) | Current Create a share link dialog. Only local unsaved radio/checkbox values changed; form never submitted | `portal-sharing.webp` (513×680, 17,660 bytes); Home sharing-control detail. The composition intentionally crops the lower dialog; no invented controls |
| P03 | `portal-guest.png` (390×620) | Current guest gallery with mocked read-only session and synthetic assets; matching disabled | `portal-guest.webp` (390×620, 30,356 bytes); Home phone composition and How it works. Gallery browsing, not fabricated match results |
| S01 | Derived from H01, no separate source photograph | Original crop prepared with existing Sharp | `social-share.jpg` (1200×630, 90,295 bytes); Open Graph/Twitter image, labelled synthetic in metadata |
| G01 | `src/components/Icon.astro`, decorative curves and CSS compositions | Original implementation authored for this website; existing Logo retained | Native icons, stage connectors and layered compositions; no external component code adopted |

The tool output filenames for H01–H03 were respectively `exec-d848c162-e1e7-4f2d-8163-ba9c1359146f.png`, `exec-c2497a6d-3daa-4c2e-8d0d-478f46d235fe.png`, and `exec-68157e3f-79a7-4ef7-bc61-77d88301b879.png`, under the local generated-images session directory. Stable originals are retained in the repository paths above. Tool availability in the session was used; no paid external service was procured and no generated-image exclusivity or third-party rights warranty is asserted.

### Generation briefs and crops

These are the generation briefs recorded for reproducibility, rather than a verbatim tool transcript:

- **H01:** Portrait 4:5 editorial documentary photograph of fictional Indian friends in their late twenties/thirties laughing at an outdoor celebration; an ivory dress and charcoal jacket, warm natural 35mm light, olive and terracotta tones, candid joyful expression. Adults only; no text, logos, identifiable real people or minors. Used with a central portrait crop, not an asserted customer event.
- **H02:** Landscape 3:2 editorial photograph of fictional diverse adult professionals talking at a conference reception; warm architectural light, navy and neutral clothes, candid conversation. No text, logos, real clients or minors. Central landscape crop; Home companion deliberately uses a tighter portrait crop.
- **H03:** Landscape 3:2 editorial photograph of a fictional medium-brown adult woman photographer in black linen holding a camera at a warm reception. Refined documentary light, no visible camera brand, text or logos. Central landscape crop, adult professional context.

Generation needed no uploaded customer/reference images. `prepare-images.mjs` produces central cover crops at 240/480/768/1200px using existing Astro/Sharp tooling. Photo AVIF quality 48, WebP 79; product WebP 84. H01 uses 4:5, H02/H03 3:2. Originals are outside `public/`; only optimised derivatives ship. Public photo and product files contain no EXIF, XMP, IPTC or ICC blocks, verified in the audit. Every displayed image has intrinsic dimensions; photographs have responsive `srcset`/`sizes`, priority only where used above the fold, and below-fold images load lazily.

### Hashes, labels and approvals

[Asset audit](evidence/implementation/asset-audit.json) contains every original and derivative path, byte size, dimensions, SHA-256 and metadata result (34 files). [Image manifest](../../website/assets/image-manifest.json) records all photograph variants. Source SHA-256:

| ID | SHA-256 |
|---|---|
| H01 | `a16bd312564b55f30573ea555175951d8190a094d1dd5bb1257b0ce8d30b9b00` |
| H02 | `31342c89a151858150de3503ba28a3494d6dd9ac85e2a199d9d532e4fcd65ce9` |
| H03 | `e915a62331b84f84ed902a91bb0e51ad3ee22db57a69d1c001b6b99fceeefb37` |
| P01 | `e9924999c42de6250229b2d4e7e95be8aca5da7cfc0fd53734ff8c3066b75bb3` |
| P02 | `a4d044496f0cc066efc5ad96640c8526e6e374ed31bf2a215b4046f6d6286d6c` |
| P03 | `455aac4ed40e7e03645dcf9ec3190183410d0d45f05da6de6c347a4d737930fe` |

Photograph alt text explicitly describes a synthetic demonstration; visible captions and the footer disclose synthetic photography. Portal captions identify the current interface and sample data. P03 does not show selfie input, face boxes or purported matches. P02 contains neither an active link nor a QR code. [Capture request evidence](evidence/implementation/portal-capture-requests.json) records GET-only mocked API requests; non-GET API traffic was aborted. No real tokens, biometrics, guest events or customer records were used. The mocked browser context was discarded after capture.

No attribution obligation was introduced by adopted third-party code or stock. Do not infer publication clearance from this local register: final brand, synthetic-photography suitability, product screenshot currency and public-use approval remain Gate 2/launch review items. A later replacement with real photography needs specific rights and releases.
