"""Phase 16: the files a studio takes from a client's selection - CSV, one name per line, and the
one-line list for Lightroom's file-name filter.

The pure rules are tested on plain rows; the endpoints on a real proofing. The Lightroom list follows
what Adobe Community posts describe and has NOT been tried in Lightroom (owner item D13)."""

from __future__ import annotations

import csv
import io
import uuid
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from sqlalchemy import text

from app import proofing_export as px
from tests.conftest import new_event, register
from tests.guest_support import add_photo, enter


def _row(name="IMG_001.jpg", *, asset=None, available=True, note=None, choice="selected", **more):
    return {
        "client_name": "Asha",
        "state": "submitted",
        "choice": choice,
        "favorite": False,
        "note": note,
        "asset_id": asset or uuid.uuid4(),
        "filename": name,
        "captured_at": datetime(2026, 12, 1, 10, 0, tzinfo=UTC),
        "updated_at": datetime(2026, 12, 2, 11, 30, tzinfo=UTC),
        "album": "Ceremony",
        "folder": None,
        "available": available,
        **more,
    }


# ---- the pure rules ------------------------------------------------------------------------------------
@pytest.mark.parametrize("start", ["=", "+", "-", "@", "\t", "\r"])
def test_a_cell_that_could_run_as_a_formula_is_shown_as_text(start):
    assert px.neutralise(f"{start}HYPERLINK(1)") == f"'{start}HYPERLINK(1)"


def test_ordinary_cells_are_left_alone():
    assert px.neutralise("IMG_001.jpg") == "IMG_001.jpg"
    assert px.neutralise(None) == "" and px.neutralise(0) == "0"
    assert px.neutralise("a=b") == "a=b" and px.neutralise("  =x") == "  =x"  # only a leading sign


def test_the_csv_is_utf8_with_a_bom_crlf_lines_and_every_cell_neutralised():
    rows = [
        _row("=cmd|' /C calc'!A1.jpg", note='=HYPERLINK("http://x.example","go")', album="@Album"),
        _row("IMG_002.jpg", note='She said "yes", twice\nand again', asset=uuid.UUID(int=7)),
        _row("शादी_003.jpg", available=False),
    ]
    raw = px.csv_bytes(rows)
    assert raw.startswith(b"\xef\xbb\xbf") and b"\r\n" in raw
    table = list(csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline="")))
    assert tuple(table[0]) == px.CSV_COLUMNS
    first, second, third = table[1:]
    note, filename, album = (px.CSV_COLUMNS.index(k) for k in ("note", "filename", "album"))
    assert first[note].startswith("'=HYPERLINK") and first[filename].startswith("'=cmd")
    assert first[album] == "'@Album"
    assert second[note] == 'She said "yes", twice\nand again'  # quoting kept, text unchanged
    assert second[px.CSV_COLUMNS.index("asset_id")] == str(uuid.UUID(int=7))
    assert third[filename] == "शादी_003.jpg" and third[px.CSV_COLUMNS.index("still_available")] == "no"
    assert first[px.CSV_COLUMNS.index("captured_at")] == "2026-12-01T10:00:00+00:00"
    assert px.csv_bytes([]).decode("utf-8-sig").splitlines() == [",".join(px.CSV_COLUMNS)]


def test_the_name_list_has_each_available_photo_once_sorted_with_or_without_extension():
    shared = uuid.uuid4()
    rows = [
        _row("b_002.JPG"),
        _row("a_001.jpg", asset=shared),
        _row("a_001.jpg", asset=shared, client_name="Bimal"),  # the same photo, chosen by two clients
        _row("c_003.png", available=False),
        _row("notes.txt"),
    ]
    assert px.listed_names(rows, ext=False) == ["a_001", "b_002", "notes.txt"]
    assert px.listed_names(rows, ext=True) == ["a_001.jpg", "b_002.JPG", "notes.txt"]
    assert px.listed_names([], ext=True) == []


def test_the_lightroom_line_is_one_line_comma_space_without_quotes():
    line = px.lightroom_line(["IMG_001", "IMG_002", "IMG_002", "IMG_010"])
    assert line == b"IMG_001, IMG_002, IMG_010\r\n"
    assert px.lightroom_line([]) == b""
    assert px.lines(["a", "b"]) == b"a\r\nb\r\n" and px.lines([]) == b""
    body = px.lightroom_line(["A", "B"]).decode().rstrip("\r\n")
    assert "\n" not in body and '"' not in body


def test_the_pre_download_check_names_what_could_trip_up_lightroom():
    a, b = uuid.uuid4(), uuid.uuid4()
    rows = [
        _row("IMG 001.jpg"),  # a space
        _row("IMG,002.jpg"),  # a comma
        _row("line\nbreak.jpg"),
        _row("same.jpg", asset=a),
        _row("same.png", asset=b),  # a different photo that reads the same without its extension
        _row("gone.jpg", available=False),
    ]
    c = px.check(rows, ext=False)
    assert c["photos"] == 5 and c["unavailable"] == 1 and c["extension_included"] is False
    assert c["with_spaces"] == ["IMG 001", "line\nbreak"] and c["with_commas"] == ["IMG,002"]
    assert c["with_line_breaks"] == ["line\nbreak"] and c["duplicates"] == ["same"]
    assert c["long_list"] is False
    d = px.check(rows, ext=True)
    assert d["duplicates"] == [] and d["extension_included"] is True  # with extensions they differ
    many = [_row(f"IMG_{n:04d}.jpg") for n in range(px.LONG_LIST + 1)]
    assert px.check(many, ext=False)["long_list"] is True
    assert px.check(many[: px.LONG_LIST], ext=False)["long_list"] is False
    clean = px.check([_row("IMG_001.jpg")], ext=False)
    assert clean["with_spaces"] == clean["with_commas"] == clean["duplicates"] == []


def test_a_photo_that_is_gone_is_counted_once_even_if_two_clients_chose_it():
    gone = uuid.uuid4()
    rows = [_row("x.jpg", asset=gone, available=False), _row("x.jpg", asset=gone, available=False)]
    assert px.check(rows, ext=False)["unavailable"] == 1
    assert px.listed_names(rows, ext=False) == []


# ---- the endpoints ---------------------------------------------------------------------------------------
@pytest.fixture
def world(client, owner, make_client, process):
    ev = new_event(client, "Mehta wedding")
    eid = ev["id"]
    ids = [add_photo(client, eid, [i % 5], name=f"IMG_{i:03d}.jpg") for i in range(1, 7)]
    process()
    r = client.post(f"/api/events/{eid}/proofings", json={"title": "Ça va? Final / pick"})
    assert r.status_code == 201, r.text
    w = SimpleNamespace(client=client, make_client=make_client, eid=eid, ids=ids, pid=r.json()["id"])
    w.asha = _client(w, "Asha")
    w.bimal = _client(w, "Bimal")
    return w


def _client(w, name):
    r = w.client.post(f"/api/proofings/{w.pid}/clients", json={"name": name})
    assert r.status_code == 201, r.text
    g = w.make_client()
    assert enter(g, r.json()).status_code == 200
    return SimpleNamespace(id=r.json()["id"], guest=g)


def _mark(who, asset, **body):
    r = who.guest.put(f"/api/guest/proofing/marks/{asset}", json=body)
    assert r.status_code == 200, r.text


def _get(w, what="export", expect=200, **q):
    r = w.client.get(f"/api/proofings/{w.pid}/{what}", params=q)
    assert r.status_code == expect, r.text
    return r


def _fill(w):
    ids = w.ids
    _mark(w.asha, ids[0], choice="selected", note='=HYPERLINK("http://evil.example","x")')
    _mark(w.asha, ids[1], choice="selected")
    _mark(w.asha, ids[2], choice="maybe")
    _mark(w.asha, ids[3], favorite=True)
    _mark(w.bimal, ids[1], choice="selected", note="same photo")
    _mark(w.bimal, ids[4], choice="selected")
    _mark(w.bimal, ids[5], choice="rejected")


def test_the_csv_download_is_safe_to_open_in_excel(world):
    _fill(world)
    r = _get(world, format="csv", client=world.asha.id, include="all")
    assert r.headers["content-type"].startswith("text/csv")
    assert r.headers["cache-control"] == "no-store" and r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["content-disposition"] == 'attachment; filename="a-va-final-pick-csv.csv"'
    assert r.content.startswith(b"\xef\xbb\xbf")
    rows = list(csv.DictReader(io.StringIO(r.content.decode("utf-8-sig"), newline="")))
    assert [x["filename"] for x in rows] == [f"IMG_00{n}.jpg" for n in range(1, 5)]
    first = rows[0]
    assert first["client"] == "Asha" and first["choice"] == "selected" and first["asset_id"] == world.ids[0]
    assert first["note"].startswith("'=HYPERLINK")  # shown as text, never run
    assert rows[2]["choice"] == "maybe" and rows[3]["favourite"] == "yes" and rows[3]["choice"] == ""
    assert all(x["still_available"] == "yes" for x in rows)


def test_the_name_lists_default_to_what_each_format_is_for(world):
    _fill(world)
    names = _get(world, format="filenames").content.decode()
    assert names == "IMG_001.jpg\r\nIMG_002.jpg\r\nIMG_005.jpg\r\n"  # everyone's picks, once each
    line = _get(world, format="lightroom").content.decode()
    assert line == "IMG_001, IMG_002, IMG_005\r\n"
    with_ext = _get(world, format="lightroom", ext="true").content.decode()
    assert with_ext == "IMG_001.jpg, IMG_002.jpg, IMG_005.jpg\r\n"
    without = _get(world, format="filenames", ext="false").content.decode()
    assert without == "IMG_001\r\nIMG_002\r\nIMG_005\r\n"
    assert _get(world, format="lightroom").headers["content-type"].startswith("text/plain")


def test_the_lists_can_be_for_one_client_and_for_a_kind_of_mark(world):
    _fill(world)
    one = lambda **q: _get(world, format="filenames", **q).content.decode().split()
    assert one(client=world.asha.id) == ["IMG_001.jpg", "IMG_002.jpg"]
    assert one(client=world.bimal.id) == ["IMG_002.jpg", "IMG_005.jpg"]
    assert one(client=world.asha.id, include="maybe") == ["IMG_003.jpg"]
    assert one(client="all", include="rejected") == ["IMG_006.jpg"]
    assert one(include="favorites") == ["IMG_004.jpg"]
    assert one(include="noted") == ["IMG_001.jpg", "IMG_002.jpg"]
    assert one(client=world.asha.id, include="all") == [f"IMG_00{n}.jpg" for n in range(1, 5)]
    assert _get(world, format="filenames", client="nobody", expect=404)
    assert _get(world, format="filenames", client=str(uuid.uuid4()), expect=404)
    assert _get(world, format="pdf", expect=422) and _get(world, include="everything", expect=422)


def test_a_photo_hidden_after_it_was_chosen_is_left_out_of_the_lists_but_kept_in_the_csv(world):
    _fill(world)
    world.client.patch(f"/api/assets/{world.ids[0]}", json={"hidden": True})
    assert _get(world, format="lightroom").content.decode() == "IMG_002, IMG_005\r\n"
    check = _get(world, "export/check", format="lightroom").json()
    assert check["photos"] == 2 and check["unavailable"] == 1
    rows = list(csv.DictReader(io.StringIO(_get(world, format="csv").content.decode("utf-8-sig"), newline="")))
    gone = next(x for x in rows if x["asset_id"] == world.ids[0])
    assert gone["still_available"] == "no"  # still on record, so nothing is silently dropped


def test_the_check_names_file_names_that_need_care_before_the_list_is_downloaded(world, db):
    _fill(world)
    db.execute(
        text("UPDATE media_asset SET original_filename = 'Bride and groom.jpg' WHERE id = :i"),
        {"i": world.ids[0]},
    )
    db.execute(
        text("UPDATE media_asset SET original_filename = 'Dad, Mum.jpg' WHERE id = :i"),
        {"i": world.ids[4]},
    )
    db.commit()
    c = _get(world, "export/check", format="lightroom").json()
    assert c["photos"] == 3 and c["unavailable"] == 0 and c["extension_included"] is False
    assert c["with_spaces"] == ["Bride and groom", "Dad, Mum"] and c["with_commas"] == ["Dad, Mum"]
    assert c["duplicates"] == [] and c["long_list"] is False
    assert _get(world, "export/check", format="filenames").json()["extension_included"] is True
    assert _get(world, "export/check", format="lightroom", ext="true").json()["extension_included"] is True


def test_an_export_stores_nothing_and_is_recorded_without_names(world, db):
    _fill(world)
    before = (
        db.execute(text("SELECT count(*) FROM storage_object")).scalar(),
        db.execute(text("SELECT count(*) FROM export_job")).scalar()
        if db.execute(text("SELECT to_regclass('export_job')")).scalar()
        else 0,
    )
    for fmt in ("csv", "filenames", "lightroom"):
        _get(world, format=fmt)
    db.expire_all()
    after = (
        db.execute(text("SELECT count(*) FROM storage_object")).scalar(),
        db.execute(text("SELECT count(*) FROM export_job")).scalar()
        if db.execute(text("SELECT to_regclass('export_job')")).scalar()
        else 0,
    )
    assert before == after  # nothing was written anywhere
    metas = db.execute(
        text("SELECT meta FROM audit_event WHERE action = 'proofing.export' ORDER BY id")
    ).scalars().all()
    assert [m["format"] for m in metas] == ["csv", "filenames", "lightroom"]
    blob = str(metas)
    assert "IMG_" not in blob and "Asha" not in blob and "HYPERLINK" not in blob
    # the pre-download check is a read: it is not recorded as an export
    _get(world, "export/check")
    assert db.execute(text("SELECT count(*) FROM audit_event WHERE action = 'proofing.export'")).scalar() == 3


def test_exports_belong_to_the_studio_only(world, make_client):
    _fill(world)
    anon = make_client()
    assert anon.get(f"/api/proofings/{world.pid}/export").status_code == 401
    assert anon.get(f"/api/proofings/{world.pid}/export/check").status_code == 401
    stranger = make_client()
    register(stranger)
    assert stranger.get(f"/api/proofings/{world.pid}/export").status_code == 404
    assert stranger.get(f"/api/proofings/{world.pid}/export/check").status_code == 404
    # a client's own session cannot reach the studio's export either
    assert world.asha.guest.get(f"/api/proofings/{world.pid}/export").status_code == 401


def test_an_empty_selection_exports_a_header_and_empty_lists(world):
    csv_body = _get(world, format="csv").content.decode("utf-8-sig")
    assert csv_body.strip() == ",".join(px.CSV_COLUMNS)
    assert _get(world, format="lightroom").content == b""
    assert _get(world, format="filenames").content == b""
    assert _get(world, "export/check").json()["photos"] == 0
