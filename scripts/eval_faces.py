"""Measure face-matching accuracy on a labelled folder of photos and help pick a threshold.

Layout (folder name = person; use only photos you have consent to use):

    <root>/alice/*.jpg
    <root>/bob/*.jpg

Each photo contributes its largest quality-passing face as that person's sample (photos with
several faces are flagged). Reports, with counts and 95% Wilson bounds:
  * pair verification: FNMR (same person scored too low) and FMR (different people scored high)
  * 1:N identification, leave-one-out: precision / recall of the returned photo set
  * quality / face-size breakdown, so QualityConfig defaults can be calibrated

A tiny sample cannot validate a threshold. The script says so instead of hiding it.

    python scripts/eval_faces.py <root> [--target-fmr 0.001] [--json out.json]
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from app.faces.embedder import SFACE_ZOO_COSINE_THRESHOLD
from app.faces.engine import FaceEngine
from app.faces.imaging import ImageRejected

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}


@dataclass
class Sample:
    person: str
    name: str
    emb: np.ndarray
    face_px: float
    sharpness: float
    yaw: float


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return (0.0, 1.0)
    p = k / n
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    m = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return (max(0.0, (c - m) / d), min(1.0, (c + m) / d))


def collect(root: Path, engine: FaceEngine) -> tuple[list[Sample], dict[str, list[str]]]:
    samples: list[Sample] = []
    problems: dict[str, list[str]] = {"no_face": [], "low_quality": [], "multi_face": [], "bad": []}
    for pdir in sorted(p for p in root.iterdir() if p.is_dir()):
        for img in sorted(f for f in pdir.iterdir() if f.suffix.lower() in IMAGE_EXTS):
            tag = f"{pdir.name}/{img.name}"
            try:
                results = engine.analyze_path(img)
            except ImageRejected:
                problems["bad"].append(tag)
                continue
            if not results:
                problems["no_face"].append(tag)
                continue
            ok = [r for r in results if r.embedding is not None]
            if not ok:
                problems["low_quality"].append(f"{tag} ({','.join(results[0].quality.reasons)})")
                continue
            if len(results) > 1:
                problems["multi_face"].append(tag)
            r = ok[0]  # results are sorted largest-first
            m = r.quality.metrics
            samples.append(
                Sample(pdir.name, img.name, r.embedding, m["face_px"], m.get("sharpness", 0.0), m["yaw_ratio"])
            )
    return samples, problems


def pct(a: np.ndarray, qs=(0, 5, 50, 95, 100)) -> str:
    if a.size == 0:
        return "n/a"
    return "  ".join(f"p{q}={np.percentile(a, q):.3f}" for q in qs)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("root", type=Path)
    ap.add_argument("--target-fmr", type=float, default=0.001)
    ap.add_argument("--json", type=Path, help="also write the numbers here")
    args = ap.parse_args()

    engine = FaceEngine()
    print(f"models: {engine.model_keys}   quality: {engine.quality}")
    samples, problems = collect(args.root, engine)
    for k, v in problems.items():
        if v:
            print(f"  {k}: {len(v)} -> {', '.join(v[:6])}{' ...' if len(v) > 6 else ''}")
    persons = sorted({s.person for s in samples})
    print(f"usable samples: {len(samples)} from {len(persons)} people")
    if len(samples) < 2 or len(persons) < 2:
        print("need at least 2 people with usable photos")
        return 1

    E = np.stack([s.emb for s in samples])
    S = E @ E.T
    n = len(samples)
    gen, imp = [], []
    for i in range(n):
        for j in range(i + 1, n):
            (gen if samples[i].person == samples[j].person else imp).append(S[i, j])
    gen, imp = np.array(gen), np.array(imp)
    print(f"\nPAIRS  genuine={gen.size}  impostor={imp.size}")
    print(f"  genuine  cosine: {pct(gen)}")
    print(f"  impostor cosine: {pct(imp)}")

    thresholds = sorted({round(float(t), 3) for t in np.arange(0.15, 0.651, 0.025)}
                        | {SFACE_ZOO_COSINE_THRESHOLD})
    print("\nthreshold   FNMR (miss)            FMR (false match)       "
          "| 1:N precision  recall")
    # leave-one-out identification
    per_person = {p: sum(s.person == p for s in samples) for p in persons}
    rows = []
    for t in thresholds:
        fn = int((gen < t).sum())
        fm = int((imp >= t).sum())
        fnl, fnh = wilson(fn, gen.size)
        fml, fmh = wilson(fm, imp.size)
        tp = ret = rel = 0
        for i, q in enumerate(samples):
            if per_person[q.person] < 2:
                continue
            for j in range(n):
                if j == i:
                    continue
                same = samples[j].person == q.person
                rel += same
                if S[i, j] >= t:
                    ret += 1
                    tp += same
        prec = tp / ret if ret else float("nan")
        rec = tp / rel if rel else float("nan")
        rows.append({"threshold": t, "fnmr": fn / max(gen.size, 1), "fmr": fm / max(imp.size, 1),
                     "fnmr_ci": [fnl, fnh], "fmr_ci": [fml, fmh], "precision": prec, "recall": rec})
        mark = "  <- opencv_zoo default" if t == SFACE_ZOO_COSINE_THRESHOLD else ""
        print(f"  {t:5.3f}    {fn:3d}/{gen.size:<4d} {fn / max(gen.size, 1):6.1%} "
              f"[{fnl:5.1%},{fnh:5.1%}]   {fm:4d}/{imp.size:<5d} {fm / max(imp.size, 1):6.2%} "
              f"[{fml:5.2%},{fmh:5.2%}]  | {prec:6.1%}  {rec:6.1%}{mark}")

    need = math.ceil(3 / args.target_fmr)
    safe_t = float(imp.max()) + 0.001 if imp.size else None
    print(f"\nTHRESHOLD GUIDANCE (target FMR <= {args.target_fmr:g})")
    print(f"  highest impostor score seen: {imp.max():.3f}  -> zero observed false matches at >= {safe_t:.3f}")
    if imp.size < need:
        print(f"  NOT VALIDATED: proving FMR <= {args.target_fmr:g} at 95% needs about {need} impostor pairs "
              f"with zero failures; this set has {imp.size}. Treat any threshold here as provisional.")
    if len(persons) < 20:
        print(f"  Only {len(persons)} people: add more distinct people (and varied lighting, angles, glasses, "
              f"ages) before trusting accuracy numbers.")

    px = np.array([s.face_px for s in samples])
    print("\nQUALITY METRICS OF USED FACES (to calibrate QualityConfig)")
    print(f"  face_px   {pct(px, (0, 25, 50, 75, 100))}")
    print(f"  sharpness {pct(np.array([s.sharpness for s in samples]), (0, 25, 50, 75, 100))}")
    print(f"  yaw_ratio {pct(np.array([s.yaw for s in samples]), (0, 25, 50, 75, 100))}")

    if args.json:
        args.json.write_text(json.dumps({"models": engine.model_keys, "samples": len(samples),
                                         "people": len(persons), "genuine_pairs": int(gen.size),
                                         "impostor_pairs": int(imp.size), "sweep": rows}, indent=1))
        print(f"\nwrote {args.json}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
