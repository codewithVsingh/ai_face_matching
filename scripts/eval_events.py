"""Phase 12 / decision D1: measure face matching on real event photos, offline.

    scan   python scripts/eval_events.py scan  <root> --out data/eval/run1 [--max-photos N]
    score  python scripts/eval_events.py score --out data/eval/run1

`<root>` holds one sub-folder per event, each with JPEG/PNG/WebP photos (HEIC and video are counted
and skipped: they are not supported yet). Photos are read in place and are never copied.

`scan` runs the same detector, quality gate and embedder the product uses and writes to --out
(keep it under the git-ignored `data/eval/`):
  report.json   AGGREGATE numbers only: faces per photo, face-size histogram, why the gate drops
                faces, what a smaller `min_face_px` would keep, speed, how sensitive the People
                grouping is to its threshold. No file names, no images, no identities.
  faces.npz     face vectors + measurements (private; a face vector is biometric data)
  photos.csv    index -> relative path (private)
  sheets/       one contact sheet of face crops per recurring group (private)
  labels.csv    template: write a person's name next to each group id (same name = same person;
                leave blank / `skip` / `mixed` to leave a group out)

`score` reads labels.csv and reports pair verification (miss / false-match rates with 95% bounds)
and identification precision/recall per match threshold, for the production quality gate and for
smaller `min_face_px` values. It never changes a setting; thresholds are the owner's decision.
Do not paste sheets or crops into chats or reports: they contain real people's faces.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

BACKEND = Path(__file__).resolve().parent.parent / "backend"
sys.path.insert(0, str(BACKEND))

from app.faces import evalkit
from app.faces.embedder import SFACE_ZOO_COSINE_THRESHOLD
from app.faces.engine import FaceEngine
from app.faces.imaging import ImageRejected, load_bgr
from app.people import cluster_faces

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}
SKIPPED_EXTS = {".heic", ".heif", ".mp4", ".mov", ".avi"}
SHEET_GROUP_MIN = 3  # only recurring faces are worth labelling
SHEET_MAX_GROUPS = 60
SHEET_FACES = 8
CROP = 96


def _crop(img_bgr: np.ndarray, box: tuple[int, int, int, int]) -> Image.Image:
    x, y, w, h = box
    pad = int(0.25 * max(w, h))
    x0, y0 = max(0, x - pad), max(0, y - pad)
    x1, y1 = min(img_bgr.shape[1], x + w + pad), min(img_bgr.shape[0], y + h + pad)
    im = Image.fromarray(np.ascontiguousarray(img_bgr[y0:y1, x0:x1, ::-1]))
    return im.resize((CROP, CROP))


def scan(args) -> int:
    root, out = Path(args.root), Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    events = sorted(p for p in root.iterdir() if p.is_dir())
    if not events:
        print("no event folders found under", root)
        return 1
    engine = FaceEngine()
    print(f"models: {engine.model_keys}")
    faces: list[evalkit.FaceRec] = []
    photos: list[Path] = []
    per_event: list[dict] = []
    times: list[float] = []
    for ei, ev in enumerate(events):
        files = sorted(f for f in ev.rglob("*") if f.is_file())
        use = [f for f in files if f.suffix.lower() in IMAGE_EXTS]
        skipped = sum(1 for f in files if f.suffix.lower() in SKIPPED_EXTS)
        if args.max_photos:
            use = use[: args.max_photos]
        bad = no_face = 0
        e_faces: list[evalkit.FaceRec] = []
        per_photo: list[int] = []
        for f in use:
            t0 = time.perf_counter()
            try:
                img = load_bgr(f)
                res = engine.analyze(img, embed_low_quality=True)
            except ImageRejected:
                bad += 1
                continue
            times.append(time.perf_counter() - t0)
            pi = len(photos)
            photos.append(f)
            per_photo.append(len(res))
            no_face += not res
            for r in res:
                m = r.quality.metrics
                e_faces.append(
                    evalkit.FaceRec(
                        event=ei,
                        photo=pi,
                        px=m["face_px"],
                        det=m["det_score"],
                        yaw=m["yaw_ratio"],
                        sharp=m.get("sharpness", 0.0),
                        reasons=tuple(r.quality.reasons),
                        emb=r.embedding,
                        box=(r.face.x, r.face.y, r.face.w, r.face.h),
                    )
                )
        faces.extend(e_faces)
        usable = (
            np.stack([f.emb for f in e_faces if evalkit.passes(f)])
            if any(evalkit.passes(f) for f in e_faces)
            else np.zeros((0, 128), np.float32)
        )
        per_event.append(
            {
                "event": ei + 1,
                "photos_scanned": len(per_photo),
                "undecodable": bad,
                "skipped_unsupported_files": skipped,
                "photos_without_faces": no_face,
                "faces_per_photo": evalkit.percentiles(per_photo, (50, 95, 100)),
                "face_size_px": evalkit.size_histogram(f.px for f in e_faces),
                "gate": evalkit.gate_summary(e_faces),
                "people_sweep": evalkit.people_sweep(usable),
            }
        )
        print(f"event {ei + 1}/{len(events)}: {len(per_photo)} photos, {len(e_faces)} faces")

    report = {
        "models": engine.model_keys,
        "quality_gate": {
            "min_face_px": engine.quality.min_face_px,
            "min_det_score": engine.quality.min_det_score,
            "max_yaw_ratio": engine.quality.max_yaw_ratio,
            "min_sharpness": engine.quality.min_sharpness,
        },
        "match_threshold_default": SFACE_ZOO_COSINE_THRESHOLD,
        "events": per_event,
        "overall": {
            "photos_scanned": len(photos),
            "faces": len(faces),
            "gate": evalkit.gate_summary(faces),
            "face_size_px": evalkit.size_histogram(f.px for f in faces),
            "seconds_per_photo": evalkit.percentiles(times, (50, 95)),
            "photos_per_minute": round(60 * len(times) / sum(times), 1) if times else 0,
        },
        "labelled": "not yet: label the groups in labels.csv, then run `score`",
    }
    (out / "report.json").write_text(json.dumps(report, indent=1), encoding="utf-8")

    # ---- groups for the owner to label (private files) ----
    gid = np.full(len(faces), -1, int)
    next_id = 1
    for ei in range(len(events)):
        idx = [i for i, f in enumerate(faces) if f.event == ei and evalkit.passes(f)]
        if len(idx) < 2:
            continue
        lab = cluster_faces(np.stack([faces[i].emb for i in idx]).astype(np.float32), 0.45)
        for local in sorted(set(lab)):
            members = [idx[j] for j in range(len(idx)) if lab[j] == local]
            for i in members:
                gid[i] = next_id
            next_id += 1
    np.savez_compressed(
        out / "faces.npz",
        emb=np.stack([f.emb if f.emb is not None else np.zeros(128, np.float32) for f in faces])
        if faces
        else np.zeros((0, 128), np.float32),
        has_emb=np.array([f.emb is not None for f in faces]),
        event=np.array([f.event for f in faces]),
        photo=np.array([f.photo for f in faces]),
        px=np.array([f.px for f in faces]),
        reasons=np.array([",".join(f.reasons) for f in faces]),
        group=gid,
    )
    with (out / "photos.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["photo", "path"])
        for i, p in enumerate(photos):
            w.writerow([i, str(p.relative_to(root))])
    sizes = {g: int((gid == g).sum()) for g in set(gid.tolist()) if g > 0}
    big = sorted((g for g, n in sizes.items() if n >= SHEET_GROUP_MIN), key=lambda g: -sizes[g])[
        :SHEET_MAX_GROUPS
    ]
    sheets = out / "sheets"
    sheets.mkdir(exist_ok=True)
    cache: dict[int, np.ndarray] = {}
    for g in big:
        members = [i for i in range(len(faces)) if gid[i] == g]
        members.sort(key=lambda i: -faces[i].px)
        pick = members[:SHEET_FACES]
        sheet = Image.new("RGB", (CROP * SHEET_FACES, CROP + 18), "white")
        ImageDraw.Draw(sheet).text(
            (4, 3),
            f"group {g}: {len(members)} faces in {len({faces[i].photo for i in members})} photos",
            fill="black",
        )
        for k, i in enumerate(pick):
            p = faces[i].photo
            if p not in cache:
                cache.clear()
                cache[p] = load_bgr(photos[p])
            sheet.paste(_crop(cache[p], faces[i].box), (k * CROP, 18))
        sheet.save(sheets / f"group_{g:03d}.jpg", quality=85)
    with (out / "labels.csv").open("w", newline="", encoding="utf-8") as fh:
        fh.write(
            "# group_id,person   (same name on several lines = same person; blank/skip/mixed = leave out)\n"
        )
        for g in big:
            fh.write(f"{g},\n")
    print(f"\nwrote {out / 'report.json'} (aggregates only)")
    print(
        f"label the {len(big)} groups in {out / 'labels.csv'} using sheets/ (private), then run `score`"
    )
    return 0


def score(args) -> int:
    out = Path(args.out)
    z = np.load(out / "faces.npz")
    labels = evalkit.read_labels((out / "labels.csv").read_text(encoding="utf-8"))
    if len({*labels.values()}) < 2:
        print("need at least two different people in labels.csv")
        return 1
    group, emb, has = z["group"], z["emb"], z["has_emb"]
    px, reasons = z["px"], z["reasons"]
    result: dict[str, object] = {}
    for variant in (None, *evalkit.MIN_PX_VARIANTS):
        keep, who = [], []
        for i in range(len(group)):
            g = int(group[i])
            if g not in labels or not has[i]:
                continue
            r = [x for x in str(reasons[i]).split(",") if x]
            other = [x for x in r if x != "too_small"]
            ok = not other and (
                (variant is None and "too_small" not in r)
                or (variant is not None and px[i] >= variant)
            )
            if ok:
                keep.append(i)
                who.append(labels[g])
        name = "production gate" if variant is None else f"min_face_px={variant}"
        result[name] = evalkit.labelled_metrics(emb[keep], who)
        m = result[name]
        print(
            f"\n{name}: {m.get('faces')} faces, {m.get('people')} people, "
            f"{m.get('genuine_pairs')} genuine / {m.get('impostor_pairs')} impostor pairs"
        )
        for row in m.get("sweep", []):
            mark = (
                "  <- current default"
                if abs(row["threshold"] - SFACE_ZOO_COSINE_THRESHOLD) < 0.03
                else ""
            )
            print(
                f"  t={row['threshold']:.2f}  miss {row['fnmr']:.1%} {row['fnmr_ci']}  false-match {row['fmr']:.3%}  "
                f"precision {row['precision']}  recall {row['recall']}{mark}"
            )
    (out / "labelled.json").write_text(json.dumps(result, indent=1), encoding="utf-8")
    print("\nCAVEAT: labels came from reviewing automatic groups, so miss rates are lower bounds.")
    print("These numbers are a proposal input only; no setting was changed.")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("scan")
    s.add_argument("root")
    s.add_argument("--out", required=True)
    s.add_argument("--max-photos", type=int, default=0, help="per event; 0 = all")
    sc = sub.add_parser("score")
    sc.add_argument("--out", required=True)
    args = ap.parse_args()
    return scan(args) if args.cmd == "scan" else score(args)


if __name__ == "__main__":
    sys.exit(main())
