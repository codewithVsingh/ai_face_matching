"""The background upload engine: scans watched folders, reconciles with the server, uploads one
file at a time, and survives sleeping, network loss, restarts and a revoked link.

`step()` does one unit of work and says whether it did anything, so tests can drive the engine
without threads; `start()` runs it in a thread."""

from __future__ import annotations

import threading
from pathlib import Path

from eventlens_desktop import formats, reconcile, store, tokenstore, watcher
from eventlens_desktop.api import DeviceClient, Offline, ServerBusy, ServerRefused, Unauthorized
from eventlens_desktop.throttle import Throttle, within_active_hours
from eventlens_desktop.uploader import Interrupted, Uploader

SCAN_EVERY = 10.0
MAX_ATTEMPTS = 8
BACKOFF = (2.0, 4.0, 8.0, 15.0, 30.0, 60.0)
PRECHECK_BATCH = 200


class Engine:
    def __init__(self, *, client_factory=None, sleep=None, scan_every: float = SCAN_EVERY, settle: float = watcher.SETTLE_SECONDS):
        self._factory = client_factory or self._default_client
        self.throttle = Throttle(store.get_setting("bandwidth_kbps", 0))
        self.paused: bool = bool(store.get_setting("paused", False))
        self.offline = False
        self.needs_reconnect = False
        self.last_error: str | None = None
        self.progress: dict[int, int] = {}
        self.current: int | None = None
        self._cancel: set[int] = set()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._scan_every, self._settle = scan_every, settle
        self._last_scan = 0.0
        self._fail_streak = 0
        self._wait = sleep or (lambda s: self._stop.wait(s))
        self._client: DeviceClient | None = None
        self._recover()

    def _recover(self) -> None:
        """A job left 'uploading' means the app was killed or the computer lost power mid-file.
        Nothing is running yet, so put it back in line; the uploader resumes from the server's
        own list of stored parts."""
        with store.db() as c:
            c.execute("UPDATE job SET state='queued', updated_at=? WHERE state='uploading'", (store.now(),))

    # ---- connection ----------------------------------------------------------------------------
    @staticmethod
    def _default_client() -> DeviceClient | None:
        server, token = store.get_setting("server"), tokenstore.load()
        return DeviceClient(server, token) if server and token else None

    def client(self) -> DeviceClient | None:
        if self._client is None:
            self._client = self._factory()
        return self._client

    def reset_client(self) -> None:
        if self._client is not None:
            self._client.close()
        self._client = None
        self.needs_reconnect = False
        self.offline = False

    @property
    def connected(self) -> bool:
        return self.client() is not None and not self.needs_reconnect

    # ---- controls ------------------------------------------------------------------------------
    def set_paused(self, value: bool) -> None:
        self.paused = value
        store.set_setting("paused", value)

    def set_bandwidth(self, kbps: int) -> None:
        kbps = max(0, int(kbps))
        store.set_setting("bandwidth_kbps", kbps)
        self.throttle.set_rate(kbps)

    def cancel_job(self, job_id: int) -> None:
        self._cancel.add(job_id)
        with store.db() as c:
            c.execute("UPDATE job SET state='cancelled', note='Cancelled.', updated_at=? WHERE id=? AND state IN ('queued','uploading')",
                      (store.now(), job_id))  # fmt: skip

    def should_stop(self, job_id: int) -> str | None:
        if self._stop.is_set():
            return "stopped"
        if job_id in self._cancel:
            return "cancelled"
        if self.paused or not within_active_hours(store.get_setting("active_hours")):
            return "paused"
        return None

    def _progress(self, job_id: int, sent: int) -> None:
        self.progress[job_id] = sent

    # ---- one unit of work ----------------------------------------------------------------------
    def can_work(self) -> bool:
        return (
            not self.paused
            and self.connected
            and within_active_hours(store.get_setting("active_hours"))
        )

    def scan_all(self, force: bool = False) -> int:
        now = store.now()
        if not force and now - self._last_scan < self._scan_every:
            return 0
        self._last_scan = now
        n = 0
        for f in store.rows("SELECT * FROM folder WHERE auto_upload = 1"):
            n += watcher.scan_folder(f, settle=self._settle)
        return n

    def step(self) -> bool:
        if self.needs_reconnect or self.client() is None:
            return False
        if self.offline:
            return self._probe()
        did = self.scan_all() > 0
        if not self.can_work():
            return did
        try:
            did = self._precheck() or did
            job = store.one("SELECT * FROM job WHERE state = 'queued' ORDER BY id LIMIT 1")
            if job is None:
                return did
            self._run_job(job)
            return True
        except Offline:
            self._go_offline()
            return True
        except Unauthorized:
            self.needs_reconnect = True
            self.last_error = "This computer is no longer linked. Link it again."
            return True

    def _probe(self) -> bool:
        """While offline: wait out the back-off, then ask the server whether it is back."""
        delay = BACKOFF[min(self._fail_streak - 1, len(BACKOFF) - 1)] if self._fail_streak else BACKOFF[0]
        self._wait(delay)
        if self._stop.is_set():
            return False
        try:
            self.client().me()
        except Offline:
            self._fail_streak += 1
            return True
        except Unauthorized:
            self.needs_reconnect = True
            return True
        except (ServerBusy, ServerRefused):
            pass
        self.offline, self._fail_streak = False, 0
        self.last_error = None
        return True

    def _go_offline(self) -> None:
        self.offline = True
        self._fail_streak += 1
        self.last_error = "The server cannot be reached. Uploads continue automatically when it is back."

    def _precheck(self) -> bool:
        jobs = store.rows("SELECT * FROM job WHERE state = 'queued' AND sha256 IS NULL ORDER BY id LIMIT ?", (PRECHECK_BATCH,))
        if not jobs:
            return False
        return reconcile.precheck(self.client(), jobs, lambda: self.should_stop(0)) > 0

    def _run_job(self, job: dict) -> None:
        jid = job["id"]
        with store.db() as c:
            c.execute("UPDATE job SET state='uploading', attempts=attempts+1, updated_at=? WHERE id=?", (store.now(), jid))
        self.current = jid
        up = Uploader(self.client(), self.throttle, self.should_stop, self._progress)
        try:
            out = up.run(job)
        except Interrupted as exc:
            self._finish(job, "queued" if exc.reason != "cancelled" else "cancelled", None, None, record=False)
            self._cancel.discard(jid)
        except formats.Unsupported as exc:
            self._finish(job, "skipped", "skipped", exc.message)
        except FileNotFoundError:
            self._finish(job, "failed", "failed", "The file is no longer there.")
        except OSError as exc:
            self._finish(job, "failed", "failed", f"The file could not be read ({exc.__class__.__name__}).")
        except ServerRefused as exc:
            self._finish(job, "failed", "failed", exc.message or "The server refused this file.")
        except ServerBusy as exc:
            self._finish(job, "failed" if job["attempts"] + 1 >= MAX_ATTEMPTS else "queued", "failed" if job["attempts"] + 1 >= MAX_ATTEMPTS else None, "The server was busy.", record=job["attempts"] + 1 >= MAX_ATTEMPTS)
            self._wait(exc.retry_after or BACKOFF[min(job["attempts"], len(BACKOFF) - 1)])
        except (Offline, Unauthorized):
            self._finish(job, "queued", None, None, record=False)
            raise
        else:
            self._fail_streak = 0
            self._finish(job, "done", out.outcome, out.note, asset_id=out.asset_id)
        finally:
            self.current = None
            self.progress.pop(jid, None)

    def _finish(self, job: dict, state: str, outcome: str | None, note: str | None, *, record: bool = True, asset_id: str | None = None) -> None:
        with store.db() as c:
            c.execute(
                "UPDATE job SET state=?, note=?, asset_id=COALESCE(?, asset_id), sent=CASE WHEN ?='done' THEN size ELSE sent END, updated_at=? WHERE id=?",
                (state, note, asset_id, state, store.now(), job["id"]),
            )
            if record and outcome:
                name = c.execute("SELECT event_name FROM folder WHERE id = ?", (job["folder_id"],)).fetchone()
                c.execute(
                    "INSERT INTO history (at, path, event_id, event_name, outcome, size, note) VALUES (?,?,?,?,?,?,?)",
                    (store.now(), Path(job["path"]).name, job["event_id"], name["event_name"] if name else "", outcome, job["size"], note),
                )

    # ---- thread --------------------------------------------------------------------------------
    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="eventlens-upload", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=10)

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                busy = self.step()
            except Exception as exc:  # noqa: BLE001 - the loop must survive anything
                self.last_error = f"Unexpected problem: {exc.__class__.__name__}"
                busy = False
            if not busy:
                self._stop.wait(0.5)

    # ---- numbers for the screen ----------------------------------------------------------------
    def counts(self) -> dict[str, int]:
        out = {s: 0 for s in ("queued", "uploading", "done", "failed", "skipped", "cancelled")}
        for r in store.rows("SELECT state, COUNT(*) n FROM job GROUP BY state"):
            out[r["state"]] = r["n"]
        return out
