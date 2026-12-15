# Phase 08 - Portal architecture, accounts, workspaces and onboarding: completion report

Date: 2026-12-15. Local only: **nothing was pushed, merged or deployed.** The Phase 07 work is one local commit (`51ee93f`). The Phase 08 work was committed locally afterwards on your instruction (not pushed).
The backlog for everything deferred is `docs/roadmap/MASTER_PENDING_ITEMS.md`.

## Verdicts (given separately)

| Area | Verdict |
|---|---|
| Implementation | **COMPLETE for the Phase 08 scope**, with the honest limits in section 6 (collaborator/organiser have no event access yet; invitations are copy-links; no billing). |
| Local integration | **PASS.** `afm` is migrated to 0006 after a verified backup; API and worker run the Phase 08 code; every feature is reachable from the navigation with no feature flag. |
| Focused testing | **PASS.** 28 new backend + 22 new portal tests, plus the related suites, all green (section 4). Full regression suites were deliberately **not** run (per the acceleration policy). |
| Security | **PASS WITH CONDITIONS.** Roles, escalation, last-owner, isolation and invitation rules are enforced server-side and tested; no new penetration test, and the Phase 07 conditions (scanner off, cloud unverified) still stand. |
| Deferred requirements | Listed in section 6 and the backlog, each with a phase. |
| Production readiness | **NOT production-ready.** Unchanged Phase 07 blockers (no installed malware scanner, cloud unverified, no pen test/load test, D3 legal review, register custody). |

## 1. Phase 07 checkpoint result (Task 1)

- **Backup:** `D:\qa_learning\Event_Photo_Platform\backups\afm_20261215-135652_rev0004.dump` (outside the repo), verified by restoring into a scratch database and comparing the row counts of 25 tables (identical); scratch database dropped.
- **Migration 0004 -> 0005** applied to `afm`: only the empty tables `rate_limit_counter` and `register_applied` were added; no other row changed.
- `afm register status/backfill/reconcile/verify`: gate open, 0 pending / invalid / missing (afm has no deletions or revocations, so backfill added 0). Local API and worker restarted; smoke (login, event list, logout, bogus guest link -> 404 not 503) passed.
- **The four concerns:**
  1. *Quota mutation survivor* - a deterministic test now holds the organisation row lock in a second transaction and shows a reservation waits; removing `.with_for_update()` makes it fail (mutation caught).
  2. *Register outage loss window* - when the register directory is unwritable, records go to a local **spool** (`AFM_REGISTER_SPOOL_DIR`, git-ignored); reads use both; the worker moves spooled records back. Tested.
  3. *Staff sessions during a restore, before reconciliation* - `current_user` refuses a session that a recorded revocation ended (the session that changed the password is kept). If the register is unreadable the check is skipped with a warning (staff keep working; guests stay gated).
  4. *localhost vs 127.0.0.1* - in `dev` the swapped loopback origin is accepted by the CSRF check.
  Register protections were not bypassed.
- **One local commit: `51ee93f`** (45 files). Not pushed.

## 2. Phase 08 summary

**Backend** (all additive): permission matrix (`app/permissions.py`); workspace profile, logo, onboarding; create/switch workspaces (header `X-Workspace-Id`); team service (invite, accept, role change, remove, leave) with escalation guard and last-owner protection (`app/team.py`); invitations (random token, only its SHA-256 stored, 7-day expiry, single use under a row lock, bound to the invited e-mail, replace-on-reinvite, 410 for used/expired/revoked); notifications (`app/notifications.py`, worker creates upload-problem notifications for owners/admins); sessions list/revoke; preferences; honest support endpoint; registration with `account_type` and `invite_token`; activity category `team`.

**Portal** (existing React/Vite portal extended, nothing rebuilt):
- New app shell: sidebar with WORKSPACE (Home, Events, Galleries *Soon*, Studio CRM *Soon*), MANAGEMENT (Team, Storage, Brand, Activity), ACCOUNT (Subscription, Settings, Help & Support); workspace switcher with create; collapsible desktop sidebar (remembered), mobile drawer, breadcrumbs, notifications bell (unread count, popover), account menu, skip link; items hidden by role; "Soon" items are not links.
- Pages: Home (profile-completeness card, quick actions, recent events, recent activity), Events (moved to `/app/events`), Team, Brand (studio profile + logo), Subscription (real usage/quota/members, no prices), Settings (Profile, Security with active sessions, Notifications, Workspaces, Privacy), Notifications, Help & Support, Onboarding (`/welcome`, 4 skippable steps, saved to the database, never repeated), Invite page (`/invite/:token`), registration with account type and invitation mode. `/app/account` redirects to `/app/settings`.
- Shared primitives added: Menu/popover, Skeleton, ErrorState, PermissionDenied, StatusDot, SoonBadge, SectionHeading, TextAreaField, data-table styles, `shell.css`.
- Existing accounts are not forced through onboarding (migration default `completed`; verified on `afm`: the one existing organisation is `completed`).

## 3. Modified files (summary)

Backend new: `app/permissions.py`, `team.py`, `notifications.py`, `sessions.py`, `api/workspaces.py`, `api/notifications.py`, `api/account_settings.py`, `alembic/versions/0006_phase_8_workspaces_team_notifications.py`, `tests/test_phase8_workspace.py`. Backend modified: `models.py`, `deps.py`, `main.py`, `config.py`, `ratelimit.py`, `web_security.py`, `worker.py`, `register.py`, `reconcile.py`, `api/auth.py`, `events.py`, `account.py`, `activity.py`, `tests/test_migration_0004.py`, `tests/test_phase7_isolation.py`.
Portal new: `lib/workspace.tsx`, `lib/profile.ts`, `shell.css`, `components/ui/Menu.tsx`, `States.tsx`, `components/layout/WorkspaceSwitcher.tsx`, `NotificationBell.tsx`, `features/workspace/ProfileFields.tsx`, `pages/Onboarding.tsx`, `pages/InviteAccept.tsx`, `pages/app/{Home,Team,Brand,Subscription,Help,Notifications}.tsx`, `test/phase8.test.tsx`. Portal modified: `App.tsx`, `AppLayout.tsx`, `Auth.tsx`, `Account.tsx`, `Events.tsx`, `Activity.tsx`, `Storage.tsx`, `EventLayout.tsx`, `EventSettings.tsx`, API client/types, UI index/Icon/Field/SelectField, `lib/activity.ts`, `index.css`, and the tests `account`, `routing`, `phase5`.
Docs: this report, `docs/roadmap/MASTER_PENDING_ITEMS.md` (new), `architecture/DATABASE_SCHEMA.md`, `architecture/API_CONTRACTS.md`, `OPEN_DECISIONS.md`.
The public website is untouched (hash `44236a66...f1819`, 77 files, re-checked).

## 4. Migration status and test results

- **`afm`: revision 0006 (head).** Second backup before applying: `D:\qa_learning\Event_Photo_Platform\backups\afm_20261215-143350_rev0005.dump`, verified by scratch restore (row counts identical), then 0006 applied; row counts unchanged afterwards. 0006 was first proven on a disposable database (upgrade, data preserved, downgrade refusal, `alembic check` clean).
- **Backend, focused:** `test_phase8_workspace.py` (28: registration/account types, legacy workspaces stay `completed`, onboarding save/skip, profile validation, persistence, logo, second workspace + events/usage scoping + stranger 404, invitation flow incl. hashing, single use, wrong e-mail, expiry, revoke, replacement, register-through-invite, permission matrix, escalation guard, last-owner protection, admin cannot permanently delete, sessions list/revoke + register protection, preferences, support honesty, notifications per workspace/read/private/prefs/link validation), migration, isolation sweep, register, web-security, auth, account, activity -> **121 passed**. `ruff check app` clean.
- **Portal, focused:** `phase8.test.tsx` (22: role-aware nav and "Soon" items, collaborator message, breadcrumbs, workspace switch drops previous data and sends the header, create workspace, onboarding save/skip/never-again, team invite one-time link without claiming e-mail, confirmed removal, permission-denied without server calls, invitation page states, accept, registration with account type and with invitation, sessions, preferences, bell/read state, support honesty, brand save and read-only) + the touched suites -> **65 passed**. `tsc -b` + `vite build` clean (one 563 kB chunk warning); `oxlint` warnings only.
- **Browser walkthrough (one, real Chromium against the local app, synthetic `@example.com` users):** registered as a studio -> onboarding (saved a step, skipped) -> Home with completeness card -> Team invite (link shown, "No e-mail was sent") -> created an event -> created a second workspace from the switcher -> its Events list was empty (no data from the first) -> switched back, the event was there -> signed out, registered through the invitation as a Photographer (Team/Activity hidden, mobile drawer correct at 390 px). It found two real defects, both fixed: the drawer's close button showed on desktop, and onboarding audit actions showed raw names in Recent activity.
- **Not run (by policy):** full backend/portal regression, cross-browser, accessibility sweep, load tests. The existing demo account's password is not known to me, so the existing event was not opened in the browser; existing-account compatibility rests on the migration default, the `afm` data check and the legacy-workspace test.

## 5. Decisions I made without explicit guidance

1. **Active workspace = `X-Workspace-Id` header**, validated against membership (404 otherwise). No header = old behaviour (all workspaces), so older clients keep working.
2. **Collaborator and organiser see no event data** until per-event assignment exists (Phase 09); the UI says so instead of showing an empty page.
3. **Permanent deletion stays owner-only**; admins can do everything else an owner can except deletion, owner changes and managing other admins.
4. **Invitations require the invited e-mail**, are copy-links (no e-mail sent), 7 days, single use; re-inviting replaces the older pending invitation.
5. **Studio logo is stored in the database** (<= 512 px, re-encoded PNG), not in object storage.
6. Onboarding shows only to a **new** workspace's owner/admin; existing workspaces default to `completed`.
7. "Preferred modules" in onboarding are a recorded preference only; they switch nothing on or off.
8. Galleries and Studio CRM are listed as disabled **Soon** items because your screenshots show them; they are not links.
9. `/app` is now Home and Events moved to `/app/events` (links and tests updated); `/app/account` redirects to Settings.
10. Registration with an invitation creates no personal workspace.
11. Staff session revocation check skips (with a warning) if the register is unreadable; the register spool design (section 1).
12. I restarted **my own** API/worker processes (stopped by PID) for the migration; the owner's Vite server was left alone and serves the new portal through hot reload.
13. The browser walkthrough created **synthetic data in `afm`**: users `walk.p8@example.com`, `teammate.p8@example.com`, two workspaces and one event. **Deleted again on your instruction** (two users, two workspaces, one event; `afm` now holds only the original demo account; their audit rows remain because the audit log is append-only).

## 6. Remaining defects and deferred items

See `docs/roadmap/MASTER_PENDING_ITEMS.md`. Phase 08 specific: event assignment (09), invitation e-mail and e-mail/WhatsApp notifications (14), billing (22), Galleries/CRM (their phases), workspace deletion / ownership transfer UI / e-mail change / account deletion, single large JS chunk. No known failing test and no known open defect in the tested scope.

## 7. Reminders for you

**D1** consented-photo accuracy test, **D3** legal review of the consent text, **D5** tus resumable uploads, **D6** selfie camera on a real phone; and the owner decisions: backup retention period, where the deletion register lives in production and who holds its key, and whether to install ClamAV and turn scanning on.

**STOP AFTER PHASE 08 - PROVIDE THE COMPLETION REPORT.** Phase 09 has not been started; nothing is pushed.
