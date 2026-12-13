"""Small box maths shared by the worker and the people tools."""

from __future__ import annotations


def iou(a: tuple[int, int, int, int], b: tuple[int, int, int, int]) -> float:
    """Intersection over union of two (x, y, w, h) boxes: 0 = apart, 1 = identical."""
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    iw = min(ax + aw, bx + bw) - max(ax, bx)
    ih = min(ay + ah, by + bh) - max(ay, by)
    if iw <= 0 or ih <= 0:
        return 0.0
    inter = iw * ih
    union = aw * ah + bw * bh - inter
    return inter / union if union > 0 else 0.0


# A face found again after a re-index lands almost exactly on the box that was removed; 0.4 leaves
# room for the detector's small run-to-run differences while a neighbouring face (they barely
# overlap) is never caught by mistake.
SUPPRESSION_IOU = 0.4
