"""Phase 12: the accuracy-measurement helpers (pure maths on synthetic vectors, no photos)."""

from __future__ import annotations

import numpy as np

from app.faces import evalkit
from app.faces.evalkit import FaceRec


def _face(px=80.0, reasons=(), emb=True, event=0, photo=0):
    return FaceRec(
        event,
        photo,
        px,
        0.9,
        0.1,
        40.0,
        tuple(reasons),
        np.ones(128, np.float32) if emb else None,
        (0, 0, 10, 10),
    )


def _people(rng, n=3, per=12, noise=0.12, dim=128):
    centres = rng.normal(size=(n, dim))
    centres /= np.linalg.norm(centres, axis=1, keepdims=True)
    embs, who = [], []
    for p in range(n):
        for _ in range(per):
            v = centres[p] + rng.normal(scale=noise / np.sqrt(dim), size=dim)
            embs.append(v / np.linalg.norm(v))
            who.append(f"p{p}")
    return np.asarray(embs, np.float32), who


def test_a_smaller_size_limit_only_changes_the_size_rule():
    small = _face(px=45, reasons=("too_small",))
    blurry_small = _face(px=45, reasons=("too_small", "blurry"))
    turned = _face(px=90, reasons=("head_turned",))
    ok = _face(px=90)
    assert not evalkit.passes(small) and evalkit.passes(small, 40) and not evalkit.passes(small, 48)
    assert not evalkit.passes(blurry_small, 40)  # blur still rejects it whatever the size limit
    assert (
        not evalkit.passes(turned, 40)
        and evalkit.passes(ok)
        and not evalkit.passes(_face(emb=False))
    )


def test_the_gate_summary_counts_reasons_and_what_a_smaller_limit_would_keep():
    faces = [
        _face(),
        _face(px=50, reasons=("too_small",)),
        _face(px=30, reasons=("too_small", "blurry")),
        _face(px=90, reasons=("head_turned",)),
    ]
    s = evalkit.gate_summary(faces)
    assert s["faces"] == 4 and s["kept"] == 1 and s["kept_share"] == 0.25
    assert s["dropped_by_reason"] == {"blurry": 1, "head_turned": 1, "too_small": 2}
    assert s["kept_if_min_face_px"] == {"40": 2, "48": 2, "60": 1, "80": 1}


def test_the_size_histogram_buckets_every_face_exactly_once():
    h = evalkit.size_histogram([5, 25, 59.9, 60, 150, 999])
    assert (
        sum(h.values()) == 6
        and h["0-20"] == 1
        and h["40-60"] == 1
        and h["60-80"] == 1
        and h["200+"] == 1
    )


def test_the_people_sweep_merges_more_when_the_threshold_is_loose():
    rng = np.random.default_rng(7)
    embs, _ = _people(rng, 4, 10, noise=0.5)
    rows = evalkit.people_sweep(embs, (0.05, 0.95))
    assert rows[0]["groups"] < rows[1]["groups"] and rows[0]["faces"] == 40
    assert evalkit.people_sweep(np.zeros((0, 128), np.float32), (0.45,))[0]["groups"] == 0


def test_labelled_metrics_separate_well_separated_people_and_expose_overlap():
    rng = np.random.default_rng(8)
    embs, who = _people(rng, 3, 10, noise=0.1)
    m = evalkit.labelled_metrics(embs, who, (0.5,))
    row = m["sweep"][0]
    assert m["people"] == 3 and m["genuine_pairs"] == 3 * 45 and m["impostor_pairs"] == 300
    assert (
        row["fnmr"] == 0.0
        and row["fmr"] == 0.0
        and row["precision"] == 1.0
        and row["recall"] == 1.0
    )
    # swap labels so "genuine" pairs are really different people: the miss rate must show it
    wrong = evalkit.labelled_metrics(embs, [w if i % 2 else "x" for i, w in enumerate(who)], (0.5,))
    assert wrong["sweep"][0]["fnmr"] > 0.3
    assert "lower bound" in m["caveat"]


def test_too_little_labelled_data_says_so_instead_of_a_number():
    assert (
        "need at least two"
        in evalkit.labelled_metrics(np.ones((1, 128), np.float32), ["a"])["note"]
    )


def test_labels_file_parsing_ignores_comments_blanks_skips_and_mixed():
    text = "# header\n1,Asha\n2,\n3,skip\n4,Mixed\nx,Bob\n5, Asha \n6,Ravi\n"
    assert evalkit.read_labels(text) == {1: "Asha", 5: "Asha", 6: "Ravi"}
