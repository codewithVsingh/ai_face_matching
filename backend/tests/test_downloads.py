"""Watermarked previews, metadata-free originals, and ZIP downloads for guests and photographers."""

from __future__ import annotations

import io
import zipfile
from datetime import UTC, datetime, timedelta

import numpy as np
import pytest
from PIL import Image
from sqlalchemy import text

from app import exports, tombstones
from app.config import get_settings
from app.main import app
from app.storage import get_storage
from tests.conftest import jpeg_bytes, new_event, register, upload
from tests.guest_support import create_grant, enter
from tests.test_tombstones import FlakyStorage


def exif_jpeg(seed: int, size=(320, 240)) -> bytes:
    exif = Image.Exif()
    exif[0x010F] = "SecretCam Inc"
    exif[0x0110] = "Serial-12345"
    gps = exif.get_ifd(0x8825)
    gps[1], gps[2], gps[3], gps[4] = "N", (12.0, 58.0, 30.0), "E", (77.0, 35.0, 10.0)
    return jpeg_bytes(seed, size=size, exif=exif)


def pixels(data: bytes) -> np.ndarray:
    return np.asarray(Image.open(io.BytesIO(data)).convert("RGB"))


def _count(db, table: str, where: str = "true") -> int:
    db.expire_all()
    return db.execute(text(f"SELECT count(*) FROM {table} WHERE {where}")).scalar()


@pytest.fixture
def world(client, owner, make_client, process, db, storage):
    ev = new_event(client, "Gala")

    class W:
        pass

    w = W()
    w.client, w.ev, w.make_client, w.process, w.db, w.storage = (
        client,
        ev,
        make_client,
        process,
        db,
        storage,
    )
    w.src = [exif_jpeg(1), exif_jpeg(2), exif_jpeg(3)]
    w.ids = [
        upload(client, ev["id"], d, name=f"IMG_{i}.jpg").json()["id"] for i, d in enumerate(w.src)
    ]
    process()

    def guest(**kw):
        g = make_client()
        assert enter(g, create_grant(client, ev["id"], **kw)).status_code == 200
        return g

    w.guest = guest
    return w


# ---- watermark --------------------------------------------------------------------------------
def test_guests_see_the_watermark_but_the_photographer_and_originals_do_not(world):
    a = world.ids[0]
    stored_preview = world.client.get(f"/api/assets/{a}/preview").content
    world.client.patch(f"/api/events/{world.ev['id']}", json={"watermark_text": "© Gala Studio"})
    g = world.guest(can_download=True, download_quality="original")

    for kind in ("thumb", "preview"):
        r = g.get(f"/api/guest/assets/{a}/{kind}")
        assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg"
        assert (
            "no-store" in r.headers["cache-control"]
            and r.headers["x-content-type-options"] == "nosniff"
        )
        mine = world.client.get(f"/api/assets/{a}/{kind}").content  # the photographer's own view
        assert r.content != mine
        assert not np.array_equal(pixels(r.content), pixels(mine)), kind  # pixels really changed
        assert pixels(r.content).shape == pixels(mine).shape
    # the photographer's views and the stored files are never stamped
    assert world.client.get(f"/api/assets/{a}/preview").content == stored_preview
    assert world.client.get(f"/api/assets/{a}/original").content == world.src[0]


def test_removing_the_watermark_serves_the_plain_files_again(world):
    a = world.ids[0]
    g = world.guest()
    plain = g.get(f"/api/guest/assets/{a}/preview").content
    world.client.patch(f"/api/events/{world.ev['id']}", json={"watermark_text": "Studio"})
    assert g.get(f"/api/guest/assets/{a}/preview").content != plain
    world.client.patch(f"/api/events/{world.ev['id']}", json={"watermark_text": None})
    assert g.get(f"/api/guest/assets/{a}/preview").content == plain


def test_web_downloads_carry_the_watermark(world):
    world.client.patch(f"/api/events/{world.ev['id']}", json={"watermark_text": "Studio"})
    g = world.guest(can_download=True)  # default quality: web
    r = g.get(f"/api/guest/assets/{world.ids[0]}/download")
    plain = world.client.get(f"/api/assets/{world.ids[0]}/preview").content
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
    assert not np.array_equal(pixels(r.content), pixels(plain))


# ---- original downloads -----------------------------------------------------------------------
def test_an_original_download_has_no_metadata_and_the_same_pixels(world):
    g = world.guest(can_download=True, download_quality="original")
    r = g.get(f"/api/guest/assets/{world.ids[0]}/download")
    assert r.status_code == 200
    assert (
        r.headers["content-disposition"] == f'attachment; filename="photo-{world.ids[0][:8]}.jpg"'
    )
    out = Image.open(io.BytesIO(r.content))
    assert not out.getexif().get_ifd(0x8825) and b"SecretCam" not in r.content
    assert b"Serial-12345" not in r.content
    assert out.size == (320, 240)  # full resolution, not the 1920px preview limit
    # lossless: not re-encoded, so the picture is bit-identical to what was uploaded
    assert np.array_equal(pixels(r.content), pixels(world.src[0]))
    # and the photographer's stored original still has everything
    assert world.client.get(f"/api/assets/{world.ids[0]}/original").content == world.src[0]


def test_originals_are_never_watermarked(world):
    world.client.patch(f"/api/events/{world.ev['id']}", json={"watermark_text": "Studio"})
    g = world.guest(can_download=True, download_quality="original")
    r = g.get(f"/api/guest/assets/{world.ids[0]}/download")
    assert np.array_equal(pixels(r.content), pixels(world.src[0]))


def test_an_original_that_cannot_be_cleaned_is_not_handed_out(world, monkeypatch):
    from app.api import guest as guest_api
    from app.mediastrip import StripError

    def refuse(data):
        raise StripError("cannot be sure")

    monkeypatch.setattr(guest_api, "strip_metadata", refuse)
    g = world.guest(can_download=True, download_quality="original")
    r = g.get(f"/api/guest/assets/{world.ids[0]}/download")
    assert r.status_code == 503 and b"JFIF" not in r.content and b"Exif" not in r.content


def test_download_needs_the_link_to_allow_it(world):
    g = world.guest()  # can_download False
    assert g.get(f"/api/guest/assets/{world.ids[0]}/download").status_code == 403
    assert g.post("/api/guest/exports", json={"scope": "all"}).status_code == 403


def test_the_quality_is_reported_to_the_guest_and_the_photographer(world):
    g = world.guest(can_download=True, download_quality="original")
    assert g.get("/api/guest/session").json()["download_quality"] == "original"
    assert world.guest().get("/api/guest/session").json()["download_quality"] == "web"
    links = world.client.get(f"/api/events/{world.ev['id']}/grants").json()
    assert {g["download_quality"] for g in links} == {"web", "original"}
    r = world.client.post(
        f"/api/events/{world.ev['id']}/grants", json={"kind": "invite", "download_quality": "raw"}
    )
    assert r.status_code == 422


# ---- guest ZIPs -------------------------------------------------------------------------------
def _request(g, **body):
    return g.post("/api/guest/exports", json={"scope": "all", **body})


def _names(storage, db) -> list[str]:
    key = db.execute(text("SELECT storage_key FROM export_job WHERE state='ready'")).scalar()
    with zipfile.ZipFile(io.BytesIO(storage.read_bytes(key))) as z:
        return z.namelist()


def test_a_guest_can_request_wait_and_download_a_zip(world, build_exports):
    g = world.guest(can_download=True)
    r = _request(g)
    assert r.status_code == 202
    e = r.json()
    assert e["state"] == "queued" and e["photo_count"] == 3 and e["download_url"] is None
    assert (
        g.get(e["download_url"] or f"/api/guest/exports/{e['id']}/download").status_code == 409
    )  # not yet

    assert build_exports() == 1
    e = g.get(f"/api/guest/exports/{e['id']}").json()
    assert e["state"] == "ready" and e["file_count"] == 3 and e["byte_size"] > 0
    assert e["download_url"] == f"/api/guest/exports/{e['id']}/download"

    z = g.get(e["download_url"])
    assert z.status_code == 200 and z.headers["content-type"] == "application/zip"
    assert (
        "no-store" in z.headers["cache-control"]
        and "attachment" in z.headers["content-disposition"]
    )
    with zipfile.ZipFile(io.BytesIO(z.content)) as zf:
        # opaque names - nothing from the photographer's file names - and no dates
        assert zf.namelist() == ["photo-0001.jpg", "photo-0002.jpg", "photo-0003.jpg"]
        assert all(i.date_time == (1980, 1, 1, 0, 0, 0) for i in zf.infolist())
        assert not any(b"IMG_" in n.encode() for n in zf.namelist())


def test_zipped_originals_have_their_metadata_removed(world, build_exports):
    g = world.guest(can_download=True, download_quality="original")
    e = _request(g).json()
    assert e["quality"] == "original"
    build_exports()
    z = g.get(f"/api/guest/exports/{e['id']}/download")
    with zipfile.ZipFile(io.BytesIO(z.content)) as zf:
        for i, name in enumerate(zf.namelist()):
            data = zf.read(name)
            assert b"SecretCam" not in data and b"Serial-12345" not in data
            assert not Image.open(io.BytesIO(data)).getexif().get_ifd(0x8825)
            assert np.array_equal(pixels(data), pixels(world.src[i]))  # full-size, lossless


def test_zipped_web_photos_carry_the_watermark(world, build_exports):
    world.client.patch(f"/api/events/{world.ev['id']}", json={"watermark_text": "Studio"})
    g = world.guest(can_download=True)
    e = _request(g).json()
    build_exports()
    with zipfile.ZipFile(io.BytesIO(g.get(f"/api/guest/exports/{e['id']}/download").content)) as zf:
        first = zf.read("photo-0001.jpg")
    plain = world.client.get(f"/api/assets/{world.ids[0]}/preview").content
    assert not np.array_equal(pixels(first), pixels(plain))


def test_photos_hidden_after_the_request_are_left_out(world, build_exports, db, storage):
    g = world.guest(can_download=True)
    e = _request(g).json()
    world.client.patch(f"/api/assets/{world.ids[1]}", json={"hidden": True})
    build_exports()
    done = g.get(f"/api/guest/exports/{e['id']}").json()
    assert done["state"] == "ready" and done["file_count"] == 2
    assert len(_names(storage, db)) == 2


def test_photos_outside_an_album_link_are_never_included(world, build_exports, db, storage):
    al = world.client.post(f"/api/events/{world.ev['id']}/albums", json={"title": "Family"}).json()
    world.client.patch(f"/api/assets/{world.ids[0]}", json={"album_id": al["id"]})
    g = world.guest(can_download=True, album_id=al["id"])
    e = _request(g).json()
    assert e["photo_count"] == 1
    build_exports()
    assert len(_names(storage, db)) == 1
    # asking for another album through the same link finds nothing
    other = world.client.post(
        f"/api/events/{world.ev['id']}/albums", json={"title": "Other"}
    ).json()
    assert _request(g, album_id=other["id"]).status_code == 422


def test_scope_matches_and_favorites_only_contain_those_photos(world, build_exports, db, storage):
    g = world.guest(can_download=True)
    assert g.put(f"/api/guest/favorites/{world.ids[2]}").status_code == 204
    e = _request(g, scope="favorites").json()
    assert e["photo_count"] == 1
    build_exports()
    assert _names(storage, db) == ["photo-0001.jpg"]
    assert _request(g, scope="matches").status_code == 422  # no search done: nothing to download
    assert _request(g, scope="nonsense").status_code == 422
    assert (
        g.post(
            "/api/guest/exports", json={"scope": "favorites", "album_id": world.ev["id"]}
        ).status_code
        == 422
    )


def test_guests_cannot_see_or_fetch_each_others_zips(world, build_exports):
    g1, g2 = world.guest(can_download=True), world.guest(can_download=True)
    e = _request(g1).json()
    build_exports()
    for method, url in (
        ("get", f"/api/guest/exports/{e['id']}"),
        ("get", f"/api/guest/exports/{e['id']}/download"),
        ("delete", f"/api/guest/exports/{e['id']}"),
    ):
        assert getattr(g2, method)(url).status_code == 404, (method, url)
    assert g2.get("/api/guest/exports").json() == []
    assert g1.get(f"/api/guest/exports/{e['id']}/download").status_code == 200  # still fine


def test_a_guest_of_another_event_cannot_fetch_a_zip(world, make_client, build_exports):
    g1 = world.guest(can_download=True)
    e = _request(g1).json()
    build_exports()
    ev2 = new_event(world.client, "Other")
    g3 = make_client()
    enter(g3, create_grant(world.client, ev2["id"], can_download=True))
    assert g3.get(f"/api/guest/exports/{e['id']}/download").status_code == 404


def test_the_photographers_session_is_not_a_guest_session(world, build_exports):
    g = world.guest(can_download=True)
    e = _request(g).json()
    build_exports()
    assert world.client.get(f"/api/guest/exports/{e['id']}/download").status_code == 401


def test_the_number_of_active_zips_per_guest_is_limited(world):
    g = world.guest(can_download=True)
    for _ in range(get_settings().export_max_active_per_session):
        assert _request(g).status_code == 202
    r = _request(g)
    assert r.status_code == 429 and r.json()["detail"]["code"] == "too_many_downloads"
    # removing one makes room
    first = g.get("/api/guest/exports").json()[0]
    assert g.delete(f"/api/guest/exports/{first['id']}").status_code == 204
    assert _request(g).status_code == 202


def test_size_limits_are_enforced_before_anything_is_built(world, monkeypatch):
    g = world.guest(can_download=True)
    monkeypatch.setattr(get_settings(), "export_max_files", 2)
    r = _request(g)
    assert r.status_code == 422 and r.json()["detail"]["code"] == "too_many_photos"
    monkeypatch.setattr(get_settings(), "export_max_files", 100)
    monkeypatch.setattr(get_settings(), "export_max_bytes", 1000)
    assert _request(g).json()["detail"]["code"] == "too_large"
    assert _count(world.db, "export_job") == 0


def test_a_zip_that_grows_past_the_limit_while_building_fails_cleanly(
    world, build_exports, monkeypatch
):
    g = world.guest(can_download=True)
    e = _request(g).json()
    monkeypatch.setattr(get_settings(), "export_max_bytes", 1000)
    build_exports()
    done = g.get(f"/api/guest/exports/{e['id']}").json()
    assert done["state"] == "failed" and done["error"] and done["download_url"] is None
    assert _count(world.db, "export_job", "storage_key IS NOT NULL") == 0


def test_requests_are_audited_without_personal_detail(world, build_exports):
    g = world.guest(can_download=True)
    e = _request(g).json()
    build_exports()
    g.get(f"/api/guest/exports/{e['id']}/download")
    rows = world.db.execute(
        text("SELECT action, meta FROM audit_event WHERE action LIKE 'guest.export%' ORDER BY id")
    ).all()
    assert [r[0] for r in rows] == ["guest.export.request", "guest.export.download"]
    # counts, labels and the ids the funnel needs: no name, address, network address or file name
    meta = rows[0][1]
    assert {k: meta[k] for k in ("scope", "quality", "photos")} == {"scope": "all", "quality": "web", "photos": 3}
    assert set(meta) == {"scope", "quality", "photos", "session", "grant"}


# ---- ending a ZIP -----------------------------------------------------------------------------
def _ready(world, g, build_exports):
    e = _request(g).json()
    build_exports()
    key = world.db.execute(text("SELECT storage_key FROM export_job WHERE state='ready'")).scalar()
    assert key and world.storage.exists(key)
    return e, key


def test_leaving_removes_the_guests_zips(world, build_exports):
    g = world.guest(can_download=True)
    e, key = _ready(world, g, build_exports)
    assert g.post("/api/guest/exit").status_code == 204
    assert not world.storage.exists(key)
    assert _count(world.db, "export_job", "state = 'expired'") == 1
    assert g.get(f"/api/guest/exports/{e['id']}/download").status_code == 401


def test_entering_through_another_link_removes_the_previous_zips(world, build_exports):
    g = world.guest(can_download=True)
    _, key = _ready(world, g, build_exports)
    assert enter(g, create_grant(world.client, world.ev["id"])).status_code == 200
    assert not world.storage.exists(key)


def test_revoking_the_link_removes_the_zips_at_once(world, build_exports):
    grant = create_grant(world.client, world.ev["id"], can_download=True)
    g = world.make_client()
    enter(g, grant)
    _, key = _ready(world, g, build_exports)
    assert world.client.post(f"/api/grants/{grant['id']}/revoke", json={"confirm_text": "REVOKE"}).status_code == 204
    assert not world.storage.exists(key)
    assert g.get("/api/guest/exports").status_code == 401


def test_a_zip_expires_after_its_time(world, build_exports, session_factory):
    g = world.guest(can_download=True)
    e, key = _ready(world, g, build_exports)
    world.db.execute(text("UPDATE export_job SET expires_at = now() - interval '1 minute'"))
    world.db.commit()
    # even before the sweep runs, it can no longer be fetched
    assert g.get(f"/api/guest/exports/{e['id']}/download").status_code == 404
    assert g.get(f"/api/guest/exports/{e['id']}").json()["state"] == "expired"
    with session_factory() as s:
        assert exports.sweep(s, world.storage)["exports_expired"] == 1
    assert not world.storage.exists(key)


def test_the_sweep_ends_zips_of_sessions_that_ran_out(world, build_exports, session_factory):
    g = world.guest(can_download=True)
    _, key = _ready(world, g, build_exports)
    world.db.execute(text("UPDATE guest_session SET expires_at = now() - interval '1 second'"))
    world.db.commit()
    with session_factory() as s:
        assert exports.sweep(s, world.storage)["exports_expired"] == 1
    assert not world.storage.exists(key)


def test_deleting_old_session_rows_cannot_orphan_a_zip(
    world, build_exports, session_factory, tmp_path
):
    from app.retention import purge_guest_data

    g = world.guest(can_download=True)
    _, key = _ready(world, g, build_exports)
    world.db.execute(text("UPDATE guest_session SET expires_at = now() - interval '30 days'"))
    world.db.commit()
    with session_factory() as s:
        assert purge_guest_data(s)["downloads_removed"] == 1
    assert _count(world.db, "guest_session") == 0 and _count(world.db, "export_job") == 0
    with session_factory() as s:  # the file's removal was queued before the rows went
        tombstones.sweep(s, world.storage)
    assert not world.storage.exists(key)


def test_a_zip_finished_after_its_session_ended_is_discarded(world, session_factory, storage):
    g = world.guest(can_download=True)
    _request(g)
    g.post("/api/guest/exit")  # ends the session while the ZIP is still waiting
    assert exports.run_one(session_factory, storage) is False  # nothing left to build
    assert _count(world.db, "export_job", "state = 'expired'") == 1


def test_access_lost_before_the_build_stops_the_build(world, session_factory, storage):
    grant = create_grant(world.client, world.ev["id"], can_download=True)
    g = world.make_client()
    enter(g, grant)
    _request(g)
    # revoke behind the API's back (as if it happened a moment before the worker looked)
    world.db.execute(text("UPDATE access_grant SET revoked_at = now()"))
    world.db.commit()
    assert exports.run_one(session_factory, storage) is True
    assert _count(world.db, "export_job", "state = 'expired'") == 1
    assert _count(world.db, "export_job", "storage_key IS NOT NULL") == 0


def test_a_downgraded_link_never_hands_out_originals(world, build_exports, db):
    world.client.patch(f"/api/events/{world.ev['id']}", json={"watermark_text": "Studio"})
    g = world.guest(can_download=True, download_quality="original")
    e = _request(g).json()
    assert e["quality"] == "original"
    db.execute(text("UPDATE access_grant SET download_quality = 'web'"))
    db.commit()
    build_exports()
    z = g.get(f"/api/guest/exports/{e['id']}/download")
    with zipfile.ZipFile(io.BytesIO(z.content)) as zf:
        for i, name in enumerate(zf.namelist()):
            # the web copy, stamped: the original's pixels must not come out any more
            assert not np.array_equal(pixels(zf.read(name)), pixels(world.src[i]))
            assert pixels(zf.read(name)).shape[:2] == (240, 320)


def test_a_crashed_build_is_retried_then_given_up_on(world, build_exports, monkeypatch):
    g = world.guest(can_download=True)
    e = _request(g).json()

    def boom(*a, **k):
        raise RuntimeError("disk on fire")

    monkeypatch.setattr(exports.zipfile, "ZipFile", boom)
    assert build_exports() == 3  # three attempts, then it stays failed
    done = g.get(f"/api/guest/exports/{e['id']}").json()
    assert done["state"] == "failed" and "disk on fire" not in str(done)


def test_an_abandoned_build_is_picked_up_again_after_its_lease_runs_out(
    world, session_factory, storage
):
    g = world.guest(can_download=True)
    e = _request(g).json()
    world.db.execute(
        text(
            "UPDATE export_job SET state='running', attempts=1, lease_expires_at = now() + interval '5 minutes'"
        )
    )
    world.db.commit()
    assert exports.run_one(session_factory, storage) is False  # someone is on it
    world.db.execute(text("UPDATE export_job SET lease_expires_at = now() - interval '1 second'"))
    world.db.commit()
    assert exports.run_one(session_factory, storage) is True
    assert g.get(f"/api/guest/exports/{e['id']}").json()["state"] == "ready"


def test_a_storage_outage_while_expiring_is_retried(
    world, build_exports, tmp_path, session_factory
):
    g = world.guest(can_download=True)
    _, key = _ready(world, g, build_exports)
    flaky = FlakyStorage(tmp_path / "flaky")  # the same ZIP, now in a store that is having trouble
    flaky.put_bytes(key, world.storage.read_bytes(key))
    app.dependency_overrides[get_storage] = lambda: flaky
    flaky.down = True
    assert g.post("/api/guest/exit").status_code == 204  # leaving still works
    assert flaky.exists(key)  # the file could not be deleted right now ...
    flaky.down = False
    world.db.execute(
        text("UPDATE deletion_tombstone SET next_attempt_at = now() - interval '1 second'")
    )
    world.db.commit()
    with session_factory() as s:
        tombstones.sweep(s, flaky)
    assert not flaky.exists(key)  # ... but it was not forgotten


# ---- photographer ZIPs ------------------------------------------------------------------------
def test_the_photographer_gets_their_files_byte_for_byte_with_their_own_names(world, build_exports):
    url = f"/api/events/{world.ev['id']}/exports"
    r = world.client.post(url, json={"quality": "original"})
    assert r.status_code == 202 and r.json()["download_url"] is None
    build_exports()
    e = world.client.get(f"{url}/{r.json()['id']}").json()
    assert e["state"] == "ready" and e["file_count"] == 3
    z = world.client.get(e["download_url"])
    assert z.status_code == 200
    with zipfile.ZipFile(io.BytesIO(z.content)) as zf:
        assert zf.namelist() == ["IMG_0.jpg", "IMG_1.jpg", "IMG_2.jpg"]
        assert [zf.read(n) for n in zf.namelist()] == world.src  # not stripped, not stamped


def test_photographer_zip_names_are_made_safe_and_unique(client, owner, process, build_exports):
    ev = new_event(client)
    for i, name in enumerate(
        ["../../evil.jpg", "a/b\\c.jpg", "same.jpg", "same.jpg", "...", "x:y*z?.jpg"]
    ):
        upload(client, ev["id"], jpeg_bytes(100 + i), name=name)
    process()
    r = client.post(f"/api/events/{ev['id']}/exports", json={"quality": "original"}).json()
    build_exports()
    z = client.get(f"/api/events/{ev['id']}/exports/{r['id']}/download")
    with zipfile.ZipFile(io.BytesIO(z.content)) as zf:
        names = zf.namelist()
    assert len({n.lower() for n in names}) == 6
    assert all("/" not in n and "\\" not in n and not n.startswith(".") for n in names), names
    assert "same.jpg" in names and "same (2).jpg" in names


def test_photographer_web_zip_has_everything_including_hidden_photos(world, build_exports):
    world.client.patch(f"/api/assets/{world.ids[0]}", json={"hidden": True})
    world.client.patch(f"/api/events/{world.ev['id']}", json={"watermark_text": "Studio"})
    r = world.client.post(f"/api/events/{world.ev['id']}/exports", json={"quality": "web"}).json()
    build_exports()
    z = world.client.get(f"/api/events/{world.ev['id']}/exports/{r['id']}/download")
    with zipfile.ZipFile(io.BytesIO(z.content)) as zf:
        assert zf.namelist() == ["IMG_0.jpg", "IMG_1.jpg", "IMG_2.jpg"]
        plain = world.client.get(f"/api/assets/{world.ids[0]}/preview").content
        assert zf.read("IMG_0.jpg") == plain  # the owner's own copy is not stamped


def test_a_photographer_zip_can_be_limited_to_one_album(world, build_exports):
    al = world.client.post(f"/api/events/{world.ev['id']}/albums", json={"title": "A"}).json()
    world.client.patch(f"/api/assets/{world.ids[1]}", json={"album_id": al["id"]})
    r = world.client.post(
        f"/api/events/{world.ev['id']}/exports", json={"album_id": al["id"]}
    ).json()
    assert r["photo_count"] == 1
    other = world.client.post(
        f"/api/events/{world.ev['id']}/exports", json={"album_id": world.ev["id"]}
    )
    assert other.status_code == 404


def test_other_organizations_cannot_touch_photographer_zips(world, make_client, build_exports):
    r = world.client.post(f"/api/events/{world.ev['id']}/exports", json={}).json()
    build_exports()
    stranger = make_client()
    register(stranger)
    base = f"/api/events/{world.ev['id']}/exports"
    assert stranger.post(base, json={}).status_code == 404
    assert stranger.get(base).status_code == 404
    for method in ("get", "delete"):
        assert getattr(stranger, method)(f"{base}/{r['id']}").status_code == 404
    assert stranger.get(f"{base}/{r['id']}/download").status_code == 404
    assert make_client().get(f"{base}/{r['id']}/download").status_code == 401


def test_a_photographer_zip_is_only_reachable_through_its_own_event(world, build_exports):
    r = world.client.post(f"/api/events/{world.ev['id']}/exports", json={}).json()
    build_exports()
    other = new_event(world.client, "Other event")  # same owner, different event
    base = f"/api/events/{other['id']}/exports"
    assert world.client.get(f"{base}/{r['id']}").status_code == 404
    assert world.client.get(f"{base}/{r['id']}/download").status_code == 404
    assert world.client.delete(f"{base}/{r['id']}").status_code == 404
    assert world.client.get(base).json() == []
    # and the delete above did not touch it
    assert (
        world.client.get(f"/api/events/{world.ev['id']}/exports/{r['id']}").json()["state"]
        == "ready"
    )


def test_a_guest_zip_is_not_reachable_through_the_photographer_api(world, build_exports):
    g = world.guest(can_download=True)
    e = _request(g).json()
    build_exports()
    base = f"/api/events/{world.ev['id']}/exports"
    assert world.client.get(f"{base}/{e['id']}").status_code == 404
    assert world.client.get(f"{base}/{e['id']}/download").status_code == 404
    assert world.client.get(base).json() == []  # the list holds their own downloads only


def test_archiving_removes_every_zip(world, build_exports):
    r = world.client.post(f"/api/events/{world.ev['id']}/exports", json={}).json()
    g = world.guest(can_download=True)
    _request(g)
    build_exports()
    keys = world.db.execute(text("SELECT storage_key FROM export_job")).scalars().all()
    assert len(keys) == 2 and all(world.storage.exists(k) for k in keys)
    world.client.patch(f"/api/events/{world.ev['id']}", json={"state": "archived"})
    assert not any(world.storage.exists(k) for k in keys)
    assert (
        world.client.get(f"/api/events/{world.ev['id']}/exports/{r['id']}").json()["state"]
        == "expired"
    )
    # and a new one cannot be started on an archived event
    assert world.client.post(f"/api/events/{world.ev['id']}/exports", json={}).status_code == 409


def test_expiry_time_is_set_when_the_zip_is_ready(world, build_exports):
    g = world.guest(can_download=True)
    e = _request(g).json()
    world.db.execute(text("UPDATE export_job SET expires_at = now() + interval '5 minutes'"))
    world.db.commit()
    build_exports()
    done = g.get(f"/api/guest/exports/{e['id']}").json()
    left = datetime.fromisoformat(done["expires_at"]) - datetime.now(UTC)
    assert (
        timedelta(hours=get_settings().export_ttl_hours - 1)
        < left
        <= timedelta(hours=get_settings().export_ttl_hours)
    )
