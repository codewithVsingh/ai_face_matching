"""Watched folders: a polling scan (no extra dependency) that queues new photos once they have
stopped changing. Originals are only read - never moved, renamed, changed or deleted."""

from __future__ import annotations

import os
import uuid
from pathlib import Path

from eventlens_desktop import formats, paths, store

IGNORED_NAMES = {"thumbs.db", "desktop.ini", ".ds_store"}
IGNORED_SUFFIXES = (".tmp", ".part", ".crdownload", ".partial", ".download", ".lrdata")
SETTLE_SECONDS = 5.0  # a file must be unchanged this long before it is queued (still being copied?)


def _ignored(name: str) -> bool:
    low = name.lower()
    return low in IGNORED_NAMES or low.startswith(("~$", ".")) or low.endswith(IGNORED_SUFFIXES)


def walk(root: Path):
    """Every candidate photo under `root` (depth-first, sorted for a stable order)."""
    skip = paths.home().resolve()
    stack = [root]
    while stack:
        d = stack.pop()
        try:
            entries = sorted(os.scandir(d), key=lambda e: e.name.lower())
        except OSError:
            continue
        dirs = []
        for e in entries:
            if _ignored(e.name):
                continue
            try:
                if e.is_dir(follow_symlinks=False):
                    if Path(e.path).resolve() != skip:  # never the app's own cache
                        dirs.append(Path(e.path))
                elif e.is_file(follow_symlinks=False) and formats.kind_of(e.name):
                    yield Path(e.path), e.stat()
            except OSError:
                continue
        stack.extend(reversed(dirs))


def relative_dir(root: Path, file: Path) -> str | None:
    rel = file.parent.relative_to(root)
    return None if str(rel) == "." else rel.as_posix()


def _readable(path: Path) -> bool:
    try:
        with open(path, "rb") as f:
            f.read(1)
        return True
    except OSError:
        return False  # locked by the camera software or still being written


def scan_folder(folder: dict, *, settle: float = SETTLE_SECONDS, now: float | None = None) -> int:
    """Look at one watched folder; queue what is new and stable. Returns the number queued."""
    root = Path(folder["path"])
    if not root.is_dir():
        return 0
    now = store.now() if now is None else now
    queued = 0
    with store.db() as c:
        for file, st in walk(root):
            key = store.path_key(file)
            seen = c.execute(
                "SELECT size, mtime, first_seen, queued FROM seen WHERE folder_id = ? AND path = ?",
                (folder["id"], key),
            ).fetchone()
            if seen is None or seen["size"] != st.st_size or seen["mtime"] != st.st_mtime:
                c.execute(
                    "INSERT INTO seen (folder_id, path, size, mtime, first_seen, queued) VALUES (?,?,?,?,?,0) "
                    "ON CONFLICT(folder_id, path) DO UPDATE SET size=excluded.size, mtime=excluded.mtime, "
                    "first_seen=excluded.first_seen, queued=0",
                    (folder["id"], key, st.st_size, st.st_mtime, now),
                )
                first_seen, was_queued = now, 0
            else:
                first_seen, was_queued = seen["first_seen"], seen["queued"]
            if was_queued or not folder.get("auto_upload", 1):
                continue
            if now - first_seen < settle or now - st.st_mtime < settle or not _readable(file):
                continue
            rel = relative_dir(root, file) if folder.get("keep_subfolders") and folder.get("album_id") else None
            enqueue(c, folder, key, st.st_size, st.st_mtime, rel)
            c.execute("UPDATE seen SET queued = 1 WHERE folder_id = ? AND path = ?", (folder["id"], key))
            queued += 1
        c.execute("UPDATE folder SET last_scan_at = ? WHERE id = ?", (now, folder["id"]))
    return queued


def enqueue(
    c, folder: dict, path_key: str, size: int, mtime: float, relative_path: str | None
) -> None:
    """Add (or re-arm) the upload job for one file. A job already uploading is left alone."""
    t = store.now()
    row = c.execute(
        "SELECT id, state, size, src_mtime FROM job WHERE path = ? AND event_id = ?", (path_key, folder["event_id"])
    ).fetchone()
    if row is None:
        c.execute(
            "INSERT INTO job (folder_id, path, event_id, album_id, relative_path, state, size, src_mtime, idem_key, created_at, updated_at) "
            "VALUES (?,?,?,?,?,'queued',?,?,?,?,?)",
            (
                folder["id"], path_key, folder["event_id"], folder.get("album_id"), relative_path,
                size, mtime, "edu-" + uuid.uuid4().hex, t, t,
            ),
        )  # fmt: skip
    elif row["state"] in ("failed", "skipped", "cancelled") or (
        row["state"] == "done" and (row["size"] != size or row["src_mtime"] != mtime)
    ):
        # retried, or the file changed since it was uploaded: send it again (as a new version)
        c.execute(
            "UPDATE job SET state='queued', size=?, src_mtime=?, sent=0, upload_id=NULL, sha256=NULL, note=NULL, "
            "attempts=0, idem_key=?, relative_path=?, album_id=?, updated_at=? WHERE id=?",
            (size, mtime, "edu-" + uuid.uuid4().hex, relative_path, folder.get("album_id"), t, row["id"]),
        )
