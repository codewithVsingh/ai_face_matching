# Master pending items

One backlog for everything that is unfinished, deferred or waiting for a decision. Created in Phase 08 (2026-12-15) by carrying forward the items of the Phase 06, 06.5 and 07
reports. **Each item has a future phase.** Update this file at the end of every phase instead of writing a new pending-items document.
Severity = impact on the roadmap: **High** blocks a claim you will want to make, **Med** should be solved before real users, **Low** polish or measurement.

Phase numbers follow the revised roadmap: 09 events/assignment, 10 Photo Drive, 11-12 guest delivery and accuracy, 14 notifications (e-mail/WhatsApp), 22 billing, 23 final certification and production, 24 website.

## A. Waiting for the owner

| ID | Item | Sev | Phase |
|---|---|---|---|
| D1 | Accuracy test on consented photos (thresholds are untuned) | High | 12 |
| D3 | Legal review of the consent notice (draft `2026-12-v1`) | High | before any commercial use; 23 |
| D5 | Is provider multipart enough, or is tus wanted? | Low | 10 |
| D6 | Selfie camera on a real phone (HTTPS or localhost) | Med | 11 |
| D7 | Accept the provisional EventLens look, name and photos | Low | 24 |
| D8-P7 | Backup retention period to state publicly; where the deletion register lives in production (separate/object-lock volume) and who holds its key | High | 23 |
| P7-1 | Install ClamAV and set `AFM_MALWARE_SCAN_MODE=required` (the scanner is built but **off**, nothing is installed, so uploads are not virus-scanned) | High | 23 |
| P6-B01/B02/B27 | Authorise live IDrive e2 / Backblaze B2 certification; choose primary/backup provider, region, retention | High | 22/23 |
| P6-B26/R1 | Retention policy (nothing expires by itself today) | Med | with D3 |
| P8-1 | Support e-mail address (`AFM_SUPPORT_EMAIL`); until set, Help & Support says honestly that no contact is configured | Low | 14 |

## B. Engineering follow-ups

| ID | Item | Sev | Phase |
|---|---|---|---|
| P9-2 | **Live Groq verification**: confirm the account is on the Free plan, then one small synthetic request (two unplanned generic requests were already made, see the Phase 09 report) | Med | owner, now |
| P9-3 | Activity log category "Team" does not yet include `event.assign/unassign/update` | Low | 14 |
| P9-4 | No bulk assignment, per-event custom roles, time-limited assignment; assignment notices are in-app only | Low | 14 |
| P9-5 | "Preview guest experience" is guidance only (a link secret cannot be shown again) | Low | 11 |
| P8-4 | **Invitation e-mail delivery.** Invitations are links the inviter copies; nothing is sent. Needs an e-mail provider | Med | 14 |
| P8-5 | In-app notifications only; no e-mail/WhatsApp, no digest, no push. Kinds today: team changes, quarantined/failed uploads | Med | 14 |
| P8-6 | **Billing and plans.** Subscription page shows real usage and quota only; no plans, prices, invoices or payment | High for commercial | 22 |
| P8-7 | Galleries and Studio CRM appear in the sidebar as disabled "Soon" items | Low | per module phase |
| P8-8 | Workspace deletion, ownership transfer UI and workspace rename history are not built (the last owner cannot leave; create is limited to 10 owned workspaces) | Low | 09 |
| P8-9 | Account-level e-mail change and account deletion are not available | Med | 09 / privacy workflow |
| P8-10 | Studio logo is stored in the database (<= 512 px). Fine for a profile image; move to object storage if logos are reused in galleries or invitations | Low | 11 |
| P8-11 | Notifications poll every 60 s (no push/websocket); sessions list has no location/IP (on purpose) | Low | 14 |
| P8-12 | Portal bundle is one 563 kB chunk (no code splitting); lint shows only "fast refresh" style warnings | Low | 23 |
| P8-13 | Session check for staff skips (with a warning) when the register is unreadable, so staff keep working during a register outage (guests stay gated) | Low | 23 |
| P7-2 | Cloud security properties (bucket policy, least-privilege key, CORS, SSE, versions) not verified | High | 22/23 |
| P7-3 | Presigned staff links cannot be revoked before their 120 s TTL | Low | 23 |
| P7-4 | Audit gaps: quarantine, scan failure, rate-limit denials and gate closures are logged but not audited | Med | 14 |
| P7-5 | Quota-style 429s (search limit per link, active ZIP caps) keep their own response shape without `Retry-After` | Low | 11 |
| P7-6 | Per-IP ceiling is per process; behind a proxy `AFM_TRUST_FORWARDED_FOR` must be right | Med | 23 |
| P7-7 | Register limits: forgeable with directory + key; a record deleted before the DB applied it is undetectable; archive state is not registered | Med | 23 |
| P7-8 | No load/abuse-at-scale test; no independent penetration test | High | 23 |
| P7-9 | Guest privacy-request workflow, children policy, e-mail consent text | High | 11 / D3 |
| P6-B03 | HEIC / camera RAW intake (decoder licence and platform review) | Med | 10 |
| P6-B04 | Photo Drive: directory drag-and-drop, richer trash | Med | 10 |
| P6-B16 | Quota policy beyond originals (derivatives, trash) | Low | 22 |
| P6-B17/B23 | Egress/CPU/memory instrumentation; no run above 1000 files; one-machine benchmark | Med | 23 |
| P6-B18 | Direct upload slower than classic POST on one machine | Med | 10 / 23 |
| P6-B29 | Existing photos keep legacy keys/`local` provider until `storage migrate` | Low | 23 |
| P6-B10/B12/B13 | WebP/AVIF derivatives; provider composite checksums; fairness cap off by default | Low | later / 23 |
| Phase-7 lint | 12 pre-existing ruff findings in Phase 6.x scripts/tests left alone | Low | any |

## C. Closed in Phase 09

- **P9-1** migration 0007 applied to `afm` after a verified backup (2026-12-15); API and worker restarted on Phase 9 code.
- **P8-3** event assignment for collaborators and organisers: done and enforced server-side (see the Phase 09 report).
- Status corrections from existing evidence (`PHASE_06_5_PENDING_ITEMS.md`, `PHASE_06_5_RECOVERY_REPORT.md`): **P6-B19** classic S3 uploads already use managed `v1/` keys (DONE in 6.5, `test_key_compat.py`); **P6-B20** duplicate-file rows already guarded (DONE in 6.5); **P6-B21** `afm storage adopt-orphans` already exists (DONE in 6.5; a live-provider run is still not done). They were listed as open here by mistake.

## D. Closed in Phase 08

- The synthetic walkthrough users, workspaces and event were deleted from `afm` on the owner's instruction (their audit rows remain; the audit log is append-only).
- Persistent database migrated to **0005** (backup verified first) and then **0006**; `afm` now at head.
- Phase 07 checkpoint concerns: quota-reservation lock covered by a deterministic test (mutation caught); register-outage window closed by a local spool; revoked sessions refused before reconciliation; `localhost`/`127.0.0.1` dev origins accepted.
- D9 (apply 0004) was closed earlier. P6-B28 (commit the Phase 6 source) was closed in earlier commits.
