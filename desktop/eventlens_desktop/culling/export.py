"""Export the selected photos by COPYING them. Originals are never moved, renamed or changed, and an
existing file at the destination is never overwritten (a numbered name is used instead)."""

from __future__ import annotations

import shutil
from collections.abc import Callable
from pathlib import Path


class ExportError(Exception):
    pass


def _inside(child: Path, parent: Path) -> bool:
    try:
        child.resolve().relative_to(parent.resolve())
        return True
    except ValueError:
        return False


def free_name(dest: Path) -> Path:
    if not dest.exists():
        return dest
    n = 2
    while True:
        cand = dest.with_name(f"{dest.stem} ({n}){dest.suffix}")
        if not cand.exists():
            return cand
        n += 1


def export_selected(items: list[dict], source_root: Path, dest_root: Path, progress: Callable[[int, int], None] = lambda d, t: None) -> dict:
    dest_root = Path(dest_root)
    if _inside(dest_root, source_root) or _inside(source_root, dest_root):
        raise ExportError("Choose a folder that is not inside (or around) the folder being culled.")
    dest_root.mkdir(parents=True, exist_ok=True)
    copied = 0
    skipped: list[str] = []
    for n, it in enumerate(items):
        progress(n, len(items))
        src = Path(it["path"])
        rel = Path(it["rel"])
        target = free_name(dest_root / rel)
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, target)
            copied += 1
        except OSError:
            skipped.append(rel.as_posix())
    progress(len(items), len(items))
    return {"copied": copied, "skipped": skipped, "destination": str(dest_root)}
