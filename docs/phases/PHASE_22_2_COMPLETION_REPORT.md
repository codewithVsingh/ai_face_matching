# Phase 22.2 completion report: accounts and privacy

Date: 2026-12-18. Second phase of the deferred-work programme. Migration `0025` (additive), applied to `afm` after a backup (`backups/afm_20261218_pre0025.dump`) that was restored into a scratch database and migrated there first; row counts matched.

## Built

| Area | What |
|---|---|
| Change e-mail | password again; takes effect only from the link sent to the new address; the old address can cancel, and for 14 days undo (undo also retires the password); every session signed out |
| Delete account | carried out after 14 days, can be called off; the only owner of a workspace must hand it over or delete it first; the row is anonymised |
| Delete workspace | 14 days; guest and public pages close at once; then events, files and records are removed; invoices, payment events and deletion records stay |
| Ownership | an owner can hand the workspace to a team member |
| Administrator safety | password again for changes (15 minutes), one-time codes with recovery codes (required for admins outside development), `admin totp-reset`, and the person is told when an administrator changes their account |
| Guest privacy requests | ask from the gallery, confirm from the inbox, studio answers; "remove my face" removes the matched face data and keeps the photos |
| Retention | each workspace may choose periods for old events, invitation replies, lost enquiries and archived contacts; nothing is chosen by default |
| Restores | unsubscriptions, account and workspace deletions are re-applied to a restored backup (P14-4) |

New library: `cryptography` (Apache-2.0 or BSD-3-Clause), for secrets stored encrypted. New setting: `AFM_ENCRYPTION_KEY` (required outside development).

## Checks

| Check | Result |
|---|---|
| New backend tests (`test_phase22_2_accounts.py`) | 14 passed |
| Related existing backend tests | 858 passed, 2 failed; both were tests that had to learn about the new public mail-link routes and the new required key. After updating them, those files and the new one: 57 passed |
| Portal | 588 passed, `tsc -b` clean |
| Migration | upgrade, downgrade, upgrade on a scratch database; no model differences |
| `ruff check app` | clean |
| Browser walkthrough (disposable database, local storage, local mail sink) | address change by mail link; one-time codes and sign-in with a recovery code; guest request, confirmation and answer; retention saved; workspace deletion, closed guest session and "Keep this workspace"; admin password prompt; refusal to delete the only owner's account. The new guest and workspace screens fitted a phone width |

## Not verified

- No real mail server: every mail went to a local sink on this PC.
- Not walked in the browser: cancelling and undoing an address change, a completed account deletion, ownership transfer between two people, and "remove my face" after a real selfie search (all covered by backend tests except transfer between two signed-in browsers).
- A real authenticator app was not used; codes were computed in the browser from the shown key.
- No portal unit tests were added for the new screens.

## Open

See `MASTER_PENDING_ITEMS.md` B17 (P222-1 to P222-4), D2, D16 and D20.
