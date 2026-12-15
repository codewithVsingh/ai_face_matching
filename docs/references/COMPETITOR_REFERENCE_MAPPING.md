# Competitor reference mapping (Phase 6 scope)

Reference material: the 39 owner-supplied screenshots of a competing product, in
`D:\qa_learning\Event_Photo_Platform\Snapshare_All_39_Screenshots` (outside this repository).

## How this was done, and what it is NOT

* The screenshots were **opened and read as evidence of workflow and wording only**. Nothing from
  them is copied into the product: no layout, branding, copy, icons, imagery or names.
* **They were never used as test fixtures.** They contain photographs of real people, a personal
  event, a phone number and an account e-mail address; none of that is reproduced here or stored in
  the repository. All test images are synthetic (`backend/scripts/phase6_seed.py`).
* No URL printed in a screenshot was opened.
* **Coverage is honest, not complete.** Folder `01_Photographer_Portal` (15 files) was viewed in full.
  From `02_Guest_Portal` (18 files) and `03_QR_Posters_and_Guest_Onboarding` (6 files) only the files
  named below were viewed; the other 20 were not individually reviewed because guest browsing and QR
  posters are outside Phase 6 (they belong to the guest/face-search phases already built). Nothing is
  mapped to a file that was not viewed.

## Mapping to Phase 6

| Screenshot (folder / file) | What it shows | Phase 6 requirement it informs | What we did (or deliberately did not) |
|---|---|---|---|
| 01 / `image(2).png`, `image(20261214-162959).webp`, `image(20261214-163134).webp` | Per-event "Photo Drive": dashed drop zone, "Drag & drop or choose files", "Or add a Folder", a storage counter ("0 Photos uploaded"), a left rail of event features | 6.2 upload experience: drag-and-drop **and** file picker **and** folder import; a visible count/usage | Portal upload panel accepts drag-drop and a file picker, plus a **folder picker** (`webkitdirectory`, relative path kept only as a display/folder hint). Usage shown on the Storage page. Drag-and-drop of whole directories (DataTransfer entries) is deferred (see pending items) |
| same three files | Helper text "Select jpeg, jpg, png, heic or camera RAW" | 6.3 formats | **Not matched on purpose.** We accept JPEG, PNG and WebP. HEIC and camera RAW are refused with an honest message ("not supported yet") instead of being silently mishandled; adding them needs a vetted decoder and an owner licence decision (backlog P6-B03) |
| 01 / `image(20261214-162736).webp`, `image(20261214-162748).webp` | First-run questionnaire ("What would you like to try first?") | none (onboarding/marketing) | Out of scope |
| 01 / `image(20261214-162725).webp` | Plan screen: "Upload in full size or compressed, up to 3 GB" | 6.2 quota and storage accounting | We implemented a **per-workspace byte quota** (configurable, off by default) counted on **original** bytes, with in-flight reservations; no plan tiers or payments (explicitly out of scope). The competitor's "full size or compressed" choice is not offered: originals are always kept intact |
| 01 / `image(20261214-163020).webp` | Analytics tab with a "Memory 0 MB" tile | 6.2/6.4 usage visibility | Our Storage page and `/api/account/usage` report original/preview/thumbnail bytes, space left, uploading and in-trash counts |
| 01 / `image(20261214-163134).webp` | Event rail with "Delete Event" at the bottom and "Collaborator / Clients" lists | 6.4 lifecycle, deletion | Event deletion already existed (archive first, typed name). Phase 6 made it also remove **in-flight upload staging objects** and abort open multipart uploads. Collaborator/client lists: out of scope |
| 01 / `image(20261214-163046).webp`, `image(20261214-163102).webp` | "Client Preview" of the delivered gallery on a phone frame | none for ingestion | Out of scope (delivery UI) |
| 01 / `image(20261214-162834).webp`, `image(20261214-163213).webp`, `image(20261214-163528).webp`, `image(20261214-162807).webp`, `image(20261214-162926).webp`, `image(20261214-162941).webp` | Leads/CRM, workspace dashboard, "More" menu, home page, two-step event creation | none | Out of scope (CRM, payments, workspace tooling are explicitly excluded) |
| 02 / `WhatsApp Image 2026-12-14 at 22.28.50.webp` | Guest album grid with per-photo download icon | 6.3 thumbnails / derivatives | Informs only the need for fast, small grid thumbnails. Our worker builds a 480 px thumbnail and a 1920 px preview per photo; originals are never served to the grid |
| 02 / `WhatsApp Image 2026-12-14 at 22.28.52.webp` | Empty result state: "New photos may still be uploading; tap Check for new photos" | 6.2/6.3 processing visibility | Photographer side shows Uploading → Verifying → Processing → Ready/Failed per file; a photo is invisible to guests until `ready` (pre-existing rule, kept and tested) |
| 02 / `WhatsApp Image 2026-12-14 at 22.28.48.webp`, 03 / `WhatsApp Image 2026-12-14 at 22.29.48.webp` | Guest landing page; printed QR poster | none | Out of scope |

## Where we deliberately differ

* **Resumable, verifiable ingestion.** The browser sends bytes straight to private staging storage
  with signed URLs bound to exact length and type; the server re-reads, hashes and validates the
  bytes before any asset exists. The screenshots show no equivalent, so this is our own design.
* **Honest formats.** Unsupported formats are refused with a clear reason; nothing pretends to be
  processed.
* **Manual, reversible deletion.** Trash is soft; purge is a manual, dry-run-first action (R1).

## Open points for the owner

* Whether HEIC/RAW intake is wanted for the first paying customers (needs a decoder with a licence
  that fits a commercial product) - P6-B03.
* Whether "full size or compressed" should become a per-event choice - not decided; originals are
  always kept today.
