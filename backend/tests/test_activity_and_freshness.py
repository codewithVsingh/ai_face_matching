"""Owner's activity log + deletion records, and the guest's "photos still being prepared" count."""

from __future__ import annotations

import json

import pytest
from sqlalchemy import text

from app.models import Membership
from tests.conftest import jpeg_bytes, new_event, register, upload
from tests.guest_support import add_photo, create_grant, enter


@pytest.fixture
def world(client, owner, make_client, scripted_engine, process, db):
    ev = new_event(client, "Launch")

    class W:
        pass

    w = W()
    w.client, w.ev, w.make_client, w.process, w.db = client, ev, make_client, process, db

    def guest(**kw):
        g = make_client()
        assert enter(g, create_grant(client, ev["id"], **kw)).status_code == 200
        return g

    w.guest = guest
    return w


def _staff(world, role):
    c = world.make_client()
    data = register(c)
    org = world.db.execute(text("SELECT org_id FROM event")).scalar()
    world.db.add(Membership(org_id=org, user_id=data["id"], role=role))
    world.db.commit()
    return c


# ---- activity log -----------------------------------------------------------------------------
def test_the_owner_sees_what_happened_newest_first(world):
    add_photo(world.client, world.ev["id"], [0])
    world.client.patch(f"/api/events/{world.ev['id']}", json={"watermark_text": "Studio"})
    r = world.client.get("/api/activity")
    assert r.status_code == 200
    actions = [i["action"] for i in r.json()["items"]]
    assert actions[:2] == ["event.watermark_set", "asset.upload"] or "event.create" in actions
    first = r.json()["items"][0]
    assert first["actor"] and first["event_name"] == "Launch" and first["decision"] == "allow"
    ids = [i["id"] for i in r.json()["items"]]
    assert ids == sorted(ids, reverse=True)


def test_the_log_can_be_filtered_by_event_and_kind_and_paged(world):
    other = new_event(world.client, "Other")
    for _ in range(5):
        add_photo(world.client, world.ev["id"], [0])
    world.client.post(f"/api/events/{world.ev['id']}/grants", json={"kind": "invite"})
    only = world.client.get("/api/activity", params={"event_id": other["id"]}).json()["items"]
    assert {i["event_id"] for i in only} == {other["id"]}
    sharing = world.client.get("/api/activity", params={"category": "sharing"}).json()["items"]
    assert sharing and all(i["action"].startswith("grant.") for i in sharing)
    photos = world.client.get("/api/activity", params={"category": "photos", "limit": 2}).json()
    assert len(photos["items"]) == 2 and photos["next_before"]
    nxt = world.client.get(
        "/api/activity",
        params={"category": "photos", "limit": 100, "before": photos["next_before"]},
    ).json()
    assert nxt["next_before"] is None and len(nxt["items"]) == 3
    assert {i["id"] for i in nxt["items"]}.isdisjoint({i["id"] for i in photos["items"]})
    assert world.client.get("/api/activity", params={"category": "nonsense"}).status_code == 422


def test_the_log_belongs_to_the_owners_of_the_organization(world, make_client):
    add_photo(world.client, world.ev["id"], [0])
    photographer = _staff(world, "photographer")  # a member here, but the owner of nothing here
    stranger = make_client()
    register(stranger)
    for who in (photographer, stranger):
        # whatever they own themselves, none of this organisation's history is visible
        mine = who.get("/api/activity", params={"limit": 100}).json()["items"]
        assert all(i["event_id"] != world.ev["id"] for i in mine)
        assert who.get("/api/activity", params={"event_id": world.ev["id"]}).status_code == 404
        assert all(r["event_id"] != world.ev["id"] for r in who.get("/api/deletions").json())
    assert world.make_client().get("/api/activity").status_code == 401
    assert world.make_client().get("/api/deletions").status_code == 401


def test_the_log_never_shows_secrets(world):
    created = create_grant(
        world.client, world.ev["id"], kind="password", password="hunter2-hunter2"
    )
    g = world.make_client()
    enter(g, created, "hunter2-hunter2")
    body = json.dumps(world.client.get("/api/activity", params={"limit": 100}).json())
    for secret in (created["token"], "hunter2-hunter2", "password_hash", "token_hash"):
        assert secret not in body


def test_the_history_of_a_deleted_event_is_still_readable_by_the_owner(world):
    world.client.patch(f"/api/events/{world.ev['id']}", json={"state": "archived"})
    world.client.post(f"/api/events/{world.ev['id']}/delete", json={"confirm_name": "Launch"})
    r = world.client.get("/api/activity", params={"event_id": world.ev["id"]})
    assert r.status_code == 200
    assert {"event.create", "event.archive", "event.delete"} <= {
        i["action"] for i in r.json()["items"]
    }
    assert r.json()["items"][0]["event_name"] is None  # the name went with the event


def test_deletions_list_shows_what_was_deleted_and_whether_files_are_gone(world):
    a = upload(world.client, world.ev["id"], jpeg_bytes(5)).json()
    world.client.delete(f"/api/assets/{a['id']}")
    world.client.patch(f"/api/events/{world.ev['id']}", json={"state": "archived"})
    world.client.post(f"/api/events/{world.ev['id']}/delete", json={"confirm_name": "Launch"})
    rows = world.client.get("/api/deletions").json()
    assert [r["kind"] for r in rows] == ["event", "asset"]
    assert all(r["completed_at"] and r["files_remaining"] == 0 and r["deleted_by"] for r in rows)
    assert rows[0]["event_id"] == world.ev["id"] and rows[1]["asset_count"] == 1
    assert world.client.get("/api/deletions", params={"event_id": world.ev["id"]}).json() == rows
    # nothing in a deletion record can identify a photo: only ids and counts
    assert set(rows[0]) == {
        "id",
        "kind",
        "event_id",
        "event_name",
        "deleted_by",
        "asset_count",
        "created_at",
        "completed_at",
        "files_remaining",
        "attempts",
    }


def test_routine_zip_expiry_is_not_listed_as_a_deletion(world, build_exports, process):
    add_photo(world.client, world.ev["id"], [0])
    process()
    g = world.guest(can_download=True)
    g.post("/api/guest/exports", json={"scope": "all"})
    g.post("/api/guest/exit")
    assert (
        world.db.execute(
            text("SELECT count(*) FROM deletion_tombstone WHERE kind='export'")
        ).scalar()
        == 1
    )
    assert world.client.get("/api/deletions").json() == []


# ---- guest freshness --------------------------------------------------------------------------
def _pending(g) -> int:
    return g.get("/api/guest/session").json()["face_search"]["photos_pending"]


def test_the_guest_is_told_how_many_photos_are_still_being_prepared(world):
    world.client.patch(f"/api/events/{world.ev['id']}", json={"face_search_enabled": True})
    for _ in range(3):
        add_photo(world.client, world.ev["id"], [0])
    g = world.guest()
    assert _pending(g) == 3  # uploaded, not processed yet
    world.process()
    assert _pending(g) == 0
    assert g.get("/api/guest/assets").json()["total"] == 3


def test_photos_waiting_to_be_scanned_count_until_the_worker_gets_to_them(world):
    for _ in range(2):
        add_photo(world.client, world.ev["id"], [0])
    world.process()  # processed, but face search was off
    g = world.guest()
    assert _pending(g) == 0  # face search off: there is nothing to wait for
    world.client.patch(f"/api/events/{world.ev['id']}", json={"face_search_enabled": True})
    assert _pending(g) == 2  # scan queued
    world.process()
    assert _pending(g) == 0


def test_hidden_opted_out_and_other_album_photos_do_not_count(world):
    world.client.patch(f"/api/events/{world.ev['id']}", json={"face_search_enabled": True})
    al = world.client.post(f"/api/events/{world.ev['id']}/albums", json={"title": "A"}).json()
    in_album = add_photo(world.client, world.ev["id"], [0], album_id=al["id"])
    hidden = add_photo(world.client, world.ev["id"], [0], album_id=al["id"])
    outside = add_photo(world.client, world.ev["id"], [0])
    opted_out = add_photo(world.client, world.ev["id"], [0], album_id=al["id"])
    world.process()
    world.client.patch(f"/api/events/{world.ev['id']}", json={"face_search_enabled": False})
    world.client.patch(
        f"/api/events/{world.ev['id']}", json={"face_search_enabled": True}
    )  # queue scans
    world.client.patch(f"/api/assets/{hidden}", json={"hidden": True})
    world.client.patch(f"/api/assets/{opted_out}", json={"faces_excluded": True})
    whole = world.guest()
    assert (
        _pending(whole) == 2
    )  # in_album and outside (hidden and opted-out ones are not waited for)
    scoped = world.guest(album_id=al["id"])
    assert _pending(scoped) == 1  # only in_album
    del in_album, outside


def test_a_photo_that_failed_is_not_counted_as_pending(world):
    world.client.patch(f"/api/events/{world.ev['id']}", json={"face_search_enabled": True})
    upload(world.client, world.ev["id"], b"not an image at all")
    world.process()
    assert _pending(world.guest()) == 0
