import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.models import MAX_FOLDER_DEPTH
from tests.conftest import new_event, register


def album(client, event_id, title="Ceremony"):
    r = client.post(f"/api/events/{event_id}/albums", json={"title": title})
    assert r.status_code == 201, r.text
    return r.json()


def folder(client, album_id, name, parent_id=None):
    return client.post(
        f"/api/albums/{album_id}/folders", json={"name": name, "parent_id": parent_id}
    )


# ---- events -----------------------------------------------------------------------------------
def test_event_crud(client, owner):
    ev = new_event(client, "Sharma Wedding")
    assert ev["face_search_enabled"] is False  # biometric processing is OFF by default
    assert client.get(f"/api/events/{ev['id']}").json()["name"] == "Sharma Wedding"
    r = client.patch(
        f"/api/events/{ev['id']}", json={"name": "Sharma & Rao Wedding", "event_date": "2026-12-20"}
    )
    assert r.json()["name"] == "Sharma & Rao Wedding" and r.json()["event_date"] == "2026-12-20"
    assert [e["id"] for e in client.get("/api/events").json()] == [ev["id"]]


def test_blank_event_name_rejected(client, owner):
    for blank in ("", "   ", "\t\n"):
        assert client.post("/api/events", json={"name": blank}).status_code == 422


def test_other_organizations_cannot_see_or_touch_my_event(client, make_client, owner):
    ev = new_event(client)
    a = album(client, ev["id"])
    outsider = make_client()
    register(outsider)
    # 404 (not 403): outsiders cannot even learn the event exists
    assert outsider.get(f"/api/events/{ev['id']}").status_code == 404
    assert outsider.patch(f"/api/events/{ev['id']}", json={"name": "pwned"}).status_code == 404
    assert outsider.get(f"/api/events/{ev['id']}/albums").status_code == 404
    assert outsider.post(f"/api/events/{ev['id']}/albums", json={"title": "x"}).status_code == 404
    assert outsider.get(f"/api/events/{ev['id']}/processing").status_code == 404
    assert outsider.patch(f"/api/albums/{a['id']}", json={"title": "x"}).status_code == 404
    assert outsider.delete(f"/api/albums/{a['id']}").status_code == 404
    assert outsider.get("/api/events").json() == []


def test_unknown_ids_are_404(client, owner):
    missing = uuid.uuid4()
    assert client.get(f"/api/events/{missing}").status_code == 404
    assert client.get(f"/api/assets/{missing}").status_code == 404


def test_cannot_create_event_in_someone_elses_organization(client, make_client, owner):
    other = make_client()
    other_me = register(other)
    r = client.post(
        "/api/events", json={"name": "sneaky", "org_id": other_me["memberships"][0]["org_id"]}
    )
    assert r.status_code == 404


def test_only_owner_may_switch_face_search(client, make_client, owner, db):
    ev = new_event(client)
    pg = make_client()
    pg_me = register(pg)
    # make the second user a photographer with event.edit (not ai.face_toggle)
    db.execute(
        text(
            "INSERT INTO membership (org_id, user_id, role, permissions) "
            "VALUES (:o, :u, 'photographer', '[\"event.edit\"]'::jsonb)"
        ),
        {"o": ev["org_id"], "u": pg_me["id"]},
    )
    db.commit()
    assert (
        pg.get(f"/api/events/{ev['id']}").status_code == 200
    )  # photographers can work on the event...
    assert pg.patch(f"/api/events/{ev['id']}", json={"name": "renamed"}).status_code == 200
    assert (
        pg.patch(f"/api/events/{ev['id']}", json={"face_search_enabled": True}).status_code == 403
    )  # ...not flip biometrics
    assert (
        client.patch(f"/api/events/{ev['id']}", json={"face_search_enabled": True}).status_code
        == 200
    )


def test_event_creator_photographer_can_toggle_face_search_and_sees_owner_names(
    client, make_client, owner, db
):
    owner_me = client.get("/api/auth/me").json()
    ev = new_event(client)
    pg = make_client()
    pg_me = register(pg)
    db.execute(
        text(
            "INSERT INTO membership (org_id, user_id, role, permissions) "
            "VALUES (:o, :u, 'photographer', '[\"events.create\", \"ai.face_toggle\"]'::jsonb)"
        ),
        {"o": ev["org_id"], "u": pg_me["id"]},
    )
    db.commit()
    # Non-creator photographer sees who the studio owners are
    other_ev = pg.get(f"/api/events/{ev['id']}", headers={"X-Workspace-Id": ev["org_id"]}).json()
    assert owner_me["display_name"] in other_ev["owner_names"]

    # Photographer granted events.create + ai.face_toggle creates their own event -> can enable face matching on it
    own_ev = pg.post(
        "/api/events", json={"name": "Pg Event", "org_id": ev["org_id"]}
    ).json()
    assert own_ev["can_manage_face_search"] is True
    res = pg.patch(f"/api/events/{own_ev['id']}", json={"face_search_enabled": True})
    assert res.status_code == 200 and res.json()["face_search_enabled"] is True


# ---- albums -----------------------------------------------------------------------------------
def test_albums_are_listed_in_order(client, owner):
    ev = new_event(client)
    album(client, ev["id"], "Ceremony")
    album(client, ev["id"], "Reception")
    assert [a["title"] for a in client.get(f"/api/events/{ev['id']}/albums").json()] == [
        "Ceremony",
        "Reception",
    ]


# ---- folders ----------------------------------------------------------------------------------
def test_nested_folders_and_depth(client, owner):
    ev = new_event(client)
    a = album(client, ev["id"])
    root = folder(client, a["id"], "Day 1").json()
    child = folder(client, a["id"], "Morning", root["id"]).json()
    assert (root["depth"], child["depth"], child["parent_id"]) == (1, 2, root["id"])
    listing = client.get(f"/api/albums/{a['id']}/folders").json()
    assert [f["name"] for f in listing] == ["Day 1", "Morning"]


@pytest.mark.parametrize("bad", ["a/b", "a\\b", "  "])
def test_folder_names_cannot_contain_path_separators(client, owner, bad):
    a = album(client, new_event(client)["id"])
    assert folder(client, a["id"], bad).status_code == 422


def test_folder_move_cycle_is_rejected(client, owner):
    a = album(client, new_event(client)["id"])
    top = folder(client, a["id"], "top").json()
    mid = folder(client, a["id"], "mid", top["id"]).json()
    leaf = folder(client, a["id"], "leaf", mid["id"]).json()
    for target in (top["id"], mid["id"], leaf["id"]):  # into itself / its own descendants
        r = client.patch(f"/api/folders/{top['id']}", json={"parent_id": target})
        assert r.status_code == 422, (target, r.text)


def test_folder_move_updates_subtree_depths(client, owner):
    a = album(client, new_event(client)["id"])
    x = folder(client, a["id"], "x").json()
    y = folder(client, a["id"], "y", x["id"]).json()
    z = folder(client, a["id"], "z", y["id"]).json()  # x(1) > y(2) > z(3)
    other = folder(client, a["id"], "other").json()
    assert (
        client.patch(f"/api/folders/{x['id']}", json={"parent_id": other["id"]}).status_code == 200
    )
    depths = {f["name"]: f["depth"] for f in client.get(f"/api/albums/{a['id']}/folders").json()}
    assert depths == {"other": 1, "x": 2, "y": 3, "z": 4}
    assert z["depth"] == 3  # was 3 before the move
    # and back to the album root
    assert client.patch(f"/api/folders/{x['id']}", json={"parent_id": None}).status_code == 200
    depths = {f["name"]: f["depth"] for f in client.get(f"/api/albums/{a['id']}/folders").json()}
    assert depths["x"] == 1 and depths["z"] == 3


def test_depth_cap_is_enforced(client, owner):
    a = album(client, new_event(client)["id"])
    parent = None
    for i in range(MAX_FOLDER_DEPTH):
        r = folder(client, a["id"], f"f{i}", parent)
        assert r.status_code == 201, (i, r.text)
        parent = r.json()["id"]
    assert folder(client, a["id"], "too-deep", parent).status_code == 422


def test_parent_must_be_in_the_same_album(client, owner):
    ev = new_event(client)
    a1, a2 = album(client, ev["id"], "A1"), album(client, ev["id"], "A2")
    f1 = folder(client, a1["id"], "in-a1").json()
    assert folder(client, a2["id"], "child", f1["id"]).status_code == 404


def test_database_itself_rejects_cross_event_links(db, client, owner):
    """Defence in depth: even raw SQL cannot attach an album to another organization's event."""
    ev = new_event(client)
    other_org = db.execute(
        text("INSERT INTO organization (name) VALUES ('Other') RETURNING id")
    ).scalar()
    db.commit()
    with pytest.raises(IntegrityError):
        db.execute(
            text("INSERT INTO album (org_id, event_id, title) VALUES (:o, :e, 'forged')"),
            {"o": other_org, "e": ev["id"]},
        )
    db.rollback()


def test_foreign_key_blocks_folder_with_parent_in_another_album(db, client, owner):
    ev = new_event(client)
    a1, a2 = album(client, ev["id"], "A1"), album(client, ev["id"], "A2")
    f1 = folder(client, a1["id"], "f1").json()
    with pytest.raises(IntegrityError):
        db.execute(
            text(
                "INSERT INTO folder (event_id, album_id, parent_id, name, depth) VALUES (:e, :a, :p, 'bad', 2)"
            ),
            {"e": ev["id"], "a": a2["id"], "p": f1["id"]},
        )
    db.rollback()
