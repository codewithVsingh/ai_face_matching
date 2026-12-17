# Photographer portfolio (Phase 21)

A studio's own public page at `/p/<address>`, built in the portal under **Portfolio** and fed by the studio's own photos. It is a customer-facing feature for the studio's business, not EventLens's marketing website (which is frozen until Phase 24). Code: `backend/app/portfolio.py` (content rules), `backend/app/api/portfolio.py` (routes), `portal/src/features/portfolio/`, `portal/src/pages/app/Portfolio.tsx`, `portal/src/pages/PortfolioPage.tsx`.

## Rules that never bend

1. **Only photos the studio explicitly chose appear.** Nothing is added automatically; no event, album or gallery is ever published as a whole.
2. **Publishing needs a ticked, versioned statement** ("I have the right to show every photo on this page to the public, and the people who can be recognised in them have agreed where their agreement is needed"; `AUTHORIZATION_VERSION = "2026-12-v1"`). The server refuses a publish without `confirm: true` and the current version (409 if the wording changed). Who, when, which version and how many photos are stored (`portfolio.authorized_*`) and audited. It is asked again at every publish.
3. **A photo is shown only while it is allowed**, decided again on every page and photo request: it belongs to the workspace, is `ready`, not in the trash, not removed, and **not hidden**. Hiding, trashing or deleting a photo takes it off the live page and its address at once. A gallery left empty disappears.
4. **Web-size copies only** (`thumb`, `preview` derivatives, EXIF already stripped). Never an original; `size=original` is a 422.
5. **No face data and no tracking on the page**: no face search, no guest session, no cookies, no analytics, no visit counter, no map embed, no third-party request (fonts are bundled). No event name, event id, guest data or hidden contact detail is in the public payload.
6. **Contact details are opt-in and snapshotted**: e-mail, phone and website appear only if ticked, and are copied at publish, so editing the workspace profile never changes the live page silently. Social links likewise (https only).
7. **Search engines are off until chosen** (`indexable = false`): `X-Robots-Tag: noindex, nofollow` and a robots meta tag, and the page is left out of `sitemap.xml`.
8. **A custom domain is only recorded.** It is shown as "Waiting for DNS" / "Not active yet" and never as working: nothing is served by Host header, no DNS lookup, no certificate. The DNS records to add are not shown because there is no hosting target yet.

## Data (migration `0021`, additive)

`portfolio` (one row per workspace; `org_id` primary key, cascade): `slug` (unique; `^[a-z0-9][a-z0-9-]{1,38}[a-z0-9]$`, reserved words refused, no `--`), `draft` and `published` (JSONB: `published = {"content": ..., "studio": {...snapshot...}}`), `live`, `version`, `indexable` (default false), `enquiry_enabled` (default true), `custom_domain` (unique, lower-case), `authorization_version`, `authorized_at`, `authorized_by`, `authorized_photo_count`, draft and publish stamps. `CHECK (NOT live OR published IS NOT NULL)`. `crm_lead.source` gains `'portfolio'` (downgrade rewrites those rows to `other` first). No photo table: the content holds asset ids.

## Content (`PortfolioContent`, strict; unknown keys are refused)

Look (the Phase 15 themes, fonts, mode, accent); headline (required to publish), tagline, photographer name, biography (3,000), cover photo; up to **12 services** (title, text, price note as plain text, nothing computed), **8 galleries** (60 photos each, **300 in all**), **12 testimonials** (a "permission" tick is required for each), **8 team cards** (text only), contact choices and location text, a maps **link** (https, Google / Apple / OpenStreetMap hosts only), social keys (from the workspace profile), enquiry heading and introduction, SEO title (70), description (160) and share picture.

## Routes

Staff, cookie session, permission **`portfolio.manage`** (owner by default; grantable to admin and photographer; **never** to collaborator or organizer; outsiders get 404): under `/api/workspaces/{org}/portfolio`

| Route | Notes |
|---|---|
| `GET` | state: draft, published content, status (`draft`, `published`, `changes`, `unpublished`), `missing_photos`, authorization wording and last confirmation, custom domain state, profile values |
| `PUT /draft` | saves; refuses (422) a photo that is hidden, trashed, unknown or another workspace's |
| `PATCH /settings` | `slug` (422 rules, 409 taken), `indexable`, `enquiry_enabled`, `custom_domain` (422 not a domain name, 409 taken; `""` clears) |
| `GET /slug-check?slug=` | availability and reason |
| `POST /publish` | `{confirm: true, version}`; needs headline and no missing photo; snapshots content and studio details; `version += 1` |
| `POST /unpublish` | 409 if not live |
| `GET /photo/{asset_id}?size=` | the same web-size copy a visitor would get, for the editor's preview; eligible photos only |

Public, no sign-in, rate-limited (`portfolio.view`, `.file`, `.sitemap`, `.enquiry`, `.enquiry_page`, `.enquiry_address`): `GET /api/portfolio/{slug}`, `GET /api/portfolio/{slug}/photo/{asset_id}?size=thumb|preview`, `GET /api/portfolio/{slug}/logo`, `POST /api/portfolio/{slug}/enquiry`, `GET /api/portfolio/sitemap.xml`. An unknown address, a draft and a switched-off page all answer the same **404** `{"detail": "Portfolio not found"}`. Only photo ids named in the published content are served.

Audit (ids and counts only, never text, names, addresses or domains): `portfolio.draft_saved` (photos, galleries), `portfolio.settings_changed` (which settings), `portfolio.published` (version, photos, authorization version), `portfolio.unpublished`.

## Lead capture

The page's enquiry form is the CRM's enquiry pipeline (`crm/intake.create_enquiry_lead`, shared with the studio's own `/enquire/<token>` form): same fields, honeypot, consent tick, notice text and version from the CRM settings (409 if the wording changed since the page loaded), `crm.enquiry_received` audit and in-app notification. The lead's source is **`portfolio`** (shown as "Portfolio"); "interested in" is a pick-list of the studio's services. A bot's hidden field gets the same answer and nothing is stored. Switching the form off makes the route 404.

## Page

React route `/p/:slug` (`PortfolioView`, shared with the editor preview), laid out with **container queries**, so the editor's 390 / 820 / 1280 preview lays out as a phone, tablet and desktop really would. Title, description, canonical, Open Graph and JSON-LD (`ProfessionalService`; only details the studio ticked) are written in the browser. The app's `index.html` carries a static `noindex`; the page changes that one tag (never adds a second). **Crawlers and link previews that do not run script, and any search engine that obeys the static tag, will not see the SEO settings until the production host serves real HTML (Phase 23); the portal says so.**
