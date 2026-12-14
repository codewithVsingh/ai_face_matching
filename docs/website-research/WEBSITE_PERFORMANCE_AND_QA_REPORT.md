# Website performance and QA report

14 December 2026 · Concept C P0 implementation · Local Chrome lab evidence

The website is a static Astro build with nine pages and zero executable client JavaScript. This report records actual checks, initial failures, corrections and untested areas. Automated results are not WCAG certification, recognition validation or public-host performance evidence.

## Environment and method

Windows local workspace; Node and the repository's existing pnpm/Astro dependencies; Google Chrome **158.0.8127.108** in fresh headless profiles; Playwright from an existing local tool cache; axe-core **4.12.0**; Lighthouse **13.8.0**. The integrated browser connector was unavailable during discovery, so the explicitly authorised existing local-browser automation fallback was used. User browser profiles and user-owned portal/development services were not changed or stopped.

Normal static preview: `http://127.0.0.1:4322/` remains running for review. A separate loopback-only temporary server at port 4323 was used for the local indexable QA build and stopped after measurement. No public host or TLS/network/CDN deployment was tested. Physical phones, Safari, Firefox, native screen readers and actual browser-UI zoom were not exercised.

Build and browser evidence timestamps are UTC; the work date is 14 December 2026 in Asia/Calcutta. No source/dependency upgrade was performed. QA-only tools are outside the site's dependency graph and public assets.

## Baseline investigation

The complete discovery outputs remain in [baseline summary](evidence/baseline-summary.json) and the adjacent reports. Home discovery results were desktop **69**, mobile **67**, repeat mobile **65**, tablet **70**; How it works mobile **94**, Privacy mobile **100**. These are separate recorded lab runs, not a fabricated three-run median. Home TBT was unusually high despite no scripts or photographic media.

Before replacing source, an additional unchanged-home [Lighthouse trace](evidence/implementation/before-lighthouse-traced.report.json), [raw trace](evidence/implementation/before-lighthouse-traced-0.trace.json), [browser trace](evidence/implementation/before-home-trace.json) and [CDP metrics](evidence/implementation/before-home-browser-metrics.json) were retained:

- The extra unchanged mobile Lighthouse run scored **83**, LCP **772ms**, TBT **702ms**, CLS **0**, with a slow-CPU warning. This improvement before source changes demonstrates why a single score cannot establish a redesign effect.
- Its main-thread breakdown attributed **1,418.7ms to style/layout**, 429.7ms to other work, 117.9ms rendering, 53.6ms parsing, and 34.8ms combined instrumented script evaluation/compilation. There was still no website script resource. Lighthouse instrumentation must not be called a client bundle.
- The raw trace includes a **333.3ms Layout** event and a **437.1ms GPU task**. GPU time and renderer layout are different threads; their nested durations are not added as an alleged script task.
- The separate unthrottled browser capture measured first-load layout **215.1ms**, then **2.5ms** and **1.3ms** on repeat navigations; website ScriptDuration remained **0**. This establishes a substantial cold/warm rendering difference on this host.

The unmodified `844b913` website was then rebuilt in an isolated ignored QA folder. Twelve fresh-browser measurements interleaved three rounds of original, Arial-only, emoji-removed and combined variations at actual 4× CDP CPU slowdown. [All rows and medians](evidence/implementation/baseline-ablation.json) remain available. Median layout was original **1,514.8ms**, Arial-only **1,060.6ms**, emoji-removed **987.9ms**, combined **1,351.6ms**. Individual results varied substantially and the combined change was not consistently better.

**Established:** the principal old-home bottleneck is cold renderer layout/style work, with GPU/startup and host variability also visible; it is not an application JavaScript payload. **Not established:** a unique font, emoji, CSS property, OS cache or background-process root cause. Font/content changes can affect the cost, but the experiment does not prove one causal fix. No OS font-cache reset or user-service shutdown was attempted. The redesign uses a simpler explicit Georgia/Segoe UI stack and original static compositions; improved final scores should not be attributed exclusively to either change.

The temporary baseline server was stopped. Automatic approval review rejected deletion of its ignored `.qa-baseline/` copy with only “blocked by policy” supplied; the scratch copy remains local and is not a deliverable or dependency. No alternative deletion method was attempted.

## Final performance measurements

<!-- PERFORMANCE_RESULTS_START -->
**All requested median lab targets were met.** All 24 final runs completed; three runs per cell. Performance ranges retain the variation rather than showing only the best score.

| Page | Profile | Performance median (range) | Accessibility / Best practices / SEO medians | LCP median | TBT median | CLS median |
|---|---|---:|---|---:|---:|---:|
| Home | desktop | 100 (100–100) | 100 / 100 / 100 | 0.42s | 0.0ms | 0.000 |
| Home | mobile | 100 (98–100) | 100 / 100 / 100 | 1.73s | 38.0ms | 0.000 |
| How it works | desktop | 100 (100–100) | 100 / 100 / 100 | 0.34s | 0.0ms | 0.000 |
| How it works | mobile | 100 (100–100) | 100 / 100 / 100 | 1.06s | 0.0ms | 0.000 |
| Privacy | desktop | 100 (100–100) | 100 / 100 / 100 | 0.25s | 0.0ms | 0.000 |
| Privacy | mobile | 100 (100–100) | 100 / 100 / 100 | 0.91s | 3.1ms | 0.000 |
| Features | desktop | 100 (100–100) | 100 / 100 / 100 | 0.29s | 0.0ms | 0.000 |
| Features | mobile | 100 (100–100) | 100 / 100 / 100 | 1.13s | 71.1ms | 0.000 |

1 of 24 runs emitted a slow-CPU or other warning; the exact warnings are retained in individual reports and the analysis JSON. Simulated mobile uses 412×823 at DPR 1.75 with default 4× CPU/network simulation; desktop uses the Lighthouse desktop preset (1350×940, DPR 1). These are consistent presets within each group, not the responsive screenshot dimensions.
<!-- PERFORMANCE_RESULTS_END -->

Protocol: Home, How it works, Privacy and the new image-rich Features page; desktop preset and default simulated mobile; three sequential fresh-browser Lighthouse runs per page/profile, 24 total; no concurrent site builds, browser QA or test suites. Every completed report and warning is retained under [performance evidence](evidence/implementation/performance/), with individual [runs](evidence/implementation/performance/runs.json) and [medians](evidence/implementation/performance/medians.json). Each homepage profile's first run also retains trace/devtools assets. The local indexable build allows a meaningful SEO audit; staging exclusion is verified independently.

The initial six homepage runs before the final decorative-watermark spacing change are preserved separately under [pre-final evidence](evidence/implementation/performance-pre-final-detail/). They are not mixed into final medians. That run sequence was deliberately interrupted before completing How it works, so it is not a complete final dataset. No poor completed score was silently discarded.

Targets: desktop performance ≥95, mobile ≥90, accessibility/best practices/indexable SEO ≥95, LCP ≤2.5s, CLS ≤0.1. Scores are laboratory results from this machine, not uptime, field Web Vitals or a recognition-speed guarantee. Compression, caching and server headers on a future host require separate validation.

No field INP was measured. TBT is a lab diagnostic and must not be substituted for INP. The [trace analysis](evidence/implementation/performance/analysis.json) retains first-home-run main-thread categories, largest image-decode/layout events and image requests for both profiles; event durations can nest or belong to different threads and must not be summed as exclusive CPU time.

The first final homepage traces still show layout as the main category: 286.7ms desktop and 922.4ms mobile in Lighthouse's breakdown. The largest raw layout events are 227.1ms/178.5ms respectively; the largest decode tasks are 26.5ms/24.1ms on image-decode threads. Imagery therefore adds measurable decode work, but it is not the dominant recorded task. These first-run trace observations are diagnostics, not additional medians or evidence that the underlying cold-rendering issue has been completely eliminated.

## Responsive and visual QA

[Final browser evidence](evidence/implementation/final-visual-qa.json): all nine pages at **320, 360, 390, 430, 768, 1024, 1280, 1440 and 1920px**, **81 combinations**. The browser context had JavaScript disabled. Checks include one H1, zero script elements, loaded images, document overflow, metadata and request/cookie collection. Final results contain no page-check, missing-image, external-request or interaction errors.

Actual full-page screenshots are retained at **390, 768 and 1440px** for every page, plus hero and mobile-menu states. All three [review boards](WEBSITE_VISUAL_REVIEW.html) were visually inspected. Before captures of all six original pages at those same widths come from the unchanged HEAD rebuild; new Features and audience pages are explicitly labelled new. Earlier discovery captures and the initial implementation pass remain, rather than being replaced by a claim that the first pass was perfect.

Keyboard/functional results: native mobile Menu opens and navigates; desktop Product/For disclosures open, remain mutually exclusive and navigate; FAQ opens with Enter and closes with Space; first Tab exposes the skip link and Enter focuses `main`. The initial and final checks both ran without site JavaScript. Native disclosures retain browser-specific behaviour; Escape-to-dismiss/outside-click behaviour was not added or promised.

[Content-length cases](evidence/implementation/content-cases-qa.json) add 18 checks across all nine widths: every real FAQ answer expanded simultaneously, and a long contact-address label. Both have no horizontal overflow. The contact stress case substitutes only the address value in genuine configured-build HTML through a read-only browser fixture; actual environment-switch behaviour is verified by the separate build/configuration tests. [Expanded FAQ mobile](evidence/implementation/faq-all-open-390.png), [desktop](evidence/implementation/faq-all-open-1440.png) and [long contact label at 320px](evidence/implementation/contact-long-label-320.png) captures are retained.

## Accessibility results and limits

[Initial scan](evidence/implementation/accessibility-initial-qa.json) found three distinct issues, repeated at two widths: low-contrast decorative watermark text, low-contrast large 404 number, and a heading-level jump in the workflow section. The text colours were corrected and the missing H2 added. Manual review then found potential watermark decoration/copy overlap; the decorative lettering now has its own lower space.

[Final axe evidence](evidence/implementation/accessibility-qa.json) covers 18 closed-page scans at 390/1440px plus mobile Menu/FAQ open state, with zero automated violations. Tags include WCAG 2 A/AA, 2.1 A/AA, 2.2 AA and best practice. Axe's incomplete colour-contrast checks are retained and accompanied by computed foreground/background values; they are not silently converted into automated passes. The visible text/surface combinations and decorative overlap were reviewed separately.

The 18 retained incomplete-node colour checks have computed ratios of at least **5.49:1** on their solid ancestor surfaces. The mobile decoration bounding-box check finds no overlap with the watermark panel's eyebrow, heading or paragraph. These checks address the observed cases; they do not claim to resolve every possible browser/assistive-technology issue.

Reduced-motion emulation reports smooth scroll disabled and button transition `0s`. Forced-colours emulation reports a visible `3px solid` focus outline. CSS viewport reflow equivalents at 640px and 320px (200%/400% of a 1280px baseline) have no horizontal overflow.

The initial experiment using `body { zoom: 2/4 }` reported overflow; that method does not resize the CSS viewport or media-query breakpoints like native browser zoom. Its failures remain in the initial JSON. It was replaced by an explicitly labelled reflow-equivalent check, **not** reported as a successful native-UI zoom test. Native screen-reader announcements, browser zoom controls, physical touch, actual high-contrast settings and non-Chrome browser rendering remain manual follow-up work. Small screenshot text is supplementary imagery; current functionality is described as live adjacent text.

## SEO, configuration and static independence

[Configuration QA](evidence/implementation/config-qa.json) exercises 18 pages across the ordinary staging build and a locally opted-in indexable build:

| Check | Verified result |
|---|---|
| Default indexing | All nine HTML pages `noindex, nofollow`; no sitemap emitted or advertised |
| Local indexable variant | Eight normal pages have unique titles/descriptions and canonical URLs under reserved `https://eventlens.example/`; sitemap contains exactly those eight routes |
| 404 in both modes | Always noindex, no canonical, excluded from sitemap; unknown request status 404 |
| Robots | `Allow: /` in both, so robots can read meta noindex; sitemap URL advertised only in the opted-in build |
| Social metadata | Local image, real 1200×630 dimensions, descriptive alt, OG title/description/URL, Twitter large card |
| Internal links | Every internal page route and local/cross-page fragment resolves; no empty/P1 navigation |
| Contact empty | No mailto or fake form; useful fallback guidance |
| Contact configured | `mailto:hello@example.invalid` appears only in local configured QA output |
| Portal helper | Default localhost origin and configured `https://portal.example/product///` both produce the expected `/login` and `/register` paths without doubled slashes |
| Outage independence | All non-website origins blocked in the browser; all pages still load. No backend/portal service was stopped |
| Cookies / network | No Set-Cookie, no stored cookies, no external asset/API requests during navigation |

The local QA domains use reserved `.example`/`.invalid` values, not real public endpoints. All normal source CTAs go through the preserved `portalUrl()` helper. The portal's website-return configuration remains unchanged. No account-registration or sign-in mutation was exercised just to test a marketing link; the portal's existing route tests provide relevant UI regression evidence.

[Static output audit](evidence/implementation/static-output-qa.json) records actual HTML/CSS/image byte sizes, hashes and zero emitted JavaScript. Asset metadata removal and image hashes are in the [asset audit](evidence/implementation/asset-audit.json). Product capture fixtures are read-only; [capture requests](evidence/implementation/portal-capture-requests.json) contain no mutations, real guest tokens or active QR codes. No biometric engine or accuracy test was run.

The conservative hero composition bound, even using both photographs at their largest 1200px variant plus the full guest capture, is **142,340 bytes AVIF** or **236,174 bytes WebP**. Both are below the approximately 300KB mobile / 450KB desktop target; responsive selection normally transfers less. This includes the companion photograph and product preview, not just the main portrait. Source PNGs and the social image are not part of the hero transfer.

## Regression and failure record

`pnpm build` passes Astro checks with zero errors/warnings/hints and builds nine static pages. The extra old-source files in the ignored baseline experiment can affect the local diagnostic file count; they are outside delivered source.

Latest portal check: `pnpm exec vitest run --maxWorkers=1 --reporter=json --outputFile=../docs/website-research/evidence/implementation/portal-regression.json` — **91 passed, 0 failed**. [Raw output](evidence/implementation/portal-regression.json). Portal and backend code were not modified.

The discovery-stage default parallel run had **three failures**, preserved in the discovery testing report and this [explicit observation ledger](evidence/implementation/portal-initial-failure-record.json): sharing's “starts with downloads off and safest audience”, routing's signed-out root redirect, and phase5 download-quality flow. The original initial-failure console/JSON export is not retained in the research folder; the ledger is a recorded scenario summary, not fabricated raw output. [Discovery test JSON](evidence/portal-tests.json) is the subsequent **serial pass**. Timeouts/loading-state observations are consistent with timing sensitivity, but the underlying causes have not been fixed or proven. The discovery serial rerun and this new 91/91 serial pass do **not** establish that the parallel failures are resolved. No backend test suite was rerun; this assignment did not change backend behaviour.

Other unsuccessful engineering attempts were confined to QA: an initial product-fixture matcher also caught `/src/api` modules, an initially ambiguous checkbox locator and a Sharp resize call failed before captures were corrected. Those were harness errors, not newly observed portal defects. The final captured states and GET-only request record are the evidence used for the website.

## Reproduction and remaining checks

Use existing tooling locations via `QA_PLAYWRIGHT_MODULE`, `QA_AXE_PATH` and `QA_LIGHTHOUSE_CLI`; scripts fail explicitly if a required tool is unavailable. Current local cache paths are recorded in the [evidence README](evidence/implementation/README.md). Do not add these QA tools as runtime dependencies.

1. `pnpm build` with indexing false/default; run static preview on loopback port 4322.
2. Build an isolated output with `SITE_INDEXING_ENABLED=true`, the reserved website/portal/mail values documented above, and `astro build --outDir ../docs/website-research/evidence/implementation/indexable-build`; serve it only on loopback 4323 with `scripts/qa-server.mjs`.
3. Run `visual-qa.mjs final`, `accessibility-qa.mjs`, `config-qa.mjs`, `asset-audit.mjs` and `static-output-qa.mjs`. These are test harnesses, not client code.
4. Once other CPU-heavy work has finished, run `performance-qa.mjs` for all 24 sequential measurements. Keep every report and compare medians.

Before public release, complete assistive-technology and real-device/browser review, approve imagery/brand/contact/policy decisions, resolve product readiness separately, and validate actual host compression/cache/404/headers and field performance after a separately approved deployment. The local build and screenshots are ready for owner design review, not a claim of production certification.
