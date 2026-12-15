"""Offline encoding comparison using only approved synthetic website assets; no DB/model calls."""

import io
import json
import time
from datetime import UTC, datetime
from pathlib import Path

from PIL import Image

from app.config import get_settings
from app.faces.imaging import load_pil
from app.media import make_derivative
from app.watermark import apply_watermark

root = Path(__file__).resolve().parents[2]
out = root / "docs/portal-media-and-dropdowns/evidence"
out.mkdir(parents=True, exist_ok=True)
settings = get_settings()
rows = []
for name in ["celebration", "conference", "photographer"]:
    source = root / f"website/assets/source/{name}.png"
    if not source.exists():
        source = root / f"website/public/media/{name}.webp"
    data = source.read_bytes()
    image = load_pil(data)
    for kind, size, old_quality, quality, target, floor in [
        (
            "thumbnail",
            settings.thumb_px,
            80,
            settings.thumb_quality,
            settings.thumb_target_bytes,
            70,
        ),
        (
            "preview",
            settings.preview_px,
            85,
            settings.preview_quality,
            settings.preview_target_bytes,
            72,
        ),
    ]:
        old = image.convert("RGB")
        old.thumbnail((size, size), Image.Resampling.LANCZOS)
        buffer = io.BytesIO()
        old.save(
            buffer,
            "JPEG",
            quality=old_quality,
            optimize=True,
            **({"icc_profile": image.info["icc_profile"]} if image.info.get("icc_profile") else {}),
        )
        before = len(buffer.getvalue())
        timings = []
        for _ in range(3):
            start = time.perf_counter()
            new = make_derivative(image, size, quality, target_bytes=target, min_quality=floor)
            timings.append((time.perf_counter() - start) * 1000)
        stamped = apply_watermark(new, "Sample studio")
        rows.append(
            {
                "sample": name,
                "source": str(source.relative_to(root)),
                "synthetic": True,
                "source_bytes": len(data),
                "source_dimensions": image.size,
                "kind": kind,
                "old_bytes": before,
                "new_bytes": len(new),
                "saving_percent": round((1 - len(new) / before) * 100, 1),
                "watermarked_bytes": len(stamped),
                "soft_target_bytes": target,
                "encode_median_ms": round(sorted(timings)[1], 1),
            }
        )
report = {
    "date": datetime.now(UTC).isoformat(),
    "method": "Offline, sequential encodes of three approved synthetic originals; previous JPEG 80/85 versus new progressive policy; 3 timings per sample/size; no DB, model or customer data. Not a field/network benchmark.",
    "rows": rows,
}
(out / "compression-comparison.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
print(json.dumps(rows, indent=2))
