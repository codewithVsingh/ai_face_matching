# Portal UI and account refresh

14 December 2026 · Local implementation · No push or deployment

Follow-up: opened option menus now use a custom combobox/listbox throughout the portal, and browsing-copy encoding has been tuned. See the [media and dropdown update](../portal-media-and-dropdowns/README.md) for the current implementation and latest checks. The results below preserve this earlier account/UI refresh checkpoint.

Open the working portal at **http://localhost:5173/**. The existing local API was restarted to load the account endpoints. Existing events, photos and account records were preserved. Backend regression tests use the repository's isolated `afm_test` database; browser QA uses intercepted synthetic responses and makes no live API mutations.

## What changed

- **Login and registration:** a responsive two-column entrance, original CSS/SVG gallery illustration, clearer form hierarchy, consistent fields and show/hide password buttons. Successful sign-in/registration clears prior cached workspace data before setting the new account session.
- **Workspace:** a persistent desktop sidebar, compact mobile menu, avatar/account dropdown, workspace identity, active navigation and visible storage summary. The account dropdown supports outside-click and Escape dismissal.
- **Events:** live event/photo/active-event/storage metrics, search, active/archived filters and clearer event cards. Counts come from existing event data and the new usage endpoint, not fabricated analytics.
- **Event sections:** redesigned heading and Photos/Albums/People/Sharing/Settings tabs. Shared cards, upload surface, forms, native selectors, buttons, dialogs, empty states and tables have consistent treatment. Horizontal tables are keyboard-focusable.
- **Profile:** editable display name and visible sign-in address, studio memberships and roles. Name changes persist through `PATCH /api/auth/me` and update the account header. The email is deliberately read-only; no pretend email-change or avatar-upload action was added.
- **Security:** current-password verification, new-password confirmation, show/hide controls and a real password-change endpoint. Other photographer sessions are revoked on success; the current authenticated session is retained. Failed verification is rate limited. Passwords are hashed through the existing security implementation and never added to audit metadata.
- **Storage:** actual tracked bytes split into originals, previews, thumbnails and prepared ZIPs; per-workspace photo/event counts and pending-cleanup indication. Refresh is available; values refresh periodically and after upload/photo mutations. There is no fabricated storage plan, percentage quota or billing tier.
- **Album sharing:** every active album now has **Share & QR code**. It opens the existing sharing form with that album selected, followed by the existing link/QR result and downloadable album QR PNG. Password, expiry, album audience, download permissions and web/original quality remain functional choices. Event-wide sharing is still available from Sharing and the event heading.

The blue EventLens working identity and existing self-hosted Inter font are retained. No dependency, database schema, migration, cloud storage integration or face-model change was introduced. The marketing website is unchanged. Existing D1–D7 and retention/legal/security readiness decisions remain open.

## How to share an album

1. Open an event → **Albums**.
2. On the album, select **Share & QR code**.
3. Keep that album selected under **What they can see**. Choose **Link + password** if needed, then set expiry and download permissions.
4. Select **Create link**; copy the link and select **Download QR code**.

QRs encode the guest link; they do not add identity verification or override permissions. The existing backend stores only a link-token fingerprint. **Copy/download the link and QR when created: they are shown once.** Previously created secret links cannot be recovered from that fingerprint; create a replacement and revoke the old one if it was lost. Passwords should be shared separately.

## Storage measurement boundaries

`GET /api/account/usage` aggregates recorded blob sizes and ZIP records only through the signed-in user's workspace memberships. Independent grouped queries avoid multiplication from joins. A photographer sees the workspace usage they already have access to; another organisation's usage is excluded. Workspaces with no files return zero without implying a storage quota.

It is **not a free-disk-space measurement**. Database bytes, caches, temporary files and already-deleted records awaiting physical cleanup are excluded. Pending cleanup jobs are reported separately because their bytes are not retained by the existing tombstone model. No filesystem scan or host-capacity disclosure is used. Display units follow the existing 1024-based formatter, extended to GB/TB; exact integers remain available in the API.

## Validation

| Check | Result |
|---|---|
| `pnpm build` | TypeScript and Vite production build pass |
| `pnpm lint` | Passes with seven existing warnings about Fast Refresh exports and the virtual-grid library; no new lint error |
| Portal Vitest, serial worker | **96/96 pass** across nine files, including five new profile/security/storage/album-sharing cases; a subsequent focused auth/account/sharing/routing pass is **19/19** after cache/archived-action refinements |
| Backend selected regression | **49/49 pass** across `test_account.py`, `test_auth.py`, `test_guest_access.py`; one existing Starlette/httpx deprecation warning |
| Backend Ruff | Changed API/test files pass check and formatting |
| Responsive browser matrix | See [final raw results](evidence/browser-qa.json): 12 routes at 320, 390, 768, 1024 and 1440px, with actual captures at mobile/tablet/desktop |
| Browser interaction | Account menu, Escape, mobile navigation, album preselection, password-link creation and actual QR PNG download are exercised against synthetic fixtures |
| Accessibility | **24 closed-page axe scans, zero violations**. Separate [open-menu/dialog and keyboard checks](evidence/controls-qa.json) include QR download, table scrolling and password visibility. Earlier [initial](evidence/browser-initial-qa.json), [refinement](evidence/browser-refinement-qa.json) and [dialog contrast](evidence/controls-initial-qa.json) failures are retained |
| Local runtime | Live API schema now includes profile update, password change and usage endpoints; the local API was restarted because it did not use auto-reload |

Initial axe findings were repeated shared-header/footer contrast failures, empty-state heading order and duplicate complementary landmarks (27 page/rule occurrences). Those were corrected. The second pass found a keyboard-inaccessible horizontal Activity table, subsequently corrected. This is not a screen-reader, Safari, physical-device or WCAG certification claim. Real-phone selfie validation and recognition evaluation remain outside this change; no biometric processing was run during browser QA.

An additional open-dialog scan found helper text too light on the selected password-radio background; the event helper-text colour was darkened. The final modal checks are retained separately so a clean closed-page scan is not presented as proof that open controls were tested. Desktop/mobile [review boards](evidence/review-board-1440.jpg), [mobile board](evidence/review-board-390.jpg), [login](evidence/login-1440.png), [profile](evidence/app-account-1440.png), [storage](evidence/app-storage-1440.png) and [album actions](evidence/app-events-sample-event-albums-390.png) provide actual visual evidence.

The previous discovery's intermittent parallel portal-test failures are not declared resolved by these serial passes. No new parallel-run claim is made. The complete backend suite and real guest/camera workflow were not rerun; the selected tests target the changed account APIs and existing access boundaries.

## Evidence and reproduction

Actual screenshots live under [evidence](evidence/). All depicted accounts, usage numbers, albums and photographs in this QA package are synthetic fixtures. The QR PNG points to a deliberately nonfunctional QA token; it is not an active grant. The production interface—not an invented UI—is rendered from the built portal. The CSS illustration is original; no third-party component source or new photo asset was adopted. The QA sample photograph reuses an already approved synthetic website asset and is not shipped as a new portal asset.

`portal/scripts/portal-ui-qa.mjs` uses existing local Playwright and axe tools through `QA_PLAYWRIGHT_MODULE` and `QA_AXE_PATH`. It runs against the loopback production preview at port 5175 and intercepts API requests. The preview and all fixtures are local QA utilities, not deployment infrastructure. No test address/password or synthetic usage count is hard-coded into the product interface.

The temporary preview was stopped after QA. To reproduce, run `pnpm build` and `pnpm preview --host 127.0.0.1 --port 5175` from `portal/`, then the browser script; `--controls-only` exercises open menus/dialogs separately. The normal development portal and API remain available on ports 5173/8000. [Scope and check summary](evidence/scope-and-checks.json) records the unchanged website, manifests, model schema and migrations.

New source: `pages/app/Account.tsx`, `pages/app/Storage.tsx`, `features/sharing/ShareLinkDialogs.tsx`, `lib/account.ts`, `workspace.css`, original `Icon.tsx`, `backend/app/api/account.py`, and account regression tests. Existing layouts, shared controls and event pages consume these components. Profile/password endpoints extend the existing auth module; no migration is needed.
