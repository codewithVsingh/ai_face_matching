"""Measurement helpers for the face-matching evaluation scripts (Phase 12, decision D1).

Pure functions on numbers: no database, no network, no file names. `scripts/eval_events.py` is the
command-line front end. Nothing here changes a threshold; it only measures, so the owner can decide.
"""

from __future__ import annotations

import itertools
import math
from dataclasses import dataclass

import numpy as np

from app.people import cluster_faces

# Face-box sizes (smaller side, original pixels) the report buckets into.
SIZE_BINS = (0, 20, 40, 60, 80, 120, 200, 10**9)
PEOPLE_THRESHOLDS = (0.35, 0.40, 0.45, 0.50, 0.55)
MIN_PX_VARIANTS = (40, 48, 60, 80)
MATCH_THRESHOLDS = tuple(round(float(t), 3) for t in np.arange(0.15, 0.651, 0.05))


@dataclass
class FaceRec:
    """One detected face. `emb` is kept for every face (even ones the gate rejects) so a gate
    variant can be evaluated offline without running the models again."""

    event: int
    photo: int
    px: float
    det: float
    yaw: float
    sharp: float
    reasons: tuple[str, ...]
    emb: np.ndarray | None
    box: tuple[int, int, int, int]


def passes(f: FaceRec, min_px: int | None = None) -> bool:
    """Would this face be indexed? `min_px=None` keeps the production gate; a number replaces only
    the size rule (every other rule - confidence, head turn, blur - still applies)."""
    if f.emb is None:
        return False
    other = [r for r in f.reasons if r != "too_small"]
    if other:
        return False
    if min_px is None:
        return "too_small" not in f.reasons
    return f.px >= min_px


def percentiles(values, qs=(5, 50, 95)) -> dict[str, float]:
    a = np.asarray(list(values), dtype=float)
    if a.size == 0:
        return {f"p{q}": 0.0 for q in qs}
    return {f"p{q}": round(float(np.percentile(a, q)), 2) for q in qs}


def size_histogram(px) -> dict[str, int]:
    a = np.asarray(list(px), dtype=float)
    out: dict[str, int] = {}
    for lo, hi in itertools.pairwise(SIZE_BINS):
        label = f"{lo}+" if hi >= 10**9 else f"{lo}-{hi}"
        out[label] = int(((a >= lo) & (a < hi)).sum())
    return out


def gate_summary(faces: list[FaceRec]) -> dict:
    """How many faces the production gate keeps, why it drops the rest, and what a smaller
    size limit would add."""
    total = len(faces)
    kept = sum(passes(f) for f in faces)
    reasons: dict[str, int] = {}
    for f in faces:
        for r in f.reasons:
            reasons[r] = reasons.get(r, 0) + 1
    variants = {str(m): sum(passes(f, m) for f in faces) for m in MIN_PX_VARIANTS}
    return {
        "faces": total,
        "kept": kept,
        "kept_share": round(kept / total, 4) if total else 0.0,
        "dropped_by_reason": dict(sorted(reasons.items())),
        "kept_if_min_face_px": variants,
    }


def people_sweep(embs: np.ndarray, thresholds=PEOPLE_THRESHOLDS) -> list[dict]:
    """How the People grouping behaves at several thresholds on one event's faces. With no
    labels this cannot say which threshold is right, only how sensitive the grouping is."""
    out = []
    n = len(embs)
    for t in thresholds:
        if n == 0:
            out.append({"threshold": t, "faces": 0, "groups": 0, "singletons": 0, "largest": 0})
            continue
        labels = cluster_faces(np.asarray(embs, np.float32), t)
        sizes = np.bincount(labels)
        out.append(
            {
                "threshold": t,
                "faces": n,
                "groups": len(sizes),
                "singletons": int((sizes == 1).sum()),
                "largest": int(sizes.max()),
            }
        )
    return out


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return (0.0, 1.0)
    p = k / n
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    m = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return (max(0.0, (c - m) / d), min(1.0, (c + m) / d))


def labelled_metrics(embs: np.ndarray, persons: list[str], thresholds=MATCH_THRESHOLDS) -> dict:
    """Pair verification and leave-one-out identification for faces whose person is known.

    `embs` are L2-normalised, so cosine similarity is a dot product. Returns counts with 95%
    Wilson bounds. CAVEAT recorded in the output: when the labels were made by reviewing groups the
    same embeddings produced, genuine pairs are over-represented among similar faces, so the miss
    rate (FNMR) here is a lower bound, not an estimate of real-world accuracy."""
    n = len(persons)
    if n < 2:
        return {"people": 0, "faces": n, "note": "need at least two labelled faces"}
    E = np.asarray(embs, np.float32)
    S = E @ E.T
    same = np.equal.outer(np.array(persons), np.array(persons))
    iu = np.triu_indices(n, 1)
    gen = S[iu][same[iu]]
    imp = S[iu][~same[iu]]
    per = {p: persons.count(p) for p in set(persons)}
    rows = []
    for t in thresholds:
        fn, fm = int((gen < t).sum()), int((imp >= t).sum())
        tp = ret = rel = 0
        for i in range(n):
            if per[persons[i]] < 2:
                continue
            mask = np.ones(n, bool)
            mask[i] = False
            hit = (S[i] >= t) & mask
            rel += int((same[i] & mask).sum())
            ret += int(hit.sum())
            tp += int((hit & same[i]).sum())
        rows.append(
            {
                "threshold": t,
                "fnmr": round(fn / max(gen.size, 1), 4),
                "fnmr_ci": [round(x, 4) for x in wilson(fn, gen.size)],
                "fmr": round(fm / max(imp.size, 1), 5),
                "fmr_ci": [round(x, 5) for x in wilson(fm, imp.size)],
                "precision": round(tp / ret, 4) if ret else None,
                "recall": round(tp / rel, 4) if rel else None,
            }
        )
    return {
        "people": len(per),
        "faces": n,
        "genuine_pairs": int(gen.size),
        "impostor_pairs": int(imp.size),
        "highest_impostor_score": round(float(imp.max()), 4) if imp.size else None,
        "sweep": rows,
        "caveat": "labels came from reviewing automatic groups: FNMR is a lower bound",
    }


def read_labels(text: str) -> dict[int, str]:
    """`cluster_id,person` lines. Blank person, `skip` and `mixed` are left out; the header row
    and `#` comments are ignored. The same person on several lines merges those clusters."""
    out: dict[int, str] = {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        head, _, person = line.partition(",")
        person = person.strip()
        if not head.strip().isdigit() or person.lower() in ("", "skip", "mixed"):
            continue
        out[int(head)] = person
    return out
