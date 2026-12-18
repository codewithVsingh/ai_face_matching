# Phase 22.1 completion report: close-out of the post-Phase-22 work

Date: 2026-12-18. First phase of the deferred-work programme. No migration (`afm` stays at `0024`).

## What was checked

The work committed as `202b7fb` (B2 storage, admin console redesign, offline payments, pagination) had only focused tests.

| Check | Result |
|---|---|
| Backend full regression on `202b7fb` | 1420 passed, 0 failed (30 min) |
| Portal on `202b7fb` | 587 passed, `tsc -b` clean |
| Desktop on `202b7fb` | 43 passed |
| Browser walkthrough of the admin screens (disposable database, local storage, simulated gateway, no mail server) | done; defects below |

## Defects found and fixed

| Found | Fix |
|---|---|
| Offline payments were missing from "collected" and "paid this month" (their gateway is empty, and SQL's `!=` drops empty values) | counted; simulated payments are now left out of both |
| "Free" storage showed the whole disk's size when the disk was mostly full of other files | never more than the disk has left; cap use and disk use are separate numbers |
| An open order (no invoice number) was an empty, unclickable link for the studio | shown as "Order (not numbered)" |
| Administrator dialogs for platform-wide settings said the reason is shown to the workspace owner | says "admin audit log" |
| Every admin page was 39 px too wide on a phone; Operations still 3 px after the first fix | header and grid fixed |
| `/admin/workspaces` was a dead address | goes to the workspace list |
| The capacity bar turned amber at 0% of the cap because the server disk was full | the bar follows the cap; the disk is said in words |

## Also done

- `admin create` asks for the password at a prompt (`--password-stdin` for scripts). The `--password` argument is gone.
- The per-user storage list is paged in the database.
- When the default storage is 75% or 90% full (cap or server disk), the worker mails each platform administrator, at most once a day per level. The plan said "warn on upload": the warning goes to administrators only, because studios have no business seeing the platform's capacity, and uploads are not blocked.

## Tests after the fixes

| Check | Result |
|---|---|
| `test_phase22_admin.py` with billing, mail and account-mail tests | passed (5 new tests) |
| `ruff check app` | clean |
| Portal | 588 passed, `tsc -b` clean, build ok |
| Phone width, after the fixes | Operations and Storage fit; the other admin pages fitted after the header fix |

The full backend regression was run before these backend fixes, not after. The next full run is after 22.5.

## Not verified

- The storage warning mail was tested with a test mailbox only. No real mail server is set up.
- The administrator password prompt was tested through `--password-stdin`; typing at the interactive prompt was not tried.
- Capacity figures were checked with local storage, not against B2.
