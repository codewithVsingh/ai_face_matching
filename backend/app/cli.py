"""`afm` command line: model management and the Phase 1 index/search workflow.

    afm models download | verify
    afm detect  <image> [--save annotated.jpg]
    afm index   <folder> --out data/index/demo
    afm search  <selfie> --index data/index/demo [--threshold 0.363]

The selfie is read, embedded in memory and never written anywhere.
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import cv2

from app.faces import registry
from app.faces.embedder import SFACE_ZOO_COSINE_THRESHOLD
from app.faces.engine import FaceEngine, SelfieRejected
from app.faces.imaging import ImageRejected, load_bgr
from app.faces.index import FaceIndex

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}


def _cmd_models(args: argparse.Namespace) -> int:
    specs = [registry.DEFAULT_DETECTOR, registry.DEFAULT_EMBEDDER]
    if args.which == "download":
        specs = list(registry.ALL_MODELS.values()) if args.all else specs
        for spec in specs:
            path = registry.download(spec, force=args.force)
            print(
                f"ok  {spec.key:<15} {path.name}  sha256={spec.sha256[:12]}…  license={spec.license}"
            )
        return 0
    bad = 0
    for spec in registry.ALL_MODELS.values():
        try:
            registry.ensure_model(spec)
            print(f"ok       {spec.key}")
        except FileNotFoundError:
            print(f"missing  {spec.key}")
            bad += spec in specs
        except registry.ModelIntegrityError as exc:
            print(f"CORRUPT  {spec.key}: {exc}")
            bad += 1
    return 1 if bad else 0


def _cmd_detect(args: argparse.Namespace) -> int:
    engine = FaceEngine()
    img = load_bgr(args.image)
    t0 = time.perf_counter()
    results = engine.analyze(img, embed_low_quality=True)
    ms = (time.perf_counter() - t0) * 1000
    print(f"{args.image}: {img.shape[1]}x{img.shape[0]}  {len(results)} face(s)  {ms:.0f} ms")
    for i, r in enumerate(results):
        f, q = r.face, r.quality
        m = q.metrics
        print(
            f"  #{i} box=({f.x},{f.y},{f.w},{f.h}) score={f.score:.2f} "
            f"yaw={m['yaw_ratio']:.2f} sharp={m.get('sharpness', 0):.0f} "
            f"{'OK' if q.ok else 'REJECT: ' + ','.join(q.reasons)}"
        )
        if args.save:
            color = (0, 200, 0) if q.ok else (0, 0, 255)
            cv2.rectangle(
                img, (f.x, f.y), (f.x + f.w, f.y + f.h), color, max(2, img.shape[1] // 500)
            )
    if args.save:
        cv2.imwrite(args.save, img)
        print(f"annotated image -> {args.save}")
    return 0


def _cmd_index(args: argparse.Namespace) -> int:
    engine = FaceEngine()
    folder = Path(args.folder)
    photos = sorted(p for p in folder.rglob("*") if p.suffix.lower() in IMAGE_EXTS)
    index = FaceIndex(engine.model_keys, engine.embedder.spec.dim)
    stats = {"photos": 0, "faces_indexed": 0, "faces_skipped": 0, "no_face": 0, "rejected": 0}
    t0 = time.perf_counter()
    for p in photos:
        try:
            results = engine.analyze_path(p)
        except ImageRejected as exc:
            stats["rejected"] += 1
            print(f"  skip {p.name}: {exc}", file=sys.stderr)
            continue
        stats["photos"] += 1
        if not results:
            stats["no_face"] += 1
        for r in results:
            if r.embedding is None:
                stats["faces_skipped"] += 1
                continue
            f = r.face
            index.add(str(p.relative_to(folder)), (f.x, f.y, f.w, f.h), r.embedding)
            stats["faces_indexed"] += 1
    index.save(Path(args.out))
    secs = time.perf_counter() - t0
    rate = stats["photos"] / secs if secs else 0.0
    print(f"indexed {stats} in {secs:.1f}s ({rate:.2f} photos/s) -> {args.out}.npz/.json")
    return 0


def _cmd_search(args: argparse.Namespace) -> int:
    engine = FaceEngine()
    index = FaceIndex.load(Path(args.index))
    try:
        query = engine.embed_selfie(load_bgr(args.selfie))
    except SelfieRejected as exc:
        print(f"selfie rejected [{exc.reason}]: {exc}")
        return 2
    hits = index.search(query, engine.model_keys, args.threshold, args.top)
    print(f"{len(hits)} matching photo(s) at cosine >= {args.threshold}")
    for h in hits:
        print(f"  {h.score:.3f}  {h.photo}  face={h.face_box}")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="afm", description=__doc__.split("\n\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)

    m = sub.add_parser("models", help="download or verify pinned face models")
    m.add_argument("which", choices=["download", "verify"])
    m.add_argument("--all", action="store_true", help="also fetch alternative models")
    m.add_argument("--force", action="store_true")
    m.set_defaults(fn=_cmd_models)

    d = sub.add_parser("detect", help="show detected faces and quality for one image")
    d.add_argument("image")
    d.add_argument("--save", help="write an annotated copy here")
    d.set_defaults(fn=_cmd_detect)

    i = sub.add_parser("index", help="detect+embed every photo in a folder")
    i.add_argument("folder")
    i.add_argument("--out", required=True, help="index path prefix (writes .npz and .json)")
    i.set_defaults(fn=_cmd_index)

    s = sub.add_parser("search", help="find photos containing the person in a selfie")
    s.add_argument("selfie")
    s.add_argument("--index", required=True)
    s.add_argument("--threshold", type=float, default=SFACE_ZOO_COSINE_THRESHOLD)
    s.add_argument("--top", type=int, default=None)
    s.set_defaults(fn=_cmd_search)

    args = p.parse_args(argv)
    try:
        return args.fn(args)
    except (FileNotFoundError, ImageRejected, registry.ModelIntegrityError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
