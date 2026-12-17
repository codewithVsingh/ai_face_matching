# EventLens desktop (Phase 20)

A small app for a photographer's own computer: it watches folders and uploads to an event (resuming after a lost connection or a restart), and it can help pick the best frames before anything is uploaded. It **only reads** your original photos: it never deletes, moves or renames them. Contract and limits: `docs/architecture/DESKTOP_UPLOADER_CONTRACT.md`, `docs/phases/PHASE_20_COMPLETION_REPORT.md`.

There is **no installer yet**. Run it from the project, with the backend's Python environment (it needs `opencv-python`, `numpy`, `Pillow`, `httpx`, `fastapi` and `uvicorn`, which that environment already has):

```
cd desktop
..\backend\.venv\Scripts\python.exe -m eventlens_desktop
```

It prints a link (`http://127.0.0.1:<port>/?k=...`) that only works on this computer and opens it in your browser. Options: `--no-browser` (print the link only), `--port N`, `--no-ui` (watch and upload, no screens), `--cull FOLDER` (analyse a folder and print a summary; changes nothing).

1. In the portal open **Settings > Computers > Link a computer**; type the code into the **Connection** tab (codes work once and expire after ten minutes).
2. **Watched folders**: choose a folder and the event (and album) its photos go to.
3. **Cull photos**: look through a folder first, adjust the settings, compare side by side, keep or reject, then **Copy selected** or **Upload selected only**.

State lives in `%LOCALAPPDATA%\EventLensDesktop` (set `EVENTLENS_DESKTOP_HOME` to use another folder). Tests: `cd desktop && ..\backend\.venv\Scripts\python.exe -m pytest tests` (synthetic images only).
