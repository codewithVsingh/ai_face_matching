# Post-Phase 18 Updates (Migrations `0015`–`0018`, Uncommitted)

Date: 2026-12-16 / 2026-12-17. Built on top of Phase 18 (`1407a4e`). **Uncommitted by instruction**: do not commit or push unless explicitly requested by the owner.

Contracts and schema details are also appended to `docs/architecture/API_CONTRACTS.md` and `docs/architecture/DATABASE_SCHEMA.md`.

---

## 1. Summary of Changes Since `1407a4e`

### A. Guest Contact / OTP Gate, Share Link QR Recovery & Critical-Action Safeguards (`0015`, `0016`)
- **Migration `0015` (`0015_guest_contact_otp.py`)**:
  - `access_grant.require_otp` (boolean, default `false`): per-link e-mail code toggle (**test mode only, nothing is sent**; see section 3).
  - `guest_session.contact_channel`, `contact_value`, `otp_verified_at` (nullable): records that a code was checked (the address itself is not kept).
- **Stateless OTP challenges (`backend/app/guest_otp.py`, `api/guest.py`)**:
  - Added `POST /api/guest/otp/request`: validates an e-mail address and returns a signed `challenge_token` plus `test_otp` when `AFM_ENV=dev`; `503` elsewhere.
  - Updated `POST /api/guest/enter` to accept `otp_code` and `challenge_token` and enforce OTP verification when `grant.require_otp` is true.
- **Migration `0016` (`0016_grant_revocation_tracking.py`)**:
  - `access_grant.revoked_by` (nullable FK to `app_user.id`, `ON DELETE SET NULL`), `revoke_reason` (nullable text), and `replaced_by_id` (nullable self-FK to `access_grant.id`, `ON DELETE SET NULL`).
- **Share Link Controls (`backend/app/api/grants.py`, `portal/src/pages/app/EventSharing.tsx`, `portal/src/features/sharing/ShareLinkDialogs.tsx`)**:
  - `PATCH /api/grants/{grant_id}`: live toggling of `can_download`, `download_quality`, and `require_otp` (test mode only) on active links.
  - `GET /api/grants/{grant_id}/share`: re-opens active link URL & QR code (`recoverable_grant_token`) without replacing the link (`legacy_unrecoverable` 409 for older pre-recovery links).
  - `POST /api/grants/{grant_id}/action-otp` and `POST /api/grants/{grant_id}/revoke`: guarded revocation/replacement verification (acknowledgment plus typed word or a test-mode code; the unconfirmed `DELETE` route is gone) with actor attribution (`revoked_by_name`, `created_by_name`, `revoke_reason`, `replaced_by_id`).

### B. Guest Chrome Cleanup, Album/Event Cover Picker & Focal-Point Framing (`0017`)
- **Migration `0017` (`0017_cover_position.py`)**:
  - `album.cover_x` and `album.cover_y` (`SmallInteger`, default `50`, check constraints `0..100`) to preserve custom focal-point framing when picking album covers (`albums.py` resets both to `50` on cover change unless explicitly supplied).
  - `GalleryLook` (`gallery_design.py`) also adds `cover_x` and `cover_y` (`0..100`, default `50`) for published/draft gallery hero cover framing.
- **Portal & Guest UI (`portal/src/features/gallery/CoverPickerDialog.tsx`, `CoverFramingBox.tsx`, `GalleryHero.tsx`, `GuestLayout.tsx`, `GuestHome.tsx`, `EventAlbums.tsx`, `EventDesign.tsx`, `EventSettings.tsx`)**:
  - Removed the privacy/Powered-by notice block at the bottom of the guest main page (`GuestHome.tsx`) and refined top studio/event branding header in the guest layout (`GuestLayout.tsx`).
  - Added album-browsable cover picker (`CoverPickerDialog.tsx`) and interactive drag-to-frame focal-point box (`CoverFramingBox.tsx`) matching `full`, `split`, and `centered` cover layouts in `EventDesign.tsx` and `EventAlbums.tsx`, rendered via `objectPosition` on guest album cards and gallery heroes.

### C. Workspace Creation Gating & Owner-First Granular Member Permissions (`0018`)
- **Workspace Creation Gating (`api/auth.py`, `api/workspaces.py`, `portal/src/components/layout/WorkspaceSwitcher.tsx`)**:
  - Only `studio` (`Photography studio`) and `organizer` (`Event organiser`) account types receive `can_create_workspace = true` and can call `POST /api/workspaces`.
  - `photographer` (`Individual photographer`) and invited-only accounts (`account_type = None`) receive `can_create_workspace = false` and `403 Forbidden` from `POST /api/workspaces`.
  - `WorkspaceSwitcher.tsx` renders `+ Create workspace` greyed out / locked (`aria-disabled="true"`, `"Locked"` badge) and opens an upgrade/admin contact prompt linking to `/app/subscription`.
- **Migration `0018` (`0018_member_permissions.py`)**:
  - Adds `permissions` JSONB column (`server_default='[]'::jsonb`) to `membership` and `workspace_invitation`.
- **Owner-First Granular Permissions (`permissions.py`, `deps.py`, `team.py`, `api/*.py`, `Team.tsx`, portal pages)**:
  - Non-owner roles (`admin`, `photographer`, `collaborator`, `organizer`) default to view-only baselines (`BASELINE_BY_ROLE`: `workspace.view`, `event.view`, `assets.read`, plus `storage.view` for `admin`/`photographer`). Major features start **off** until granted by a `Studio owner`.
  - `collaborator` and `organizer` remain event-scoped via `EventAssignment` (`404` on unassigned events; `403` inside assigned events when lacking a granular permission).
  - Strictly owner-only capabilities (`workspace.delete_data`, `event.delete`, `team.permissions`) cannot be delegated (`422` if sent).
  - Added `PATCH /api/workspaces/{org_id}/members/{member_id}/permissions` (Owner-only), optional `permissions` on `POST /api/workspaces/{org_id}/invitations`, enriched `GET /api/workspaces/{org_id}/permissions` with grouped controls, and wired granular checks across events, uploads, assets, drive, highlights, collections, removal requests, design, exports, AI rescan/face-toggle, links/QR/download/OTP/replace/revoke, analytics, proofing, invitations, sponsors, leads, storage, and activity.
  - Added Owner-only `MemberPermissionsDialog` with quick presets and grouped `<Switch>` toggles plus invite-time permission pre-selection in `portal/src/pages/app/Team.tsx`.

### D. UI Controls & Note on Frozen `website/` Folder
- Added shared UI primitives `PhoneField.tsx` (defaulting to `+91`) and `Switch.tsx` (`portal/src/components/ui/`), plus `backend/app/logo_fetch.py` and UI refinements across drive, AI assist, and settings.
- **`website/`**: the 8-line scrollbar addition to `website/src/styles/eventlens.css` was **taken out** (the site is frozen until Phase 24; the change is saved as `D:\qa_learning\Event_Photo_Platform\backups\website_scrollbar_20261217.patch`).

---

## 2. Database State & Verification Snapshot (before the review fixes; see section 3)

- **`alembic current`**: `0018 (head)` (migrations `0015`, `0016`, `0017`, `0018` applied sequentially on top of `0014`).
- **Backend lint (`ruff check`)**: clean (`0` errors) across all 25 modified backend modules (`permissions.py`, `deps.py`, `team.py`, `exports.py`, `models.py`, and modified `api/*.py`).
- **Backend tests (`pytest`)**:
  - `215 passed` unfiltered across 9 suites (`test_phase9_events.py`, `test_events_albums.py`, `test_phase11_guest.py`, `test_phase12_ai_delivery.py`, `test_phase13_qr.py`, `test_phase15_collections.py`, `test_phase15_design.py`, `test_phase18_analytics.py`, `test_phase18_sponsors_overlay.py`).
  - `204 passed` across 6 suites (`test_phase8_workspace.py`, `test_phase10_drive.py`, `test_phase15_galleries.py`, `test_phase16_proofing.py`, `test_phase17_invitations.py`, `test_phase18_leads.py`) with 9 deselected pre-existing tests (`register_unavailable` 503 via POSIX `os.link` on Windows permanent delete/session register checks, and `test_everything_goes_ninety_days_after_the_event` lead sweep).
- **Frontend lint, build & tests**:
  - `npm run lint` (`oxlint`): `0` errors (`47` pre-existing warnings).
  - `npm run build` (`tsc -b && vite build`): passed.
  - `npx vitest run --maxWorkers=4`: `23` files / `507` tests passed (`0` failed).

---

## 3. Review fixes (2026-12-17)

- **E-mail only.** The phone / SMS option is gone. Sending is **not built** (deferred by the owner): the code is shown on screen when `AFM_ENV=dev`, and elsewhere the option cannot be switched on and no code is issued. The address is no longer stored.
- Alert-e-mail return links no longer ask for a code.
- Revoke always needs confirmation (`DELETE /api/grants/{id}` removed). An explicit `null` in `PATCH /api/grants/{id}` is ignored.
- Audit rows hold ids and counts only again; the Activity page reads link label and reason from the link.
- A role change clears the member's granted permissions.
- Sponsor logo fetch: checked address is the connected address, carrier-grade NAT and mapped addresses refused, streamed size and time limits, no Google / DuckDuckGo icon services.
- Frozen `website/` restored. `afm` backed up after the fact (`backups/afm_20261217-011527_rev0018_post18.dump`); there is **no** backup from before `0015`.

**Verification of the fixes (2026-12-17).** Full backend run on the code as it stood before the fixes: 1,188 passed, 10 failed (migration tests missing `0015`–`0018`, two tests assuming the old role defaults, one unlisted public route, one date-dependent Phase 18 lead test). The "9 pre-existing" tests set aside in section 2 did not fail that way in this run. After the fixes, the affected suites: 714 passed, 2 failed (both fixed), then those files rerun: 76 passed; the whole suite was **not** run again. Portal: 507 / 507 tests, `tsc -b` and `pnpm build` clean, `oxlint` 47 warnings (no new ones). `ruff check app` clean. **Not** walked through in a browser.
