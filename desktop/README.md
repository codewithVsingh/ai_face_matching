# EventLens desktop (Phase 20)

A small app for a photographer's own computer: it watches folders and uploads to an event (resuming after a lost connection or a restart), and it can help pick the best frames before anything is uploaded. It **only reads** your original photos: it never deletes, moves or renames them. Contract and limits: `docs/architecture/DESKTOP_UPLOADER_CONTRACT.md`, `docs/phases/PHASE_20_COMPLETION_REPORT.md`.

**Installed program (22.6):** build it with `desktop/winbuild/` (see its README): a per-user installer, an icon near the clock, optional start with Windows, and signed updates from your server. The installer script has not been compiled yet.

From the project, with the backend's Python environment (it needs `opencv-python`, `numpy`, `Pillow`, `httpx`, `fastapi` and `uvicorn`, which that environment already has; the icon, full RAW and the Windows key store need `pystray`, `rawpy` and `keyring`):

```
cd desktop
..\backend\.venv\Scripts\python.exe -m eventlens_desktop
```

It prints a link (`http://127.0.0.1:<port>/?k=...`) that only works on this computer and opens it in your browser. Options: `--no-browser` (print the link only), `--port N`, `--no-ui` (watch and upload, no screens), `--cull FOLDER` (analyse a folder and print a summary; changes nothing), `--background` (start quietly with the icon, open no page), `--version`. Only one copy runs; a second start opens the first one's page.

1. In the portal open **Settings > Computers > Link a computer**; type the code into the **Connection** tab (codes work once and expire after ten minutes).
2. **Watched folders**: choose a folder and the event (and album) its photos go to.
3. **Cull photos**: look through a folder first, adjust the settings, compare side by side, keep or reject, then **Copy selected** or **Upload selected only**.

State lives in `%LOCALAPPDATA%\EventLensDesktop` (set `EVENTLENS_DESKTOP_HOME` to use another folder). Tests: `cd desktop && ..\backend\.venv\Scripts\python.exe -m pytest tests` (synthetic images only).
