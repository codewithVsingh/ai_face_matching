"""Phase 26.1: a quick-share link opens exactly ONE photo, and the event's access rules still apply."""

from __future__ import annotations

import pytest

from tests.conftest import jpeg_bytes, new_event, upload
from tests.guest_support import enter


@pytest.fixture
def world(client, owner, make_client, process, db):
    ev = new_event(client, "Gala")
    ids = [upload(client, ev["id"], jpeg_bytes(i), name=f"IMG_{i}.jpg").json()["id"] for i in (1, 2, 3)]
    process()

    class W:
        pass

    w = W()
    w.client, w.ev, w.ids, w.make_client, w.db = client, ev, ids, make_client, db
    w.share = lambda aid, **b: client.post(f"/api/events/{ev['id']}/assets/{aid}/quick-share", json=b)
    return w


def _guest(world, link):
    g = world.make_client()
    assert enter(g, link).status_code == 200
    return g


def test_the_link_shows_that_one_photo_and_nothing_else(world):
    r = world.share(world.ids[0])
    assert r.status_code == 200, r.text
    link = r.json()
    assert link["asset_id"] == world.ids[0] and link["url"].endswith(link["path"])
    assert link["can_download"] is False and link["label"] == "Photo: IMG_1.jpg"
    g = _guest(world, link)
    page = g.get("/api/guest/assets", params={"limit": 200}).json()
    assert [i["id"] for i in page["items"]] == [world.ids[0]]
    assert g.get(f"/api/guest/assets/{world.ids[0]}/preview").status_code == 200
    assert g.get("/api/guest/session").json()["access"]["photo_scoped"] is True
    for other in world.ids[1:]:
        assert g.get(f"/api/guest/assets/{other}/preview").status_code == 404
    assert g.get(f"/api/guest/assets/{world.ids[1]}/download").status_code in (403, 404)


def test_asking_again_returns_the_same_link_and_a_download_choice_makes_another(world):
    a = world.share(world.ids[0]).json()
    b = world.share(world.ids[0]).json()
    assert a["id"] == b["id"] and a["token"] == b["token"]
    c = world.share(world.ids[0], can_download=True).json()
    assert c["id"] != a["id"] and c["can_download"] is True
    assert world.share(world.ids[0], can_download=True).json()["id"] == c["id"]
    links = world.client.get(f"/api/events/{world.ev['id']}/grants").json()
    assert sum(1 for g in links if g["asset_id"] == world.ids[0]) == 2


def test_a_revoked_quick_link_is_replaced_by_a_new_one(world):
    a = world.share(world.ids[0]).json()
    assert world.client.post(f"/api/grants/{a['id']}/revoke", json={"confirm_text": "REVOKE"}).status_code == 204
    b = world.share(world.ids[0]).json()
    assert b["id"] != a["id"]
    assert enter(world.make_client(), a).status_code in (401, 403, 404, 410)
    assert enter(world.make_client(), b).status_code == 200


def test_the_events_access_rules_still_apply(world):
    world.client.put(f"/api/events/{world.ev['id']}/access", json={"view_pin": "4821"})
    link = world.share(world.ids[0]).json()
    assert enter(world.make_client(), link).status_code == 401  # the PIN is asked for at the door
    g = world.make_client()
    r = g.post("/api/guest/enter", json={"token": link["token"], "pin": "4821"})
    assert r.status_code == 200
    assert [i["id"] for i in g.get("/api/guest/assets").json()["items"]] == [world.ids[0]]
    world.client.put(f"/api/events/{world.ev['id']}/access", json={"view_pin": None})
    world.client.put(f"/api/events/{world.ev['id']}/access", json={"view_only": True})
    g2 = _guest(world, world.share(world.ids[0], can_download=True).json())
    assert g2.get(f"/api/guest/assets/{world.ids[0]}/download").status_code in (403, 404)


def test_a_photo_in_a_private_set_cannot_be_quick_shared(world):
    c = world.client.post(
        f"/api/events/{world.ev['id']}/collections", json={"title": "VIP", "private": True}
    ).json()
    world.client.put(f"/api/collections/{c['id']}/items", json={"asset_ids": [world.ids[1]]})
    assert world.share(world.ids[1]).status_code == 409
    assert world.share(world.ids[0]).status_code == 200


def test_hidden_trashed_or_foreign_photos_are_refused(world, client):
    world.client.patch(f"/api/assets/{world.ids[0]}", json={"hidden": True})
    assert world.share(world.ids[0]).status_code in (404, 409)
    assert world.share("00000000-0000-4000-8000-000000000000").status_code == 404
    other = new_event(world.client, "Other")
    r = world.client.post(f"/api/events/{other['id']}/assets/{world.ids[2]}/quick-share", json={})
    assert r.status_code == 404


def test_a_deleted_photo_ends_its_link(world):
    link = world.share(world.ids[2]).json()
    g = _guest(world, link)
    assert len(g.get("/api/guest/assets").json()["items"]) == 1
    r = world.client.delete(f"/api/assets/{world.ids[2]}")
    assert r.status_code in (200, 204), r.text
    assert g.get("/api/guest/assets").status_code == 401  # the link goes with the photo
    assert enter(world.make_client(), link).status_code in (401, 403, 404, 410)


def test_a_member_without_the_permission_is_refused(world, make_client):
    stranger = make_client()
    r = stranger.post(
        f"/api/events/{world.ev['id']}/assets/{world.ids[0]}/quick-share", json={}
    )
    assert r.status_code in (401, 403, 404)


def test_the_database_allows_only_one_scope_per_link(world, db):
    from sqlalchemy import text
    from sqlalchemy.exc import IntegrityError

    link = world.share(world.ids[0]).json()
    alb = world.client.post(f"/api/events/{world.ev['id']}/albums", json={"title": "A"}).json()
    with pytest.raises(IntegrityError):
        db.execute(
            text("UPDATE access_grant SET album_id = :a WHERE id = :g"),
            {"a": alb["id"], "g": link["id"]},
        )
        db.flush()
    db.rollback()
