# Phase 6.5 - Security review

Date: 2026-12-15. Scope: only what Phase 6.5 added or changed, plus the claims it had to correct. The Phase 6 review (`PHASE_06_SECURITY_REVIEW.md`) stands unchanged for everything else. **Verdict: no new vulnerability found in the changed code; two privacy-relevant gaps found in recovery (section 6) and left for owner decisions. This is a self-review by the author, not an independent audit, and cloud security is NOT assessed.**

## 1. Permanent photo deletion (the highest-risk change)

| Control | How it is enforced | Evidence |
|---|---|---|
| Only a workspace **owner** can erase a photograph for good | server side: `DELETE /api/assets/{id}` loads the photo with `OWNER_ONLY`; every other role, a member of another workspace and a logged-out caller get the same answer as for a photo that does not exist (404 / 401) | `tests/test_trash_flow.py`; **mutation-checked**: removing `OWNER_ONLY` made a test fail |
| Ordinary deletion in the portal is reversible | the Photos page offers "Move to trash…" only (`POST /assets/{id}/trash`); a test fails if it ever calls `DELETE` | `portal/src/test/trash.test.tsx` (mutation-checked) |
| Permanent deletion is deliberate | only in the Trash tab, owners only, behind a dialog that needs the word `DELETE` typed (field starts empty at every opening); keyboard-only operation verified in Chromium | browser run, `trash.test.tsx` |
| The portal's hiding of the button is not the security control | the API refuses non-owners regardless of the UI | above |
| What a trashed photo leaks | trashed photographs vanish from every guest list and file route at once (404), from ZIP exports and from face matching; staff can still open the files (to inspect before purging); they still occupy storage and quota until purged | `test_trash_flow.py` (guest list, thumb, preview, count) |
| Deletion leaves an auditable trace | tombstone row (completed) and an `asset.delete` audit event; verified in the browser run (`deletion_tombstone` 1, `asset.delete` 1, files removed) | browser run, DB check |

## 2. Quota and the classic upload (changed to stop holding a lock during I/O)

The workspace quota is still decided **under the per-workspace row lock**, now at the only place bytes become committed, in the same transaction as the rows. A lock-free early check only refuses obviously oversized files before a write. A file that no longer fits at the authoritative check is deleted again and nothing is charged. Three new tests (race of 8 uploads for room for 3; lock free during the write; loser leaves no object) were mutation-checked (dropping the authoritative check made two fail; holding the lock made one fail). The old direct-upload quota tests pass unchanged. Residual: transient physical overshoot of at most (concurrency x maximum file size) until the loser's object is removed; if the process dies in that window the object is an orphan (managed key, reported and removed by cleanup).

## 3. Recovery tooling

* `afm storage adopt-orphans` is an **operator command only** (no HTTP route). It is scoped by workspace key, refuses to attach a key to a different workspace's event (tested), never deletes, skips objects named by a pending deletion record (so a deleted photograph is not resurrected by adoption), and brings photographs back **hidden and in the trash** so nothing reaches a guest until staff restore it (mutation-checked).
* `afm usage physical` is read-only. `afm storage cleanup` stayed dry-run by default and limited to the managed prefix; tests now also prove it never touches a photograph however old.
* Migration `0004` downgrade refuses to discard trashed photographs, cloud-routed objects or unfinished uploads unless `AFM_ALLOW_LOSSY_DOWNGRADE=1`.

## 4. Information shown to the browser (correction of a wording problem)

Earlier text said the client never learns "the bucket or the key". More precisely: **the server chooses the storage location and the client never chooses or sends one; but a signed upload or download URL necessarily contains the storage host, the bucket name and the key it is signed for**, because that is how signed URLs work. Those values are short-lived (upload 15 min, download 120 s by default), grant exactly one operation on one object, and reveal no credential or other object. They are never logged or placed in error bodies (existing tests). `API_CONTRACTS.md` now says this. An issued download link cannot be revoked before it expires (P6-B07, unchanged).

## 5. Measurement and test tooling

* `app/profiling.py` is off unless `AFM_PROFILE=1`; its records hold a kind, counters and timings only (verified in the retained logs: no URL, key, filename, email or signature). With it off nothing is logged and no hook is installed.
* The profiling and browser-test scripts talk only to loopback endpoints and **refuse** a non-loopback S3 endpoint; they create disposable databases (`afm_p65_*`) and buckets and remove them; they refuse to run against the configured development database.
* **One near miss, reported honestly:** while writing the recovery rehearsal I imported the application before pointing it at the disposable database, so its first request tried to write to the persistent development database `afm`. It failed (the new columns do not exist there at revision 0003) and rolled back; I verified afterwards that `afm` was unchanged (1 user, 1 workspace, 1 event, 5 sessions, 8 audit events, revision 0003). The script now sets the environment first and **refuses to start** if the application module was imported earlier or the settings do not name the rehearsal database.
* A throwaway account on a disposable stack (an `@example.com` address and a random password) was used for the browser runs; its password appeared in my tool output once. The stack, its database and bucket were destroyed.
* Third-party tools used only for measurement and not shipped: `psutil` (BSD-3, optional `perf` extra), `axe-core` 4.14.1 (MPL-2.0), the Playwright test browser. Licence notes added to `docs/THIRD_PARTY_NOTICES.md`.
* Secret scan of the new files, scripts and evidence: no key, signature or token. The only credential-like literal is the documented development default `afm_dev_password` (already in `.env.example`).

## 6. Gaps found (privacy-relevant, recovery)

1. **A restore from an older dump resurrects rows for photographs deleted later** (the row, not the files) and forgets the deletion record. Needs a deletion log outside the database before real users. Owner decision O6.5-12.
2. **Object backups retain deleted photographs.** A deletion request is not complete until backups expire; the backup retention period must be decided and stated (D3 / R1).
Neither is a vulnerability in the code; both are properties of how backup and restore work, now measured (`PHASE_06_5_RECOVERY_REPORT.md`).

## 7. Not assessed / unchanged

Cloud provider authorisation and key policy (needs live runs, P6-B01/B02/B05); CSRF review, shared-store rate limits, malware scanning, signed-link revocation, dependency and secret scanning in CI (Phase 7 inputs, `PHASE_06_PENDING_ITEMS.md` section C); encryption at rest (P6-B09); real-device and non-Chromium browser behaviour; no biometric expansion (face matching code untouched except that profiling hooks surround the worker's existing job handler).
