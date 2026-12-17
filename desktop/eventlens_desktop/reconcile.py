"""Local-to-cloud reconciliation: which of my files does the cloud event already hold?

Asked by content hash, and the answer covers only the files listed. Nothing here sends a photo."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from eventlens_desktop import formats, store, watcher
from eventlens_desktop.api import DeviceClient
from eventlens_desktop.uploader import Interrupted, sha256_of


def _hash_job(job: dict, should_stop) -> tuple[str, int] | None:
    """(sha256, size) of what would be uploaded for this job, or None if it cannot be prepared."""
    src = Path(job["path"])
    try:
        st = src.stat()
        prepared = formats.prepare(src, st.st_size, st.st_mtime)
        ust = prepared.path.stat()
        return sha256_of(prepared.path, ust.st_size, ust.st_mtime, should_stop), ust.st_size
    except formats.Unsupported as exc:
        with store.db() as c:
            c.execute("UPDATE job SET state='skipped', note=?, updated_at=? WHERE id=?", (exc.message, store.now(), job["id"]))
            c.execute(
                "INSERT INTO history (at, path, event_id, event_name, outcome, size, note) VALUES (?,?,?,?,?,?,?)",
                (store.now(), src.name, job["event_id"], "", "skipped", job["size"], exc.message),
            )
        return None
    except OSError:
        return None


def precheck(client: DeviceClient, jobs: list[dict], should_stop: Callable[[], str | None] = lambda: None) -> int:
    """Hash queued jobs, ask the server, and settle what it already holds. Returns jobs settled or hashed."""
    by_event: dict[str, list[tuple[dict, str, int]]] = {}
    touched = 0
    for job in jobs:
        try:
            got = _hash_job(job, should_stop)
        except Interrupted:
            break
        if got is None:
            touched += 1
            continue
        by_event.setdefault(job["event_id"], []).append((job, got[0], got[1]))
    for event_id, items in by_event.items():
        res = client.reconcile(event_id, [{"sha256": h, "size": s} for _, h, s in items])
        status = {r["sha256"]: r["status"] for r in res}
        with store.db() as c:
            for job, h, _size in items:
                st = status.get(h, "missing")
                if st == "uploaded":
                    c.execute("UPDATE job SET state='done', sha256=?, sent=size, note=?, updated_at=? WHERE id=?",
                              (h, "Already in the event; not uploaded again.", store.now(), job["id"]))  # fmt: skip
                    c.execute(
                        "INSERT INTO history (at, path, event_id, event_name, outcome, size, note) VALUES (?,?,?,?,?,?,?)",
                        (store.now(), Path(job["path"]).name, event_id, "", "already_there", job["size"], "Already in the event."),
                    )
                elif st == "in_trash":
                    c.execute("UPDATE job SET state='skipped', sha256=?, note=?, updated_at=? WHERE id=?",
                              (h, "This photo is in the event's trash. Restore it there instead.", store.now(), job["id"]))  # fmt: skip
                else:
                    c.execute("UPDATE job SET sha256=?, updated_at=? WHERE id=?", (h, store.now(), job["id"]))
                touched += 1
    return touched


def report(client: DeviceClient, folder: dict, progress: Callable[[int, int], None] = lambda done, total: None,
           should_stop: Callable[[], str | None] = lambda: None) -> dict:
    """Compare everything under a watched folder with the event. Read-only on both sides."""
    root = Path(folder["path"])
    files = [(p, st) for p, st in watcher.walk(root)]
    total = len(files)
    entries: list[dict] = []
    unsupported: list[dict] = []
    for i, (p, st) in enumerate(files):
        progress(i, total)
        try:
            prepared = formats.prepare(p, st.st_size, st.st_mtime)
            ust = prepared.path.stat()
            entries.append({"name": str(p.relative_to(root)).replace("\\", "/"), "sha256": sha256_of(prepared.path, ust.st_size, ust.st_mtime, should_stop), "size": ust.st_size})
        except formats.Unsupported as exc:
            unsupported.append({"name": str(p.relative_to(root)).replace("\\", "/"), "reason": exc.message})
        except OSError:
            unsupported.append({"name": str(p.relative_to(root)).replace("\\", "/"), "reason": "The file could not be read."})
    res = client.reconcile(folder["event_id"], [{"sha256": e["sha256"], "size": e["size"]} for e in entries]) if entries else []
    status = {r["sha256"]: r["status"] for r in res}
    buckets: dict[str, list[str]] = {"uploaded": [], "in_progress": [], "in_trash": [], "missing": []}
    for e in entries:
        buckets[status.get(e["sha256"], "missing")].append(e["name"])
    progress(total, total)
    return {
        "folder": folder["path"],
        "event": folder["event_name"],
        "total": total,
        "uploaded": len(buckets["uploaded"]),
        "in_progress": len(buckets["in_progress"]),
        "in_trash": len(buckets["in_trash"]),
        "missing": len(buckets["missing"]),
        "unsupported": len(unsupported),
        "missing_names": buckets["missing"][:200],
        "in_trash_names": buckets["in_trash"][:200],
        "unsupported_list": unsupported[:200],
    }
