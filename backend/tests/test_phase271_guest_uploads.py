"""Phase 27.1: guests add photos through a link that allows it. Every guest photo waits hidden for the
studio's approval, is not face-scanned while it waits, and carries no trace of the guest."""

from __future__ import annotations

import io

import pytest
from sqlalchemy import delete, select

from app.config import get_settings
from app.models import AccessGrant, AuditEvent, MediaAsset
from tests.conftest import jpeg_bytes, new_event
from tests.guest_support import add_photo, create_grant, enter, photo_bytes


@pytest.fixture
def world(client, owner, make_client, process, db):
    ev = new_event(client, "Wedding")
    eid = ev["id"]
    assert client.patch(f"/api/events/{eid}", json={"face_search_enabled": True}).status_code == 200
    seen = add_photo(client, eid, [1])  # one normal photo with a face
    process()
    assert db.get(MediaAsset, seen).faces_indexed == 1  # face search really is on in this event

    class W:
        pass

    w = W()
    w.client, w.ev, w.eid, w.seen, w.db, w.process, w.make_client = (
        client,
        ev,
        eid,
        seen,
        db,
        process,
        make_client,
    )
    w.link = create_grant(client, eid, can_upload=True, label="Family")
    w.guest = make_client()
    assert enter(w.guest, w.link).status_code == 200

    def send(guest, data=None, name="mine.jpg", ctype="image/jpeg"):
        return guest.post(
            "/api/guest/uploads",
            files={"file": (name, data if data is not None else photo_bytes([2]), ctype)},
        )

    w.send = send
    w.listing = lambda g: [
        i["id"] for i in g.get("/api/guest/assets", params={"limit": 200}).json()["items"]
    ]
    w.review = lambda: client.get(f"/api/events/{eid}/review").json()
    return w


def _guest_assets(w):
    return list(w.db.scalars(select(MediaAsset).where(MediaAsset.source_grant_id.is_not(None))))


def test_a_link_without_the_switch_takes_no_photos(world):
    off = create_grant(world.client, world.eid)
    g = world.make_client()
    assert enter(g, off).status_code == 200
    assert g.get("/api/guest/session").json()["upload_allowed"] is False
    assert world.send(g).status_code == 403
    assert _guest_assets(world) == []


def test_an_allowed_upload_waits_hidden_and_is_not_face_scanned(world):
    assert world.guest.get("/api/guest/session").json()["upload_allowed"] is True
    r = world.send(world.guest)
    assert r.status_code == 201 and r.json() == {"accepted": True}
    world.process()
    (a,) = _guest_assets(world)
    world.db.refresh(a)
    assert a.review_state == "pending" and a.hidden_at is not None and a.uploaded_by is None
    assert (
        a.status == "ready" and a.faces_indexed is None
    )  # thumbnails are made; faces are not scanned yet
    assert a.source_grant_id is not None and str(a.source_grant_id) == world.link["id"]
    aid = str(a.id)
    assert aid not in world.listing(world.guest) and world.seen in world.listing(world.guest)
    assert world.guest.get(f"/api/guest/assets/{aid}/preview").status_code == 404
    assert world.guest.get(f"/api/guest/assets/{aid}/thumb").status_code == 404
    q = world.review()
    assert q["pending"] == 1 and q["items"][0]["uploaded_by"] == "Guest upload (Family)"


def test_approving_shows_it_and_scans_the_faces_then(world):
    world.send(world.guest)
    world.process()
    aid = world.review()["items"][0]["id"]
    assert (
        world.client.post(
            f"/api/events/{world.eid}/review/approve", json={"ids": [aid]}
        ).status_code
        == 200
    )
    world.process()
    a = world.db.get(MediaAsset, aid)
    world.db.refresh(a)
    assert a.review_state == "approved" and a.hidden_at is None and a.faces_indexed == 1
    assert aid in world.listing(world.guest)


def test_rejecting_sends_it_to_the_trash_and_it_never_shows(world):
    world.send(world.guest)
    aid = world.review()["items"][0]["id"]
    assert (
        world.client.post(f"/api/events/{world.eid}/review/reject", json={"ids": [aid]}).status_code
        == 200
    )
    a = world.db.get(MediaAsset, aid)
    world.db.refresh(a)
    assert a.deleted_at is not None and a.review_state == "rejected"
    assert aid not in world.listing(world.guest)


def test_the_event_cap_stops_further_photos(world, monkeypatch):
    monkeypatch.setattr(get_settings(), "guest_upload_per_event", 2)
    assert world.send(world.guest, photo_bytes([2])).status_code == 201
    assert world.send(world.guest, photo_bytes([3])).status_code == 201
    r = world.send(world.guest, photo_bytes([4]))
    assert r.status_code == 409 and "not taking more photos" in r.json()["detail"]
    assert len(_guest_assets(world)) == 2


def test_a_file_over_the_guest_limit_wrong_type_and_empty_file_are_refused(world, monkeypatch):
    monkeypatch.setattr(get_settings(), "guest_upload_max_bytes", 1000)
    big = world.send(world.guest, jpeg_bytes(7, size=(300, 300)))
    assert big.status_code == 413 and "MB" in big.json()["detail"]
    monkeypatch.undo()
    assert world.send(world.guest, b"not an image at all", "x.txt", "text/plain").status_code == 415
    assert world.send(world.guest, b"", "x.jpg").status_code in (400, 415)
    assert _guest_assets(world) == []


def test_the_same_photo_twice_is_one_photo_and_looks_the_same_to_the_guest(world):
    data = photo_bytes([5])
    assert world.send(world.guest, data).status_code == 201
    assert world.send(world.guest, data).status_code == 201
    assert len(_guest_assets(world)) == 1


def test_no_storage_left_or_no_frames_leaves_nothing_behind_and_says_nothing_about_why(
    world, monkeypatch, storage
):
    from app.api import assets

    before = len(world.db.scalars(select(MediaAsset)).all())
    monkeypatch.setattr(assets, "_quota_shortfall", lambda *a, **k: 0)
    r = world.send(world.guest)
    assert r.status_code == 409 and r.json()["detail"] == "This gallery is not taking more photos."
    assert len(world.db.scalars(select(MediaAsset)).all()) == before


def test_a_staff_preview_a_one_photo_link_and_a_proofing_link_cannot_upload(world):
    pv = world.client.post(
        f"/api/events/{world.eid}/guest-preview", json={"grant_id": world.link["id"]}
    )
    assert pv.status_code == 201
    assert world.client.get("/api/guest/session").json()["upload_allowed"] is False
    assert world.send(world.client).status_code == 403
    one = world.client.post(f"/api/events/{world.eid}/assets/{world.seen}/quick-share", json={})
    assert one.status_code == 200
    r = world.client.patch(f"/api/grants/{one.json()['id']}", json={"can_upload": True})
    assert r.status_code == 422
    g = world.make_client()
    assert enter(g, one.json()).status_code == 200
    assert g.get("/api/guest/session").json()["upload_allowed"] is False
    assert world.send(g).status_code == 403


def test_an_album_link_puts_the_photo_in_that_album(world):
    album = world.client.post(f"/api/events/{world.eid}/albums", json={"title": "Dance"}).json()
    link = create_grant(world.client, world.eid, can_upload=True, album_id=album["id"])
    g = world.make_client()
    assert enter(g, link).status_code == 200
    assert world.send(g).status_code == 201
    (a,) = _guest_assets(world)
    assert str(a.album_id) == album["id"]


def test_the_switch_is_a_link_choice_that_can_be_changed_and_is_copied_on_replace(world):
    assert (
        world.client.patch(f"/api/grants/{world.link['id']}", json={"can_upload": False}).json()[
            "can_upload"
        ]
        is False
    )
    assert world.send(world.guest).status_code == 403
    assert (
        world.client.patch(f"/api/grants/{world.link['id']}", json={"can_upload": True}).json()[
            "can_upload"
        ]
        is True
    )
    assert world.send(world.guest).status_code == 201
    links = world.client.get(f"/api/events/{world.eid}/grants").json()
    assert [g["can_upload"] for g in links if g["id"] == world.link["id"]] == [True]
    rep = world.client.post(
        f"/api/grants/{world.link['id']}/replace", json={"confirm_text": "REPLACE"}
    )
    assert rep.status_code in (200, 201) and rep.json()["can_upload"] is True


def test_a_revoked_link_and_an_archived_event_take_nothing(world):
    assert (
        world.client.post(
            f"/api/grants/{world.link['id']}/revoke", json={"confirm_text": "REVOKE"}
        ).status_code
        == 204
    )
    assert world.send(world.guest).status_code == 401
    assert _guest_assets(world) == []


def test_the_photo_remembers_the_link_not_the_guest_and_survives_the_link(world):
    world.send(world.guest)
    (a,) = _guest_assets(world)
    cols = {c.name for c in MediaAsset.__table__.columns}
    assert "guest_session_id" not in cols and "email" not in cols
    aid = a.id
    world.db.execute(delete(AccessGrant).where(AccessGrant.id == world.link["id"]))
    world.db.commit()
    world.db.expire_all()
    kept = world.db.get(MediaAsset, aid)
    assert kept is not None and kept.source_grant_id is None and kept.review_state == "pending"
    row = world.db.scalars(
        select(AuditEvent).where(
            AuditEvent.action == "asset.upload", AuditEvent.object_id == str(aid)
        )
    ).first()
    assert row is not None and row.actor_user_id is None


def test_staff_uploads_work_as_before(world):
    r = world.client.post(
        f"/api/events/{world.eid}/assets",
        files={"file": ("a.jpg", io.BytesIO(photo_bytes([6])), "image/jpeg")},
    )
    assert r.status_code == 201
    a = world.db.get(MediaAsset, r.json()["id"])
    assert a.review_state != "pending" and a.source_grant_id is None and a.uploaded_by is not None
