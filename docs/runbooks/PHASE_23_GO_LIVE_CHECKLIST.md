# Go-live checklist (Phase 23)

Nothing below is ticked: Phase 23 produced a deployable package, not a deployment. Tick items as you do them. "Owner" items need a person
or a purchase; "Run" items are commands from `deploy/README.md`.

## 1. Before the server exists

- [ ] Buy or choose the server (4 cores, 8 GB RAM, SSD; photos go to the bucket). Owner.
- [ ] Domain bought; `A`/`AAAA` record for the platform address points at the server. Owner.
- [ ] Production Backblaze B2 **plan and bucket** (not the test bucket), restricted application key, CORS rule for the platform address (P22A-5, D20). Owner.
- [ ] A **second** bucket with its own key for off-site backups. Owner.
- [ ] Brevo account: verified sender domain (SPF, DKIM, DMARC), API key; WhatsApp number and template approval; India DLT registration for SMS. Owner.
- [ ] Razorpay: account and KYC for live use (studios connect their own accounts, the platform's account bills subscriptions). Owner.
- [ ] Lawyer reviews the privacy notice, terms, consent text, retention periods (D3, D8, D14 to D16, D18). Owner.
- [ ] Accountant confirms GST handling and invoice numbering (D19). Owner.
- [ ] Code-signing certificate for the Windows installer (otherwise SmartScreen warns). Owner.
- [ ] Back up `C:\Users\Vikas\.eventlens-release\release_ed25519.pem` (the desktop update signing key; the only copy). Owner.

## 2. Install (see `deploy/README.md`)

- [ ] `deploy/.env.production` filled in; a copy stored away from the server (password manager), including `AFM_ENCRYPTION_KEY` and `AFM_REGISTER_KEY`.
- [ ] `build` and `up -d` succeed; every service healthy; `https://<domain>/healthz` ok.
- [ ] `afm ops check` shows no `fail` and no `warn` (restore drill warns until the first drill has run: trigger it by hand once).
- [ ] First administrator created; second factor set up; recovery codes stored.
- [ ] Certificate is a real one (browser shows the lock), `curl -I` shows the security headers (HSTS, CSP, nosniff, Referrer-Policy, Permissions-Policy).
- [ ] `/docs`, `/openapi.json` and `/internal/*` return the portal page, not the API.

## 3. Prove the safety nets

- [ ] Run `backup.sh` by hand; the file appears; run the drill; it says `ok` and `afm ops check` shows `restore_drill: ok`.
- [ ] Off-site copy: the `BACKUP_S3_*` values set; the object appears in the second bucket (**never tested against a real bucket**).
- [ ] Restore the newest dump into a new database on a **different** machine and start the stack against it once. Photos load (they come from the bucket).
- [ ] Alert address set; stop `clamav` for a minute, you receive "fail", start it, you receive "recovered".
- [ ] Outside uptime monitor on `/healthz`; test by stopping `web`.
- [ ] Disk alert threshold understood (`afm ops check` warns below 15% free, fails below 5%).

## 4. Prove the product (real keys, test mode first)

- [ ] Brevo: one real e-mail, one SMS, one WhatsApp message to your own address and number (keys step).
- [ ] Razorpay **test** keys: checkout window, recurring charge, refund, one studio client payment (keys step).
- [ ] Print the QR poster and scan it with a real phone (D6).
- [ ] Upload a real consented photo set; check face matching with your chosen threshold (D1) and culling thresholds (D17).
- [ ] Open a portfolio, a gallery and a guest link on a real Android and a real iPhone.
- [ ] Own domain: a spare domain pointed at the target shows `Live` and serves over HTTPS (**never tested with a real certificate or real DNS**).
- [ ] Install the desktop app on a clean Windows PC, sign in, upload, update to a newer release.

## 5. Security and compliance

- [ ] Independent penetration test (not done; the internal review is in the completion report). Owner.
- [ ] `pnpm audit --prod` and `pip-audit` repeated on the day of release.
- [ ] Backup retention stated publicly equals `BACKUP_RETENTION_DAYS` (D8-P7); where the deletion register lives and who holds the key written down.
- [ ] Switch live payments only after the above, in a separate step, with a small real payment you can refund.

## 6. Day two

- [ ] A named person receives the alerts and knows the restore command.
- [ ] Calendar reminder: quarterly restore drill on a second machine; yearly secret rotation; renew the code-signing certificate.
- [ ] Capacity: repeat `deploy/loadtest/loadtest.py` against the real server (see `PHASE_23_LOAD_TEST.md`); the numbers measured on a development PC are not a promise.
