"""Upload one file through the server's multipart session contract, resumably.

Resume rule: the server's own list of stored parts (GET /api/device/uploads/{id}) decides what is
still missing. The Idempotency-Key kept in the job finds the same session after a crash or restart.
The original photo is only read; what is sent is the file itself (JPEG/PNG/WebP) or the converted
copy in the app's cache folder (RAW preview / HEIC)."""

from __future__ import annotations

import hashlib
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path

from eventlens_desktop import formats, store
from eventlens_desktop.api import DeviceClient, Offline, ServerBusy, ServerRefused
from eventlens_desktop.throttle import Throttle

CHUNK = 64 * 1024


class Interrupted(Exception):
    """Told to stop (paused, cancelled, shutting down). The server keeps the parts already stored."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


@dataclass
class Outcome:
    outcome: str  # uploaded | already_there
    note: str | None = None
    asset_id: str | None = None


def sha256_of(path: Path, size: int, mtime: float, should_stop: Callable[[], str | None] = lambda: None) -> str:
    key = store.path_key(path)
    hit = store.one("SELECT sha256 FROM hashcache WHERE path = ? AND size = ? AND mtime = ?", (key, size, mtime))
    if hit:
        return hit["sha256"]
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(1024 * 1024):
            reason = should_stop()
            if reason:
                raise Interrupted(reason)
            h.update(chunk)
    digest = h.hexdigest()
    with store.db() as c:
        c.execute(
            "INSERT INTO hashcache (path, size, mtime, sha256) VALUES (?,?,?,?) "
            "ON CONFLICT(path) DO UPDATE SET size=excluded.size, mtime=excluded.mtime, sha256=excluded.sha256",
            (key, size, mtime, digest),
        )
    return digest


class Uploader:
    def __init__(
        self,
        client: DeviceClient,
        throttle: Throttle,
        should_stop: Callable[[int], str | None],
        on_progress: Callable[[int, int], None] = lambda job_id, sent: None,
    ):
        self.client, self.throttle = client, throttle
        self.should_stop, self.on_progress = should_stop, on_progress

    # ---- helpers -------------------------------------------------------------------------------
    def _stream(self, job_id: int, path: Path, start: int, length: int, base_sent: int) -> Iterator[bytes]:
        sent = 0
        with open(path, "rb") as f:
            f.seek(start)
            while sent < length:
                reason = self.should_stop(job_id)
                if reason:
                    raise Interrupted(reason)
                chunk = f.read(min(CHUNK, length - sent))
                if not chunk:
                    raise OSError("the file ended early (it changed while uploading?)")
                self.throttle.acquire(len(chunk), lambda: self.should_stop(job_id) is not None)
                reason = self.should_stop(job_id)
                if reason:
                    raise Interrupted(reason)
                sent += len(chunk)
                self.on_progress(job_id, base_sent + sent)
                yield chunk

    def _put(self, job_id: int, url_info: dict, path: Path, start: int, length: int, base_sent: int, renew) -> None:
        for attempt in (1, 2):
            resp = self.client.put(url_info, self._stream(job_id, path, start, length, base_sent), length=length)
            if resp.status_code in (200, 201, 204):
                return
            if resp.status_code == 403 and attempt == 1:
                url_info = renew()  # the signed URL expired: ask for a fresh one, once
                continue
            if resp.status_code >= 500 or resp.status_code == 429:
                raise ServerBusy(None, "Storage is busy.")
            raise ServerRefused(resp.status_code, None, "Storage refused the upload.")

    # ---- the whole file ------------------------------------------------------------------------
    def run(self, job: dict) -> Outcome:
        job_id = job["id"]
        src = Path(job["path"])
        st = src.stat()  # FileNotFoundError -> the caller marks the job failed
        prepared = formats.prepare(src, st.st_size, st.st_mtime)  # may raise formats.Unsupported
        up_path = prepared.path
        ust = up_path.stat()
        digest = job.get("sha256") or sha256_of(up_path, ust.st_size, ust.st_mtime, lambda: self.should_stop(job_id))
        body = {
            "filename": prepared.filename,
            "size": ust.st_size,
            "content_type": prepared.content_type,
            "sha256": digest,
            "album_id": job.get("album_id"),
            "relative_path": job.get("relative_path") if job.get("album_id") else None,
        }
        sess = self.client.start_upload(job["event_id"], body, job["idem_key"])
        sid = sess["id"]
        with store.db() as c:
            c.execute("UPDATE job SET upload_id = ?, sha256 = ?, size = ?, updated_at = ? WHERE id = ?",
                      (sid, digest, ust.st_size, store.now(), job_id))  # fmt: skip
        if sess["state"] == "verified":
            return self._outcome(sess, prepared)

        total = ust.st_size
        if sess["mode"] == "single":
            urls = sess.get("uploads") or self.client.renew(sid, [1])["uploads"]
            self._put(job_id, urls[0], up_path, 0, total, 0, lambda: self.client.renew(sid, [1])["uploads"][0])
            self.on_progress(job_id, total)
        else:
            part_size, count = sess["part_size"], sess["part_count"]
            have = {p["number"]: p["size"] for p in (sess.get("uploaded_parts") or [])}
            if sess.get("uploaded_parts") is None and sess["state"] != "created":
                have = {p["number"]: p["size"] for p in (self.client.upload_state(sid).get("uploaded_parts") or [])}
            done_bytes = sum(have.values())
            self.on_progress(job_id, done_bytes)
            missing = [n for n in range(1, count + 1) if n not in have]
            per_call = max(1, int(sess.get("max_part_urls") or 8))
            for i in range(0, len(missing), per_call):
                batch = missing[i : i + per_call]
                for u in self.client.renew(sid, batch)["uploads"]:
                    n = u["number"]
                    start = (n - 1) * part_size
                    length = min(part_size, total - start)
                    self._put(job_id, u, up_path, start, length, done_bytes, lambda n=n: self.client.renew(sid, [n])["uploads"][0])
                    done_bytes += length
                    self.on_progress(job_id, done_bytes)
        done = self.client.complete(sid)
        if done.get("state") != "verified":
            raise ServerRefused(422, done.get("failure_code"), done.get("message") or "The server did not accept this file.")
        return self._outcome(done, prepared)

    @staticmethod
    def _outcome(sess: dict, prepared: formats.Prepared) -> Outcome:
        asset = (sess.get("asset") or {}).get("id") or sess.get("asset_id")
        if sess.get("duplicate"):
            return Outcome("already_there", "This exact photo was already in the event.", asset)
        return Outcome("uploaded", prepared.note, asset)


__all__ = ["Interrupted", "Offline", "Outcome", "Uploader", "sha256_of"]
