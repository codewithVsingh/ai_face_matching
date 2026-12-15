# Evidence folder

Only the small result files that back the reports are kept in Git: migration rehearsal, recovery rehearsal,
format benchmark, runbook rehearsal, the "quiet" profiling runs and the Phase 6 benchmark JSON.

Bulky material (screenshots, per-run API/worker logs, the noisy first profiling matrix, and the earlier
portal UI-refresh and media/dropdown capture folders) was moved on 2026-12-15 to `local-archive/` at the
repository root. That folder is git-ignored, so it exists only on the machine that produced it. Paths
inside it mirror the original ones (for example `local-archive/docs/phases/evidence/phase65/logs/`).
Reports and READMEs that mention those files refer to the archived copies; they are not in a clone.
