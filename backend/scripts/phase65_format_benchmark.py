"""Derivative format assessment (Phase 6.5): current progressive JPEG vs WebP vs AVIF.

    python scripts/phase65_format_benchmark.py --images 6 --out format_benchmark.json

For each synthetic source photograph the benchmark makes the thumbnail (480 px) and preview (1920 px)
exactly as the worker does (`app.media.make_derivative`, the production recipe), then encodes the
same resized pixels as WebP and AVIF and reports, per derivative kind:

  * bytes and quality (SSIM and PSNR against the un-encoded resized pixels) of the current JPEG;
  * for WebP and AVIF: the SMALLEST file whose SSIM is at least the JPEG's ("matched quality"), the
    quality setting that produced it, and encode / decode time;
  * the same formats at one fixed, commonly used setting.

Limits, stated up front: the source images are SYNTHETIC (multi-scale noise, flat regions and edges;
no real photograph and nothing from any screenshot is used), so the byte RATIOS are indicative, not a
substitute for a run on consented real photographs. SSIM is a single-scale luma metric. Decode time
is Pillow's decode in this process, not a browser's. Nothing here changes the production recipe.
"""

from __future__ import annotations

import argparse
import io
import json
import statistics
import sys
import time
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

import cv2
import numpy as np
from PIL import Image

from app.config import get_settings
from app.media import make_derivative


def natural_like(w: int, h: int, seed: int) -> Image.Image:
    """1/f-style texture (octaves of upsampled noise) + a smooth colour field + flat shapes."""
    rng = np.random.default_rng(seed)
    img = np.zeros((h, w, 3), np.float32)
    amp, total = 1.0, 0.0
    for octave in range(2, 9):
        cells = (max(2, w >> (9 - octave)), max(2, h >> (9 - octave)))
        noise = rng.random((cells[1], cells[0], 3)).astype(np.float32)
        img += cv2.resize(noise, (w, h), interpolation=cv2.INTER_CUBIC) * amp
        total += amp
        amp *= 0.62
    img = img / total * 255
    y, x = np.mgrid[0:h, 0:w].astype(np.float32)
    img += 28 * np.sin(x / (w / 5) + seed)[..., None] + 20 * np.cos(y / (h / 4))[..., None]
    for _ in range(14):  # flat, hard-edged subjects
        x0, y0 = int(rng.integers(0, w - 300)), int(rng.integers(0, h - 300))
        ww, hh = int(rng.integers(150, w // 3)), int(rng.integers(150, h // 3))
        img[y0 : y0 + hh, x0 : x0 + ww] = rng.integers(20, 235, 3)
    img += rng.normal(0, 3.0, img.shape)  # sensor-like grain
    return Image.fromarray(np.clip(img, 0, 255).astype(np.uint8))


def _luma(im: Image.Image) -> np.ndarray:
    return np.asarray(im.convert("L"), dtype=np.float64)


def ssim(a: Image.Image, b: Image.Image) -> float:
    x, y = _luma(a), _luma(b)
    c1, c2 = (0.01 * 255) ** 2, (0.03 * 255) ** 2
    blur = lambda z: cv2.GaussianBlur(z, (11, 11), 1.5)
    mx, my = blur(x), blur(y)
    sxx, syy, sxy = blur(x * x) - mx * mx, blur(y * y) - my * my, blur(x * y) - mx * my
    s = ((2 * mx * my + c1) * (2 * sxy + c2)) / ((mx * mx + my * my + c1) * (sxx + syy + c2))
    return float(s.mean())


def psnr(a: Image.Image, b: Image.Image) -> float:
    d = np.asarray(a.convert("RGB"), np.float64) - np.asarray(b.convert("RGB"), np.float64)
    mse = float((d * d).mean())
    return 99.0 if mse == 0 else float(10 * np.log10(255**2 / mse))


def encode(im: Image.Image, fmt: str, quality: int) -> tuple[bytes, float]:
    buf = io.BytesIO()
    t = time.perf_counter()
    if fmt == "WEBP":
        im.save(buf, "WEBP", quality=quality, method=4)
    elif fmt == "AVIF":
        im.save(buf, "AVIF", quality=quality, speed=6)
    else:
        raise ValueError(fmt)
    return buf.getvalue(), time.perf_counter() - t


def decode_seconds(data: bytes, repeats: int = 3) -> float:
    best = 1e9
    for _ in range(repeats):
        t = time.perf_counter()
        with Image.open(io.BytesIO(data)) as im:
            im.load()
        best = min(best, time.perf_counter() - t)
    return best


def matched(ref: Image.Image, target_ssim: float, fmt: str) -> dict:
    """Smallest file with SSIM >= target (binary search over quality 1..100; both codecs are
    monotonic enough in practice for this to be a fair estimate)."""
    lo, hi, best = 1, 100, None
    while lo <= hi:
        mid = (lo + hi) // 2
        data, secs = encode(ref, fmt, mid)
        with Image.open(io.BytesIO(data)) as back:
            s = ssim(ref, back.convert("RGB"))
        if s >= target_ssim:
            best = (mid, data, secs, s)
            hi = mid - 1
        else:
            lo = mid + 1
    if best is None:  # even quality 100 is below the JPEG: report quality 100
        data, secs = encode(ref, fmt, 100)
        with Image.open(io.BytesIO(data)) as back:
            best = (100, data, secs, ssim(ref, back.convert("RGB")))
    q, data, secs, s = best
    return {
        "quality": q,
        "bytes": len(data),
        "ssim": round(s, 5),
        "encode_seconds": round(secs, 4),
        "decode_seconds": round(decode_seconds(data), 4),
    }


def fixed(ref: Image.Image, fmt: str, quality: int) -> dict:
    data, secs = encode(ref, fmt, quality)
    with Image.open(io.BytesIO(data)) as back:
        back_rgb = back.convert("RGB")
        return {
            "quality": quality,
            "bytes": len(data),
            "ssim": round(ssim(ref, back_rgb), 5),
            "psnr_db": round(psnr(ref, back_rgb), 2),
            "encode_seconds": round(secs, 4),
            "decode_seconds": round(decode_seconds(data), 4),
        }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--images", type=int, default=6)
    ap.add_argument("--megapixels", choices=["12", "24"], default="12")
    ap.add_argument("--out", type=Path)
    args = ap.parse_args()
    s = get_settings()
    w, h = (4000, 3000) if args.megapixels == "12" else (6000, 4000)
    kinds = {
        "thumb": (s.thumb_px, s.thumb_quality, s.thumb_target_bytes, 70),
        "preview": (s.preview_px, s.preview_quality, s.preview_target_bytes, 72),
    }
    rows: dict[str, list[dict]] = {k: [] for k in kinds}
    for i in range(args.images):
        src = natural_like(w, h, 500 + i)
        for kind, (px, q, target, floor) in kinds.items():
            t = time.perf_counter()
            jpeg = make_derivative(src, px, q, target_bytes=target, min_quality=floor)
            jpeg_secs = time.perf_counter() - t
            ref = src.convert("RGB")
            ref.thumbnail((px, px), Image.Resampling.LANCZOS)  # the un-encoded pixels
            with Image.open(io.BytesIO(jpeg)) as back:
                back_rgb = back.convert("RGB")
                j_ssim, j_psnr = ssim(ref, back_rgb), psnr(ref, back_rgb)
            row = {
                "image": i,
                "size_px": list(ref.size),
                "jpeg": {
                    "bytes": len(jpeg),
                    "ssim": round(j_ssim, 5),
                    "psnr_db": round(j_psnr, 2),
                    "encode_seconds_incl_resize_and_quality_steps": round(jpeg_secs, 4),
                    "decode_seconds": round(decode_seconds(jpeg), 4),
                },
                "webp_matched_ssim": matched(ref, j_ssim, "WEBP"),
                "avif_matched_ssim": matched(ref, j_ssim, "AVIF"),
                "webp_q80": fixed(ref, "WEBP", 80),
                "avif_q60": fixed(ref, "AVIF", 60),
            }
            rows[kind].append(row)
            print(
                f"image {i} {kind}: jpeg {len(jpeg)} B ssim {j_ssim:.4f} | webp@match "
                f"{row['webp_matched_ssim']['bytes']} B | avif@match {row['avif_matched_ssim']['bytes']} B"
            )

    def agg(kind: str) -> dict:
        r = rows[kind]
        jb = [x["jpeg"]["bytes"] for x in r]
        out = {"images": len(r), "jpeg_bytes_mean": round(statistics.fmean(jb))}
        for key in ("webp_matched_ssim", "avif_matched_ssim"):
            b = [x[key]["bytes"] for x in r]
            out[key] = {
                "bytes_mean": round(statistics.fmean(b)),
                "bytes_vs_jpeg": round(statistics.fmean(b) / statistics.fmean(jb), 3),
                "encode_seconds_mean": round(
                    statistics.fmean(x[key]["encode_seconds"] for x in r), 4
                ),
                "decode_seconds_mean": round(
                    statistics.fmean(x[key]["decode_seconds"] for x in r), 4
                ),
            }
        out["jpeg_encode_seconds_mean"] = round(
            statistics.fmean(x["jpeg"]["encode_seconds_incl_resize_and_quality_steps"] for x in r),
            4,
        )
        out["jpeg_decode_seconds_mean"] = round(
            statistics.fmean(x["jpeg"]["decode_seconds"] for x in r), 4
        )
        return out

    summary = {k: agg(k) for k in kinds}
    result = {
        "pillow_codecs": "WebP and AVIF as built into this Pillow",
        "source": f"synthetic natural-like images, {w}x{h}",
        "recipe": {
            k: {"px": v[0], "quality": v[1], "target_bytes": v[2]} for k, v in kinds.items()
        },
        "summary": summary,
        "rows": rows,
    }
    print(json.dumps(summary, indent=2))
    if args.out:
        args.out.write_text(json.dumps(result, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
