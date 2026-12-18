"""The desktop app's local web server: bound to 127.0.0.1 only, for the page the app opens in your
browser. It is protected against other websites and other programs on the computer:

* Host header must be this server (stops DNS-rebinding),
* a per-launch secret (handed over once in the opening link, then an HttpOnly SameSite=Strict cookie),
* state-changing calls must come from this page's own origin (no CORS at all),
* strict CSP, no framing, nothing cached.
"""


import secrets
import threading
from pathlib import Path
from urllib.parse import urlparse

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from pydantic import BaseModel, Field

from eventlens_desktop import autostart, formats, paths, reconcile, store, tokenstore, updater, watcher
from eventlens_desktop.api import DeviceClient, Offline, ServerBusy, ServerRefused, Unauthorized
from eventlens_desktop.culling import decide, export, runner
from eventlens_desktop.culling.faces import load_default
from eventlens_desktop.engine import Engine

STATIC = Path(__file__).parent / "static"
COOKIE = "eld"


class Job(BaseModel):
    state: str = "idle"
    done: int = 0
    total: int = 0
    result: dict | None = None
    error: str | None = None


class Runtime:
    """Everything the screens read or change while the app runs."""

    def __init__(self, engine: Engine, port: int):
        self.engine, self.port = engine, port
        self.secret = secrets.token_urlsafe(24)
        self.reconcile_job = Job()
        self.export_jobs: dict[int, Job] = {}
        self.face_model = load_default() is not None
        # updates (22.6): what was found, whether its installer is downloaded and verified
        self.update: updater.Update | None = None
        self.update_ready = False
        self.update_error: str | None = None
        self.update_checked_at: float | None = None
        self.transport = None  # tests replace the network
        self.registry = None  # tests replace the Windows registry
        self.run_installer = None  # tests replace starting the installer
        self.quit = lambda: None  # set by the program: close the app
        self.tray_running = False

    def check_update(self) -> None:
        """Ask the server, keep the answer. Never raises; the sentence to show is kept."""
        try:
            self.update = updater.check(transport=self.transport)
            self.update_ready = False
            self.update_error = None
        except updater.UpdateError as e:
            self.update, self.update_error = None, str(e)
        self.update_checked_at = store.now()


def tray_available() -> bool:
    from eventlens_desktop import tray

    return tray.available()


def host_ok(host: str, port: int) -> bool:
    return host.lower() in {f"127.0.0.1:{port}", f"localhost:{port}"}


def build_app(rt: Runtime) -> FastAPI:
    app = FastAPI(title="EventLens desktop", docs_url=None, redoc_url=None, openapi_url=None)
    eng = rt.engine

    @app.middleware("http")
    async def guard(request: Request, call_next):
        if not host_ok(request.headers.get("host", ""), rt.port):
            return JSONResponse({"detail": "Not found"}, status_code=404)
        path = request.url.path
        if request.method not in ("GET", "HEAD"):
            origin = request.headers.get("origin")
            if origin is None or not host_ok(urlparse(origin).netloc, rt.port):
                return JSONResponse({"detail": "Not allowed"}, status_code=403)
        if path.startswith("/api/") and not secrets.compare_digest(request.cookies.get(COOKIE, ""), rt.secret):
            return JSONResponse({"detail": "Open this page from the link the app printed."}, status_code=401)
        resp = await call_next(request)
        resp.headers["Cache-Control"] = "no-store"
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["X-Frame-Options"] = "DENY"
        resp.headers["Referrer-Policy"] = "no-referrer"
        resp.headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' data: blob:; style-src 'self'; script-src 'self'; "
            "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
        )
        return resp

    # ---- page ----------------------------------------------------------------------------------
    @app.get("/", include_in_schema=False)
    def index(request: Request, k: str | None = None):
        if k is not None:
            if not secrets.compare_digest(k, rt.secret):
                raise HTTPException(404)
            r = RedirectResponse("/", status_code=303)
            r.set_cookie(COOKIE, rt.secret, httponly=True, samesite="strict", path="/")
            return r
        return FileResponse(STATIC / "index.html", media_type="text/html")

    @app.get("/health", include_in_schema=False)
    def health():
        """Tells a second start of the app that this copy is running. Carries nothing else."""
        return {"app": "eventlens-desktop"}

    @app.get("/static/{name}", include_in_schema=False)
    def static(name: str):
        f = (STATIC / name).resolve()
        if f.parent != STATIC.resolve() or not f.is_file():
            raise HTTPException(404)
        return FileResponse(f)

    # ---- helpers -------------------------------------------------------------------------------
    def client() -> DeviceClient:
        c = eng.client()
        if c is None:
            raise HTTPException(409, "This computer is not linked to a workspace yet.")
        return c

    def mapped(fn):
        try:
            return fn()
        except Offline:
            raise HTTPException(503, "The server cannot be reached right now.") from None
        except Unauthorized:
            eng.needs_reconnect = True
            raise HTTPException(401, "This computer is no longer linked. Link it again.") from None
        except ServerRefused as exc:
            raise HTTPException(exc.status if exc.status < 500 else 502, exc.message or "The server refused this.") from None
        except ServerBusy:
            raise HTTPException(503, "The server is busy. Try again in a moment.") from None

    # ---- state ---------------------------------------------------------------------------------
    @app.get("/api/state")
    def state():
        cur = None
        if eng.current is not None:
            j = store.one("SELECT id, path, size FROM job WHERE id = ?", (eng.current,))
            if j:
                cur = {"id": j["id"], "name": Path(j["path"]).name, "size": j["size"], "sent": eng.progress.get(j["id"], 0)}
        return {
            "version": paths.VERSION,
            "linked": eng.client() is not None,
            "needs_reconnect": eng.needs_reconnect,
            "offline": eng.offline,
            "last_error": eng.last_error,
            "server": store.get_setting("server"),
            "workspace": store.get_setting("workspace_name"),
            "user": store.get_setting("user_name"),
            "paused": eng.paused,
            "bandwidth_kbps": eng.throttle.rate_kbps,
            "active_hours": store.get_setting("active_hours") or {"enabled": False, "start": "22:00", "end": "06:00"},
            "counts": eng.counts(),
            "current": cur,
            "token_store": tokenstore.backend_name(),
            "heic_decoder": formats.heic_decoder_available(),
            "raw_decoder": formats.raw_decoder_available(),
            "raw_full": formats.raw_full_wanted(),
            "face_model": rt.face_model,
        }

    def update_view():
        u = rt.update
        return {
            "installed_app": paths.frozen(),
            "found": {"version": u.version, "notes": u.notes, "size": u.size} if u else None,
            "ready": rt.update_ready,
            "error": rt.update_error,
            "checked_at": rt.update_checked_at,
            "startup": {"supported": autostart.supported(rt.registry), "enabled": autostart.is_enabled(rt.registry)},
            "tray": {"available": tray_available(), "running": rt.tray_running},
        }

    @app.get("/api/update")
    def update_state():
        return update_view()

    @app.post("/api/update/check")
    def update_check():
        rt.check_update()
        return update_view()

    @app.post("/api/update/download")
    def update_download():
        if rt.update is None:
            raise HTTPException(409, "There is no update to download. Check for updates first.")
        try:
            updater.download(rt.update, transport=rt.transport)
        except updater.UpdateError as e:
            rt.update_error, rt.update_ready = str(e), False
            raise HTTPException(502, str(e)) from None
        rt.update_ready, rt.update_error = True, None
        return update_view()

    @app.post("/api/update/install")
    def update_install():
        if rt.update is None or not rt.update_ready:
            raise HTTPException(409, "Download the update first.")
        try:
            updater.install(rt.update, run=rt.run_installer, frozen=True if rt.run_installer else None)
        except updater.UpdateError as e:
            rt.update_ready, rt.update_error = False, str(e)
            raise HTTPException(409, str(e)) from None
        threading.Timer(1.0, rt.quit).start()  # the installer replaces this program
        return {"ok": True}

    class StartupIn(BaseModel):
        enabled: bool

    @app.post("/api/startup")
    def startup(body: StartupIn):
        try:
            autostart.set_enabled(body.enabled, rt.registry)
        except OSError as e:
            raise HTTPException(409, str(e)) from None
        return update_view()

    class Connect(BaseModel):
        server: str = Field(max_length=300)
        code: str = Field(max_length=40)
        label: str = Field(default="Desktop computer", max_length=60)

    @app.post("/api/connect")
    def connect(body: Connect):
        u = urlparse(body.server.strip())
        local = (u.hostname or "") in ("localhost", "127.0.0.1", "::1")
        if u.scheme not in ("http", "https") or not u.netloc or (u.scheme == "http" and not local):
            raise HTTPException(422, "Use the https:// address of your EventLens server (plain http is only allowed for this computer).")
        c = DeviceClient(f"{u.scheme}://{u.netloc}")
        try:
            got = mapped(lambda: c.pair(body.code.strip(), body.label.strip() or "Desktop computer"))
        finally:
            c.close()
        tokenstore.save(got["token"])
        store.set_setting("server", f"{u.scheme}://{u.netloc}")
        store.set_setting("workspace_name", got["workspace_name"])
        store.set_setting("user_name", got["user_name"])
        eng.reset_client()
        return {"ok": True}

    @app.post("/api/disconnect")
    def disconnect():
        tokenstore.clear()
        store.set_setting("server", None)
        eng.reset_client()
        return {"ok": True}

    @app.get("/api/events")
    def events():
        return mapped(lambda: client().events())

    # ---- folders -------------------------------------------------------------------------------
    @app.get("/api/browse")
    def browse(path: str = ""):
        import os
        import string

        if not path:
            roots = [f"{d}:/" for d in string.ascii_uppercase if os.path.exists(f"{d}:/")] if os.name == "nt" else ["/"]
            return {"path": "", "parent": None, "dirs": roots}
        p = Path(path)
        if not p.is_dir():
            raise HTTPException(404, "That folder does not exist.")
        dirs = []
        try:
            for e in sorted(os.scandir(p), key=lambda e: e.name.lower()):
                if e.is_dir(follow_symlinks=False) and not e.name.startswith((".", "$")):
                    dirs.append(e.name)
        except OSError:
            raise HTTPException(403, "That folder cannot be opened.") from None
        return {"path": str(p), "parent": str(p.parent) if p.parent != p else "", "dirs": dirs[:500]}

    @app.get("/api/folders")
    def folders():
        out = store.rows("SELECT * FROM folder ORDER BY id")
        for f in out:
            # counted by where the file is, not by which record queued it: a folder that was stopped and
            # added again still owns the photos it already sent (P20-9)
            prefix = f["path"].rstrip("/") + "/"
            q = store.one(
                "SELECT COUNT(*) n, SUM(state='done') d FROM job WHERE event_id = ? AND substr(path, 1, ?) = ?",
                (f["event_id"], len(prefix), prefix),
            )
            f["queued_total"], f["done"] = q["n"], q["d"] or 0
        return out

    class FolderIn(BaseModel):
        path: str = Field(max_length=1000)
        event_id: str = Field(max_length=64)
        event_name: str = Field(default="", max_length=200)
        album_id: str | None = Field(default=None, max_length=64)
        keep_subfolders: bool = True
        auto_upload: bool = True

    @app.post("/api/folders", status_code=201)
    def add_folder(body: FolderIn):
        p = Path(body.path)
        if not p.is_dir():
            raise HTTPException(422, "That folder does not exist.")
        if paths.home().resolve() in (p.resolve(), *p.resolve().parents):
            raise HTTPException(422, "That is the app's own folder.")
        with store.db() as c:
            if c.execute("SELECT 1 FROM folder WHERE path = ?", (store.path_key(p),)).fetchone():
                raise HTTPException(409, "This folder is already being watched.")
            cur = c.execute(
                "INSERT INTO folder (path, event_id, event_name, album_id, keep_subfolders, auto_upload, created_at) VALUES (?,?,?,?,?,?,?)",
                (store.path_key(p), body.event_id, body.event_name, body.album_id, int(body.keep_subfolders), int(body.auto_upload), store.now()),
            )
            fid = int(cur.lastrowid)
        return {"id": fid}

    @app.delete("/api/folders/{fid}", status_code=204)
    def remove_folder(fid: int):
        """Stops watching. Photos and what was already uploaded are not touched."""
        with store.db() as c:
            c.execute("DELETE FROM seen WHERE folder_id = ?", (fid,))
            c.execute("UPDATE job SET folder_id = NULL WHERE folder_id = ?", (fid,))
            c.execute("DELETE FROM folder WHERE id = ?", (fid,))
        return Response(status_code=204)

    @app.post("/api/folders/{fid}/scan")
    def scan(fid: int):
        f = store.one("SELECT * FROM folder WHERE id = ?", (fid,))
        if f is None:
            raise HTTPException(404)
        return {"queued": watcher.scan_folder(f, settle=0)}

    # ---- queue, history, settings ---------------------------------------------------------------
    @app.get("/api/queue")
    def queue(state: str | None = None, limit: int = 200):
        limit = max(1, min(limit, 1000))
        if state:
            rows = store.rows("SELECT * FROM job WHERE state = ? ORDER BY id DESC LIMIT ?", (state, limit))
        else:
            rows = store.rows("SELECT * FROM job ORDER BY CASE state WHEN 'uploading' THEN 0 WHEN 'queued' THEN 1 ELSE 2 END, id DESC LIMIT ?", (limit,))
        for r in rows:
            r["name"] = Path(r["path"]).name
            r["sent"] = eng.progress.get(r["id"], r["sent"])
            del r["path"], r["idem_key"], r["upload_id"]
        return rows

    class Paused(BaseModel):
        paused: bool

    @app.post("/api/queue/pause")
    def pause(body: Paused):
        eng.set_paused(body.paused)
        return {"paused": eng.paused}

    @app.post("/api/jobs/{jid}/cancel")
    def cancel(jid: int):
        eng.cancel_job(jid)
        return {"ok": True}

    @app.post("/api/jobs/retry-failed")
    def retry_failed():
        with store.db() as c:
            n = c.execute("UPDATE job SET state='queued', attempts=0, note=NULL, updated_at=? WHERE state='failed'", (store.now(),)).rowcount
        return {"ok": True, "requeued": n}

    @app.post("/api/jobs/{jid}/retry")
    def retry(jid: int):
        with store.db() as c:
            c.execute("UPDATE job SET state='queued', attempts=0, note=NULL, updated_at=? WHERE id=? AND state IN ('failed','cancelled','skipped')", (store.now(), jid))
        eng._cancel.discard(jid)
        return {"ok": True}

    class SettingsIn(BaseModel):
        bandwidth_kbps: int | None = Field(default=None, ge=0, le=10_000_000)
        active_hours: dict | None = None
        raw_full: bool | None = None

    @app.post("/api/settings")
    def settings(body: SettingsIn):
        if body.raw_full is not None:
            store.set_setting("raw_full", body.raw_full)
        if body.bandwidth_kbps is not None:
            eng.set_bandwidth(body.bandwidth_kbps)
        if body.active_hours is not None:
            ah = body.active_hours
            try:
                from eventlens_desktop.throttle import parse_hhmm

                parse_hhmm(ah["start"])
                parse_hhmm(ah["end"])
            except Exception:  # noqa: BLE001
                raise HTTPException(422, "Times must look like 22:00.") from None
            store.set_setting("active_hours", {"enabled": bool(ah.get("enabled")), "start": ah["start"], "end": ah["end"]})
        return {"ok": True}

    @app.get("/api/history")
    def history(limit: int = 300):
        return store.rows("SELECT * FROM history ORDER BY id DESC LIMIT ?", (max(1, min(limit, 2000)),))

    # ---- reconcile -----------------------------------------------------------------------------
    class ReconcileIn(BaseModel):
        folder_id: int

    @app.post("/api/reconcile")
    def start_reconcile(body: ReconcileIn):
        f = store.one("SELECT * FROM folder WHERE id = ?", (body.folder_id,))
        if f is None:
            raise HTTPException(404)
        if rt.reconcile_job.state == "running":
            raise HTTPException(409, "A comparison is already running.")
        c = client()
        rt.reconcile_job = Job(state="running")

        def work():
            job = rt.reconcile_job

            def prog(d, t):
                job.done, job.total = d, t

            try:
                job.result = reconcile.report(c, f, prog)
                job.state = "done"
            except Offline:
                job.state, job.error = "failed", "The server cannot be reached."
            except Unauthorized:
                eng.needs_reconnect = True
                job.state, job.error = "failed", "This computer is no longer linked."
            except Exception as exc:  # noqa: BLE001
                job.state, job.error = "failed", f"The comparison stopped ({exc.__class__.__name__})."

        threading.Thread(target=work, daemon=True).start()
        return {"ok": True}

    @app.get("/api/reconcile")
    def reconcile_status():
        return rt.reconcile_job.model_dump()

    # ---- culling -------------------------------------------------------------------------------
    def cull_items(set_id: int) -> list[dict]:
        return store.rows("SELECT * FROM cull_item WHERE set_id = ? ORDER BY COALESCE(taken, mtime), rel", (set_id,))

    def load_set(set_id: int) -> dict:
        s = store.one("SELECT * FROM cull_set WHERE id = ?", (set_id,))
        if s is None:
            raise HTTPException(404, "Not found")
        return s

    def saved_prefs(s: dict) -> dict:
        import json

        return decide.merged_prefs(json.loads(s["prefs"] or "{}") or store.get_setting("cull_prefs", {}))

    class CullIn(BaseModel):
        path: str = Field(max_length=1000)

    def count_for_plan(folder: str) -> None:
        """A linked computer's culling counts against the plan's monthly number. Not linked, or no
        connection (a venue with no internet): culling still works and is not counted."""
        c = eng.client()
        root = Path(folder)
        if c is None or not root.is_dir():
            return
        photos = sum(1 for _ in watcher.walk(root))
        if not photos:
            return
        try:
            c.cull_allowance(photos)
        except (Offline, ServerBusy):
            return
        except Unauthorized:
            eng.needs_reconnect = True
        except ServerRefused as exc:
            if exc.status == 402:
                raise HTTPException(402, exc.message) from None

    @app.post("/api/cull", status_code=201)
    def cull_start(body: CullIn):
        count_for_plan(body.path)
        try:
            sid = runner.start(body.path)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from None
        return {"id": sid}

    @app.get("/api/cull")
    def cull_list():
        return store.rows("SELECT id, path, state, total, done, created_at FROM cull_set ORDER BY id DESC LIMIT 30")

    @app.get("/api/cull/{set_id}")
    def cull_get(set_id: int):
        s = load_set(set_id)
        items = cull_items(set_id)
        prefs = saved_prefs(s)
        verdicts = decide.decide(items, prefs)
        out = []
        for it in items:
            v = verdicts[it["id"]]
            out.append({
                "id": it["id"], "rel": it["rel"], "size": it["size"], "w": it["width"], "h": it["height"],
                "sharp": it["sharp"], "face_sharp": it["face_sharp"], "eye_open": it["eye_open"], "faces": it["faces"],
                "eyes_note": it["eyes_note"], "error": it["error"], "taken": it["taken"],
                "suggestion": v.suggestion, "reasons": v.reasons, "group": v.group, "group_size": v.group_size,
                "best": v.best_in_group, "override": it["override"],
                "choice": decide.final_choice(v.suggestion, it["override"]),
            })  # fmt: skip
        return {
            "set": {k: s[k] for k in ("id", "path", "state", "total", "done", "note")},
            "prefs": prefs,
            "labels": decide.REASON_LABEL,
            "summary": decide.summarise([i for i in items if not i["error"]], {k: v for k, v in verdicts.items()}),
            "items": out,
        }

    class PrefsIn(BaseModel):
        prefs: dict

    @app.post("/api/cull/{set_id}/prefs")
    def cull_prefs(set_id: int, body: PrefsIn):
        import json

        load_set(set_id)
        merged = decide.merged_prefs(body.prefs)
        with store.db() as c:
            c.execute("UPDATE cull_set SET prefs = ? WHERE id = ?", (json.dumps(merged), set_id))
        store.set_setting("cull_prefs", merged)  # the next folder starts with the same settings
        return {"ok": True}

    class OverrideIn(BaseModel):
        ids: list[int] = Field(max_length=20000)
        choice: str | None = None

    @app.post("/api/cull/{set_id}/override")
    def cull_override(set_id: int, body: OverrideIn):
        load_set(set_id)
        if body.choice not in (None, "keep", "reject"):
            raise HTTPException(422, "Choose keep, reject or nothing.")
        with store.db() as c:
            c.executemany("UPDATE cull_item SET override = ? WHERE set_id = ? AND id = ?", [(body.choice, set_id, i) for i in body.ids])
        return {"ok": True}

    def _item(set_id: int, item_id: int) -> dict:
        it = store.one("SELECT * FROM cull_item WHERE set_id = ? AND id = ?", (set_id, item_id))
        if it is None:
            raise HTTPException(404)
        return it

    @app.get("/api/cull/{set_id}/thumb/{item_id}")
    def cull_thumb(set_id: int, item_id: int):
        _item(set_id, item_id)
        f = runner.thumb_path(set_id, item_id)
        if not f.exists():
            raise HTTPException(404)
        return FileResponse(f, media_type="image/jpeg")

    @app.get("/api/cull/{set_id}/image/{item_id}")
    def cull_image(set_id: int, item_id: int, side: int = 1800):
        it = _item(set_id, item_id)
        try:
            data = runner.preview_jpeg(it["path"], max(300, min(side, 4000)))
        except (formats.Unsupported, OSError):
            raise HTTPException(404, "This photo cannot be shown.") from None
        return Response(data, media_type="image/jpeg")

    def _selected(set_id: int) -> list[dict]:
        s = load_set(set_id)
        items = [i for i in cull_items(set_id) if not i["error"]]
        verdicts = decide.decide(items, saved_prefs(s))
        return [i for i in items if decide.final_choice(verdicts[i["id"]].suggestion, i["override"]) == "keep"]

    class ExportIn(BaseModel):
        destination: str = Field(max_length=1000)

    @app.post("/api/cull/{set_id}/export")
    def cull_export(set_id: int, body: ExportIn):
        s = load_set(set_id)
        chosen = _selected(set_id)
        if not chosen:
            raise HTTPException(409, "Nothing is selected yet.")
        job = Job(state="running", total=len(chosen))
        rt.export_jobs[set_id] = job

        def work():
            try:
                job.result = export.export_selected(chosen, Path(s["path"]), Path(body.destination), lambda d, t: setattr(job, "done", d))
                job.state = "done"
            except export.ExportError as exc:
                job.state, job.error = "failed", str(exc)
            except OSError as exc:
                job.state, job.error = "failed", f"The copy stopped ({exc.__class__.__name__})."

        threading.Thread(target=work, daemon=True).start()
        return {"ok": True, "count": len(chosen)}

    @app.get("/api/cull/{set_id}/export")
    def cull_export_status(set_id: int):
        return (rt.export_jobs.get(set_id) or Job()).model_dump()

    class UploadIn(BaseModel):
        event_id: str = Field(max_length=64)
        event_name: str = Field(default="", max_length=200)
        album_id: str | None = Field(default=None, max_length=64)

    @app.post("/api/cull/{set_id}/upload")
    def cull_upload(set_id: int, body: UploadIn):
        """Queue ONLY the selected photos. Everything else stays on this computer."""
        s = load_set(set_id)
        chosen = _selected(set_id)
        if not chosen:
            raise HTTPException(409, "Nothing is selected yet.")
        root = Path(s["path"])
        folder = {"id": None, "event_id": body.event_id, "album_id": body.album_id}
        with store.db() as c:
            for it in chosen:
                rel_dir = Path(it["rel"]).parent.as_posix()
                watcher.enqueue(c, folder, it["path"], it["size"], it["mtime"], None if rel_dir == "." or not body.album_id else rel_dir)
        return {"queued": len(chosen)}

    return app
