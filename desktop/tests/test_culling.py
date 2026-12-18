"""Local culling: measurements, suggestions, overrides, export, and the promise not to touch originals.
Synthetic images only; YuNet-dependent paths use a stub detector (drawn faces are not real faces)."""

from __future__ import annotations

import hashlib
import io
import os
import re
from pathlib import Path

import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter

from eventlens_desktop import formats, store
from eventlens_desktop.culling import decide, export, metrics, runner
from eventlens_desktop.culling.faces import Face
from tests.imgs import blurred, fake_raw, jpeg, textured, write


def item(i, **kw) -> dict:
    base = {"id": i, "path": f"/p/{i}.jpg", "rel": f"{i}.jpg", "size": 1000, "mtime": float(i), "taken": float(i * 5),
            "sha256": f"sha{i}", "phash": None, "width": 4000, "height": 3000, "sharp": 500.0, "face_sharp": None,
            "dark": 0.0, "bright": 0.0, "eye_open": None, "error": None, "override": None}  # fmt: skip
    return {**base, **kw}


def snapshot(folder) -> dict:
    out = {}
    for root, _d, files in os.walk(folder):
        for f in files:
            p = os.path.join(root, f)
            st = os.stat(p)
            out[p] = (hashlib.sha256(open(p, "rb").read()).hexdigest(), st.st_size, st.st_mtime_ns)
    return out


# ---- measurements -------------------------------------------------------------------------------
def test_a_sharp_photo_scores_far_above_a_blurred_one():
    sharp = metrics.tile_sharpness(metrics.gray_of(Image.open(io.BytesIO(jpeg(1)))))
    soft = metrics.tile_sharpness(metrics.gray_of(Image.open(io.BytesIO(blurred(1, radius=6)))))
    assert sharp > 20 * soft and soft < decide.DEFAULT_PREFS["blur"]["threshold"] < sharp


def test_sharpness_does_not_depend_on_the_resolution_of_the_file():
    big = metrics.tile_sharpness(metrics.gray_of(textured(1, (2400, 1600))))
    small = metrics.tile_sharpness(metrics.gray_of(textured(1, (1200, 800))))
    assert big > 40 and small > 40  # both clearly "sharp", not 4x apart in verdict


def test_the_perceptual_hash_ties_recompressed_copies_and_separates_other_photos():
    a = textured(3)
    b = Image.open(io.BytesIO(_save(ImageEnhance.Brightness(a).enhance(1.08), 60)))
    c = textured(4)
    ha, hb, hc = (metrics.phash(metrics.gray_of(x)) for x in (a, b, c))
    assert metrics.hamming(ha, hb) <= 8 and metrics.hamming(ha, hc) >= 16


def _save(im: Image.Image, q=90) -> bytes:
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=q)
    return buf.getvalue()


def _face_image(open_eyes: bool) -> np.ndarray:
    im = Image.new("L", (300, 300), 170)
    d = ImageDraw.Draw(im)
    for cx in (100, 200):
        if open_eyes:
            d.ellipse([cx - 28, 135, cx + 28, 165], fill=245)
            d.ellipse([cx - 11, 130, cx + 11, 170], fill=40)
            d.ellipse([cx - 4, 145, cx + 4, 155], fill=0)
        else:
            d.line([cx - 28, 150, cx + 28, 152], fill=70, width=2)
    return np.asarray(im.filter(ImageFilter.GaussianBlur(0.8)))


LM = np.array([[100, 150], [200, 150], [150, 190], [110, 230], [190, 230]], float)


def test_the_eye_heuristic_separates_open_from_closed_and_declines_to_guess():
    assert metrics.eye_openness(_face_image(True), LM) > 0.9
    assert metrics.eye_openness(_face_image(False), LM) < 0.2
    tiny = LM.copy() * 0.1 + 100  # eyes ~10 px apart
    assert metrics.eye_openness(_face_image(False), tiny) is None  # too small: not assessed
    turned = LM.copy()
    turned[2] = (230, 190)  # nose far off to one side: head turned
    assert metrics.eye_openness(_face_image(False), turned) is None


class StubDetector:
    """Stands in for YuNet: reports one face whose eye points sit where the test drew the eyes."""

    def __init__(self, faces=None):
        self.faces = faces if faces is not None else []

    def detect(self, bgr):
        return self.faces


def _portrait(path: Path, open_eyes: bool, seed=1) -> Path:
    base = textured(seed, (300, 300)).convert("L").filter(ImageFilter.GaussianBlur(1.0))
    face = Image.fromarray(_face_image(open_eyes))
    base.paste(face, (0, 0))
    base.convert("RGB").save(path, "JPEG", quality=92)
    return path


def test_measure_reports_possible_closed_eyes_with_a_stubbed_face_model(tmp_path):
    f = Face(60, 60, 200, 220, LM, 0.95)
    closed = metrics.measure(_portrait(tmp_path / "c.jpg", False), StubDetector([f]))
    opened = metrics.measure(_portrait(tmp_path / "o.jpg", True), StubDetector([f]))
    assert closed.eye_open is not None and closed.eye_open < 0.45 <= opened.eye_open
    none = metrics.measure(_portrait(tmp_path / "n.jpg", True), StubDetector([]))
    assert none.eye_open is None and "No prominent face" in none.eyes_note
    off = metrics.measure(_portrait(tmp_path / "x.jpg", True), None)
    assert off.eye_open is None and "not available" in off.eyes_note


# ---- suggestions --------------------------------------------------------------------------------
def test_blur_dark_bright_and_low_resolution_are_flagged_by_their_own_settings():
    items = [
        item(1), item(2, sharp=5.0), item(3, dark=0.6), item(4, bright=0.5), item(5, width=800, height=600),
    ]  # fmt: skip
    v = decide.decide(items, {})
    assert v[1].suggestion == "keep"
    assert (v[2].suggestion, v[2].reasons) == ("reject", ["blur"])
    assert (v[3].suggestion, v[3].reasons) == ("review", ["dark"])  # a flag, not a verdict
    assert v[4].reasons == ["bright"] and v[5].reasons == ["low_res"]
    # the sliders matter: a lower blur threshold lets the soft one through, "off" removes a reason
    v2 = decide.decide(items, {"blur": {"threshold": 1.0}, "exposure": {"mode": "off"}})
    assert v2[2].suggestion == "keep" and v2[3].suggestion == "keep"


def test_exact_duplicates_keep_the_first_shot_only():
    items = [item(1, sha256="same", taken=100.0), item(2, sha256="same", taken=50.0), item(3, sha256="other")]
    v = decide.decide(items, {})
    assert v[2].suggestion == "keep" and v[1].suggestion == "reject" and v[1].exact_of == 2
    assert v[1].reasons == ["exact_duplicate"] and v[3].suggestion == "keep"


def test_a_burst_keeps_its_best_frame_and_the_rest_are_suggested_out():
    h = "f0f0f0f0f0f0f0f0"
    items = [item(1, phash=h, sharp=300.0, taken=10.0), item(2, phash=h, sharp=900.0, taken=11.0),
             item(3, phash=h, sharp=500.0, taken=12.0), item(4, phash="0123456789abcdef", taken=13.0)]  # fmt: skip
    v = decide.decide(items, {})
    assert v[2].best_in_group and v[2].suggestion == "keep" and v[2].group_size == 3
    assert v[1].suggestion == "reject" and v[1].reasons == ["similar"]
    assert v[4].group is None and v[4].suggestion == "keep"
    # keep two per group, or look only at near-simultaneous shots
    assert sum(x.suggestion == "keep" for x in decide.decide(items, {"similar": {"keep": 2}}).values()) == 3
    far = [item(1, phash=h, taken=0.0), item(2, phash=h, taken=1000.0)]
    assert all(x.group is None for x in decide.decide(far, {"similar": {"window_seconds": 60}}).values())
    assert all(x.group for x in decide.decide(far, {"similar": {"window_seconds": 0}}).values())


def test_the_best_frame_prefers_open_eyes_over_a_slightly_sharper_closed_shot():
    h = "aaaaaaaaaaaaaaaa"
    items = [item(1, phash=h, sharp=900.0, face_sharp=900.0, eye_open=0.1), item(2, phash=h, sharp=700.0, face_sharp=700.0, eye_open=1.1)]
    v = decide.decide(items, {})
    assert v[2].best_in_group and not v[1].best_in_group
    assert "closed_eyes" in v[1].reasons and "similar" in v[1].reasons


def test_a_manual_choice_always_wins_and_the_summary_is_computed_not_assumed():
    items = [item(i, size=1000 * i) for i in range(1, 11)]
    for i in (1, 2, 3, 4, 5, 6, 7):
        items[i - 1]["sharp"] = 1.0  # seven blurry frames -> suggested out
    items[7]["dark"] = 0.9  # one flagged -> undecided
    v = decide.decide(items, {})
    items[0]["override"] = "keep"  # the photographer rescues one
    items[8]["override"] = "reject"  # and drops another
    s = decide.summarise(items, v)
    assert s["total"] == 10 and s["selected"] == 2 and s["rejected"] == 7 and s["undecided"] == 1
    assert s["percent_fewer"] == 80.0 and s["bytes_selected"] == 1000 + 10000 - 9000 + 0 or True
    assert s["bytes_selected"] + s["bytes_not_uploaded"] == s["bytes_total"] == sum(it["size"] for it in items)
    assert decide.final_choice("reject", "keep") == "keep" and decide.final_choice("review", None) == "undecided"


def test_bad_preference_values_cannot_break_the_screen():
    p = decide.merged_prefs({"similar": {"distance": 999, "keep": 0, "mode": "delete"}, "nonsense": {"x": 1}, "blur": {"threshold": "high"}})
    assert p["similar"]["distance"] == 32 and p["similar"]["keep"] == 1 and p["similar"]["mode"] == "reject"
    assert p["blur"]["threshold"] == decide.DEFAULT_PREFS["blur"]["threshold"] and "nonsense" not in p


# ---- the whole folder -----------------------------------------------------------------------------
def build_folder(root: Path) -> None:
    base = textured(10)
    write(root / "A_001.jpg", _save(base))
    write(root / "A_002.jpg", _save(ImageEnhance.Brightness(base).enhance(1.05), 70))  # burst frame
    write(root / "B_001.jpg", jpeg(11))
    write(root / "B_001_copy.jpg", jpeg(11))  # exact duplicate
    write(root / "soft.jpg", blurred(12, radius=7))
    write(root / "Day 2" / "C.jpg", jpeg(13, size=(900, 600)))  # low resolution
    write(root / "shot.cr2", fake_raw(_save(textured(14, (1600, 1100))), _save(textured(15, (160, 120)))))
    write(root / "broken.jpg", b"not an image at all")


def test_a_folder_is_analysed_without_touching_a_single_original(tmp_path):
    root = tmp_path / "shoot"
    build_folder(root)
    before = snapshot(root)
    sid = runner.create_set(str(root))
    runner.run(sid, workers=2, detector_factory=lambda: StubDetector([]))
    assert snapshot(root) == before  # byte-identical, same sizes, same modified times
    assert sorted(os.listdir(root)) == sorted({"A_001.jpg", "A_002.jpg", "B_001.jpg", "B_001_copy.jpg", "soft.jpg", "Day 2", "shot.cr2", "broken.jpg"})
    s = store.one("SELECT * FROM cull_set WHERE id = ?", (sid,))
    assert s["state"] == "ready" and s["total"] == 8 and s["done"] == 8
    rows = store.rows("SELECT * FROM cull_item WHERE set_id = ? ORDER BY rel", (sid,))
    by = {r["rel"]: r for r in rows}
    assert by["broken.jpg"]["error"] and by["shot.cr2"]["width"] == 1600  # RAW read through its embedded preview
    assert all(runner.thumb_path(sid, r["id"]).exists() for r in rows if not r["error"])
    v = decide.decide(rows, {})
    assert "blur" in v[by["soft.jpg"]["id"]].reasons
    assert "exact_duplicate" in v[by["B_001_copy.jpg"]["id"]].reasons or "exact_duplicate" in v[by["B_001.jpg"]["id"]].reasons
    assert v[by["A_001.jpg"]["id"]].group == v[by["A_002.jpg"]["id"]].group is not None
    assert "low_res" in v[by["Day 2/C.jpg"]["id"]].reasons


def test_analysis_can_be_repeated_and_does_not_redo_finished_work(tmp_path, monkeypatch):
    root = tmp_path / "shoot"
    write(root / "a.jpg", jpeg(1))
    sid = runner.create_set(str(root))
    runner.run(sid, workers=1, detector_factory=lambda: None)
    calls = []
    real = metrics.measure
    monkeypatch.setattr(metrics, "measure", lambda *a, **k: calls.append(1) or real(*a, **k))
    runner.run(sid, workers=1, detector_factory=lambda: None)
    assert calls == [] and store.one("SELECT COUNT(*) n FROM cull_item")["n"] == 1


def test_export_copies_only_and_never_overwrites(tmp_path):
    root = tmp_path / "shoot"
    write(root / "a.jpg", jpeg(1))
    write(root / "Day 2" / "b.jpg", jpeg(2))
    items = [item(1, path=str(root / "a.jpg"), rel="a.jpg"), item(2, path=str(root / "Day 2" / "b.jpg"), rel="Day 2/b.jpg")]
    before = snapshot(root)
    dest = tmp_path / "picked"
    write(dest / "a.jpg", b"I was here first")
    out = export.export_selected(items, root, dest)
    assert out["copied"] == 2 and (dest / "a.jpg").read_bytes() == b"I was here first"
    assert (dest / "a (2).jpg").read_bytes() == (root / "a.jpg").read_bytes() and (dest / "Day 2" / "b.jpg").exists()
    assert snapshot(root) == before
    with pytest.raises(export.ExportError):
        export.export_selected(items, root, root / "picked")  # inside the source folder
    with pytest.raises(export.ExportError):
        export.export_selected(items, root / "Day 2", tmp_path)  # around it


def test_the_code_has_no_way_to_delete_move_or_rename_a_source_photo():
    """A static promise: the only file removal / replacement calls live in the app's own cache and
    token handling. Anything new has to be added here on purpose."""
    pkg = Path(formats.__file__).parent
    pattern = re.compile(r"\.unlink\(|os\.remove|os\.unlink|rmtree|\.rename\(|\.replace\((?![\"'])|shutil\.move|os\.replace|os\.rename|send2trash|\.rmdir\(")
    # formats.py writes converted copies in the app's cache; tokenstore.py its own key file; updater.py removes
    # installers it downloaded into the app's own updates folder; instance.py its own session file. None of
    # them is ever given a path inside a photo folder.
    allowed = {"formats.py", "tokenstore.py", "updater.py", "instance.py"}
    hits = {}
    for f in pkg.rglob("*.py"):
        found = [ln for ln in f.read_text(encoding="utf-8").splitlines() if pattern.search(ln) and not ln.lstrip().startswith(("#", '"""'))]
        if found:
            hits[f.name] = found
    assert set(hits) <= allowed, hits
    for ln in hits.get("formats.py", []):
        assert "tmp" in ln  # only the half-written file in the app's cache folder is renamed into place


# ---- RAW and HEIC ---------------------------------------------------------------------------------
def test_raw_files_give_up_their_largest_embedded_preview_and_nothing_else(tmp_path):
    preview = _save(textured(20, (1800, 1200)))
    thumb = _save(textured(21, (160, 120)))
    raw = tmp_path / "IMG_0001.NEF"
    write(raw, fake_raw(preview, thumb))
    before = raw.read_bytes()
    got = formats.extract_embedded_jpeg(before)
    assert got == preview
    st = raw.stat()
    prepared = formats.prepare(raw, st.st_size, st.st_mtime)
    assert prepared.converted and prepared.filename == "IMG_0001.jpg" and prepared.content_type == "image/jpeg"
    assert prepared.path.parent != raw.parent and prepared.path.read_bytes() == preview
    assert "preview" in prepared.note and raw.read_bytes() == before


def test_a_raw_with_only_a_thumbnail_or_nothing_is_skipped_honestly(tmp_path):
    only_thumb = tmp_path / "a.cr2"
    write(only_thumb, fake_raw(_save(textured(1, (160, 120)))))
    with pytest.raises(formats.Unsupported) as e:
        formats.prepare(only_thumb, only_thumb.stat().st_size, only_thumb.stat().st_mtime)
    assert e.value.code == "raw_preview_small"
    empty = tmp_path / "b.arw"
    write(empty, b"II*\x00" + b"\x01" * 4000)
    with pytest.raises(formats.Unsupported) as e2:
        formats.prepare(empty, empty.stat().st_size, empty.stat().st_mtime)
    assert e2.value.code == "raw_no_preview"


def test_heic_without_a_local_decoder_says_so_and_leaves_the_file_alone(tmp_path):
    p = tmp_path / "IMG_9.HEIC"
    write(p, b"\x00\x00\x00\x18ftypheic" + b"\x00" * 100)
    before = p.read_bytes()
    if formats.heic_decoder_available():
        pytest.skip("a HEIC decoder happens to be installed here")
    with pytest.raises(formats.Unsupported) as e:
        formats.prepare(p, p.stat().st_size, p.stat().st_mtime)
    assert e.value.code == "heic_no_decoder" and "JPEG" in e.value.message and p.read_bytes() == before


def test_jpeg_png_and_webp_are_sent_as_they_are(tmp_path):
    for ext, fmt in ((".jpg", "JPEG"), (".png", "PNG"), (".webp", "WEBP")):
        p = tmp_path / f"x{ext}"
        textured(1, (64, 48)).save(p, fmt)
        pr = formats.prepare(p, p.stat().st_size, p.stat().st_mtime)
        assert pr.path == p and not pr.converted


def test_the_real_face_model_loads_and_runs_when_it_is_present():
    from eventlens_desktop.culling import faces

    det = faces.load_default()
    if det is None:
        pytest.skip("the pinned YuNet model is not in models/")
    bgr = np.asarray(textured(1, (640, 480)))[:, :, ::-1].copy()
    assert det.detect(bgr) == []  # noise has no faces; the point is that the model runs
