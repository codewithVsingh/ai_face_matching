# Deploying EventLens (one server, Docker Compose)

This folder is the **ready-to-deploy** package from Phase 23. Nothing here has been run on a real server yet:
it was exercised end to end on one development PC (see `docs/phases/PHASE_23_COMPLETION_REPORT.md` for what was
and was not verified). Read `docs/runbooks/PHASE_23_GO_LIVE_CHECKLIST.md` before pointing real customers at it.

## What runs

| Service | What it does | Reachable from outside |
|---|---|---|
| `web` | Caddy: HTTPS (Let's Encrypt), security headers, the portal files, sends `/api/*` and `/p/*` to `api` | ports 80 and 443 only |
| `api` | the FastAPI server (2 workers by default) | no |
| `worker` | face processing, mail and messages, scheduled jobs | no |
| `migrate` | runs database migrations once at each start, then exits | no |
| `db` | PostgreSQL 17 with pgvector | no |
| `clamav` | malware scanning of uploads | no |
| `monitor` | `afm ops watch`: health checks, one alert when something breaks and one when it recovers | no |
| `backup` | nightly dump, 30-day retention, weekly restore drill, optional off-site copy | no |

Only `web` publishes ports. Everything else lives on the private compose network.

## First install

1. **Server**: a Linux machine with Docker Engine and the Compose plugin; 4 CPU cores, 8 GB RAM, and disk for the
   database, backups and the ClamAV signatures (photos live in the object-storage bucket, not on this disk).
2. **DNS**: an `A` (and `AAAA`) record for the platform address (`AFM_DOMAIN`) pointing at the server. Open ports 80 and 443.
3. **Environment file**: `cp deploy/.env.production.example deploy/.env.production`, then fill in every line marked
   REQUIRED. Generate each secret with `python -c "import secrets; print(secrets.token_urlsafe(48))"`.
   **Keep a copy of this file away from the server**, above all `AFM_ENCRYPTION_KEY` (studios' stored payment keys
   become unreadable without it) and `AFM_REGISTER_KEY` (signs the deletion register).
4. **Photo bucket**: a production Backblaze B2 bucket with a restricted key, and your address in its CORS rules
   (the browser uploads straight to the bucket). Do not reuse the test bucket.
5. **Build and start**:
   ```
   docker compose -f deploy/docker-compose.prod.yml --env-file deploy/.env.production build
   docker compose -f deploy/docker-compose.prod.yml --env-file deploy/.env.production up -d
   ```
   The stack refuses to start with a development secret, a missing required value, or a docs page switched on
   (`app/web_security.py`). `docker compose ... ps` should show every service healthy after a couple of minutes
   (ClamAV needs time to load its signatures on the first start).
6. **First administrator** (the only way to create one; it is never available through the website):
   ```
   docker compose -f deploy/docker-compose.prod.yml --env-file deploy/.env.production run --rm api afm admin create --email you@your-domain --name "Your name"
   ```
   It asks for the password. Then sign in at `https://<AFM_DOMAIN>/` and set up the second factor (one-time codes); if the phone and recovery codes are lost, `afm admin totp-reset --email ...`.
7. **Check it**: `https://<AFM_DOMAIN>/healthz` answers `ok`; `docker compose ... exec api afm ops check` lists every check as `ok`.

## Updating

```
git pull
docker compose -f deploy/docker-compose.prod.yml --env-file deploy/.env.production build
docker compose -f deploy/docker-compose.prod.yml --env-file deploy/.env.production up -d
```

`migrate` runs first and the API only starts after it succeeds. **Take a backup first** (below). Migrations are
additive; rolling back means restoring the backup into a new database, not running migrations down.
Set `AFM_VERSION` to the date or git hash so older images stay available for a quick rollback of the code.

## Backups, restore and the drill

* The `backup` service writes `/backups/afm_<UTC time>.dump` every day at `BACKUP_HOUR_UTC`:30 (default 21:30 UTC = 03:00 India),
  checks it can be read, records a SHA-256 and a copy of the deletion register. Files older than `BACKUP_RETENTION_DAYS` (30) are deleted,
  but the newest 7 are always kept.
* After the Sunday backup, and whenever no drill has ever succeeded, it restores into a scratch database and compares the
  PostgreSQL version, pgvector and row counts with the live database. **A backup that has never been restored is not a backup:**
  `afm ops check` shows `restore_drill: warn` until the first drill passes and `fail` if the last drill failed.
* **Off-site copy**: set the `BACKUP_S3_*` values (a second bucket with its own key) and `AFM_BACKUP_OFFSITE_EXPECTED=true`.
  Without it, the backups live on the same machine as the data and do not survive losing the server. This path was only tested
  against a local S3 stand-in, not a real bucket.
* **Restore** (into a NEW database only; it refuses to overwrite one):
  ```
  docker compose ... exec backup restore.sh /backups/afm_<time>.dump afm_restored
  ```
  Then point the stack at it (or swap names while the stack is stopped). Photos are in the bucket and are not part of the dump;
  the deletion register must be restored too so deleted photos are not resurrected.
* Run the drill by hand any time: `docker compose ... exec backup restore-drill.sh`.

## Monitoring and alerts

* `afm ops check` (inside `api`) checks the database and pgvector, migrations, the worker heartbeat, stuck outgoing messages, disk space,
  backup age, restore drill, off-site copy and ClamAV. `monitor` runs it every 5 minutes (`AFM_MONITOR_SECONDS`).
* Set `AFM_ALERT_WEBHOOK_URL` (ntfy, Slack, Discord, Healthchecks, any URL accepting a JSON POST) to be told once when something fails
  and once when it recovers. Treat the address as a password.
* **Also add an outside uptime monitor** on `https://<AFM_DOMAIN>/healthz` (UptimeRobot, Better Stack, etc.). If the whole server dies,
  the `monitor` container dies with it and cannot tell you.
* Logs: every service uses the json-file driver with rotation (20 MB x 5 files). `docker compose ... logs -f api`.

## A studio's own domain (optional)

1. Choose a host name for the server's front door, e.g. `sites.example.com`, with an `A` record to this server. Set
   `AFM_CUSTOM_DOMAIN_TARGET=sites.example.com` and `AFM_INTERNAL_TOKEN` (32+ characters) and restart `api` and `web`.
2. A studio on a plan with the own-domain feature enters its domain under Portfolio > Address, and is shown the DNS record to create
   (a CNAME to the target). The portal says `Waiting for DNS` until the record is seen, then `Live`.
3. Caddy asks the API before it requests a certificate for any unknown host (`/internal/domain-ok`), so nobody can make the server
   request certificates for domains it does not host. Only the portfolio pages are served on a studio's domain; the app, the API
   and `/healthz` are not.
4. Let's Encrypt limits certificates per week; many new domains at once may have to wait.
5. If you put a CDN or another proxy in front (Cloudflare etc.), the studio's DNS record then points at the CDN, not at you, and the
   "Waiting for DNS" check cannot confirm it. Not tested.

## The desktop app's updates

Put the three files (`latest.json`, `latest.json.sig`, `EventLens-<version>.exe`, made by `desktop/winbuild/make_release.py`) into the
`desktop_updates` volume, for example
`docker run --rm -v <project>_desktop_updates:/d -v "$PWD":/s alpine cp /s/latest.json /s/latest.json.sig /s/EventLens-1.0.0.exe /d/`.
Caddy serves exactly those names, read-only, and nothing else from that folder. The app trusts only files signed by your release key;
**back up the private release key** (it exists on one PC only).

## Rotating secrets

* `AFM_SECRET_KEY`: invalidates mailed links and sessions (everyone signs in again). Do it after any suspected leak.
* `AFM_ENCRYPTION_KEY`: **do not change** without re-entering every studio's payment keys and one-time-code setup; they cannot be read with a new key.
* `AFM_REGISTER_KEY`: keep the old key to verify old register entries.
* Database password: change in `.env.production` and in the database (`ALTER USER`), then restart.
* Cloud keys (B2, Brevo, Razorpay): create the new key, put it in `.env.production`, `up -d`, then delete the old key at the provider.

## Things this package does not do

No auto-scaling, no second server, no managed database, no CDN, no web application firewall, no intrusion detection. One server is the
design for the first customers; the go-live checklist lists what to add as it grows.
