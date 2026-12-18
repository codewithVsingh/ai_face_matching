# Phase 22.6 completion report: the desktop program

Date: 2026-12-18. Sixth phase of the deferred-work programme. No server change and no migration.

## Built

| Area | What |
|---|---|
| Program | a PyInstaller build (one folder, no console window, about 200 MB) with the face model and screens inside; `desktop/winbuild/` has the spec, build script and `README.md` |
| Installer | `installer.iss` (Inno Setup 6): per-user, no administrator rights, Start-menu entry, optional shortcut, optional start with Windows, uninstall leaves photos and saved state alone. **Not compiled yet** |
| Icon | notification-area icon (open, pause/resume, check for updates, quit) |
| Start with Windows | a checkbox on the Connection screen and in the installer: one value under the current user's `Run` key |
| One copy | a second start opens the first one's page and exits |
| Signed updates | `latest.json` + Ed25519 signature on your server; the app verifies the signature, refuses anything not newer, checks the installer's size and SHA-256 twice, and installs only when the person presses the button. `winbuild/make_release.py` signs a release |
| Key store | the device key lives in Windows Credential Manager; an older file key moves there and is deleted (P20-6) |
| RAW | full-size development with LibRaw when installed, preview otherwise (P20-4); a setting turns it off |
| Folder counts | a folder stopped and added again keeps its "done" count (P20-9) |
| Log | a rotating log in the app's own folder, since the installed program has no console |

Licences were checked before adopting anything: see `docs/THIRD_PARTY_NOTICES.md`. LibRaw (LGPL-2.1) and `pystray` (LGPL-3.0) stay separate files; no GPL demosaic pack; no HEIC decoder.

## Checks

| Check | Result |
|---|---|
| Desktop tests | 77 passed (33 new in `test_phase22_6.py`: genuine and tampered manifests, wrong key, replayed older version, bad file names and numbers, truncated, longer and swapped downloads, re-check before install, the screens' update flow, start with Windows against a stand-in registry, key migration, RAW full/fallback/off, single copy, icon menu, folder counts) |
| Source-photo safety test | still passes; the two new files that delete only the app's own downloads and session file were added to its allow-list on purpose |
| Built program (PyInstaller, clean environment) | starts, serves its page, finds the bundled face model and the RAW decoder, uses Windows Credential Manager, shows its icon, a second start exits at once |
| Signed update against the built program | a fake installer signed with the real release key, served from a local folder: found, downloaded, size and hash verified; the same manifest edited by one word was refused with "not signed by EventLens" |
| `ruff` on the new files | clean |

## Not verified, honestly

* The installer script was not compiled or run (Inno Setup is not installed here; installing a tool on this computer needs your word). So the silent upgrade over a running copy, "start with Windows" from the installer and the uninstaller are untested.
* No real camera RAW file was decoded; only the "decoder is present" check ran in the built program.
* The program is not code-signed.
* No server hosts `desktop-updates/` yet (Phase 23).

Details and owners are in `MASTER_PENDING_ITEMS.md` B21. **Back up** `%USERPROFILE%\.eventlens-release\release_ed25519.pem`: it is the only copy of the key that signs updates.
