# Website: the EventLens V4 design

Status 2026-12-14: the marketing website (`website/`) now uses the EventLens V4 design, and the portal
(`portal/`) was re-themed to match. Local only (branch `website/eventlens-v4`), not pushed.

The V4 design came as a folder of 17 static HTML pages (`EventLens_V4/`, outside this repo). It was an
independent design prototype, so it was ported rather than dropped in.

## What was imported

| V4 | Now |
|---|---|
| 15 of the 17 HTML pages | Astro pages in `website/src/pages/` (same URLs as before: `/features/`, `/demo/`, ...) |
| the repeated header/footer | `src/components/SiteHeader.astro`, `SiteFooter.astro`, wrapped by `src/layouts/Site.astro` |
| `assets/css/site.css` | `src/styles/eventlens.css` (V4 unchanged, plus a clearly marked "fixes" block at the end) |
| `assets/js/site.js` | `src/scripts/site.js` (demos, menus, tabs; bundled by Astro, no network calls) |
| `assets/media/*.webp` | `public/media/*.webp`, **rebuilt from our originals** (see Media) |
| `config.js` (runtime config) | build-time config: `PUBLIC_PORTAL_URL`, `PUBLIC_CONTACT_EMAIL`, `PUBLIC_SITE_URL`, `SITE_INDEXING_ENABLED` |

Kept from the existing site: the noindex-by-default switch, canonical links, sitemap and `robots.txt`,
and the rule that every Log in / Get started button goes through `portalUrl()`.

## What was deliberately not imported

- **`design-lab.html`**: V4's own review says its keyword-search and multi-person concepts are not
  product features and must not be published as marketing. The one link into it (on Photo discovery)
  now goes to the demo, and the wording says multi-person search is not part of the product.
- **`portal.html`** (a prototype "handoff" page that showed "not configured"): Log in / Get started now
  link straight to the portal's `/login` and `/register`.

## Wording changes (copy rule: say only what the code does)

V4's copy already followed the project rules (no accuracy numbers, no compliance claims, no prices,
limits stated). Only prototype language was changed: "V4 design prototype", "design simulation",
"standalone V4 package", "Design lab", "Portal preview", and two checklist bullets that read like
internal notes ("No full white labelling claim"). The product claims were spot-checked against the
code (QR on the sharing page, originals never stamped, ZIP, no resumable upload).
Privacy still says it is **not** an approved legal notice (D1, D3 are open).

## Fixes made on top of V4

Found by rendering every page at 320/390/768/1024/1440 px, driving the interactions in a real browser,
and running axe-core (WCAG 2.x A/AA) on all pages:

1. **Mock UI cards clipped their own buttons** (88 distinct cases: Replay upload, Preview settings,
   Try full demo, View selected, Clear, ...) and the small label sat on top of the card. The frames now
   grow with their content.
2. **Blurry photos** (111-514 px wide; the celebration tile had a heart icon baked into its pixels):
   rebuilt from the full-resolution sources with the same crops and framing.
3. The sticky **sub-nav on Features never showed where you were** (the style existed, nothing set it): added.
4. **No current-page indication** in the header/footer: `aria-current` plus a visible style.
5. The **lightbox did not lock page scroll**; fixed.
6. Accessibility: footer headings (`h4` after `h2`) are now `h2`; `h1`->`h3` jumps on Solutions, Privacy
   and Contact fixed with `aria-level`; one low-contrast caption fixed. axe now reports nothing.
7. **Tap targets**: the hero step buttons were 9 px tall; hit areas enlarged without changing the look.
8. Contact: the main card no longer stretches into a large empty box while no email is set.
9. The 404 page is `noindex` (and absent from the sitemap) even when indexing is switched on.

Portal (`portal/`): the palette is semantic tokens, so only the values changed (`ember-*` renamed
`brand-*`, now the V4 blue), plus Inter/system sans for headings, the V4 logo and favicon. No layout
changes, except one fix: **the photographer header overflowed on phones** (page scrolled sideways,
"Sign out" cut off at 320-390 px); on phones it now shows the logo mark only.

## Media

All photos are crops of three synthetic scenes (`website/assets/source/*.png`, see
`docs/website-research/WEBSITE_ASSET_AND_LICENCE_REGISTER.md`). `node scripts/prepare-media.mjs`
(run in `website/`) rebuilds `public/media/` from them; the crop windows were found by matching V4's
small crops against the originals. The mosaics on four pages repeat the same few images; the pages say
so. Page weight rose from ~250 KB to ~450 KB on the home page (sharper photos).

## Checks that were run

Port fidelity (pixel diff of every original page vs the port at 1440 and 390 px: only the intended
wording differences), no horizontal overflow on any page at 320-1440, 34 scripted interaction checks
(menus incl. keyboard/Escape, walkthrough, demo filter/favourites/lightbox, scenes, tabs, FAQ search,
checklist, contact fallback), 1556 link/anchor references, config paths (email, portal URL, indexing).
Portal: 91 tests, lint, build, axe on 16 mocked screens (no violations), overflow at 320/390/768/1024.
Not done: Safari/Firefox, screen readers, real phones, Lighthouse, production headers.

## Open items

- **Font** (done 2026-12-14, at your request): the design names Inter but never loaded it, so it only looked
  right where Inter was installed. `@fontsource-variable/inter` (SIL OFL) is now a dependency of both `website/`
  and `portal/`, imported once in `Site.astro` / `main.tsx` and served from our own origin (no third-party
  request). The font stack is `'Inter Variable', Inter, 'Segoe UI', Arial, sans-serif`. English pages download
  only the ~48 KB Latin file. Re-checked with Inter: no horizontal overflow at 320 to 1440, axe clean on all 15
  website pages and 16 portal screens, 0 clipped controls, portal 91 tests and build pass. Logged in
  `docs/THIRD_PARTY_NOTICES.md`.
- **Look and photos need your acceptance** (D7 in `OPEN_DECISIONS.md`): the blue/logo are provisional,
  and the library is three scenes. Replace with a rights-cleared set before any public launch.
- Tailwind was dropped from the website on 2026-12-14 (plain CSS only): `tailwindcss` and `@tailwindcss/vite` removed from `package.json` and `astro.config.mjs`; the build output is byte-identical. The portal still uses Tailwind.
- The previous (editorial) design is preserved on branch `website/editorial-redesign-snapshot`, along
  with its research notes in `docs/website-research/`.
