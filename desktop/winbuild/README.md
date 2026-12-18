# Building and releasing the Windows program

Everything here runs on a Windows computer. **Nothing in this folder signs the program with a code-signing
certificate**: without one, Windows SmartScreen warns "unknown publisher" when the installer is first run
(a certificate is bought from a certificate authority; see the open items in `docs/roadmap/MASTER_PENDING_ITEMS.md`, B21).

## 1. Build the program

```
python -m venv build-venv
build-venv\Scripts\python -m pip install -r desktop\winbuild\requirements-build.txt
build-venv\Scripts\python desktop\winbuild\build_windows.py
```

Result: `desktop\dist\EventLens\EventLens.exe` (a folder, about 200 MB, no console window, no Python needed on the
target computer). The face model `models\face_detection_yunet_2026may.onnx` must exist (`afm models download`).
Use a **clean** virtual environment so only what the program needs is bundled.

## 2. Build the installer (needs Inno Setup 6)

```
build-venv\Scripts\python desktop\winbuild\build_windows.py --installer
```

`installer.iss` makes a per-user installer (no administrator rights): a Start-menu entry, optional desktop
shortcut, optional "start when I sign in" (same registry value the app's own setting uses), and an uninstaller
that leaves photos and the app's saved state alone. **The installer script was compiled on 2026-12-18 (Inno Setup 6.7.3)** and a silent install, first start and silent
uninstall were tried in a scratch folder; the visible wizard and an upgrade over a running copy were not.

### Signing with a code-signing certificate

Once you own a certificate (a hardware token, a cloud signing service, or a certificate installed in Windows), find its
thumbprint (`certmgr.msc`, or `Get-ChildItem Cert:\CurrentUser\My`) and build with it set:

```
set EVENTLENS_SIGN_THUMBPRINT=<the thumbprint>
build-venv\Scripts\python desktop\winbuild\build_windows.py --installer
```

The build then signs `EventLens.exe` (before it goes into the installer) and the finished installer, with a timestamp
(`EVENTLENS_SIGN_TIMESTAMP_URL`, default DigiCert's free service) so the signature outlives the certificate. A token may
ask for its PIN. With no thumbprint the build says "NOT SIGNED" and carries on. **Tested only with a temporary
self-signed certificate (signature applied and timestamped, then the certificate was deleted); never with a real
certificate.** This is separate from the update-signing key below: update files are signed with the release key either way.

## 3. Publish a release (the owner, with the signing key)

```
python desktop\winbuild\make_release.py desktop\dist\EventLensDesktop-0.3.0-setup.exe 0.3.0 --notes "What changed"
```

Upload the installer, `latest.json` and `latest.json.sig` to `<server>/desktop-updates/`. Installed apps ask
for `latest.json` once a day (and on "Check for updates"), verify the signature with the public key compiled
into `eventlens_desktop/updater.py`, refuse anything that is not newer, download the installer, check its size and
SHA-256 against the signed numbers, and only then offer "Install and restart". The person always presses the button.

**The signing key.** The private key is `%USERPROFILE%\.eventlens-release\release_ed25519.pem` on the computer that
created it. It is **not in the repository and was never printed**. Back it up somewhere safe: if it is lost, no
installed app can be updated again (they would need a new installer carrying a new key). To rotate, make a new key,
ship an installer with its public key in `updater.PUBLIC_KEY_B64`, then sign later releases with the new key.

## 4. Licences

`pystray` (LGPL-3.0) and LibRaw inside `rawpy` (LGPL-2.1, the separate `raw_r.dll`; no GPL demosaic packs) stay
separate files in the one-folder build, so they can be replaced. Keep `docs/THIRD_PARTY_NOTICES.md` and the licence
texts with every release. PyInstaller is GPL-2.0-or-later **with** an exception that allows shipping programs built
with it. No HEIC decoder is bundled (its wheel carries GPL code).
