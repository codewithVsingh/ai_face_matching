# Phase 22.3 completion report: messaging

Date: 2026-12-18. Third phase of the deferred-work programme. Migration `0026` (additive), applied to `afm` after a backup (`backups/afm_20261218_pre0026.dump`) that was restored into a scratch database and migrated there first; the only differences were the three new empty tables.

**Nothing has been sent through a real provider.** Everything was built against Brevo's documentation and checked with simulated providers. Real e-mail, SMS and WhatsApp wait for the keys step.

## Built

| Area | What |
|---|---|
| Channels | e-mail (SMTP or Brevo), SMS and WhatsApp (Brevo or a dev-only simulation), browser notifications; a channel that is not set up says so and queues nothing |
| Delivery reports | Brevo webhook (bearer token), suppression list for bounces, blocks, spam reports and unsubscribes, list of messages that did not arrive |
| Limits | monthly SMS + WhatsApp allowance per plan (editable in Admin), quiet hours for reminders, rate limits on codes and hand-sent messages |
| Consent | a number is confirmed by code before plan notices go to it; separate tick for SMS and WhatsApp; stop link for studio clients |
| Browser notifications | staff notifications and guest new-photo alerts, encrypted per the Web Push standard; no address needed for guests |
| Used by | guest codes by e-mail or mobile (single use, limited), proofing invites, one reminder and a deadline notice, quotes and invoices, plan reminders |
| Portal | mobile number and device settings, messages sent by the workspace, code by mobile, device alerts for guests, send buttons on proofing clients and documents, client contact editing, stop page |

No new library. New settings are listed in `.env.example`; `python -m app.cli messaging vapid` makes the push key.

## Checks

| Check | Result |
|---|---|
| New backend tests (`test_phase22_3_messaging.py`) | 19 passed |
| Related existing backend tests | 859 run: 857 passed, 2 failed; both asserted the old behaviour (a phone number refused; the channel always called "email"). Updated, and re-run with the messaging, guest and proofing files: 114 passed |
| Portal | 592 passed, `tsc -b` clean |
| Migration | upgrade, downgrade, upgrade on a scratch database; no model differences |
| `ruff check app` | clean |
| Push encryption | matches the published example in RFC 8291 |
| Browser walkthrough (disposable database, simulated SMS/WhatsApp, local mail sink) | number confirmed and SMS notices ticked; refusal when the plan has no allowance; client invite by e-mail, SMS and WhatsApp; document by SMS and e-mail; message list; stop link; guest entry with a code sent to a mobile number; new screens fit a phone width |

The walkthrough found three things automated tests had missed, all fixed: no control to add a number to an existing client; no way to opt out for a client with only a number; the browser sign-up button could wait forever if the push service does not answer.

The test browser signed up with Google's push service and was removed again before anything was sent, so **delivery to a real browser is untested**.

## One incident

The first version of the delivery-report endpoint opened its own database connection, so during a test run it reached the real `afm` database instead of the test one. The query failed on a column that did not exist yet; at most one rate-limit counter row was written, which expires by itself. It now uses the request's database session like every other endpoint.

## Not done, and known limits

See `docs/roadmap/MASTER_PENDING_ITEMS.md` B18. The main ones: WhatsApp template parameters and delivery events are unverified; SMS in India needs DLT registration; replies such as STOP are not read; SMS and WhatsApp to invitation guests come with the guest list in 22.7.
