"""Phase 16: turning a client's selection into files the studio can use.

Pure functions over plain dict rows, so every rule is testable without a database:

* **CSV** is opened in Excel. A client's note, or an odd file name, may begin with `=`, `+`, `-` or `@`
  (or a tab / carriage return) and would then run as a formula; such cells are prefixed with an
  apostrophe so they are always shown as text.
* **filenames** is one name per line.
* **lightroom** is ONE line, names separated by a comma and a space, with no quotes and no line
  breaks. It is what Adobe Community posts describe for Library Filter > Text > File Name >
  *Contains* (not *Contains All*). It has NOT been tried in Lightroom here (owner item D13).
  The extension is left off by default because the studio's catalogue usually holds the RAW files
  while the client chose among JPEG copies, and because "Contains" also matches part of a name.

Nothing is stored: the endpoints build these on the fly and stream them.
"""

from __future__ import annotations

import csv
import io
import os
import re
from collections import Counter

# a long pasted list is slow in Lightroom (users report minutes for hundreds of names)
LONG_LIST = 300
_FORMULA_START = ("=", "+", "-", "@", "\t", "\r")
_IMAGE_EXT = (".jpg", ".jpeg", ".png", ".webp")

CSV_COLUMNS = (
    "client",
    "state",
    "choice",
    "favourite",
    "filename",
    "asset_id",
    "album",
    "folder",
    "note",
    "still_available",
    "captured_at",
    "marked_at",
)


def neutralise(value: object) -> str:
    """A cell that a spreadsheet will show as text, never run."""
    s = "" if value is None else str(value)
    return "'" + s if s.startswith(_FORMULA_START) else s


def csv_bytes(rows: list[dict]) -> bytes:
    """UTF-8 with a byte-order mark (so Excel reads accents and Indic scripts correctly)."""
    out = io.StringIO(newline="")
    w = csv.writer(out, lineterminator="\r\n")
    w.writerow(CSV_COLUMNS)
    for r in rows:
        w.writerow(
            [
                neutralise(r["client_name"]),
                r["state"],
                r["choice"] or "",
                "yes" if r["favorite"] else "",
                neutralise(r["filename"]),
                str(r["asset_id"]),
                neutralise(r.get("album")),
                neutralise(r.get("folder")),
                neutralise(r["note"]),
                "yes" if r["available"] else "no",
                r["captured_at"].isoformat(timespec="seconds") if r.get("captured_at") else "",
                r["updated_at"].isoformat(timespec="seconds") if r.get("updated_at") else "",
            ]
        )
    return b"\xef\xbb\xbf" + out.getvalue().encode("utf-8")


def _stem(name: str) -> str:
    base, ext = os.path.splitext(name)
    return base if ext.lower() in _IMAGE_EXT else name


def listed_names(rows: list[dict], *, ext: bool) -> list[str]:
    """One name per distinct photo that is still available, sorted, as it will be written."""
    seen: dict[str, str] = {}
    for r in rows:
        if r["available"] and str(r["asset_id"]) not in seen:
            seen[str(r["asset_id"])] = r["filename"] if ext else _stem(r["filename"])
    return sorted(seen.values(), key=lambda n: (n.lower(), n))


def lines(names: list[str]) -> bytes:
    return ("\r\n".join(names) + ("\r\n" if names else "")).encode("utf-8")


def lightroom_line(names: list[str]) -> bytes:
    # unique, because Lightroom matches by name and a repeated name adds nothing
    return (", ".join(dict.fromkeys(names)) + ("\r\n" if names else "")).encode("utf-8")


def check(rows: list[dict], *, ext: bool) -> dict:
    """What the studio should know BEFORE it downloads a text list."""
    names = listed_names(rows, ext=ext)
    avail = {str(r["asset_id"]) for r in rows if r["available"]}
    gone = {str(r["asset_id"]) for r in rows if not r["available"]} - avail
    return {
        "photos": len(avail),
        "unavailable": len(gone),  # chosen once, hidden or deleted since: not listed
        # different photos that end up with the same text in the list
        "duplicates": sorted(n for n, k in Counter(names).items() if k > 1),
        "with_spaces": sorted(n for n in set(names) if re.search(r"\s", n)),
        "with_commas": sorted(n for n in set(names) if "," in n),
        "with_line_breaks": sorted(n for n in set(names) if re.search(r"[\r\n]", n)),
        "long_list": len(names) > LONG_LIST,
        "extension_included": ext,
    }
