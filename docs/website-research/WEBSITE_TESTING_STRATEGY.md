# Testing strategy and discovery baseline

> Implementation update, 14 December 2026: Gate 1 is approved and the local P0 site is implemented. This document preserves the accepted discovery proposal. See the [implementation report](WEBSITE_IMPLEMENTATION_REPORT.md) and [final QA report](WEBSITE_PERFORMANCE_AND_QA_REPORT.md) for delivered behaviour, measurements and remaining limits. Gate 2 is pending.

14 December 2026 · Baseline only; no redesign implemented

## Actual checks performed

| Check | Result / scope |
|---|---|
| Initial working tree | Clean at `844b913`; no applicable AGENTS.md discovered |
| Website `pnpm build` | Passed: Astro check 18 files, 0 errors, 0 warnings, 0 hints; six static pages |
| Start local site | Existing dev server on localhost:4321 preserved; separate built-site preview on 127.0.0.1:4322 used for audit and stopped after evidence capture |
| Static output inspection | Six HTML pages each have one H1; zero `.js` files, zero script elements, no runtime API references or broken local file links in inspected output |
| Network requests | Lighthouse reports for home/workflow/privacy show only local HTML, shared CSS and favicon; no script/API/third-party resource requests |
| HTTP checks | Five public pages, robots and both sitemap files return 200; missing route returns 404 with custom error content; direct `/404.html` artifact returns 200 as a file, which is distinct from a missing URL |
| Cookies | No Set-Cookie header in tested marketing responses; no script/cookie mechanism in inspected sources |
| Canonicals/sitemap | Localhost:4321 canonicals match configured default; five canonical routes in sitemap, 404 excluded; no portal routes |
| Portal source boundary | Auth layout “Back to website” uses configured SITE_URL; portal remains noindex; website product links use portalUrl |
| Portal tests | Initial default-worker run reported 3 async query/screen-load failures. Serial rerun passed **91/91** with no source changes. This supports UI-layer checks, not live backend/recognition validation |
| Backend tests | Existing relevant test definitions inspected; not rerun. Database fixture drops/recreates `afm_test`, so a website discovery task did not invoke it merely to establish claims |
| Proposed palette math | Normal text pairs 4.89:1–16.50:1; white/ember 5.18:1; essential control-line/paper 4.04:1. Actual photographs/final states still require checking |

Evidence: [baseline summary](evidence/baseline-summary.json), [HTTP responses](evidence/http-baseline.json), [portal test JSON](evidence/portal-tests.json), [palette ratios](evidence/proposed-palette-contrast.json). Source/image extraction and local-link scan can be repeated with `node docs/website-research/evidence/summarize-baseline.mjs` from the repository root. The script reads existing reports/build files; it does not operate the portal/backend or generate a prototype.

## Laboratory performance baseline

Lighthouse **13.8.0**, installed through temporary `pnpm dlx` tooling, not website dependencies. Node v22.23.4, pnpm 10.11.0, Windows, Headless Chrome 158 as reported by the runner. Tested built static preview, not Astro dev output. Default simulated throttling; mobile 412×823 at DPR 1.75, desktop 1350×940 at DPR 1, tablet desktop preset overridden to 768×1024/DPR 1. Reports contain exact configuration/timestamps.

| Page / run | Performance | Accessibility | Best practices | SEO | LCP | CLS | TBT |
|---|---:|---:|---:|---:|---:|---:|---:|
| Home desktop | 69 | 100 | 100 | 100 | 0.38s | 0 | 1,293ms |
| Home mobile | 67 | 100 | 100 | 100 | 1.39s | 0 | 4,598ms |
| Home mobile repeat | 65 | 100 | 100 | 100 | 1.43s | 0 | 2,059ms |
| Home tablet | 70 | 100 | 100 | 100 | 0.36s | 0 | 1,102ms |
| How it works mobile | 94 | 100 | 100 | 100 | 0.76s | 0 | 277ms |
| Privacy mobile | 100 | 100 | 100 | 100 | 1.01s | 0 | 53ms |

Do not present these scores as target achievement. Home performance is below the brief's targets. The mobile runs warn that the device CPU is slower than Lighthouse expects; benchmark index varied from 135 to 666 across runs. Some initial audits overlapped local test/audit activity; the mobile repeat ran after the portal tests and first audits finished and still showed high blocking time. Host contention/calibration may affect the numbers, but the cause has **not** been proven and no score is discarded. The page has no site JavaScript; do not attribute TBT to a fabricated JavaScript bundle. Future investigation should inspect traces/paint/style/font work and repeat in a stable, documented environment before optimising based on these results.

Home network total transfer reported 9,825 bytes. HTML is 12,994 bytes uncompressed and shared CSS 25,181 bytes uncompressed; transfer and file size are different measurements. Current home has no photographic payload, so new imagery introduces an explicit performance budget. No INP or real-user field measurement was available; TBT/FID estimates are not INP.

The local baseline's SEO 100 does not mean the site is ready to index or that it ranks. Current default is indexable HTML/Allow robots and localhost canonicals. Future default-noindex staging builds may correctly score lower for SEO. Separately inspect an indexable production-equivalent build using a reserved origin without publishing it.

Open reports: [home desktop](evidence/baseline-home-desktop.report.html), [home mobile](evidence/baseline-home-mobile.report.html), [mobile repeat](evidence/baseline-home-mobile-repeat.report.html), [tablet](evidence/baseline-home-tablet.report.html), [workflow](evidence/baseline-how-mobile.report.html), [privacy](evidence/baseline-privacy-mobile.report.html).

Representative command from `website/`:

```powershell
pnpm dlx lighthouse http://127.0.0.1:4322/ --output=json --output=html --output-path=../docs/website-research/evidence/baseline-home-mobile --chrome-flags=--headless --quiet --no-enable-error-reporting
```

Desktop used `--preset=desktop`; tablet additionally used `--screenEmulation.width=768 --screenEmulation.height=1024 --screenEmulation.deviceScaleFactor=1`. Preserve the report version/config with results; the command resolves a current tool unless explicitly pinned on a later run.

## Visual review and limitations

Direct browser integration returned “browser access host is unavailable.” Native Chrome windows were minimised and could not be restored/captured through the available tools. An attempt through the computer-use skill also failed to activate the window. No normal interactive-browser test was claimed. Lighthouse independently produced full-page screenshots, extracted and inspected as local images:

- [Desktop homepage, 1350px](evidence/baseline-home-desktop.jpg): clear basic alignment and restrained typography; abstract coloured placeholder dominates the hero's visual explanation; no real photographic or portal evidence.
- [Tablet homepage, 768px](evidence/baseline-home-tablet.jpg): navigation fits in this capture, but the large headline wraps to five lines alongside a narrow mock gallery and three narrow workflow cards. Prefer a single-column hero/roomier flow at this range; no navigation overflow is inferred from source alone.
- [Mobile homepage, 412px](evidence/baseline-home-mobile.jpg): legible one-column text and visible hero actions; tall abstract gallery delays the workflow; six trust paragraphs lengthen the page. No visible content overlap in this captured state; this is not an all-width overflow measurement.
- [Mobile workflow](evidence/baseline-how-mobile.jpg): readable but dominated by two successive long step lists; no actual UI/photos to explain operations visually.
- [Mobile privacy](evidence/baseline-privacy-mobile.jpg): screenshot retained; source reveals repeated six-item trust grid before the detailed lifecycle. Use anchored sections/table and more precise consent boundaries.

The screenshots are current **before** evidence, not design-concept renders or after screenshots. No interactive dropdown/menu/FAQ, keyboard, real-camera, screen-reader, actual phone or all-nine-width test is marked passed. Existing historical mobile-menu screenshot was inspected as context only. No authenticated portal screenshots were available among the inspected assets; current product features were audited through source/test evidence. Sanitised genuine captures are an implementation asset task, not invented screenshots.

Separate external reference captures were attempted for design research, not baseline scoring: Pic-Time supplied a partially painted desktop image, while Samaro produced NO_FCP. The error report is retained and the sampler stopped after reporting the error. Neither outcome establishes competitor mobile behaviour, accessibility conformance or production reliability. See the competitor report and evidence manifest.

## QA after approved implementation

| Test group | Required execution and acceptance evidence |
|---|---|
| Responsive/visual | Every major page at 320, 360, 390, 430, 768, 1024, 1280, 1440, 1920px. Capture full page + hero/nav/detail sections; document no horizontal overflow, cropped faces/controls, wrapping, alignment and action visibility. Verify short/long FAQ/contact cases |
| Functional | Follow every header/footer/breadcrumb/content link; open/close native menus/FAQ with pointer/keyboard; test portal helper/environment variants without altering product code; configured/empty contact; sitemap/robots/canonical; missing route's real 404 |
| Integration/outage | Website works with no access to portal/backend/storage. Product links remain plain links; no health checks/API fallback. Read-only verification of portal return-to-website link and noindex remains separate from modifying portal |
| No-JS/offline boundaries | Disable JS and verify all essential content/navigation/disclosures. Do not claim offline photo discovery: static marketing can be independent while portal still requires its own services |
| Keyboard/focus | Skip link, logical Tab order, Enter/Space summary operation, visible unobscured focus, no traps, dropdown links reachable, focus unaffected by overlays |
| Assistive technology | Screen-reader landmarks/headings/link names/details state and reading order; 200%/400% zoom, larger text, forced colours where available |
| Accessibility | Automated axe/Lighthouse plus manual checks. Final normal text ≥4.5:1, large/nontext ≥3:1 as applicable; source alt/caption review; reduced motion. Aim 44px primary touch targets; WCAG 2.2 AA minimum target size has 24px/spacing exceptions, not a universal 44px mandate. [W3C target-size guidance](https://www.w3.org/WAI/WCAG22/Understanding/target-size-minimum.html) |
| Performance | Built preview, home + workflow + trust + new image-rich page, desktop/mobile; three sequential runs each in stable environment, report all and median. Pin tool/browser/settings; local lab only. Targets desktop 95–100, mobile 90–100, other categories 95–100 where applicable; LCP ≤2.5s, CLS ≤0.1; INP ≤200ms only if actually measurable |
| Content/privacy | Every public claim mapped to inventory, no unsupported prices/testimonials/compliance; bystander indexing, withdrawal and download controls explained correctly; no guest data/tokens/active QR in assets |
| Static output | Zero executable client JS/hydration; no emitted JS files, API fetches, tracking pixels, external runtime assets, cookies or sensitive configuration. Inspect generated HTML/CSS/image references, not just source imports |
| Configuration | Build with empty contact and supplied test email; portal origins with trailing slash/path helper behaviour; canonical and sitemap test origins; staging noindex vs explicit production-equivalent build; no public indexing enabled |
| Regression | Existing website build/check; any existing website tests; no website lint/test script exists currently. Portal 91-test baseline only as relevant; do not “fix” backend/portal as part of this assignment. Inspect diff for unintended changes |

Retain failures and corrections alongside screenshots. A build pass or Lighthouse 100 accessibility score alone is insufficient. If tooling remains unavailable, state the exact untested behaviours and perform the available checks; do not substitute a claim of full QA. No after/performance comparison or release-ready declaration is due before Stage 3 implementation and Stage 4 verification.
