"""Phase 25: gallery access controls - view PIN, download PIN, gallery expiry, view-only."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import text

from tests.conftest import jpeg_bytes, new_event, upload
from tests.guest_support import create_grant


def _iso(delta: timedelta) -> str:
    return (datetime.now(UTC) + delta).isoformat()


@pytest.fixture
def world(client, owner, make_client, process, db):
    ev = new_event(client, "Gala")
    asset = upload(client, ev["id"], jpeg_bytes(1), name="IMG_1.jpg").json()["id"]
    process()

    class W:
        pass

    w = W()
    w.client, w.ev, w.asset, w.make_client, w.db = client, ev, asset, make_client, db

    def access(**body):
        return client.put(f"/api/events/{ev['id']}/access", json=body)

    def enter(grant, **extra):
        g = make_client()
        body = {"token": grant["token"], **extra}
        return g, g.post("/api/guest/enter", json=body)

    w.access, w.enter = access, enter
    w.grant = lambda **kw: create_grant(client, ev["id"], **kw)
    return w


# ---- the studio's settings --------------------------------------------------------------------
def test_defaults_are_no_pin_no_expiry_downloads_as_the_link_says(world):
    r = world.client.get(f"/api/events/{world.ev['id']}/access")
    assert r.status_code == 200
    assert r.json() == {
        "view_pin": None,
        "download_pin": None,
        "gallery_expires_at": None,
        "view_only": False,
    }


def test_the_studio_reads_its_pins_back_but_the_database_holds_them_encrypted(world):
    r = world.access(view_pin="4821", download_pin="7390")
    assert r.status_code == 200, r.text
    assert (r.json()["view_pin"], r.json()["download_pin"]) == ("4821", "7390")
    raw = world.db.execute(
        text("SELECT view_pin_enc, download_pin_enc FROM event WHERE id = :i"), {"i": world.ev["id"]}
    ).one()
    assert "4821" not in raw[0] and "7390" not in raw[1]
    listed = [e for e in world.client.get("/api/events").json() if e["id"] == world.ev["id"]][0]
    assert listed["view_pin"] == "4821" and listed["has_download_pin"] is True


@pytest.mark.parametrize("bad", ["12", "123456789", "12a4", "abcd", " "])
def test_a_pin_is_four_to_eight_digits(world, bad):
    if bad.strip() == "":
        # blank clears it, it is not an error
        assert world.access(view_pin=bad).status_code == 200
        return
    assert world.access(view_pin=bad).status_code == 422


def test_a_blank_pin_removes_it_and_the_expiry_must_be_in_the_future(world):
    world.access(view_pin="1234")
    assert world.access(view_pin=None).json()["view_pin"] is None
    assert world.access(gallery_expires_at=_iso(timedelta(days=-1))).status_code == 422
    assert world.access(gallery_expires_at="2099-01-01T00:00:00").status_code == 422  # no zone
    ok = world.access(gallery_expires_at=_iso(timedelta(days=30)))
    assert ok.status_code == 200 and ok.json()["gallery_expires_at"]
    assert world.access(gallery_expires_at=None).json()["gallery_expires_at"] is None


def test_the_audit_trail_says_what_changed_but_never_a_pin(world):
    world.access(view_pin="5566")
    rows = world.db.execute(
        text("SELECT meta::text FROM audit_event WHERE action = 'event.access_settings'")
    ).all()
    assert rows and all("5566" not in r[0] for r in rows)
    assert "view_pin" in rows[-1][0]


def test_outsiders_cannot_read_or_change_access_settings(world, make_client):
    other = make_client()
    assert other.get(f"/api/events/{world.ev['id']}/access").status_code in (401, 403, 404)
    assert other.put(f"/api/events/{world.ev['id']}/access", json={"view_pin": "1111"}).status_code in (
        401,
        403,
        404,
    )


# ---- PIN to open the gallery ------------------------------------------------------------------
def test_a_view_pin_is_asked_for_at_the_door(world):
    world.access(view_pin="4821")
    grant = world.grant()
    _, r = world.enter(grant)
    assert r.status_code == 401 and r.json()["detail"]["code"] == "pin_required"
    _, r = world.enter(grant, pin="0000")
    assert r.status_code == 401 and r.json()["detail"]["code"] == "wrong_view_pin"
    g, r = world.enter(grant, pin="4821")
    assert r.status_code == 200
    assert g.get("/api/guest/assets").status_code == 200


def test_wrong_pins_lock_the_prompt_for_that_visitor(world):
    world.access(view_pin="4821")
    grant = world.grant()
    codes = []
    for n in range(7):
        _, r = world.enter(grant, pin=f"{n:04d}"[::-1] if n != 3 else "9999")
        codes.append(r.status_code)
    assert codes[:5] == [401] * 5
    assert 429 in codes[5:]
    # even the right PIN waits while locked
    _, r = world.enter(grant, pin="4821")
    assert r.status_code == 429


def test_the_pin_comes_on_top_of_a_password_link(world):
    world.access(view_pin="4821")
    grant = world.client.post(
        f"/api/events/{world.ev['id']}/grants",
        json={"kind": "password", "password": "correct horse battery"},
    ).json()
    g = world.make_client()
    r = g.post(
        "/api/guest/enter", json={"token": grant["token"], "password": "correct horse battery"}
    )
    assert r.status_code == 401 and r.json()["detail"]["code"] == "pin_required"
    r = g.post(
        "/api/guest/enter",
        json={"token": grant["token"], "password": "correct horse battery", "pin": "4821"},
    )
    assert r.status_code == 200


def test_the_studios_own_preview_needs_no_pin(world):
    world.access(view_pin="4821")
    r = world.client.post(f"/api/events/{world.ev['id']}/guest-preview", json={})
    assert r.status_code in (200, 201), r.text


# ---- download PIN -----------------------------------------------------------------------------
def test_downloads_wait_for_the_download_pin_once_per_session(world):
    world.access(download_pin="7390")
    g, r = world.enter(world.grant(can_download=True))
    assert r.status_code == 200
    s = g.get("/api/guest/session").json()
    assert s["can_download"] is True and s["download_pin_required"] is True
    asset = world.asset
    assert g.get(f"/api/guest/assets/{asset}/download").status_code == 403
    assert g.post("/api/guest/exports", json={"scope": "all"}).status_code == 403
    bad = g.post("/api/guest/download-pin", json={"pin": "0000"})
    assert bad.status_code == 401 and bad.json()["detail"]["code"] == "wrong_download_pin"
    ok = g.post("/api/guest/download-pin", json={"pin": "7390"})
    assert ok.status_code == 200 and ok.json()["download_pin_required"] is False
    assert g.get(f"/api/guest/assets/{asset}/download").status_code == 200
    # looking at the photo never needed the PIN
    assert g.get(f"/api/guest/assets/{asset}/preview").status_code == 200


def test_a_new_session_must_type_the_download_pin_again(world):
    world.access(download_pin="7390")
    grant = world.grant(can_download=True)
    g1, _ = world.enter(grant)
    g1.post("/api/guest/download-pin", json={"pin": "7390"})
    g2, _ = world.enter(grant)
    assert g2.get("/api/guest/session").json()["download_pin_required"] is True


def test_changing_the_download_pin_closes_downloads_again_for_nobody_already_in(world):
    # an unlocked session stays unlocked until it ends: documented, not a hidden surprise
    world.access(download_pin="7390")
    g, _ = world.enter(world.grant(can_download=True))
    g.post("/api/guest/download-pin", json={"pin": "7390"})
    world.access(download_pin="1357")
    assert g.get(f"/api/guest/assets/{world.asset}/download").status_code == 200


def test_the_download_pin_does_nothing_on_a_link_that_cannot_download(world):
    world.access(download_pin="7390")
    g, _ = world.enter(world.grant(can_download=False))
    s = g.get("/api/guest/session").json()
    assert s["can_download"] is False and s["download_pin_required"] is False
    assert g.post("/api/guest/download-pin", json={"pin": "7390"}).status_code == 409


# ---- view only --------------------------------------------------------------------------------
def test_view_only_switches_downloads_off_for_every_link(world):
    g, _ = world.enter(world.grant(can_download=True))
    assert g.get(f"/api/guest/assets/{world.asset}/download").status_code == 200
    world.access(view_only=True)
    s = g.get("/api/guest/session").json()
    assert s["can_download"] is False and s["view_only"] is True
    assert g.get(f"/api/guest/assets/{world.asset}/download").status_code == 403
    assert g.post("/api/guest/exports", json={"scope": "all"}).status_code == 403
    items = g.get("/api/guest/assets").json()["items"]
    assert items and all(i["download_url"] is None for i in items)
    # looking is unchanged
    assert g.get(f"/api/guest/assets/{world.asset}/preview").status_code == 200
    world.access(view_only=False)
    assert g.get(f"/api/guest/assets/{world.asset}/download").status_code == 200


# ---- expiry -----------------------------------------------------------------------------------
def test_an_expired_gallery_is_closed_to_guests_but_open_to_the_studio(world):
    g, _ = world.enter(world.grant())
    world.access(gallery_expires_at=_iso(timedelta(days=7)))
    assert g.get("/api/guest/assets").status_code == 200
    # the date arrives
    world.db.execute(
        text("UPDATE event SET gallery_expires_at = now() - interval '1 minute' WHERE id = :i"),
        {"i": world.ev["id"]},
    )
    world.db.commit()
    r = g.get("/api/guest/assets")
    assert r.status_code == 410 and r.json()["detail"]["code"] == "gallery_expired"
    _, r = world.enter(world.grant())
    assert r.status_code == 410
    # the studio still sees every photo, and opens the gallery again with a later date
    assert world.client.get(f"/api/events/{world.ev['id']}/assets").status_code == 200
    world.db.execute(text("UPDATE event SET gallery_expires_at = NULL WHERE id = :i"), {"i": world.ev["id"]})
    world.db.commit()
    assert g.get("/api/guest/assets").status_code == 200
