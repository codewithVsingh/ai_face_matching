# Phase 22.5 completion report: plan features and add-ons

Date: 2026-12-18. Fifth phase of the deferred-work programme. Migration `0028` (additive), applied to `afm` after a backup (`backups/afm_20261218_pre0028.dump`) that was restored into a scratch database and migrated there first: existing events got no gallery window, existing workspaces (no subscription) keep everything, and the seeded plans got their feature lists.

No real payment was made; add-ons were bought with the practice payment service only.

## Built

| Area | What |
|---|---|
| Features per plan | each plan has a list of features, edited in the admin console (with a reason, audited). The server refuses what the plan lacks (`402 plan_feature`) for proofing, invitations, logo, watermark, analytics (basic and full), the whole CRM, and the desktop uploader. Reading is never refused: losing a feature makes it read-only and deletes nothing |
| Founders | founders and workspaces without a subscription keep everything |
| Locked screens | a notice says what the plan lacks and links to the plans; the server's refusal is shown as the same notice, not as an error |
| Plan cards | list what each plan adds and the days a gallery stays open |
| Brand | plans with `no_badge` show guest pages without the EventLens bar |
| Gallery window | new Pinhole galleries close to guests after 60 days, Event Pass galleries after 90. The studio keeps every photo and its own preview. A subscription keeps galleries open (a lapsed one 30 days longer); the owner is warned 7 days before. "Keep it open 12 more months" (Rs 199 + GST) is on the event page |
| Sponsor Strip | Rs 999 + GST per event; adding sponsors needs it. Bought from the Sponsors screen |
| Darkroom | the "Ask about Darkroom" form stores the enquiry; the administrator sees and marks them handled |
| Free workspaces | one person may own 2 free workspaces (platform setting) |
| Culling | the desktop uploader counts culled photos against the plan's monthly allowance (a meter) |

Closes P22-4 and P22-10, changes P22-8, partly closes P22-5 (see below). Limits are in B20.

## Deliberately not built

* **Original Vault**: originals are already kept on every plan; selling it would require expiring originals, which conflicts with "never delete".
* **Own domain**: needs the domain routing of Phase 23. It exists in the catalogue but is hidden from customers and marked in the admin editor so it is never shown as working.

## Checks

| Check | Result |
|---|---|
| New backend tests (`test_phase22_5_features.py`) | 15 passed |
| Desktop | 44 passed |
| Portal | 606 passed (7 new), `tsc -b` clean |
| Full backend regression (1,488 tests, 37 minutes) | 1,487 passed; 1 failed because an older messaging test put the workspace on Lens, which since this phase has no proofing (Prime and up). The test now uses Prime; the 34 messaging and feature tests pass |
| Migration | upgrade, downgrade, upgrade on a scratch database, no model differences; restored backup of `afm` migrated |
| `ruff check app` and the new tests | clean |
| Browser walkthrough (disposable database, practice payment service) | closing-date card and Keepsake purchase; Sponsor Strip locked, refused by the server (402) when bypassed, bought, unlocked; proofing, invitations, analytics, CRM, Brand and desktop screens show the plan notice; plan cards list features; admin edited a plan's features, gallery days and cull allowance; free-workspace setting shown |

The walkthrough found: the event page kept the old closing date after buying the extension, the receipt said "your plan is updated" for an event add-on, the locked analytics screen showed the refusal as a red error under the notice, and the admin editor's note about own domain wrapped badly. All fixed. The event is now read again when the receipt is closed (reading it earlier removed the Sponsors screen's button and the receipt with it).

## Decisions needed (D19)

Please confirm the **gallery window** behaviour change (e) and the feature lists (f); both are drafts, editable in the admin console. Analytics follows the approved plan (basic Zoom, full Wide), not the research table (basic Prime, full Zoom).
