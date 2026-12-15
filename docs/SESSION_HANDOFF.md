# Session handoff (updated 2026-12-15, end of Phase 14; Phase 14 is committed locally as `e970bd3` and NOT pushed; Phase 13 is `30442bb`, Phase 12 `cedff21`, threshold 0.40 `39b7a3e`)

Read this first if you are a new assistant session (or person) picking the project up. It is the shortest accurate picture of where the work stands. Details live in the files it links to.

## 1. What this is

An event photo platform: a guest opens a link or QR code, takes a selfie and gets back **their** photos from that event; photographers/studios manage workspaces, events, albums, uploads, team and access.
Learning/portfolio first, commercial later. Repo `D:\qa_learning\Event_Photo_Platform\ai_face_matching` (remote `codewithVsingh/ai_face_matching`, branch `main`). Competitor screenshots in `D:\qa_learning\Event_Photo_Platform\Snapshare_All_39_Screenshots` are a functional/visual reference only: never copy their branding, photos or code.

| Part | Tech | Port |
|---|---|---|
| `backend/` | FastAPI, SQLAlchemy 2, Alembic, PostgreSQL 17 + pgvector, worker process | API 8000 |
| `portal/` | React + Vite + TypeScript + Tailwind v4, react-router, TanStack Query, vitest, pnpm | dev 5173 |
| `website/` | Astro static marketing site, **frozen until Phase 24** | 4321 |
| Docker | `afm_db` (Postgres, host port 54329), `afm_s3` (local S3-compatible substitute `pgsty/silo`, 127.0.0.1:19000; call it "local S3-compatible substitute", never "MinIO verified") | |

## 2. Where the work stands

Phases 0-6.5 done earlier. **Phase 07** (security foundation, deletion/revocation register D8, PostgreSQL rate limits, malware-scan plumbing) and **Phase 08** (portal shell, accounts, workspaces, roles, team, invitations, onboarding, notifications, settings) are **committed and pushed**: `51ee93f` (Phase 7), `a71631f` (Phase 8).
**Phase 09** (dashboard, event wizard/management, event control center, per-event assignment, optional Groq AI) is **committed and pushed** (`cf2e9a9`).
**Phase 10** (Smart Photo Drive) is **committed and pushed** (`2628f7c`, docs `624f62b`). **Phase 11** (premium guest portal: event home, shell, albums/folders, highlights, viewer, selected-photo downloads, help/privacy, photographer guest preview, optional PWA; unhide-bypass fix) is **committed and pushed (`5c6285a`)**; read `docs/phases/PHASE_11_COMPLETION_REPORT.md` first. Local dev database `afm` is at migration **0009** (head), applied on 2026-12-15 after a verified backup (`backups/afm_20261215-180059_rev0008_pre0009.dump`). Reports: `docs/phases/PHASE_07_COMPLETION_REPORT.md`, `PHASE_08_...`, `PHASE_09_...`. Central backlog: `docs/roadmap/MASTER_PENDING_ITEMS.md` (update it every phase; do not create new pending-item documents). Open owner decisions: `docs/OPEN_DECISIONS.md`.
**Phase 13** (QR Studio, share kit, Replace link; report `docs/phases/PHASE_13_COMPLETION_REPORT.md`) is committed and pushed; no migration.
**Phase 14** (e-mail delivery, notification e-mail copy, guest photo-removal requests, event-local guest e-mail alerts; report `docs/phases/PHASE_14_COMPLETION_REPORT.md`) is **built, tested (full regression run) and documented, committed locally as `e970bd3`, unpushed**; migration **0010** is applied to `afm` (backup `backups/afm_20261215-223716_rev0009_pre0010.dump`, scratch restore verified). **The owner's last instruction was: plan Phase 14, then it was implemented; end with STOP AFTER PHASE 14. Wait for the owner's next prompt (commit? push?); do not start Phase 15.** The next full regression is due after Phase 18.
Phase 14 owner decisions: guests get **event-local e-mail alerts only (no accounts, no biometrics kept)**; delivery is **plain SMTP** (honest "not set up" until `AFM_SMTP_*` and `AFM_MAIL_FROM_ADDRESS` are set; verified only against a local Mailpit, never a real provider); **WhatsApp stays click-to-chat**, no WhatsApp Business API. New owner items: **D10** (choose the SMTP provider and sending domain, SPF/DKIM/DMARC), **D11** (`.env.local` has `AFM_MATCH_THRESHOLD=0.45`, overriding the chosen 0.40; not touched).
**Phase 12** (AI delivery control center + evaluation tooling; report `docs/phases/PHASE_12_COMPLETION_REPORT.md`) is committed and pushed. `afm` still at 0009; no migration. D1 labelled run is done (see report section 10a); the owner chose `match_threshold` 0.40 (default in `app/faces/embedder.py`). ClamAV (docker `afm_clamav`) is installed and scanning is `required` locally; Groq is un-parked. Owner decisions recorded: HEIC/RAW deferred to Phase 20; multi-album per photo to Phase 15; no full regression until after Phase 14. Still waiting on the owner: confirming the Groq Free plan (P9-2, the key is parked in `.env.local`).

Roadmap (owner's revised plan): Milestone A = 08 accounts/shell, 09 dashboard/events (includes **event assignment for collaborators/organisers**, which Phase 08 deliberately lacks), 10 Smart Photo Drive; B = 11 guest portal, 12 AI delivery (+D1 accuracy test), 13 QR Studio, 14 guest accounts/notifications (e-mail/WhatsApp); C = 15 premium galleries, 16 proofing, 17 invitations/RSVP, 18 analytics; D = 19 CRM, 20 desktop uploader/culling, 21 portfolio, 22 billing/admin; E = 23 full certification and production; 24 marketing website last. Full text: `docs/roadmap/MASTER_IMPLEMENTATION_ROADMAP.md`.

## 3. Standing rules from the owner (binding)

**Process / speed**
- Phases 08+: build complete connected features; test only what changed (focused tests, `tsc`, one build, one short real-browser walkthrough). **Full backend + portal regression only after Phases 18, 22 and in 23 (Phases 10 and 14 ran).** Keep phases fast (earlier ones took hours and the owner objected).
- No default-off feature flags or `ENABLE_*` switches; finished features are on by default for authorised users and are in the navigation. Env vars only for real infrastructure and secrets. Keep real controls (authz, consent, entitlements, revoke, publish/unpublish). Missing external credentials must show an honest status and must not block unrelated features. Never present mocked/incomplete integrations as done (e.g. "Soon" nav items are disabled, not links).
- One concise `docs/phases/PHASE_NN_COMPLETION_REPORT.md` per phase (implemented, files, DB changes, focused test results, defects, decisions made without guidance, remaining work, separate verdicts for implementation / local integration / testing / security / deferred / production readiness) + update `MASTER_PENDING_ITEMS.md`. Update architecture/API/DB docs only when they change. No separate stabilisation phases.
- Each phase ends with "STOP AFTER PHASE NN" and waits. **Commit locally when a phase is done; push only when the owner says so.** Never force-push or rewrite history. Commit messages end with the `Co-Authored-By` line the session gives you.
- Destructive database operations, hosted changes, deployment and owner data need explicit authorisation. Before touching `afm`: verified `pg_dump` backup outside the repo (`D:\qa_learning\Event_Photo_Platform\backups\`), prove migrations on a disposable DB first. Do not reset `afm`. Stop only processes you started, by PID (the owner's Vite dev server on 5173 is theirs).
- When asking approval, end the message with the question in its own paragraph. Remind the owner of the open decisions below at phase starts, before any push, and before anything commercial.

**Privacy / product (never relax)**: a guest's selfie is never stored (raw request body, memory only); face embeddings are event-local and deletable; face models are YuNet + SFace only (InsightFace is non-commercial: benchmark only); AGPL repos (Immich, PhotoPrism, Ente, Photoview) are read-for-ideas only; log any copied MIT/Apache code in `docs/THIRD_PARTY_NOTICES.md`; face matching only ranks photos the guest may already see; website copy states only what the code does (no accuracy numbers, no legal-compliance claims, no prices).
**Secrets**: never print secrets, tokens or signed URLs; never `cat`/grep `.env`, `.env.local` unredacted (read values programmatically if needed, without printing). Tests and demos use synthetic data and `@example.com` addresses only.
**Public website**: untouched until Phase 24; its file-set hash must stay `44236a664d6c26240e86af9cabf923296f34a05152daed0e36f460db8d4f1819` (all files under `website/` except `node_modules`, `dist`, `.astro`, sorted, each `sha256sum`, then `sha256sum` of that list; 77 files).

## 4. Open owner decisions (keep reminding)

D1 consented-photo accuracy test (thresholds untuned) - D3 legal review of the consent notice - D5 tus resumable uploads (provider multipart may be enough) - D6 selfie camera on a real phone - backup retention period to state publicly - where the deletion register lives in production and who holds its key - ClamAV is installed locally and on; production still needs a managed scanner - authorise live IDrive e2 / Backblaze B2 certification (**no live cloud calls have ever been made**) - D7 provisional EventLens branding. Full list with phases: `docs/OPEN_DECISIONS.md` and `MASTER_PENDING_ITEMS.md`.

## 5. How to run it locally

```
# database + local S3 substitute (already created containers: afm_db, afm_s3)
docker start afm_db afm_s3
# API and worker (from backend/, venv at backend/.venv; settings come from .env.local, prefix AFM_)
.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
.venv\Scripts\python.exe -m app.worker
# portal
cd portal ; pnpm dev            # http://localhost:5173 (proxies /api to 8000)
# migrations
cd backend ; .venv\Scripts\python.exe -m alembic upgrade head
```
Tests: backend `cd backend ; .venv\Scripts\python.exe -m pytest <files> -q` (uses databases `afm_test`, `afm_test_mig` and `afm_test_mig10`, never `afm`; **never run two pytest sessions at once: they share `afm_test`**; `tests/conftest.py` pins `AFM_MATCH_THRESHOLD=0.40` and `AFM_MALWARE_SCAN_MODE=off` so your `.env.local` cannot change results; when adding a migration add its revision to `_at_revision` in `test_migration_0004.py`, and list new token-only guest routes in `PUBLIC_GUEST` of `test_phase7_isolation.py`); portal `cd portal ; pnpm exec vitest run <files>`, then `pnpm exec tsc -b` and `pnpm build`; lint `pnpm lint` (warnings only today), `ruff check app`.
QR Studio code: `portal/src/features/qr/` (layout, drawPoster, pdf, share, QrStudioDialog), `backend/app/api/grants.py` (`_revoke`, `replace_grant`).
AI Delivery code: `portal/src/pages/app/EventAIDelivery.tsx`, `backend/app/delivery.py`, `backend/app/api/ai_delivery.py`; evaluation: `backend/app/faces/evalkit.py`, `scripts/eval_events.py` (outputs in gitignored `data/eval/`; contain real people's face data: never view, commit or share).
Guest portal code: `portal/src/pages/guest/`, `portal/src/features/guest/` (viewer, PWA, theme), `portal/src/guest.css`, `portal/public/{sw.js,manifest.webmanifest,icons}`; backend `app/guest_view.py`, `app/api/{guest,guest_exports,guest_preview,highlights}.py`.
Baselines (last full runs, Phase 14): **824 backend tests passed** (whole suite, about 14 minutes, run alone) and **264 portal tests passed** (19 files).
E-mail code: `backend/app/{mailer,mailtext,mailtokens,outbox,alerts,removals}.py`, `app/api/{email_status,removal_requests,guest_extras}.py`, worker loops in `app/worker.py`; portal `src/pages/app/EventRequests.tsx`, `src/features/guest/{AlertsCard,NewPhotosBanner,RemovalDialog}.tsx`, `src/pages/guest/GuestAlerts.tsx`, the E-mail delivery card in `src/pages/app/Account.tsx`. To try e-mail locally run a throw-away Mailpit (`docker run -d --name mailpit -p 127.0.0.1:11025:1025 -p 127.0.0.1:18025:8025 axllent/mailpit`) and start the API and worker with `AFM_SMTP_HOST=127.0.0.1 AFM_SMTP_PORT=11025 AFM_SMTP_SECURITY=none AFM_MAIL_FROM_ADDRESS=noreply@example.com AFM_PUBLIC_URL=<portal url>`; never point it at a real provider with real addresses without the owner's go-ahead.
Operator CLI: `python -m app.cli ...` (`register status|backfill|reconcile|verify`, `storage ...`). The existing demo account is `demo@eventlens.dev`; its password is in the owner's local config, not in the repo.
The API and worker that were running at the end of the session were started by the previous assistant session; they may no longer be running.

## 6. Architecture notes you will need

- **Auth/sessions**: cookie sessions, argon2id; staff sessions are checked against the deletion/revocation register so a restored old backup cannot revive revoked sessions. CSRF origin check in `SecurityMiddleware` (`web_security.py`); dev allows `localhost` and `127.0.0.1` interchangeably.
- **D8 register** (`app/register.py`, `reconcile.py`): HMAC-signed JSON files in `AFM_REGISTER_DIR`, spool fallback `AFM_REGISTER_SPOOL_DIR` when the directory is unwritable; guests are fail-closed (gate) if the register and DB disagree; the worker reconciles every 30 s. Runbook: `docs/runbooks/PHASE_07_REGISTER_RECOVERY_AND_MIGRATION.md`.
- **Workspaces/roles (Phase 8)**: roles `owner, admin, photographer, collaborator, organizer`; capability matrix in `backend/app/permissions.py`, enforced server-side (403 inside your workspace, 404 for others'). The portal sends `X-Workspace-Id`; no header = all the caller's workspaces. Permanent deletion is owner-only. Invitations are copy-links (random token, SHA-256 stored, 7 days, single use, bound to the invited e-mail); since Phase 14 an invitation e-mail is also queued when mail is set up. Logo stored in the DB. New workspaces start with onboarding `pending`; existing ones are `completed`.
- **Portal**: app shell in `portal/src/components/layout/AppLayout.tsx` (nav plan in `NAV`), active workspace logic in `portal/src/lib/workspace.tsx`, styles `portal/src/shell.css` + `workspace.css`, UI primitives in `portal/src/components/ui/`. Events list lives at `/app/events`; `/app` is Home.
- **Storage**: provider-independent adapters (`backend/app/storage/`), direct-to-storage uploads, quotas, trash; docs `docs/architecture/STORAGE_ARCHITECTURE.md`. DB schema and API contract docs: `docs/architecture/DATABASE_SCHEMA.md`, `API_CONTRACTS.md`.
- Gotchas: routers are wrapped (`_IncludedRouter`), enumerate routes through `app.openapi()["paths"]`; `get_settings()` is `lru_cache`d; Alembic constraints use a naming convention (e.g. `ck_membership_role_valid`); Windows checkout shows LF/CRLF warnings (harmless); keep `ruff format` away from old Phase 6.x scripts.

## 7. Suggested first moves for a new session

1. Read this file, `docs/phases/PHASE_10_COMPLETION_REPORT.md` and `docs/roadmap/MASTER_PENDING_ITEMS.md`.
2. `git status` and `git log --oneline -5` (expect HEAD `e970bd3` or later; Phase 14 is committed locally and unpushed until the owner says so).
3. Do **not** start Phase 15 until the owner gives the prompt; when they do, apply section 3. Photo Drive code: `portal/src/features/drive/`, `portal/src/features/upload/`, `backend/app/drive.py`, `backend/app/api/drive.py`.
