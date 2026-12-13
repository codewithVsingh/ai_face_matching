"""Group the faces of ONE event into "people", for the photographer only.

This is deliberately modest. It answers "which faces in this event look like each other?" so a
photographer can handle a request such as "please remove me" in one step instead of hunting
through hundreds of photos. It does not name anyone, it never looks beyond one event, nothing it
computes is stored (the groups are recomputed from the event's face vectors on each request, so
there is no second copy of biometric data to protect or delete), and guests never see it.

Method: leader clustering with centroids, then one refinement pass.
  1. Faces are visited best-detected first. A face joins the most similar existing group if its
     cosine similarity to that group's centre is at least `threshold`, otherwise it starts one.
  2. Every face is then re-assigned to the closest of the final centres (a group's early members
     were judged against a centre that has since moved).
The threshold is UNTUNED (see docs/OPEN_DECISIONS.md D1): groups are suggestions the photographer
reviews, never decisions.
"""

from __future__ import annotations

import io

import numpy as np
from PIL import Image, ImageOps

_CHUNK = 4096


def _unit(x: np.ndarray) -> np.ndarray:
    n = np.linalg.norm(x, axis=-1, keepdims=True)
    return x / np.where(n == 0, 1.0, n)


def cluster_faces(
    vectors: np.ndarray, threshold: float, priority: np.ndarray | None = None
) -> np.ndarray:
    """Label every row with a group number; 0 is the largest group, then 1, ... Same input, same
    output (ties break by row order)."""
    n = len(vectors)
    if n == 0:
        return np.zeros(0, dtype=np.int64)
    x = _unit(np.asarray(vectors, dtype=np.float32))
    order = np.argsort(-priority, kind="stable") if priority is not None else np.arange(n)

    sums = np.zeros((n, x.shape[1]), dtype=np.float32)  # at most n groups
    centres = np.zeros_like(sums)
    labels = np.full(n, -1, dtype=np.int64)
    k = 0
    for i in order:
        if k:
            sims = centres[:k] @ x[i]
            best = int(np.argmax(sims))
            if sims[best] >= threshold:
                labels[i] = best
                sums[best] += x[i]
                centres[best] = _unit(sums[best])
                continue
        labels[i] = k
        sums[k] = x[i]
        centres[k] = x[i]
        k += 1

    # refinement: recompute the centres from the members, then give each face its closest one
    final = np.zeros((k, x.shape[1]), dtype=np.float32)
    np.add.at(final, labels, x)
    final = _unit(final)
    refined = labels.copy()
    for start in range(0, n, _CHUNK):
        sims = x[start : start + _CHUNK] @ final.T
        best = np.argmax(sims, axis=1)
        top = sims[np.arange(len(best)), best]
        keep = top >= threshold  # a face far from every centre stays where it was
        refined[start : start + _CHUNK][keep] = best[keep]

    # compact (drop emptied groups) and rank by size, biggest first
    used, inverse = np.unique(refined, return_inverse=True)
    sizes = np.bincount(inverse, minlength=len(used))
    rank = np.empty(len(used), dtype=np.int64)
    rank[np.lexsort((used, -sizes))] = np.arange(len(used))
    return rank[inverse]


def face_crop(
    preview_jpeg: bytes, asset_width: int, box: tuple[int, int, int, int], out_px: int = 128
) -> bytes:
    """A square, slightly padded JPEG of one face, cut from the photo's preview.

    `box` is in the coordinates of the full-size, upright photo (`asset_width` wide); the preview
    is a scaled copy of it, so the box is scaled by the ratio of the two widths."""
    with Image.open(io.BytesIO(preview_jpeg)) as im:
        im = ImageOps.exif_transpose(im).convert("RGB")
        scale = im.width / asset_width if asset_width else 1.0
        x, y, w, h = (v * scale for v in box)
        side = max(w, h) * 1.7  # room around the face so it is recognisable
        cx, cy = x + w / 2, y + h / 2
        left, top = round(cx - side / 2), round(cy - side / 2)
        right, bottom = round(cx + side / 2), round(cy + side / 2)
        # PIL pads with black where the square leaves the picture, which keeps the face centred
        crop = im.crop((left, top, right, bottom)).resize(
            (out_px, out_px), Image.Resampling.LANCZOS
        )
    out = io.BytesIO()
    crop.save(out, "JPEG", quality=82)  # a fresh JPEG: no metadata of the original is carried over
    return out.getvalue()
