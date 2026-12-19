# Phase 27.2 completion report: e-mail me my favourites (and an optional, confirmed share with the studio)

Date: 2026-12-19. Follow-up to Phase 27, built after the owner pushed 27.1 and said "go on Phase 27.2". One additive migration, `0036_favourite_lists` (`afm` is now at `0036`; backed up first as `D:\qa_learning\Event_Photo_Platform\backups\afm_20261219_1240_rev0035_pre0036.dump`, verified by listing it; downgrade to 0035 and upgrade proven on `afm_test`).

**Owner answers used (2026-12-19):** "Email me my favourites" plus a separate optional "share my picks with the studio".

## Answer to "is it acceptable that hearts are not tied to an e-mail?"

Yes, and it stays that way. The anonymous per-photo counts (Phase 27) and the "stay in touch" leads (Phase 18) are untouched and still cannot be joined to a visit. The new, consented route is a **separate list the guest creates on purpose**: a snapshot of photo ids with no session, link or lead column (a test checks the column list).

## Built

| Area | What |
|---|---|
| Guest side | On the Favourites page (only when the server can send mail): "E-mail me my favourites", an address box and a separate **unticked** box "Also share my picks with <studio>" with its sentence. One mail goes to the address with a link to the list (works about 30 days). Same answer whatever happens, so addresses cannot be probed. |
| The page in the mail | `/f/<token>`, no account. Shows the picks (same watermark and visibility as the gallery, previews only, no download); hidden, trashed or newly private photos drop out. A "Delete my list" button removes the list at any time. |
| Share with the studio | Ticking the box stores the address and the exact wording, **but the studio sees nothing until the address owner presses "Yes, share them" on that page** (a stranger who types someone else's address cannot put it on the studio's list; opening the link alone changes nothing because mail scanners open links). "No, delete my list and address" removes it. |
| Studio side | A "Favourite lists guests shared" card on the Leads page: address, photo count, thumbnails, date, delete, a CSV (spreadsheet-safe, with the words agreed to), and a count of shares still waiting for the guest's yes (no addresses shown). Needs `leads.manage`. |
| Retention | An unshared list ends when its link expires (30 days). A share nobody confirmed loses its address after 48 hours. A confirmed share is deleted 90 days after the event (for an undated event, 90 days after it was made), when the event is archived or deleted, on withdrawal, or when the studio deletes it. The worker's tidy-up runs with the lead tidy-up. |

## Privacy and safety rules

* The address is **not stored** unless the guest also asked to share (a database CHECK forbids it); otherwise it exists only in the queued mail, whose normal clean-up applies.
* No column links a list to a guest session, an access link, a lead or a search. Leads and anonymous counts are unchanged.
* The token is derived (HMAC), so a deleted list kills its link; any bad, expired or deleted link answers one identical 404.
* A PIN-protected gallery does not offer the mail (a forwarded link would bypass the PIN), and a PIN set later closes old links. Paused, archived, closed or expired galleries close the page too.
* Rate limits: 5 an hour per guest session, 20 per IP, 3 a day per address; the page itself is limited per IP. Staff previews cannot send.
* If a mail cannot be queued (not configured, suppressed address) nothing is kept and the guest sees the same answer.

## Checks

* Backend `test_phase272_favourite_lists.py`: 15 tests (honest refusals; only this guest's hearts, no address kept, no person columns; page works without a session and shows only listed visible photos, forged tokens refused; hidden and trashed drop out; watermark; PIN, expired link and preview; the yes-before-the-studio-sees flow; unshared never reaches the studio and cannot be confirmed; withdrawal; studio delete, CSV safety and header; other studios refused; tidy-up (ended, unconfirmed, 90 days after the event); archived event; per-address limit; unqueueable mail keeps nothing). Adjacent 170 backend tests pass (27.1 uploads, guest alerts, leads, gate, gallery design, CRM leads).
* Portal `phase272.test.tsx`: 8 tests (form and unticked share box, server refusal, hidden without mail or hearts, page with photos and delete, share only on the button, dead link, studio card with delete); 95 adjacent portal tests pass; tsc, ruff clean; oxlint clean on the new files.
* **Real browser** with a local throw-away mail server (Mailpit): hearted two photos as a guest, e-mailed them with the share box ticked, the mail arrived with the link, opened it as a fresh visitor (photos shown; "Share these picks?" with the exact words; the studio card showed none yet), pressed "Yes, share them", the Leads page then listed the address with 2 photos and the CSV carried the wording, then "Delete my list and address" removed it (table empty, link 404). I fixed one sentence the browser showed ("Your address is not kept" was untrue with the share box ticked).
* Not clicked: phone width, a real mail provider (D10), the "No, delete" button in a browser (test only).

## Not built or limits (honest)

* The list is a snapshot of the hearts at the moment of sending: later hearts are not added (the guest can send another).
* No "Add to CRM" button on a shared list yet, and no mailing from the studio to these addresses (the studio contacts them its own way).
* The mail link is for the guest alone: anyone they forward it to sees the picks (previews only, watermarked); forwarding a shared list's mail also lets that person say yes or delete.
* Wording (the share sentence, the mail and page texts) is my draft: new decision **D26**.
* My synthetic workspace `walk26@example.com` has the throwaway event "Guest photos walk" (also used for 27.1); a Mailpit container named `walk272_mailpit` was mine and is removed.

STOP AFTER PHASE 27.2
