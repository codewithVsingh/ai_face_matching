# Phase 22.4 completion report: payments

Date: 2026-12-18. Fourth phase of the deferred-work programme. Migration `0027` (additive), applied to `afm` after a backup (`backups/afm_20261218_pre0027.dump`) that was restored into a scratch database and migrated there first; the only differences were the five new empty tables.

**Razorpay has never been called and no money has moved.** Everything was built against Razorpay's documentation and checked with the practice payment service and replaced gateway calls. Real test payments wait for the keys step.

## Built

| Area | What |
|---|---|
| Payment window | the portal opens Razorpay's own window and the server checks the signature and, for one-off payments, that the money was captured |
| Automatic payment | cards and UPI autopay: at checkout or turned on later, turned off any time, retries, halted state, a note above Rs 15,000; a plan change, suspension or workspace deletion stops it |
| Reminders | two more during the grace period (half way and on the last day) |
| Refunds | full or part, from the admin invoice page, with a (part) credit note once confirmed; a lost answer is repeated without paying twice |
| Studios' own account | keys entered by the owner with the password, stored encrypted and never shown again; its own signed webhook |
| Clients paying | "Pay now" on the private invoice link; the payment appears in the CRM; it can be refunded, not deleted |
| Phone layout | the client's document shows quantity and price under each line, so the amount stays on screen |

No new library. New settings are listed in `.env.example`. This closes P19-4, P22-6, P22-7 and P222-4.

## Checks

| Check | Result |
|---|---|
| New backend tests (`test_phase22_4_payments.py`) | 15 passed |
| Related existing backend tests (billing, admin, accounts, messaging, CRM, isolation, migrations) | 237 run: 236 passed, 1 failed because the four new public payment routes were not on the isolation test's public list; added with the reason, then isolation, payment and migration tests passed (31) |
| Portal | 599 passed, `tsc -b` clean |
| Migration | upgrade, downgrade, upgrade on a scratch database; no model differences |
| `ruff check app` and the new tests | clean (three older notes remain in test files this phase did not change) |
| Browser walkthrough (disposable database, practice payment service) | studio account saved with secrets cleared from the form; client paid on a phone-width page; studio returned part of it; automatic payment set up at checkout, turned off and on again; administrator returned part of a platform invoice and a part credit note appeared |

The tests found two faults that were fixed: a refund whose answer was lost could not be asked for again, and an online payment could be deleted like a hand entry. The walkthrough found that a client's invoice on a phone pushed the amount column off screen (older than this phase); fixed.

## Not done, and known limits

See `docs/roadmap/MASTER_PENDING_ITEMS.md` B19. The main ones: webhook header names and the subscription signature order are unconfirmed until the keys step; an automatic payment keeps the amount agreed when it was set up; a refund does not change the plan; client payments are rupees only and for the whole balance; the production security headers (Phase 23) must allow Razorpay's script.

The Razorpay window itself has not been seen in a browser: it needs real test keys.
