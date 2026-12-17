"""From measurements and the photographer's preferences to SUGGESTIONS.

A suggestion is never an action: nothing is deleted, moved or renamed. A manual choice always wins.
The default thresholds are untuned starting points (see open decision D17): the sliders exist
because no number is right for every camera, lens and style."""

from __future__ import annotations

import copy
from dataclasses import dataclass, field

from eventlens_desktop.culling.metrics import hamming

DEFAULT_PREFS: dict = {
    "blur": {"mode": "reject", "threshold": 40.0},
    "exposure": {"mode": "flag", "dark_fraction": 0.45, "bright_fraction": 0.35},
    "low_res": {"mode": "flag", "min_side": 1200},
    "exact_duplicate": {"mode": "reject"},
    "similar": {"mode": "reject", "distance": 10, "window_seconds": 120, "keep": 1},
    "closed_eyes": {"mode": "flag", "threshold": 0.45},
}
MODES = ("off", "flag", "reject")
REASON_LABEL = {
    "blur": "Blurry",
    "dark": "Too dark",
    "bright": "Too bright",
    "low_res": "Low resolution",
    "exact_duplicate": "Exact duplicate",
    "similar": "Similar to a better shot",
    "closed_eyes": "Possible closed eyes",
}
NEIGHBOURS = 40  # a photo is compared with this many neighbours in time order (bursts are adjacent)


def merged_prefs(saved: dict | None) -> dict:
    """The defaults with the saved values laid over them, each value clamped to something sane."""
    p = copy.deepcopy(DEFAULT_PREFS)
    for key, vals in (saved or {}).items():
        if key in p and isinstance(vals, dict):
            for k, v in vals.items():
                if k in p[key]:
                    if k == "mode":
                        if v in MODES:
                            p[key][k] = v
                    elif isinstance(v, int | float) and not isinstance(v, bool):
                        p[key][k] = type(DEFAULT_PREFS[key][k])(v)
    p["similar"]["distance"] = max(0, min(32, int(p["similar"]["distance"])))
    p["similar"]["keep"] = max(1, min(10, int(p["similar"]["keep"])))
    p["similar"]["window_seconds"] = max(0, int(p["similar"]["window_seconds"]))
    return p


@dataclass
class Verdict:
    suggestion: str = "keep"  # keep | review | reject
    reasons: list[str] = field(default_factory=list)  # keys of REASON_LABEL
    group: int | None = None
    group_size: int = 1
    best_in_group: bool = False
    exact_of: int | None = None


def _quality(it: dict, eyes_thr: float) -> tuple:
    eyes_ok = 1 if it.get("eye_open") is None or it["eye_open"] >= eyes_thr else 0
    return (eyes_ok, it.get("face_sharp") or 0.0, it.get("sharp") or 0.0)


def groups_of(items: list[dict], dist: int, window: int) -> list[list[dict]]:
    """Similar-photo groups: perceptual-hash distance <= dist, taken within `window` seconds (0 = any
    time) - compared with neighbours in shooting order, which is where bursts live."""
    order = sorted(items, key=lambda i: ((i.get("taken") or i.get("mtime") or 0), i["path"]))
    parent = {i["id"]: i["id"] for i in order}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for a_idx, a in enumerate(order):
        if not a.get("phash"):
            continue
        ta = a.get("taken") or a.get("mtime") or 0
        for b in order[a_idx + 1 : a_idx + 1 + NEIGHBOURS]:
            if not b.get("phash"):
                continue
            tb = b.get("taken") or b.get("mtime") or 0
            if window and abs(tb - ta) > window:
                break  # sorted by time: nothing later can be nearer
            if hamming(a["phash"], b["phash"]) <= dist:
                parent[find(a["id"])] = find(b["id"])
    by_root: dict[int, list[dict]] = {}
    for i in order:
        by_root.setdefault(find(i["id"]), []).append(i)
    return [g for g in by_root.values() if len(g) > 1]


def decide(items: list[dict], prefs: dict) -> dict[int, Verdict]:
    p = merged_prefs(prefs)
    out = {i["id"]: Verdict() for i in items}
    mode_of: dict[str, str] = {}

    def add(item_id: int, reason: str, mode: str) -> None:
        if mode == "off":
            return
        out[item_id].reasons.append(reason)
        mode_of[f"{item_id}:{reason}"] = mode

    # exact duplicates: identical bytes; the earliest shot (then the first path) is the original
    seen: dict[str, dict] = {}
    for it in sorted(items, key=lambda i: ((i.get("taken") or i.get("mtime") or 0), i["path"])):
        sha = it.get("sha256")
        if not sha:
            continue
        if sha in seen:
            out[it["id"]].exact_of = seen[sha]["id"]
            add(it["id"], "exact_duplicate", p["exact_duplicate"]["mode"])
        else:
            seen[sha] = it

    thr_eyes = p["closed_eyes"]["threshold"]
    for it in items:
        i = it["id"]
        if it.get("error"):
            continue
        if (it.get("sharp") or 0) < p["blur"]["threshold"]:
            add(i, "blur", p["blur"]["mode"])
        if (it.get("dark") or 0) >= p["exposure"]["dark_fraction"]:
            add(i, "dark", p["exposure"]["mode"])
        if (it.get("bright") or 0) >= p["exposure"]["bright_fraction"]:
            add(i, "bright", p["exposure"]["mode"])
        if it.get("width") and min(it["width"], it["height"]) < p["low_res"]["min_side"]:
            add(i, "low_res", p["low_res"]["mode"])
        if it.get("eye_open") is not None and it["eye_open"] < thr_eyes:
            add(i, "closed_eyes", p["closed_eyes"]["mode"])

    # similar groups (exact duplicates inside one are already handled: keep the group to distinct shots)
    distinct = [it for it in items if out[it["id"]].exact_of is None and not it.get("error")]
    for gid, g in enumerate(groups_of(distinct, p["similar"]["distance"], p["similar"]["window_seconds"]), 1):
        ranked = sorted(g, key=lambda it: _quality(it, thr_eyes), reverse=True)
        for rank, it in enumerate(ranked):
            v = out[it["id"]]
            v.group, v.group_size = gid, len(g)
            if rank < p["similar"]["keep"]:
                v.best_in_group = True
            else:
                add(it["id"], "similar", p["similar"]["mode"])

    for it in items:
        v = out[it["id"]]
        modes = [mode_of[f"{it['id']}:{r}"] for r in v.reasons]
        v.suggestion = "reject" if "reject" in modes else "review" if modes else "keep"
    return out


def final_choice(suggestion: str, override: str | None) -> str:
    """keep | reject | undecided. The photographer's own choice always wins."""
    if override in ("keep", "reject"):
        return override
    return {"keep": "keep", "reject": "reject"}.get(suggestion, "undecided")


def summarise(items: list[dict], verdicts: dict[int, Verdict]) -> dict:
    keep = reject = undecided = 0
    keep_bytes = out_bytes = 0
    for it in items:
        c = final_choice(verdicts[it["id"]].suggestion, it.get("override"))
        if c == "keep":
            keep += 1
            keep_bytes += it["size"]
        else:
            reject += c == "reject"
            undecided += c == "undecided"
            out_bytes += it["size"]
    total = len(items)
    return {
        "total": total,
        "selected": keep,
        "rejected": reject,
        "undecided": undecided,
        "percent_fewer": round(100 * (total - keep) / total, 1) if total else 0.0,
        "bytes_total": keep_bytes + out_bytes,
        "bytes_selected": keep_bytes,
        "bytes_not_uploaded": out_bytes,
    }
