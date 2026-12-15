# Phase 09 - Photographer dashboard, event management and optional AI assistance: completion report

Date: 2026-12-15. Local only: **nothing was pushed, merged or deployed.** The Phase 09 work is **uncommitted** in the working tree (HEAD is still `52ed9d5`); I did not commit because the prompt allows a checkpoint commit only "if authorised".
The backlog for everything deferred is `docs/roadmap/MASTER_PENDING_ITEMS.md`.

## Verdicts (given separately)

| Area | Verdict |
|---|---|
| Implementation | **COMPLETE for the Phase 09 scope**, with the limits in section 6. |
| Local integration | **PASS.** After your authorisation, `afm` was backed up (verified by a scratch restore), migrated to **0007**, and the API (port 8000) and worker were restarted on the Phase 09 code. The code was also walked through in a real browser against a disposable database. |
| Focused testing | **PASS.** 33 new backend tests (32 scenarios + 1 migration), 12 new portal tests, plus the related suites, all green (section 4). Full regression suites were deliberately **not** run (acceleration policy; next full run is after Phase 10). |
| Security | **PASS WITH CONDITIONS.** Per-event assignment is enforced server-side on every event resource and removal revokes at once (tested); AI input/output is validated and private data is never sent. Conditions: no new penetration test; the Phase 07 conditions still stand. |
| AI assistance | **BUILT and tested with a mocked provider; live use NOT approved.** The key is present, but I cannot verify that the Groq account is on the Free plan. **Two live requests were made by accident during the browser walkthrough** (section 5, "Disclosure"). |
| Deferred requirements | Section 6 and the backlog, each with a phase. |
| Production readiness | **NOT production-ready.** Unchanged Phase 07 blockers (no installed malware scanner, cloud unverified, no pen test/load test, D3 legal review, register custody). |

## 1. What was delivered

**9.1 Dashboard (Home).** One endpoint, `GET /api/dashboard`, computed from the database for the active workspace and limited to the events the caller may see: events total/active/archived, published/not published, photos total/ready/being prepared/failed/held back, uploads in progress, five recent events, five upcoming events, and failed photos with their reason. The page adds welcome and workspace identity, storage used (from the existing usage endpoint), studio-profile completeness (owner/admin), quick create/upload/team/settings, and recent activity (owner/admin). Nothing from later phases (views, downloads, revenue) is shown.

**9.2 Event creation wizard** (`/app/events/new`). Step 1: name (the only required field), type (eight presets or custom text), date and optional end date, location, description (with the writing helper), optional cover photograph. Step 2 (skippable, or use "Create without client details"): client/organiser name, e-mail, phone, internal notes, team assignment. Ends in the event control center. The cover is uploaded through the normal upload path after the event exists; if that fails the event is still created and you are told.

**9.3 Event management.** Events page with grid and list views (remembered), cover images, search (name, place, type), status filter (published / not published / archived), sort (recent activity, date newest/oldest, name), photo and album counts, edit details, archive (with confirmation) and restore. Permanent deletion stays owner-only and archived-first, unchanged.

**9.4 Event team and assignment (resolves P8-3).** Table `event_assignment`. Owners and admins always have access; **photographers keep workspace-wide access** (so an assignment for them is only a marker); **collaborators and event organisers reach only the events they are assigned to**. Owners/admins assign and remove people on the event's *Team & Clients* page or in the wizard. The check runs on every request (no cached grant), so removal revokes access on the next call. Removing a member from the workspace also removes their assignments. Assigned people are notified.

**9.5 Event control center.** Sidebar: Overview, Photo Drive, Processing, AI Delivery (the existing People/face-matching tools), Albums, Sharing, Team & Clients, Activity, Settings (+ Trash for writers). Items shown follow the access list the server returns for the caller. Overview has the setup checklist (guidance only, never blocking: event information, cover, photo folders, photographs, team, sharing) and quick actions (upload, manage albums, preview guest experience, suggest albums). Existing pages were integrated, not rebuilt. **Not built, as instructed:** Photo Drive redesign, premium gallery editor, QR Studio, proofing.

**9.6 Optional AI assistant.** Two tools only: event description and album suggestions. See section 3.

## 2. Authorisation model (event level)

| Role | Reach | Event capabilities |
|---|---|---|
| owner, admin | every event of the workspace | all (admin cannot delete for good; owner only) |
| photographer | every event of the workspace (established policy) | all except team/activity/event delete |
| collaborator | **assigned events only** | view, read photos, upload photos, create/rename/delete albums and folders |
| organiser | **assigned events only** | view, read photos, edit event details and client information, manage guest links |

Denied to collaborators and organisers on every route (tested; 403/404): original files, trash/restore/delete, People tools, exports/downloads ZIPs, event settings (archive, watermark, face matching), event deletion, "exclude from face matching", and everything of any unassigned event or other workspace. Collaborators do not see client contact details or internal notes. Implementation: the loaders in `app/deps.py` take an optional required capability; **a route that names none stays closed to scoped roles**, so a forgotten route fails safe.

## 3. Optional AI (Groq)

* **Adapter** `backend/app/ai.py`: `httpx` against `https://api.groq.com/openai/v1/chat/completions`, model `openai/gpt-oss-20b` (config `AFM_AI_MODEL`), key from `AFM_GROQ_API_KEY` read through the existing settings loader (git-ignored `.env.local`). Timeout 12 s, JSON output, **one request per click, no retry loop**, no fallback model, no paid service. No request at startup or during event creation (tested).
* **No activation flag.** Key present = the tools offer AI text; key missing, budget used up, 429, timeout, error or invalid answer = a deterministic local template with a plain notice saying why. The platform works fully without Groq.
* **What is sent:** event type, optional place, optional style, optional keywords typed in the helper, and a fixed instruction. **Never** the event name, client data, notes, team, ids, photos. Input that looks like an e-mail address, phone number or web address is refused before anything is sent (422). The key is never logged or returned.
* **What comes back:** parsed JSON, validated (description 20-1200 characters without contact details; 3-10 album names, de-duplicated, characters limited). The photographer reviews and edits; nothing is saved or created by the AI endpoints. Albums are created only for the names the photographer ticks.
* **Budget** (PostgreSQL `ai_usage`, no text stored; checked under an advisory lock so concurrent clicks cannot overshoot): 10 requests/minute and 300/day for the whole application, 25/day per workspace, 4/minute per user; after a 429 from the provider the application waits one minute before asking again. All values are config (`AFM_AI_*`) and sit well below Groq's published free allowances.
* **Free plan:** an API key does not prove the plan, and I have no way to check the account. **I therefore treat live use as not approved.**

## 4. Migration, tests and checks

* **Migration `0007`** (additive): optional columns on `event` (`event_type`, `end_date`, `location`, `description`, `client_name`, `client_email`, `client_phone`, `internal_notes`, `cover_asset_id` with ON DELETE SET NULL), tables `event_assignment` and `ai_usage`. **No lifecycle column**: existing events keep every id, photo, album, link and permission, and none can become public. Verified: upgrade, downgrade and re-upgrade on a disposable database with an existing event (`test_0007_*`); drift check models vs migrations; a from-scratch migration 0001 to 0007 on the walkthrough database.
* **`afm` is at 0007** (applied on 2026-12-15 on your instruction). Backup `D:\qa_learning\Event_Photo_Platform\backups\afm_20261215-162628_rev0006.dump`, restore-verified on a scratch database (same revision and row counts); the existing event kept its data, no new guest link or assignment exists. Procedure used: (1) `pg_dump` of `afm` to `D:\qa_learning\Event_Photo_Platform\backups\`, restore-verify on a scratch database; (2) stop the API; (3) `alembic upgrade head`; (4) restart the API and worker from `backend/` on the new code. Downgrade is possible (`alembic downgrade 0006`) and loses only Phase 9 data (assignments, details, ledger).
* **Backend focused:** `test_phase9_events.py` 32 passed; migration suite 6 passed; related suites (events/albums, lifecycle, Phase 8, Phase 7 isolation, uploads, account, trash, downloads, guest access, people) passed - see the final line in section 7 for the last combined run. The conftest now blocks any test from reaching the real AI provider.
* **Portal focused:** 12 new (dashboard numbers, wizard minimum and full path, AI template flow, list filters/sort/layout, archive/restore, assigned-only collaborator, control center sections per role, assign/remove, settings save and organiser limits, album suggestions review); whole portal suite 175 passed; `tsc -b` clean; `vite build` clean; oxlint: warnings only (pre-existing kind).
* **Browser walkthrough** (disposable database `afm_p9walk`, own API/worker/Vite on other ports; deleted afterwards): registered a synthetic studio owner (`@example.com`), created an event through the wizard with the template description, saw the control center and checklist, created the six Indian-wedding albums from the suggestion dialog, uploaded two synthetic photos (processed), set a cover (card shows it), dashboard numbers matched. One expected console 401 (signed-out check).
* Website `website/` hash unchanged (section 7).

## 5. Decisions I made without explicit guidance

1. **"Published" is derived, never stored:** active + at least one live, unexpired, unrevoked guest link. It cannot be set by accident and no existing event changes state. "Not published" = active without a live link; "Archived" = existing state.
2. **Photographers keep workspace-wide access**; assignment limits only collaborators and organisers (kept the established policy rather than silently narrowing photographers).
3. **Organisers may manage guest links and edit details/client info but not touch photos; collaborators may upload and organise but not share, export or see client details.** Easy to adjust in `permissions.EVENT_CAPABILITIES`.
4. **Originals are denied to scoped roles** (they work from previews).
5. Cover = one of the event's own photos (`cover_asset_id`), URL is the existing thumbnail route (no new storage).
6. AI budgets as in section 3; templates cover each preset type, with an Indian-wedding set when the style contains "Indian".
7. Added `httpx` as a runtime dependency (it was dev-only).
8. Setup checklist includes a "Photographs" step and treats "Team assignment" as done when someone is assigned.
9. Corrected the "assignment planned" copy in Team, Help and Events/Home pages.

**Disclosure - two live Groq requests.** While preparing the browser walkthrough I tried to blank the key for my disposable API. The first attempt failed (an empty PowerShell variable deletes it, and the old process was still holding the port), so the helper button reached the real provider **twice** with the generic text "wedding, Jaipur" (180 prompt tokens each, about 75 completion tokens each; no names, no client data, no photos). Both returned valid text and were recorded in that disposable ledger. This is not the approved "one small request after you confirm the Free plan". It is a small amount of quota; if the account is not on the Free plan, please check it for those two calls. I then ran the API with the key blanked inside the process; the rest of the walkthrough used templates.

## 6. Remaining defects and deferred items

* The API (port 8000) and one worker are running again on Phase 9 code, started by me; the owner's Vite dev server on 5173 is untouched.
* Live Groq verification: waiting for you to confirm the Free plan and approve one request (a request from the portal helper is equivalent).
* Event type / date-range search is name, place and type only; no tags, no saved views.
* Cover chosen in the wizard is uploaded as a normal photo of the event (it also appears in the Photo Drive).
* "Preview guest experience" opens Sharing with guidance: a link's secret cannot be shown again, so there is no one-click preview.
* Assignment notifications are in-app only (P8-5 e-mail/WhatsApp stays Phase 14).
* No bulk assignment, no per-event custom roles, no time-limited assignment.
* Activity labels for the new actions exist; the category filter in the full activity log does not yet group `event.assign/unassign/update` under "Team".
* Pre-existing: `tests/uploads/test_quota.py` has one old ruff finding (BLE001).

## 7. Reminders for you

* Decide: confirm the Groq plan; commit the checkpoint locally; push when you say so.
* Still open from before: **D1** accuracy test, **D3** legal review of the consent text, **D5** tus, **D6** real-phone selfie, backup retention and register custody (D8-P7), **ClamAV** (P7-1).
* Final checks at the end of the run: see the lines below.

**STOP AFTER PHASE 09 - PROVIDE THE COMPLETION REPORT.**
