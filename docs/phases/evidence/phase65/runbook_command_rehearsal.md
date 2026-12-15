# Runbook command rehearsal (disposable database only)

Date 2026-12-15. The command sequence of `docs/runbooks/PHASE_06_5_PERSISTENT_DATABASE_MIGRATION.md`
(sections 3-6B) was run literally in PowerShell against the disposable database `afm_p65_rehearsal`
(600 synthetic photos, revision 0003) with the database name substituted for `afm` and the backup folder
moved to the temp directory. The persistent `afm` database was not touched.

| Step | Result |
|---|---|
| `pg_dump -Fc` inside the container, `docker cp` out | 232,569-byte dump written |
| row-count listing before | saved |
| scratch restore into `afm_verify_p65` | revision 0003, 6 users, 6 events, 600 photos = same as source |
| `alembic upgrade head` | `0003 -> 0004`, `alembic check`: no new upgrade operations |
| counts after migration | 6 / 6 / 600 / 0 upload sessions |
| rollback B (drop, create, `pg_restore`) | revision 0003, 600 photos, per-table row counts identical to "before" (`fc`: no differences) |
| rollback A (guarded `alembic downgrade 0003`) | The database held no trash / off-disk objects / unfinished sessions, so the guard allowed it; the guard's refusals are proven by `tests/test_migration_0004.py` |

Limits: the container is the same Postgres 17 image as the owner's; the owner's own dump path
(`D:\qa_learning\Event_Photo_Platform\backups`) was not created or written.
