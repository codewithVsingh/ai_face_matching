# Billing, plans and platform administration - contract (Phase 22)

Status: built and tested locally. **No real payment has ever been made or attempted.** The gateway is
`none` by default; `fake` is for development and tests; `razorpay` is written to the provider's
documented API and has never been called. All plan names, prices, limits, GST wording and grace
periods are **drafts (open decision D19)** and can be changed in the admin console.

## 1. Vocabulary

| Word | Meaning |
|---|---|
| **Frame** | One live photo. The billing unit. |
| **Frame Bank** | Ready / uploaded / processing, non-deleted photos in **active** events, plus uploads in flight, that are **not** under an active Event Pass. Archiving an event returns its Frames; moving a photo to Trash returns it. |
| **Plan** | A row of the catalogue: Pinhole (free), Lens, Prime, Zoom, Wide, Panorama (paid), Darkroom (custom, no public price), Founders (legacy, unlimited). |
| **Founding workspace** | A workspace with **no subscription row**. It has no limits and nothing about it changes. Every workspace that existed before migration 0022 is one. |
| **Cycle** | `monthly`, `quarterly` (10% off), `half_yearly` (20% off), `annual` (30% off). Prices are stored in paise, **before GST**. |
| **Event Pass** | Single (3,000 Frames), packs of 5 / 15 / 40, Plus (10,000 Frames). Bought, then **started on one event** (within 12 months of purchase); the event then has its own Frames for 90 days and the plan does not pay for them. |
| **Add-on** | Extra Frames (packs of 10,000) or Studio seats, prorated to the end of the current period. Only these two exist. |

## 2. Entitlements (`app/billing/entitlements.py`)

`effective(db, org)` = plan limits, replaced by the administrator's **overrides** (an override is the
whole limit; add-ons are then neither added nor reported), plus add-ons, for a workspace with a
subscription. No row = unlimited. A lapsed (`expired`, `canceled`) subscription is treated as Pinhole.

Where limits are enforced (each answers **402 `plan_limit`**, detail `{code, message, what, limit, used}`):

| Entry point | Limit |
|---|---|
| `uploads.create_session` (browser upload, desktop uploader, direct upload) | Frames |
| `POST /api/events`, event restore / unarchive | live events |
| Team invitation create and accept | seats (members + open invitations) |

**Plan features (22.5).** Each plan has `features` (a list; `NULL` = everything, used by founders and Darkroom).
`require_feature` answers **402 `plan_feature`** `{code, message, what, from_plan}` for: `proofing` (create, edit, send,
reopen; closing past a deadline stays allowed), `invitations` (draft, publish, settings, reminders), `logo`, `watermark`,
`no_badge` (guest pages drop the platform bar), `analytics_basic` (event analytics), `analytics_full` (export, workspace
analytics, report links), `crm` (every CRM write except erase, void, archive, refund, gateway removal and enquiry switch-off),
`desktop` (pairing and uploads), `own_domain` (catalogue only). Reading is never refused: losing a feature makes it
read-only. Founders and a workspace without a subscription keep everything. Also per plan: `cull_allowance` (a meter,
`POST /api/device/cull`) and `gallery_days`.

**Gallery window (22.5, `billing/keepsake.py`).** An event created while the workspace is on a plan with `gallery_days` closes to
guests at creation + days (`closes_at`); a subscription keeps it open until period end + 30 days, an Event Pass until the pass
ends, a bought Keepsake Extension adds 365 days. Closed galleries answer guests **410 `gallery_closed`**; the studio's own
preview and every photo are untouched. The worker warns the owner 7 days ahead once. Existing events have no window.

**Per-event add-ons.** `POST .../billing/checkout` `{kind: "event_addon", addon: "keepsake"|"sponsor", event_id}`; invoice kind
`addon`; Sponsor Strip is needed to add sponsors (founders exempt). Darkroom: `POST .../billing/darkroom` (stored,
`GET /api/admin/darkroom`, `POST /api/admin/darkroom/{id}/handled`). Free workspaces per owner: platform setting
`free_workspace_limit` (402 `plan_limit`, what `workspaces`).

A **suspended** workspace answers **423 `workspace_suspended`** to the same writes plus new share links;
its public portfolio answers 404 and leaves the sitemap. **Billing never deletes or hides data.** An
expired, past-due or suspended workspace can still view and download everything. The byte quota is a
separate storage safety and is unchanged.

Permissions: `billing.view`, `billing.manage` (owner-first, grantable to admin, never held by
collaborator or organizer). Without `billing.view` the Subscription page shows a usage-only view.

## 3. Lifecycle (`app/billing/lifecycle.py`, worker step every 10 minutes)

`active` -> period end -> `past_due` (grace days, default 7, platform setting) -> `expired` (Pinhole
limits). Cancel-at-period-end ends the plan at the period end without grace. A reminder is sent before the period ends, and (22.4) two more during grace: half way and on the last
day. A live automatic payment gets two extra days before the plan counts as unpaid. Unpaid orders older
than the stale window are voided. Event Pass windows end on their own date.
The sweep never touches photos.

## 4. Gateway (`app/billing/gateway.py`)

| Provider | Behaviour |
|---|---|
| `none` (default) | Checkout answers `503 payments_not_configured`; the portal says so. |
| `fake` | Development and tests only; **refused when the environment is production**. Checkout kind `simulated`; the portal shows "SIMULATED - no money moves" and the invoice says so. |
| `razorpay` | Active only when all three keys are set. HMAC-SHA256 over the raw body, constant-time compare on `X-Razorpay-Signature`. The portal opens Razorpay's own payment window (22.4). **Never called; live: NOT RUN, waits for the owner's test keys.** |

Checkout: `POST /api/workspaces/{org}/billing/checkout` -> `{invoice, checkout: {kind, order_ref, key_id?}}`.
An order is an **unnumbered `open` invoice**; it is numbered only when paid. Webhook:
`POST /api/billing/webhook/{provider}` (public; signature first; idempotent through `payment_event
(provider, event_id)`; wrong amount = not applied; unknown event = 200 ignored). Only ids and amounts are
stored. **No card data is ever stored or seen**: checkout is gateway-hosted.

### 4.1 Automatic payment (22.4, `app/billing/autopay.py`)

* A mandate (`gateway_subscription`) is made for one plan, period and amount. It can be asked for at
  checkout, or turned on later for a running paid period (first charge on the day the period ends).
* States: `created` -> `active` -> `retrying` -> `halted`; `cancel_pending` -> `cancelled`; `completed`.
  Stopping is recorded first and sent to the gateway after; the worker repeats it until the gateway answers.
* A charge is applied once (by payment id), only for the agreed amount. A charge that arrives after the
  mandate was stopped is kept as money received, changes no plan, and tells the workspace owner.
* One way of paying at a time: a new mandate, a one-off plan purchase, "do not renew", an administrator's
  plan change or suspension, and workspace deletion all stop the older mandate.
* Above Rs 15,000 the bank asks for approval each time and UPI autopay is refused; the portal says so.

### 4.2 Refunds (22.4, `app/billing/refunds.py`)

Full or partial, through the gateway the money came by. The row is committed before the call, with its id
as the idempotency key, so a lost answer is repeated safely and never paid twice. A platform refund that
the gateway confirms makes a (part) credit note; a failed one makes none; refunds made in the gateway's
dashboard are picked up from the webhook. A refund never changes the plan by itself.

### 4.3 A studio's own account (22.4, `app/billing/studio.py`)

Each studio may connect its own Razorpay. Key secret and webhook secret are encrypted with
`AFM_ENCRYPTION_KEY` and never returned. Only an owner may change them, with the password typed again.
An issued INR invoice with a balance gets "Pay now" on `/d/<secret>`; the money goes to the studio, the
platform never holds it. A payment counts only with the gateway's signature and, from the browser, after
the gateway says it was captured; it is written once as a CRM payment with method `online`, which cannot
be deleted, only refunded. Money that arrives for a voided or already paid invoice is still recorded and
the studio is told.

## 5. Invoices (`app/billing/invoices.py`)

* Number `EL/INV/2026-27/000001` per Indian financial year (April start), gap-free under an advisory
  lock; credit notes use series `CN`. Printable page in the portal; **no server-made PDF**.
* Tax: 18% (platform setting). Same state as the supplier -> CGST + SGST (an odd paisa goes to SGST);
  otherwise IGST. State comes from the first two characters of a **checksum-valid GSTIN** or the chosen
  state. The customer's billing profile is copied into the invoice when it is created; **an issued
  invoice is frozen**: it is voided and credited by a credit note, never edited.
* Until the supplier's name, GSTIN and address are set (admin console) every invoice says it is **a
  layout draft, not reviewed by a chartered accountant and not a certified tax invoice (D19)**. A
  simulated invoice also says no money moved.
* **Offline payment collection (`0024`, platform admin only)**: `billing_invoice` tracks `payment_channel`
  (`gateway | bank | upi | cash | cheque | card | other`), `payment_details` (`JSONB` storing UTR/ref,
  UPI VPA/app, bank/transfer mode/last-4, cheque #, card network/last-4, payer name/contact, received date,
  internal admin notes), and `collected_by`. No full card numbers, CVVs, PINs, or full bank account numbers
  are ever requested or stored. Customer-facing invoice endpoints expose channel/reference details while
  stripping admin-only keys (`notes`, `payer_contact`, `account_last4`, `branch`).

## 6. API

Workspace (`/api/workspaces/{org}/billing`, `billing.view` unless noted): `GET ""` (plan, limits, usage,
passes, gateway, `can_manage`), `GET|PUT /profile` (put: manage), `POST /checkout` (manage; kinds
`subscription`, `addon`, `pass`), `POST /simulate/{invoice}` (fake only), `POST /cancel`, `POST /resume`,
`POST /passes/{id}/activate`, `GET /invoices` (light rows: no line items or addresses, plus `description`,
`payment_channel`, `payment_ref`, safe `payment_details`; accepts optional `?paginated=true&offset=&limit=`
returning `{total, items}`), `GET /invoices/{id}`. Public: `POST /api/billing/webhook/{provider}`.

Platform administration (`/api/admin`, **404 for anyone without the flag**):
* Overview & directories: `GET /overview` (workspaces, users, occupied vs allotted B2 storage capacity, MRR estimate, workers),
  `GET /workspaces` (filters `q`, `plan`, `suspended`, `sort`), `GET /workspaces/{org}`,
  `GET /users`, `GET /users/{id}`, `POST /users/{id}/{account-type|status}`,
  `GET /operations`, `GET /audit`, `GET /storage`, `PUT /storage/caps`, `GET /storage/users`.
* Workspace interventions: `POST /workspaces/{org}/{plan|limits|extend|passes|suspend|unsuspend}`.
* Offline collection & invoices (platform admin only):
  * `POST /workspaces/{org}/record-payment` (supports `kind`: `subscription | addon | pass | manual`, `collect_now`
    paid vs open order, and structured `channel` + Bank/UPI/Cash/Cheque/Card metadata),
  * `POST /invoices/{id}/{mark-paid|void|credit-note}`, `GET /invoices/{id}`,
  * `GET /invoices` (filters `org_id`, `q`, `state`, `channel`, `kind`; returns `{total, summary, items}`).
* Catalogue, settings & webhooks: `GET /plans`, `PUT /plans/{key}`, `GET|PUT /settings`,
  `GET /webhooks` (accepts optional `?paginated=true&provider=&state=&q=&offset=&limit=` returning `{total, items}`).
**Every mutation needs a `reason` (3+ characters), is audited as `admin.*`, is rate limited, and workspace-scoped actions are shown to the workspace owner in Activity as "Platform support".**

Added in 22.4: `POST /checkout` takes `autopay` (subscriptions); `POST /checkout/confirm`
`{invoice_id?, subscription_ref?, payment_ref, signature}` -> `{state: paid|waiting|authorised, invoice?}`;
`POST /autopay/on`, `POST /autopay/off`, `POST /autopay/simulate` (fake only). The overview carries
`autopay` and `autopay_ask_above_paise`. Admin: `POST /invoices/{id}/refund` `{amount_paise?, reason}`;
`credit-note` takes `amount_paise` too; invoice detail carries `credited_paise`, `refundable_paise`,
`refunds`. Studio: `GET|PUT /crm/gateway`, `POST /crm/gateway/remove`, `POST /crm/payments/{id}/refund`
under `/api/workspaces/{org}`; public `POST /api/doc/{token}/pay`, `.../pay/confirm`, `.../pay/simulate`
(fake only) and the webhook `POST /api/billing/studio/{hook_id}`.

Account mail (`/api/auth`): `POST /verify-email/send`, `POST /verify-email`, `POST /forgot-password`
(same answer for every address), `POST /reset-password` (204; signs out everywhere).

Approval queue and poster (`/api/events/{id}`): `GET /review`, `POST /review/approve`,
`POST /review/reject`, `GET|PUT /poster-design`.

## 7. Platform administrator

`app_user.is_platform_admin` is set **only** from the server command line; there is no API to set it.
`python -m app.cli admin grant|revoke|list --email ...` works on existing accounts.
`admin create --email ... --name ...` makes a new administrator account with no workspace,
already marked as e-mail confirmed; it refuses an address that already has an account. The password is
typed twice at a prompt (`--password-stdin` for scripts), never passed as an argument. The flag opens `/api/admin/*` and **nothing
else**: it does not make the person a member of any workspace, and a test asserts `load_membership` is
unchanged. There is no re-authentication prompt (reason + audit only).

What the console shows:

* **Workspaces**: plan, state, usage counts and storage bytes, and the member list (name, e-mail,
  account type, role, permissions, number of assigned events).
* **Users** (every account): name, e-mail, account type, confirmed or not, active or disabled, open
  session count, workspaces with plan, role and permissions, and files and bytes uploaded.
* **Invoices**: billing details and, for offline payments, the recorded payer, reference and notes.
* **Operations and storage**: workers, queues, mail states, the `admin.*` audit log, bytes by provider
  and by user.

Money figures (collected, paid this month) include offline payments and leave out simulated ones.

Storage capacity: `used_pct` is use of the provider's cap (of the disk when there is no cap),
`disk_used_pct` is the server disk (local storage only), `free_bytes` is never more than the disk has
left, and `alert_level` follows the worse of the two (75% warn, 90% critical). The worker mails each
platform administrator at most once a day per level when the default provider reaches it, if a mail
server is set up. Studios are not told, and no upload is refused because of a cap.

It never shows photos, faces, guests, clients, CRM or portfolio content.

What it can do to an account: change the account type, and disable or re-enable it (disabling signs the
account out everywhere; administrators cannot disable themselves). Both need a reason and are written to
the admin audit log. They are not workspace actions, so they do **not** appear in any workspace's
Activity.

## 8. Account mail

Timed tokens (`mailtokens.sign_timed / verify_timed`): the expiry is inside the MAC; verify tokens are
bound to the e-mail address (48 hours), reset tokens to the current password hash so a link works **once**
(1 hour). Links carry the token in the `#fragment` and the portal removes it from the address bar. Billing
mail (and billing notifications by e-mail) goes only to a **verified** address; the bell still tells the
owner. Receipts are never merged or dropped by the one-mail-per-minute gap. Delivery works only once an
SMTP provider is configured (D10); until then the portal says so.

## 9. Not built (also in `MASTER_PENDING_ITEMS.md`)

Live Razorpay or any real payment (waits for the owner's test keys); Original Vault and own domain (see B20);
server-made invoice PDFs;
certified GST invoicing; hiding galleries when an Event Pass ends (the pass stops
shielding its event, so the event's photos count against the plan again; if the plan is full, new uploads
are refused, and nothing is hidden or deleted).
