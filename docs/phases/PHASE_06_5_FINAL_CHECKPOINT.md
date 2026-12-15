# Phase 6.5 - Final local checkpoint

Date: 2026-12-15. Written for the project owner. Bounded checkpoint requested after the Phase 6/6.5 review. No cloud contact, no hosted change, no Phase 07 work.

## 1. Result in one table

| Item | Result |
|---|---|
| Dev database `afm` migration 0003 -> 0004 | **DONE**, one transaction, no errors |
| Existing data after migration | **Identical** (every pre-existing table has the same row count; 4 new empty tables) |
| Backup | `D:\qa_learning\Event_Photo_Platform\backups\afm_20261215-115610_rev0003.dump` (60,166 bytes, outside the repository) plus `afm_20261215-115610_counts_before.txt` |
| Backup proven | restored into scratch database `afm_verify`: revision 0003 and all 21 table counts identical; scratch database dropped |
| Local API and worker | started on the new code after the migration; API on 127.0.0.1:8000 (`/healthz`: ok, database up, pgvector true), worker running |
| Smoke test | passed (section 3) |
| Backend suite (committed tree, local S3 substitute up) | **553 passed, 0 skipped, 0 failed** (589 s) |
| Portal suite / `tsc -b` | **141/141 passed** (12 files, once, quiet machine) / clean |
| Website | unchanged: `44236a664d6c26240e86af9cabf923296f34a05152daed0e36f460db8d4f1819` equals the baseline `44236a66...f1819` |
| Local commit | see section 5 |
| Pushed / merged / deployed | no further push; nothing merged or deployed |

## 2. Migration steps actually performed

1. **Target and writers:** target is database `afm` in container `afm_db` (host port 54329, the URL in `.env`). No uvicorn or worker process existed, nothing listened on port 8000, and the database had no open connections. (Your dev API/worker were already not running; see P65-12.)
2. **Backup and proof** as above. The first backup attempt failed on a Git-Bash path problem (the file was never created and the database was not touched); the retry with Windows paths succeeded. The runbook now notes this.
3. **Reconfirmed before migrating:** revision 0003; app_user 1, organization 1, membership 1, event 1, audit_event 8, user_session 5, media_asset 0.
4. `alembic upgrade head`: "Running upgrade 0003 -> 0004". `alembic current` = 0004 (head); `alembic check` = "No new upgrade operations detected".
5. **After:** same counts as before in every existing table; new tables `storage_migration`, `storage_migration_item`, `upload_session`, `usage_ledger` exist and are empty.

## 3. Smoke test (live local API on `afm`, legacy local disk storage, synthetic image)

Used a throwaway account (`@example.com`), because I do not have the password of your existing account, so **I did not log in as you and your own event was not exercised**. Register, login, me, create event, list events, usage endpoint, classic upload of a synthetic JPEG (processed to `ready` in 2 s by the worker, thumbnail served), move to trash (gone from the photo list, trash list works), restore (back to `ready`), permanent delete as owner, archive and delete the event all returned the expected status codes. Direct (presigned) upload was not part of this smoke test: `afm` uses the local disk provider, and direct upload is covered by the suite and the earlier browser run.

**Cleanup:** the throwaway user, workspace, event, tombstones, sessions and its 5 login audit rows were removed with targeted deletes (scoped by that account's ids) and the table counts were compared with the pre-migration file: identical except the 4 new tables. The storage folder holds 0 files. One note: removing the account by SQL, not by an API, was necessary because the product has no account-deletion endpoint yet.

## 4. Test details

* Backend: `pytest -rs` over the whole suite with `afm_s3` (local S3-compatible substitute, not MinIO verification) running: 553 passed, **0 skipped** (so no skip reasons to record), 1 deprecation warning from Starlette's test client, no failures, no flaky test observed. The suite used its own database `afm_test`, not `afm`.
* Portal: 141 passed in 12 files; no flaky failure this time (the earlier load-induced failures did not recur on a quiet machine).
* Earlier evidence is unchanged and was not repeated: isolated-copy rehearsal (379 passed / 174 skipped without S3), performance matrix, recovery rehearsal.

## 5. Local commit - a deviation you should know about

You approved one baseline commit with no push. **That had already been overtaken:** on your earlier instruction (commit the relevant files, keep the rest out, then "push to origin main") the work was committed in four commits and pushed to `origin/main` before this checkpoint request (`17a66a9`, `b4486a8`, `454787e`, `61a0b59`). The working tree contained nothing else to baseline. I did **not** rewrite or squash pushed history (that would need a force-push, which you did not authorize). This checkpoint adds one small local docs commit (this report, roadmap, progress, open decisions, runbook note). It is **not pushed**. If you still want a single baseline commit, that is now a history-rewrite decision for you.

Secret check on what was committed earlier: the two secret values in `.env.local` were searched for across docs, scripts, tests and portal sources - no hits; no signed-URL signature strings in any document; `.env.local` is git-ignored. **Disclosure:** while checking configuration today I printed the local-S3 substitute's access key id and secret to this session's terminal once (a `grep` of `.env.local`). They belong to the throwaway local container only; nothing was written anywhere. If you want to be strict, recreate the container's credentials.

## 6. What is running now

Started by me, left running for your development: API (listener process id 55496 under launcher 12308, port 8000) and worker (process id 50292 under launcher 37820) from `backend/`, logs in `D:\qa_learning\Event_Photo_Platform\backups\run\` (outside the repository). Stop them by those process ids if you prefer your own terminals. Your Vite server (5173) is untouched. The local S3 container `afm_s3` is running again (needed for the suite); stop it with `docker stop afm_s3` if not needed.

## 7. Outstanding decisions and remaining blockers

* **D8 backups versus deletion:** now a mandatory Phase 07 privacy requirement (recorded in OPEN_DECISIONS).
* **D1** accuracy test with consenting volunteers; **D3** consent/privacy text; **D5** tus (deferred); **D6** real-phone test (PENDING); **R1** retention stays manual.
* Deferred by your decision: HEIC to Phase 10, RAW later, async verification, tus. Cloud certification (IDrive e2 / B2) waits for separate authorization; cloud is **NOT VERIFIED**; production **NOT READY**.
* Whether to keep the four-commit history or rewrite it into one baseline commit.
* Your own account was not smoke-tested after the migration (I lack its password); log in once to confirm your event shows.

STOP - WAITING FOR OWNER REVIEW. Phase 07 has not been started.
