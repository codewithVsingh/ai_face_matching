"""Synthetic, non-personal test photos for Phase 6 (uploads, processing, benchmarks).

Every image is generated here: smooth gradients, shapes and noise, never a real photograph, never a
screenshot, never a face. The generator is deterministic (same seed -> same bytes), so a benchmark
can be repeated, and idempotent (an existing file with the right name is kept).

    python scripts/phase6_seed.py --out D:/scratch/bench100 --count 100
    python scripts/phase6_seed.py --out D:/scratch/big --multipart-mb 40

It only ever WRITES into --out, and refuses a directory inside a git working tree unless that
directory is ignored by git (so fixtures can never be committed by accident).
"""

from __future__ import annotations

import argparse
import io
import random
import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw


def photo(seed: int, width: int, height: int, quality: int = 88) -> bytes:
    """One synthetic 'photo': a coloured gradient, some shapes, fine noise (so it does not
    compress to nothing and every seed is a distinct SHA-256)."""
    rnd = random.Random(seed)
    x = np.linspace(0, 1, width, dtype="float32")[None, :, None]
    y = np.linspace(0, 1, height, dtype="float32")[:, None, None]
    c1 = np.array([rnd.randrange(256) for _ in range(3)], dtype="float32")
    c2 = np.array([rnd.randrange(256) for _ in range(3)], dtype="float32")
    base = c1 * (1 - (x + y) / 2) + c2 * ((x + y) / 2)
    noise = np.random.default_rng(seed).normal(0, 6, (height, width, 3)).astype("float32")
    img = Image.fromarray(np.clip(base + noise, 0, 255).astype("uint8"))
    draw = ImageDraw.Draw(img)
    for _ in range(rnd.randrange(4, 9)):
        x0, y0 = rnd.randrange(width), rnd.randrange(height)
        x1, y1 = x0 + rnd.randrange(20, width // 3), y0 + rnd.randrange(20, height // 3)
        colour = tuple(rnd.randrange(256) for _ in range(3))
        (draw.ellipse if rnd.random() < 0.5 else draw.rectangle)([x0, y0, x1, y1], fill=colour)
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=quality)
    return buf.getvalue()


def big_noise_jpeg(min_mb: int, seed: int = 1) -> bytes:
    """A valid JPEG of at least `min_mb` MiB (random noise barely compresses): the multipart fixture."""
    side = 3000
    while True:
        arr = np.random.default_rng(seed).integers(0, 256, (side, side, 3), dtype="uint8")
        buf = io.BytesIO()
        Image.fromarray(arr).save(buf, "JPEG", quality=95)
        if buf.tell() >= min_mb * (1 << 20):
            return buf.getvalue()
        side = int(side * 1.2)


def _inside_tracked_tree(path: Path) -> bool:
    """True when `path` is in a git working tree and NOT ignored (a place a commit could pick up)."""
    probe = path if path.exists() else path.parent
    try:
        inside = (
            subprocess.run(
                ["git", "-C", str(probe), "rev-parse", "--is-inside-work-tree"],
                capture_output=True,
                text=True,
                check=False,
            ).stdout.strip()
            == "true"
        )
        if not inside:
            return False
        ignored = (
            subprocess.run(
                ["git", "-C", str(probe), "check-ignore", "-q", str(path)], check=False
            ).returncode
            == 0
        )
        return not ignored
    except FileNotFoundError:
        return False


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--out", required=True, type=Path)
    p.add_argument("--count", type=int, default=0, help="number of ordinary photos")
    p.add_argument("--width", type=int, default=1600)
    p.add_argument("--height", type=int, default=1067)
    p.add_argument("--seed", type=int, default=1)
    p.add_argument(
        "--multipart-mb", type=int, default=0, help="also write one valid JPEG of this size"
    )
    args = p.parse_args(argv)
    if _inside_tracked_tree(args.out.resolve()):
        print("refusing: --out is inside a git working tree and is not ignored", file=sys.stderr)
        return 2
    args.out.mkdir(parents=True, exist_ok=True)
    written = kept = 0
    for i in range(args.count):
        target = args.out / f"synthetic_{args.seed:03d}_{i:05d}.jpg"
        if target.exists():
            kept += 1
            continue
        target.write_bytes(photo(args.seed * 1_000_003 + i, args.width, args.height))
        written += 1
    if args.multipart_mb:
        target = args.out / f"synthetic_multipart_{args.multipart_mb}mb.jpg"
        if not target.exists():
            target.write_bytes(big_noise_jpeg(args.multipart_mb, args.seed))
            written += 1
        else:
            kept += 1
    total = sum(f.stat().st_size for f in args.out.glob("*.jpg"))
    print(
        f"wrote {written}, kept {kept}; {len(list(args.out.glob('*.jpg')))} files, {total / (1 << 20):.1f} MiB in {args.out}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
