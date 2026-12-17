"""Analyse a folder in the background and keep the results in the app's own database.

Resumable: items already measured (same path, size and modified time) are not measured again."""

from __future__ import annotations

import io
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path


from eventlens_desktop import formats, paths, store, watcher
from eventlens_desktop.culling import faces as faces_mod
from eventlens_desktop.culling import metrics
from eventlens_desktop.uploader import sha256_of

THUMB_SIDE = 360
_local = threading.local()


def _detector(factory):
    if not hasattr(_local, "det"):
        _local.det = factory() if factory else None
    return _local.det


def thumb_path(set_id: int, item_id: int) -> Path:
    d = paths.thumbs_dir() / str(set_id)
    d.mkdir(parents=True, exist_ok=True)
    return d / f"{item_id}.jpg"


def create_set(folder: str) -> int:
    root = Path(folder)
    if not root.is_dir():
        raise ValueError("That folder does not exist.")
    with store.db() as c:
        cur = c.execute("INSERT INTO cull_set (path, state, created_at) VALUES (?, 'scanning', ?)", (store.path_key(root), store.now()))
        return int(cur.lastrowid)


def _process(set_id: int, root: Path, file: Path, st, detector_factory) -> None:
    key = store.path_key(file)
    rel = file.relative_to(root).as_posix()
    with store.db() as c:
        row = c.execute("SELECT id, size, mtime, phash, error FROM cull_item WHERE set_id = ? AND path = ?", (set_id, key)).fetchone()
        if row and row["size"] == st.st_size and row["mtime"] == st.st_mtime and (row["phash"] or row["error"]):
            return
        if row is None:
            cur = c.execute("INSERT INTO cull_item (set_id, path, rel, size, mtime) VALUES (?,?,?,?,?)", (set_id, key, rel, st.st_size, st.st_mtime))
            item_id = int(cur.lastrowid)
        else:
            item_id = row["id"]
    try:
        digest = sha256_of(file, st.st_size, st.st_mtime)
        m = metrics.measure(file, _detector(detector_factory))
        im, _full, _t = formats.open_for_analysis(file, max_side=THUMB_SIDE)
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=80)
        thumb_path(set_id, item_id).write_bytes(buf.getvalue())
        vals = (digest, m.phash, m.width, m.height, m.sharp, m.face_sharp, m.dark, m.bright, m.mean_luma, m.faces, m.eye_open, m.eyes_note, m.taken, None, item_id)
    except formats.Unsupported as exc:
        vals = (None, None, None, None, None, None, None, None, None, None, None, None, None, exc.message, item_id)
    except Exception as exc:  # noqa: BLE001 - one unreadable file must not stop the folder
        vals = (None, None, None, None, None, None, None, None, None, None, None, None, None, f"Could not be read ({exc.__class__.__name__}).", item_id)
    with store.db() as c:
        c.execute(
            "UPDATE cull_item SET sha256=?, phash=?, width=?, height=?, sharp=?, face_sharp=?, dark=?, bright=?, mean_luma=?, "
            "faces=?, eye_open=?, eyes_note=?, taken=?, error=? WHERE id=?",
            vals,
        )
        c.execute("UPDATE cull_set SET done = done + 1 WHERE id = ?", (set_id,))


def run(set_id: int, workers: int = 3, detector_factory=faces_mod.load_default) -> None:
    """Measure every photo under the set's folder (blocking; the UI runs it in a thread)."""
    s = store.one("SELECT * FROM cull_set WHERE id = ?", (set_id,))
    root = Path(s["path"])
    files = list(watcher.walk(root))
    with store.db() as c:
        c.execute("UPDATE cull_set SET total = ?, done = 0, state = 'analysing' WHERE id = ?", (len(files), set_id))
    try:
        with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
            for f in [pool.submit(_process, set_id, root, p, st, detector_factory) for p, st in files]:
                f.result()
        state, note = "ready", None
    except Exception as exc:  # noqa: BLE001
        state, note = "failed", f"Analysis stopped ({exc.__class__.__name__})."
    with store.db() as c:
        c.execute("UPDATE cull_set SET state = ?, note = ? WHERE id = ?", (state, note, set_id))


def start(folder: str, **kw) -> int:
    set_id = create_set(folder)
    threading.Thread(target=run, args=(set_id,), kwargs=kw, name=f"eventlens-cull-{set_id}", daemon=True).start()
    return set_id


def preview_jpeg(path: str, side: int) -> bytes:
    """A larger JPEG of one photo for the compare view (made on request, never cached on disk)."""
    im, _full, _t = formats.open_for_analysis(Path(path), max_side=side)
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=88)
    return buf.getvalue()

