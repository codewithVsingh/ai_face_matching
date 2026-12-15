# Phase 13 - QR Studio and event sharing: completion report

Date: 2026-12-15. Committed and pushed to origin/main on the owner's instruction after this report was written. Nothing was deployed.
Backlog: `docs/roadmap/MASTER_PENDING_ITEMS.md` (Phase 13 limits are P13-1 to P13-7; D6 extended).

## Verdicts (given separately)

| Area | Verdict |
|---|---|
| Implementation | **COMPLETE for the agreed scope**: QR Studio (3 designs x 5 sizes, PNG and print-size PDF), share kit, "Replace link & QR", per-link usage counts. Limits in section 8. |
| Local integration | **PASS.** No migration (`afm` stays at **0009**, `alembic check` clean). API (8000) and worker restarted on the final code. Chromium walkthrough on a disposable database (desktop 1280x800, mobile 390x844): all 15 design/size combinations were **decoded with a QR reader and matched the link**; real PNG and PDF files downloaded; replace verified end to end. |
| Focused testing | **PASS.** 8 new backend tests, 12 new portal tests; adjacent suites green; whole portal suite 239 passed. No full backend regression (next due after Phase 14). |
| Security and privacy | **PASS.** Link secrets are still hashed and shown once; posters are made in the browser, the secret is never sent to our servers or logged; replace ends the old link through the same revoke code path (register note, sessions ended, match lists and consent ended, ZIPs expired); usage counts carry no guest identity. |
| Print and phone-scan | **NOT VERIFIED on paper or with a real phone.** The QR code decodes in software from the rendered poster; printing and scanning a printed poster with a phone camera is yours to test (extends D6). |
| Production readiness | **NOT production-ready.** Unchanged blockers: ClamAV is a local container only, cloud unverified, no pen/load test, D3 legal review, register custody. |

## 1. Phase 12 checkpoint

`main` = `origin/main` = `39b7a3e` (Phase 12 and the 0.40 threshold), tree clean at start; `afm` at 0009; ClamAV, API and worker running; website hash `44236a66...f1819` (re-checked at the end). The full regression was **not repeated**.

## 2. What was delivered

**Backend** (`backend/app/api/grants.py`, no schema change)

* `POST /api/grants/{id}/replace` -> 201: a fresh link (new secret) with the **same settings** (kind, label, album, download flags and quality); a password link **keeps its password**; the old link is ended in the same transaction. Guests on the old link are signed out and their match lists and consents end (exactly what revoke does: revoke and replace now share one function, `_revoke`). Needs `sharing.manage`; archived events 409; photographer previews 404; if the old link had expired a new `expires_at` is required (422), so a replacement never silently lives longer. Audited `grant.replace` (old id, new id; no secret).
* `GET /api/events/{id}/grants` items add `visits`, `searches`, `last_visit_at` (counts only; a photographer preview is not a visit).

**Portal** (`portal/src/features/qr/`, all client-side)

* **QR Studio** (large dialog opened from "Your link is ready" -> *Design poster & share*): live preview; designs **Photo top**, **QR focus**, **Colour block**; sizes **A4, A5, A6 table card, 100 mm square sticker, phone story 1080x1920**; editable headline and line (the selfie promise only if face search is on); toggles for cover photo, date, place, studio name/logo; colour (the studio colour, always darkened to 4.5:1 for white text; the QR itself stays near-black on white with a 4-module quiet zone and whole-pixel modules); **Download PNG** and **Download PDF** (single page at exact paper size, a ~60-line PDF writer, no library; story size is PNG only).
* **Share kit**: copy link, editable message, **WhatsApp** (`wa.me` link), **E-mail** (`mailto:`), **Share** where the browser supports it; a warning that anyone with the link can open the gallery. Nothing is sent through EventLens.
* **Sharing page**: each link shows visits, searches and last visit; **Replace & QR** (confirmation explains: old link stops now, guests signed out, password kept). The Albums page's *Share & QR code* uses the same studio.
* One new runtime dependency: `qrcode` 1.5.4 (MIT) to read the QR module matrix so modules can be drawn with whole-pixel size; dev-only `jsqr` 1.4.0 (Apache-2.0) used in tests and the walkthrough. Both listed in `docs/THIRD_PARTY_NOTICES.md`.
* The competitor's poster (event date, names, photo, QR, "Scan & get your photos") informed the idea only; the designs, wording and code are our own and carry no third-party branding.

## 3. Migration

None. `afm` remains **0009 (head)**; no backup was needed.

## 4. Why the QR code cannot be rebuilt for an old link

The secret in a link is stored only as a fingerprint and shown once (a database leak must not expose live galleries). So a poster can only be made while the secret is on screen. **Replace & QR** is the safe way back to a poster for an older link. You chose this over storing secrets (answer recorded in the plan).

## 5. Tests (actual results)

* Backend: `test_phase13_qr.py` **8** (settings copied, new secret, old link 404 and guests signed out with match lists gone, password kept, expiry rule, 403/404 for people without sharing rights and other workspaces, archived and preview rules, audit without secrets, usage counts without identities) + `test_guest_access.py`, `test_phase11_guest.py`, `test_events_albums.py` (revoke refactor) -> **73 passed**. `ruff check app` and `ruff format --check` clean on the changed files.
* Portal: `phase13.test.tsx` **12** (paper sizes at 300 dpi; QR and text inside the page for every size x template x option; quiet zone; colour contrast; PDF structure incl. xref offsets and intact image bytes; share links encoded; replace confirmation and warnings; PNG and PDF downloads; story size PDF-disabled; words and options; share kit; usage counts) ; whole suite **18 files / 239 passed**. `tsc -b` clean, `pnpm build` clean, `oxlint`: warnings only (pre-existing).
* Browser (Chromium, synthetic photos, disposable DB `afm_p13qr`, dropped afterwards): replaced a link twice (new secret each time; the first replacement then answered 404 and the newest answered 200); QR Studio opened with the cover photo, studio name and colour; **15/15 design x size combinations decoded with `jsqr` to exactly the link in the message box**; downloaded PNG (1.3 MB) and PDF (370 KB; opened with PyMuPDF: 1 page, 210 x 297 mm, one 2480x3508 image); mobile 390x844 had no horizontal overflow and closing the studio returned to the link dialog. **Console errors: only the expected 404 of the replaced link.**

## 6. Defects found and fixed during this phase

1. Opening the poster window closed "Your link is ready" and **dropped the link** (the dialog's close event fired when it was hidden on purpose): the unit test caught it; hiding is now ignored.
2. The QR plate touched the studio name on the photo design (seen in the walkthrough): more space added.
3. "Print at 100%" was shown for the phone story size: now says it is for screens.
4. Layout test expectation (QR width) corrected for the A4 photo design (QR is 42% of the width, 89 mm, far above the ~25 mm scanning minimum).

## 7. Decisions made without explicit guidance

* **Print** button dropped: the PDF opens in any viewer and prints at exact size.
* Posters use a system font stack (no web font) so exports look the same everywhere.
* Replace keeps the old link's settings exactly; it does not offer to change them (create a new link for different settings).
* The photo design uses the event cover; with no cover it falls back to a colour band.

## 8. Known limitations

See P13-1 to P13-7: no QR for an old link without replacing it (by design); poster designs are provisional (no custom fonts, no uploaded backgrounds, no per-event saved designs); QR codes carry the full-length link (denser than a short link, still decodes at 89 mm); no per-poster scan tracking (one link can be printed many times; give separate places separate links); the story size is not print-ready; printing and phone scanning are not verified (D6).

## 9. State left running

* `afm` at 0009. API (8000, PID 56692) and worker (PID 54788, launcher) run on the final Phase 13 code; ClamAV container `afm_clamav` runs. Your Vite on 5173 was not touched. Logs in `D:\qa_learning\Event_Photo_Platform\backups\run\`.
* My disposable stack (API 8012, worker, Vite 5199) was stopped by PID and `afm_p13qr` dropped; downloaded sample files removed. No account was created in `afm`.

## 10. Reminders

**D6 - please print one A4 or A5 poster and scan it with a real phone** (also check it at the distance people will stand) - D3 legal review - D5 tus - backup retention period - register custody - ClamAV needs a managed production setup - live cloud certification not authorised - confirm Groq Free plan (P9-2, your statement) - `D:\tmp_p9_final.txt` still undeleted (yours to delete). Phase 14 is the next one with a full regression.

STOP AFTER PHASE 13 - PROVIDE THE COMPLETION REPORT.
