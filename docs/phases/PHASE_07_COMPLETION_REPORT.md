# Phase 07 - Security foundation and backend hardening: completion report

Date: 2026-12-15. Base commit `233ec20`. **Nothing is committed or pushed (your instruction); nothing is staged.**
Dev database `afm` is untouched (still revision 0004). Your running API/worker were not restarted.

Evidence legend used throughout: **[built]** implemented, **[local]** verified by automated tests/drills on this machine,
**[ext]** needs something outside this machine, **[untested]** production behaviour not exercised.

## Verdicts (given separately, as asked)

| Area | Verdict |
|---|---|
| Local security engineering | **PASS WITH CONDITIONS** (conditions below) |
| Authentication / authorization | **PASS** (local) |
| API and resource protection | **PASS WITH CONDITIONS** (per-IP ceiling is per process; no load test; scanner off by default) |
| Backup / deletion reconciliation (D8) | **PASS** locally (full 10-step drill); production placement of the register is an owner/Phase 23 matter |
| Privacy foundation | **PASS WITH CONDITIONS** (draft only; D3 legal review pending; backup-retention durations undecided; guest-request workflow not built) |
| Database migration readiness (0005) | **READY** (prepared, tested on disposable DBs) - **HOLD on applying to `afm` until you approve** |
| Backend regression | 622 tests: **621 collected in the single full run: 620 passed, 1 failed** (a test-isolation defect in my own new test, fixed; the four Phase 7 files re-run: 68 passed); 1 test added after collection passes in that re-run. Details in section 10 |
| Portal regression | **141 / 141 passed**, `tsc -b` clean |
| Cloud security (IDrive e2 / B2, real bucket policy, CORS, encryption, versions) | **NOT VERIFIED** (no live call made) |
| Production readiness | **NOT READY** |
| Website preservation | **PRESERVED** (hash `44236a66...f1819`, 77 files, `git status website` empty) |

**Conditions for PASS WITH CONDITIONS:** (1) migration 0005 must be applied to `afm` before the new code runs on it;
(2) malware scanning is built but **off and no scanner is installed** - uploads are not antivirus-scanned until you enable it;
(3) the register must live on separate, append-only storage in production; (4) a real-provider security check and an
independent penetration test have not happened.

---

## 1. Implementation summary

Seven areas, all additive to the Phase 6/6.5 design (no framework change, no Redis, no new runtime dependency):

1. PostgreSQL-backed rate limiting replacing the in-memory per-process limiters.
2. Web-edge hardening middleware: CSRF/Origin check, security headers + CSP, no-store, body-size limits, optional CORS, per-IP ceiling, unsafe-config refusal.
3. Resource safeguards: scratch-disk guard, per-workspace finalize cap, export caps, upload/URL/download limits.
4. **D8 deletion/revocation register**, fail-closed guest gate and reconciliation (worker + CLI).
5. Malware-scan integration (ClamAV `clamd` client) with quarantine, fail-closed.
6. Local S3 dev credential rotation; storage-security review and runbooks.
7. Verification: 69 new tests (68 + 1 migration), OpenAPI-driven IDOR sweep, mutation checks, D8 restore drill, dependency and secret scans.

Baseline review: existing posture was already solid (argon2id with timing equalisation, hashed session tokens, HttpOnly/SameSite
cookies, 404-not-403 membership joins, `visible_asset_filter`). Gaps found are in section 3.

## 2. Implemented controls

| Control | Where | Status |
|---|---|---|
| Rate limits (login, registration, guest entry/search, grant password, classic upload, upload initiate / part URLs / complete, staff original + signed link, guest photo + download, ZIP create + download) | `app/ratelimit.py`, endpoints | [built][local] |
| Shared across API processes (PostgreSQL), HMAC-keyed buckets, no IP/e-mail stored, atomic count-then-judge, sweep by worker | `rate_limit_counter` | [built][local] (cross-process + concurrency tests) |
| One 429 shape + `Retry-After` | `RateLimited` handler | [built][local] |
| CSRF: Origin/Referer/`Sec-Fetch-Site` on unsafe methods | `app/web_security.py` | [built][local] |
| Security headers, CSP, `no-store` on `/api/`, HSTS when cookies are Secure | same | [built][local] |
| Body limits by header **and** while streaming (JSON 1 MiB; upload; selfie) | same | [built][local] |
| CORS off unless `AFM_CORS_ORIGINS`; wildcard refused | `config.py`, `main.py` | [built][local] |
| `/docs`, `/openapi.json` only in dev; non-dev refuses default secret / missing register key / http `public_url` | `main.py`, `validate_runtime_config` | [built][local] |
| Session fixation hygiene (old session retired on login), logout/expiry/revocation/deactivation tests | `api/auth.py` | [built][local] |
| Per-process per-IP ceiling (`api_ip_per_minute`, default 6000) | `web_security.py` | [built][local] |
| Scratch-disk guard (503), per-workspace concurrent finalize cap, active-ZIP caps | `resources.py`, `uploads.py`, exports | [built][local] |
| D8 register + gate + reconcile + CLI | `register.py`, `reconcile.py`, `guest_deps.py`, `cli.py` | [built][local] |
| Malware scanner client, quarantine, fail-closed, staff download of quarantined original refused (409) | `scanning.py`, `worker.py` | [built][local with a fake clamd]; real ClamAV [ext] |
| Owner-only permanent deletion, revoked links dead, guest/staff cookie separation, tenant/event isolation | existing + tests | [local] |

### Rate-limit table (defaults; override with `AFM_RATE_LIMIT_OVERRIDES='{"name":"max/window_s"}'`)

Failure-style: login 5 failures / 15 min (per account+IP hash); guest entry 20 / 15 min per IP; grant password 10 / 15 min per grant; search 60 / h per IP.
Request-style (`DEFAULT_LIMITS`): register, `auth.any`, `guest.enter`, `upload.classic`, upload initiate / URLs / complete, `asset.file`, `asset.link`,
`guest.file` 600/min per guest session, `guest.download` 120/min, `export.create` 10/h per user or guest session. Exact numbers: `app/ratelimit.py`.

## 3. Vulnerabilities found and resolved

| # | Finding | Severity | Resolution |
|---|---|---|---|
| V1 | No CSRF / Origin check (only SameSite=lax) | High | Origin/Referer/Fetch-Metadata check, 403 `csrf_origin`; tested incl. login-forgery |
| V2 | No security headers/CSP/no-store | Medium | Added on every response |
| V3 | Rate limiters in memory, per process, lost on restart; registration unthrottled | High | PostgreSQL counters; registration throttled |
| V4 | No request-body limits except the upload cap (large JSON/selfie bodies) | Medium | Header + streamed limits (413) |
| V5 | OpenAPI/docs exposed in every environment; default secret accepted anywhere | Medium | Dev only; non-dev refuses unsafe config |
| V6 | Restoring an older backup resurrects deleted photos, revoked links, withdrawn consent, ended sessions (D8) | **High (privacy)** | Register + fail-closed gate + reconciliation; drilled |
| V7 | Local S3 dev credentials were printed once to a session transcript in an earlier phase | Medium (local only) | Rotated; old keys verified rejected; not present in tree or git history |
| V8 | No malware scanning hook | Medium | Scanner integration + quarantine (off by default) |
| V9 | Disk/CPU exhaustion via many parallel finalizes or low scratch space | Medium | Caps + guard |
| V10 | Old session token kept alive across login (fixation hygiene) | Low | Retired on login |
| V11 | Grant-password 429 had a different shape and no `Retry-After` | Low | Now the common 429 |
| - | **IDOR / privilege escalation sweep** over all 52 staff operations and 18 guest operations using another workspace's ids; every unauthenticated route | - | **No offending route found** |

Mutation checks (the controls were switched off, the tests must fail): gate removal, deletion-register hook removal, CSRF check removal, rate-limit removal,
quarantine removal - **5 of 5 caught**; files restored byte-identical.

## 4. Database and API changes

Database: migration `0005` (additive): `rate_limit_counter(bucket, window_idx PK, hits, expires_at, index)`, `register_applied(record_id PK, applied_at)`.
Downgrade drops both. Details: `docs/architecture/DATABASE_SCHEMA.md`. **Not applied to `afm`.**
API: 429 body/`Retry-After`; 403 `csrf_origin`; 413 `body_too_large`; 503 `reconciliation_pending` / `register_unavailable`; 409 on quarantined originals;
docs only in dev; new response headers; CLI `afm register ...`. Details: `docs/architecture/API_CONTRACTS.md`.

## 5. Authentication improvements

Fresh token on login and retirement of any presented one; replay of a logged-out/expired/revoked token refused; deactivated users lose access at once;
cookie flags (HttpOnly, SameSite=lax, Secure outside dev) tested; login errors do not reveal whether an account exists; lockout recovers after the window
(time-shifted test); password change revokes other sessions and is registered (so a restored older DB cannot revive old sessions). Phase 08 account redesign **not started**.

## 6. Rate limiting and resource protection

See section 2. Safeguards leave atomic quota, checksum verification, immutable originals and lease fencing untouched (existing 6/6.5 tests still pass in the full run).
Limits not covered: **no load or abuse-at-scale test was run** (owner asked not to repeat performance matrices); the per-IP ceiling is per process.
Malformed/unsupported files: covered by existing tests (`test_mediastrip`, `test_uploads`, `uploads/test_direct_upload` - decompression bombs, truncation,
extension mismatch, EXIF/GPS stripping) and cited rather than duplicated.

## 7. Malware scanning and quarantine

Implemented: worker streams every original to `clamd` (INSTREAM) **before** decode/derivatives when `AFM_MALWARE_SCAN_MODE=required`. Detection -> `quarantined`
(`malware_detected`, terminal, never served); scanner error/timeout/unknown answer -> retried then `failed` (`scan_unavailable`), **never published**.
Default `off`: **this is not antivirus; image validation is not antivirus** and the docs say so. Evaluation, install and licence (ClamAV is GPL-2.0, separate daemon):
`docs/runbooks/PHASE_07_MALWARE_SCANNING.md`. **Verified only against a fake clamd speaking the real protocol; no real ClamAV was installed or tested [ext].**

## 8. D8 recovery evidence

`backend/scripts/phase07_d8_recovery.py` -> `docs/phases/evidence/phase07_d8_recovery.json` (**16 checks, all PASS**). Disposable database `afm_p7_d8`,
temp storage/register dirs, targets selected and verified **before** app import; refuses anything else. Real `pg_dump -Fc` / `pg_restore` and a real directory copy of objects.

| Step | Result |
|---|---|
| 1-3 setup with consents, backup, delete photos | PASS |
| 4 revoke link, withdraw consent, change password (kills old session), all after the backup | PASS |
| 5/6 restore the OLD database and OLD objects | PASS - everything **was resurrected** (the problem is real) |
| 7a before reconciliation, every guest request fails closed (503) | PASS |
| 7b process **hard-killed** (`os._exit`) mid-reconciliation: partly applied, guests **still locked out** | PASS |
| 7c reconciliation resumes; second run changes nothing (idempotent) | PASS |
| 8 deleted photos: rows and every file gone; unreachable for guests and owner | PASS |
| 9 revoked link stays revoked, withdrawn consent stays withdrawn (other guest untouched), old staff session stays dead | PASS |
| 10 unaffected photos and authorised guests work; bytes identical | PASS |
| 11 register unavailable -> guests 503; register back -> guests in | PASS |

Also tested in `test_phase7_register.py` (16 tests): tamper/forgery/truncation close the gate, deletion fails closed when the register cannot be written, no self-lockout,
event deletion, revoked link, withdrawn consent, ended sessions, crash between register write and commit healed, orphan adoption refuses registered deletions
(recovered orphans stay hidden in Trash), CLI, backfill of pre-Phase-7 deletions. No automatic event deletion exists; R1 manual retention unchanged.
**Not claimed:** protection against someone holding both the register directory and its key; detection when a record is deleted before the DB ever applied it;
backup retention durations (your decision). Procedure: `docs/runbooks/PHASE_07_REGISTER_RECOVERY_AND_MIGRATION.md`.

## 9. Consent and privacy status

`docs/privacy/PRIVACY_AND_CONSENT_REQUIREMENTS_DRAFT.md`: 16 requirements, each marked implemented / partial / open. **Draft, not legally certified; D3 pending.**
Standing rules re-checked by tests: a facial match never grants access beyond event permissions; search is event-local; selfie never stored; no cross-event search.
Open: backup retention durations, children policy, guest privacy-request workflow, transactional vs marketing consent (no e-mail exists yet).

## 10. Test commands and results

| Run | Command | Result |
|---|---|---|
| Backend, full, **once** (local S3 up) | `cd backend && .venv/Scripts/python -m pytest -q` | **620 passed, 1 failed** in 12 min 58 s. The failure: `test_records_are_idempotent_minimal_and_authenticated` (my new test) did not use the DB fixture so the register dir was not wiped between tests - a test-isolation defect, not an application defect. Fixed. |
| Phase 7 files after fix | `pytest tests/test_phase7_*.py` | **68 passed** (web security 34, isolation 8, register 16, scanning 10) - includes the backfill test added after the full run's collection |
| Guest access file after the 429 consistency tweak | `pytest tests/test_guest_access.py` | 32 passed |
| Portal | `pnpm exec tsc -b`, `pnpm exec vitest run` | clean; **141 / 141** |
| D8 drill | `python scripts/phase07_d8_recovery.py --out ../docs/phases/evidence/phase07_d8_recovery.json` | ALL CHECKS PASSED |
| Lint | `ruff check` / `ruff format --check` on all Phase 7 files | clean (12 older findings in Phase 6.x scripts/tests untouched) |

I did **not** re-run the whole backend suite after the two last small changes (backfill from deletion records; grant-password 429 shape) - those were covered by the targeted runs above.
Total test count 622 (553 before Phase 7 + 69). No skips reported. No flakes seen. Authz tests were mutation-checked (section 3).

## 11. Dependency scan

- Backend (`pip-audit` in a throwaway virtualenv, 57 packages from the backend environment): **no known vulnerabilities** (the project's own package skipped). Queried the public vulnerability service; no project data sent.
- Portal (`pnpm audit`): **0 vulnerabilities** at any severity.
- Licences: no new dependency added; tools used are Apache-2.0/MIT; ClamAV (GPL-2.0) only as an external daemon - `docs/THIRD_PARTY_NOTICES.md`.
- Website dependencies were not scanned (frozen, out of scope).

## 12. Secret scan

Scanned 354 tracked + untracked-not-ignored files for key patterns and for the **actual values** in `.env`/`.env.local` (never printed), plus git history.
- Rotated S3 key id/secret: **not in any file or any commit.** Old (pre-rotation) values: checked at rotation time - not in tree or history.
- `.env`, `.env.local`, `local-archive/`, and the new `/register/` are git-ignored.
- Findings (accepted, local-only): the dev Postgres password (`POSTGRES_PASSWORD`) and the placeholder `AFM_SECRET_KEY` appear in committed files (`docker-compose.yml`, `.env.example`, `config.py`, a Phase 6.5 script/doc). They are dev defaults, Postgres is bound to `127.0.0.1`, and non-dev start-up now **refuses** the default secret. The scan counted 4 commits containing one of these dev default values (none contain the rotated S3 credentials). Rotate it if this repository ever becomes public.
- 4 "assigned secret" pattern hits are test fixtures/placeholders (no real credentials).
- Logs/errors: test proves tokens, passwords and signed URLs do not appear in logs or error bodies; an unhandled 500 leaks nothing.

## 13. Modified files

Modified (19): `.gitignore`; `backend/app/` `api/assets.py`, `api/auth.py`, `api/grants.py`, `api/guest.py`, `api/uploads.py`, `api/event_exports.py`, `api/guest_exports.py`,
`cli.py`, `config.py`, `guest_deps.py`, `main.py`, `models.py`, `ratelimit.py`, `storageops.py`, `tombstones.py`, `worker.py`; tests `conftest.py`, `test_migration_0004.py`.
New: `app/register.py`, `app/reconcile.py`, `app/scanning.py`, `app/resources.py`, `app/web_security.py`; migration `alembic/versions/0005_...py`;
`scripts/phase07_d8_recovery.py`; tests `test_phase7_{web_security,isolation,register,scanning}.py`; docs: this report,
`docs/privacy/PRIVACY_AND_CONSENT_REQUIREMENTS_DRAFT.md`, `docs/runbooks/PHASE_07_MALWARE_SCANNING.md`, `docs/runbooks/PHASE_07_REGISTER_RECOVERY_AND_MIGRATION.md`,
`docs/phases/evidence/phase07_d8_recovery.json`; updated: master roadmap, platform architecture, database schema, API contracts, storage architecture,
progress, open decisions, third-party notices. `.env.local` (ignored) holds the rotated credentials. `website/` untouched.

## 14. Migration requirements

Migration 0005 is required **before the new code runs on `afm`** (login, guest access, the guest gate read its tables). Backup -> `alembic upgrade head` -> start new API/worker ->
`afm register backfill` once. Rollback: `alembic downgrade 0004` or restore the dump. Full steps: runbook section 4. Tested on disposable databases only.
**Not applied; awaiting your approval.** Until then your running (old-code) API/worker keep working on 0004.

## 15. Unresolved defects and deferred items

- Malware scanning off by default, no scanner installed, real ClamAV untested.
- Cloud (IDrive e2 / B2): bucket policy, least-privilege key, CORS, SSE, object versions/deletion, provider error text - **NOT VERIFIED**.
- Presigned staff links cannot be revoked before their TTL (120 s default); a gateway is deferred (section 16).
- CSRF check allows requests with neither `Origin` nor `Referer` (non-browser clients); the dev portal at `127.0.0.1:5173` is not in the default allow-list (set `AFM_ALLOWED_ORIGINS`).
- Per-IP ceiling is per process; behind a proxy `AFM_TRUST_FORWARDED_FOR` must be set correctly.
- Register: forgeable with directory + key; a record deleted before the DB applied it is undetectable; password-change reconcile also revokes the current session; archive state not registered; recommend object-lock storage.
- **Audit-log gaps:** no audit event for quarantine, scan failure, rate-limit denials, gate closure/reconciliation (logged only). Permanent delete, grants, login deny, uploads, exports are audited.
- Quota-style 429s (search limit per link/session, active-ZIP caps) still use their own message shape, without `Retry-After` (they are not time-window limits).
- No load/abuse-at-scale test; no independent penetration test; guest privacy-request workflow, children policy, e-mail consent not built (privacy doc).
- Ruff: 12 pre-existing findings in Phase 6.x scripts/tests were left alone.

Carried decisions (unchanged): D1 accuracy test (Phase 12), D3 legal review (draft done, approval pending), D5 tus deferred, D6 phone camera (Phase 11/12), R1 manual retention, HEIC (Phase 10), RAW later,
WebP/AVIF deferred, async verification deferred, IDrive/B2 certification needs your authorization, production deployment Phase 23, website Phase 24 (frozen).

## 16. Decisions I made without owner guidance

1. Register is a **directory of HMAC-signed files outside the DB** (default `<repo>/register`, git-ignored), one file per fact - chosen for idempotency, no new dependency, easy to place on separate/object-lock storage.
2. **Fail-closed for deletions** (refuse and delete nothing if the register cannot be written) but **best-effort for revocations/withdrawals** (never block a privacy action; backfill heals).
3. Guest gate closes on *any* doubt (unreadable, bad MAC, pending, missing record); staff are not blocked.
4. The worker runs reconciliation automatically every 30 s (no manual step needed after a restore).
5. CSRF check lets header-less non-browser requests through (cookie-bearing browsers always send Origin/Referer/Fetch-Metadata).
6. Scanner default **off**; quarantined originals are blocked even for staff download; scanner failure never publishes.
7. Per-process IP ceiling default 6000/min is a coarse backstop, not the main control.
8. **Rotated the local S3 dev credentials and recreated the `afm_s3` container (same volume, 0 objects) without asking** - it touched only a local container and was required by the task; old keys verified rejected. Recorded here for transparency.
9. Staff signed links stay (120 s TTL, audited, rate-limited, not for quarantined originals); gateway deferred.
10. No new dependency; ClamAV client written in ~100 lines over a socket.
11. Used `pnpm audit` and `pip-audit` (read-only queries to public advisory services); installed `pip-audit` only into a throwaway virtualenv.

## 17. Deviations from the request

- The full backend suite had **one failure in my own new test** (fixed, see section 10) and was not re-run in full afterwards, to honour "run the full suite once".
- Mutation checks were run for five controls, not every control.
- Audit coverage was *reviewed*, with gaps listed rather than all closed.
- Cloud-dependent security items could not be done (no live calls allowed).
- Consent work is a requirements draft only, as specified.
- An old Phase 6.5 mutation script was run by mistake once (the scratch file name collided); it restored itself, the Phase 6.5 mutation set showed one survivor ("quota decisions no longer serialised") that is outside Phase 7 scope and was not investigated here (worth a look in a later phase).

## 18. Final readiness verdict

**Local security engineering: PASS WITH CONDITIONS.** The platform is materially safer: CSRF/headers/limits in place, rate limits shared through PostgreSQL, deletions and
revocations survive restoring an older backup (proved with a real dump/restore drill including a hard-killed reconciliation and an unavailable register), isolation
sweeps found no hole, dependency and secret scans are clean. It is **not production-ready**: migration 0005 is not applied, a real malware scanner is not installed, the cloud
provider security properties are unverified, and no independent penetration test or legal review has happened.

Please also note the reminders: **D1** accuracy test on consented photos, **D3** legal review of the consent text (draft written), **D5** tus resumable uploads (deferred),
**D6** selfie camera on a real phone; plus the new owner decisions: backup retention durations, register location/key custody in production, and whether to enable and install ClamAV.

**STOP - WAITING FOR OWNER REVIEW.** Phase 08 has not been started. Nothing has been committed or pushed.
