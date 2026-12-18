# Phase 23 completion report: production readiness (ready to deploy, not deployed)

Date: 2026-12-18. Last phase of the deferred-work programme before the keys step. One additive migration, `0030_gallery_order_index` (`afm` is now at `0030`; backed up first to `backups/afm_20261218_pre0030.dump`, rehearsed on a scratch database with downgrade and upgrade).
**Nothing was deployed and nothing ran on a real server.** The whole stack was run end to end on one development PC.

## Built

| Area | What | Items |
|---|---|---|
| Images | `deploy/Dockerfile.api` (portal build stage, Python 3.12, face models baked and verified, non-root user, tini), `Dockerfile.web` (portal + Caddy), `Dockerfile.backup`; root `.dockerignore` | |
| Stack | `deploy/docker-compose.prod.yml`: `db`, `clamav`, `migrate`, `api`, `worker`, `monitor`, `backup`, `web`; only `web` publishes ports; health checks; log rotation (20 MB x 5); ClamAV limits raised to 200 MB; `.env.production.example` | |
| Web server | Caddy: automatic HTTPS, security headers (HSTS, CSP incl. `checkout.razorpay.com` and the storage host, nosniff, Referrer-Policy, Permissions-Policy, COOP), `/p/*` to the API (server-rendered portfolio pages), read-only `/desktop-updates/` (three known names), `/internal`, `/docs`, `/openapi.json` not reachable | P21-1, P224-6, P226-5 |
| Own domains | plan feature gate, DNS check, honest states (Not set up / Plan / Waiting for DNS / Live) with the record to create, Caddy on-demand certificate only after the API approves the host, only the portfolio served there | P21-2, P225-2 |
| Proxy | forwarded-for handling for the real client address; sitemap and canonical addresses from `AFM_PUBLIC_URL`; startup refuses development secrets, docs pages and unsafe settings in production | P7-6, P21-9 |
| Backups | nightly `pg_dump` with verification, SHA-256, register copy; 30-day retention (newest 7 always kept); weekly restore drill (also until one has passed); restore into a new database only; optional off-site copy in a second bucket | D8-P7 (partly) |
| Monitoring | `afm ops check` and `afm ops watch` (database, pgvector, migrations, worker heartbeat, stuck messages, disk, backup age, restore drill, off-site copy, ClamAV); one alert on failure and one on recovery to a webhook | |
| CI | `.github/workflows/ci.yml`: backend tests with a pgvector service, portal type-check, lint, tests and build, dependency audits, deploy-file checks and image builds | |
| Speed | migration `0030` partial index for the gallery order (first page 54 ms to 0.05 ms at 10,000 photos); `content-visibility` on masonry tiles | P10-2, P16-7 |
| Load test | `deploy/loadtest/loadtest.py`, results in `docs/runbooks/PHASE_23_LOAD_TEST.md` | P7-8 (partly) |
| Accessibility | fixes found by an automated scan of 22 views: account menu and workspace switcher names contain their visible text, nav-group and storage-bar contrast, filter menu labels, photo list row names | |
| Security hardening | push messages never follow redirects; the API's own content policy no longer doubles up on HTML pages | |
| Docs | `deploy/README.md`, `docs/runbooks/PHASE_23_GO_LIVE_CHECKLIST.md`, `PHASE_23_LOAD_TEST.md`, contract and schema additions, `THIRD_PARTY_NOTICES.md`, backlog | |

## Checks

| Check | Result |
|---|---|
| Full backend regression (one session, `afm_test`, 31 min 50 s) | **1,569 tests: 1,567 passed, 2 failed; both were old tests out of date from Phase 22.7 and were corrected** (`test_phase7_isolation`: four new public token routes were not on the list of guest-reachable routes; `test_event_lifecycle`: Devanagari watermark text is now accepted, so it moved out of the "refused" list and gained its own test). Both files then passed in full (8 and 28) |
| Full portal regression (`--maxWorkers=4`) | **636 tests in 34 files passed** (one old Storage test needed the new filter-button names) |
| Desktop tests | 77 passed |
| `tsc -b`, `vite build` | clean; main script 475 kB |
| `ruff` | clean for Phase 23 files; 3 findings remain in old files (P23-12) |
| `oxlint` | warnings only (as before) |
| New tests | 24 backend (own domain 10, ops check 10, security 4), 3 portal |
| Containerised end-to-end run (project `afm_e2e`, production mode, locally trusted certificates, then removed) | all services healthy; migrations ran; headers present; `/internal`, `/docs`, `/openapi.json` unreachable through Caddy; registration, secure cookies (HttpOnly, SameSite, Secure), upload through Caddy, worker processed to `ready`, portfolio published and served at `/p/<slug>` with canonical and sitemap on the public address; Chromium rendered it under the production policy with no console errors; own domain `live`, certificate issued only after API approval, unknown host got no connection, app/API/`/healthz` not served on it |
| Backup and restore (real, in the backup image and against the dev database) | backup ok; drill ok (versions and row counts equal); a corrupted dump fails the drill on its checksum; restore refuses an existing database; retention pruned old files and kept the newest 7; a failing run is recorded |
| Monitoring | `afm ops check` all ok in the stack; stopping ClamAV made the check `fail` and `ops watch` posted one JSON alert to a local listener |
| Dependency audit | `pnpm audit --prod`: no known vulnerabilities; `pip-audit`: none |
| Licence audit | one LGPL-3.0 package (psycopg, used unmodified; now logged); the rest MIT, BSD, Apache, MPL, ISC, PSF, OFL |
| Accessibility scan (axe-core, WCAG 2.0/2.1 A and AA, Chromium) | 22 views clean after fixes: login, register, public portfolio, guest home, dashboard, events, Drive grid, masonry and list, portfolio editor, billing, team, CRM, settings, storage, brand, activity, and a phone-size layout |
| Website | `website/` hash unchanged (`44236a66...f1819`) |

## Internal security review (what was looked at; not a penetration test)

* Static search for `shell=True`, `eval`/`exec`, `pickle`, unsafe `yaml.load`, `verify=False`, MD5/SHA-1, SQL built from strings: nothing found.
* Every outbound caller reviewed: push has a strict host allowlist and now refuses redirects; logo fetch has SSRF protection; Razorpay and Brevo use fixed addresses.
* Production refuses development secrets, API docs and insecure cookies (tests pin all three); the compose network exposes only Caddy; the internal approval route answers only with the token and is not reachable through Caddy; the on-demand certificate gate means unknown host names cannot make the server request certificates.
* Containers run as an unprivileged user; the backup container receives only the variables it needs.
* Found and fixed during the run: duplicate content-security policies on HTML pages, an own-domain host rewrite that broke the origin check, a missing `PYTHONPATH` that made the command-line tool read a stale copy.

## Verdicts, honestly

| Area | Verdict |
|---|---|
| Images, compose stack, Caddy, headers | **Works** on the dev PC. Not run on a real server |
| HTTPS with real certificates | **Not verified.** Only locally issued certificates were seen; real Let's Encrypt issuance, rate limits and DNS are untested |
| Own domain | **Works in the container run** (with a locally trusted certificate and a fake host entry). Not tested in a browser, with real DNS, a real certificate, or a CDN in front |
| Backups and restore drill | **Works and was run for real**, including failure paths. The off-site copy was only run against a local stand-in, never a real second bucket |
| Monitoring and alerts | **Works** against a local listener. Needs an address from you and an outside uptime monitor |
| CI | **Written, never run** on a CI runner |
| Load | One dev PC, load generator on the same machine: about 80 to 100 requests per second before everything queues; two known slow queries (the counts) are not fixed. **Not a statement about a real server** |
| Masonry | Grid and list are smooth at 10,000 photos; masonry is janky beyond about 2,000 loaded. Mitigated, not fixed |
| Accessibility | Automated scan clean; **no human screen-reader or keyboard-only test** |
| Security | Internal review only; **no independent penetration test** |
| Payments, e-mail, SMS, WhatsApp | Still simulated; verified against real test services only in the keys step |
| Production storage | Not set up (owner: plan, bucket, key, CORS) |

## Needs from you (nothing in code can do these)

Allow installing Inno Setup so the Windows installer can be built (P226-1); back up `C:\Users\Vikas\.eventlens-release\release_ed25519.pem` (only copy); a code-signing certificate; confirm D19e and D19f; Brevo sender domain, WhatsApp number and template approval, India DLT registration; Razorpay KYC; a server, domain, production B2 plan and bucket; lawyer, accountant, independent penetration test; a real phone and printed QR (D6), Lightroom (D13), consented photos for accuracy and culling tuning (D1, D17), branding (D7), D20 (test bucket photos); P19-8 design decision; state the backup period publicly and decide where the deletion register lives (D8-P7).
Follow `docs/runbooks/PHASE_23_GO_LIVE_CHECKLIST.md`.

## Next

The keys step: you put the Brevo and Razorpay test keys in `.env.local` yourself; then each is verified against the real test service, to your own address and number only, and the results are recorded here.
