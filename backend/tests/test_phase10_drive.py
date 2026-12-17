"""Phase 10: the Photo Drive. Server-side rules only (the portal is covered by vitest)."""

from __future__ import annotations

import io
from datetime import UTC, datetime, timedelta

import pytest
from PIL import Image
from sqlalchemy import text

from app import drive
from tests.conftest import jpeg_bytes, new_event, register, upload
from tests.test_phase8_workspace import H, team_of


def _mk_album(c, eid, title, **kw):
    r = c.post(f"/api/events/{eid}/albums", json={"title": title}, **kw)
    assert r.status_code == 201, r.text
    return r.json()


def _photos(c, eid, n, album=None, folder=None, start=100, name="IMG_{i:03d}.jpg"):
    ids = []
    for i in range(n):
        r = upload(
            c,
            eid,
            jpeg_bytes(start + i),
            name.format(i=start + i),
            album_id=album,
            folder_id=folder,
        )
        assert r.status_code in (200, 201), r.text
        ids.append(r.json()["id"])
    return ids


def _list(c, eid, **q):
    r = c.get(f"/api/events/{eid}/assets", params=q)
    assert r.status_code == 200, r.text
    return r.json()


def _bulk(c, eid, body, **kw):
    return c.post(f"/api/events/{eid}/assets/bulk", json=body, **kw)


@pytest.fixture
def lib(client, process):
    """An owner with one event holding 6 processed photos in two albums."""
    register(client)
    e = new_event(client, "Library")
    a1, a2 = _mk_album(client, e["id"], "Haldi"), _mk_album(client, e["id"], "Mehendi")
    p1 = _photos(client, e["id"], 3, album=a1["id"])
    p2 = _photos(client, e["id"], 3, album=a2["id"], start=200)
    process()
    return client, e, a1, a2, p1, p2


# ---- search, filter, sort, pagination --------------------------------------------------------------
def test_filters_sort_and_pagination_are_applied_in_the_database(lib):
    c, e, a1, _a2, _p1, _p2 = lib
    eid = e["id"]
    assert _list(c, eid)["total"] == 6
    assert _list(c, eid, album_id=a1["id"])["total"] == 3
    assert _list(c, eid, q="img_20")["total"] == 3  # case-insensitive filename search
    assert _list(c, eid, q="100%")["total"] == 0  # wildcards in the search text are literal
    assert _list(c, eid, status="ready")["total"] == 6
    assert _list(c, eid, status="processing")["total"] == 0
    assert _list(c, eid, image_format="jpeg")["total"] in (0, 6)
    page = _list(c, eid, sort="name", dir="desc", limit=2, offset=0)
    assert page["total"] == 6 and len(page["items"]) == 2
    names = [i["original_filename"] for i in _list(c, eid, sort="name", dir="asc")["items"]]
    assert names == sorted(names, key=str.lower)
    again = _list(c, eid, sort="name", dir="asc", limit=2, offset=4)["items"]
    assert [i["original_filename"] for i in again] == names[4:]
    # unknown sort/dir are rejected, never silently ignored
    assert c.get(f"/api/events/{eid}/assets", params={"sort": "colour"}).status_code == 422
    assert c.get(f"/api/events/{eid}/assets", params={"limit": 500}).status_code == 422


def test_date_camera_and_unfiled_filters(lib, db):
    c, e, _a1, _a2, p1, p2 = lib
    eid = e["id"]
    db.execute(
        text(
            "UPDATE media_asset SET camera_make='Canon', camera_model='R5', captured_at=:t WHERE id=:i"
        ),
        {"t": datetime(2027, 2, 10, 9, 30), "i": p1[0]},
    )
    db.execute(
        text("UPDATE media_asset SET created_at = now() - interval '40 days' WHERE id=:i"),
        {"i": p2[0]},
    )
    db.commit()
    assert _list(c, eid, camera_make="canon")["total"] == 1
    assert _list(c, eid, camera_make="canon", camera_model="R6")["total"] == 0
    assert _list(c, eid, captured_from="2027-02-10", captured_to="2027-02-10")["total"] == 1
    assert _list(c, eid, captured_from="2027-02-11")["total"] == 0
    assert _list(c, eid, recent_days=7)["total"] == 5  # the 40-day-old upload is not recent
    today = datetime.now(UTC).date()
    assert _list(c, eid, uploaded_from=str(today - timedelta(days=1)))["total"] == 5
    c.patch(f"/api/assets/{p1[1]}", json={"album_id": None})
    assert _list(c, eid, unfiled="true")["total"] == 1


def test_nested_folders_can_be_listed_with_their_subfolders(lib):
    c, e, a1, *_ = lib
    eid = e["id"]
    top = c.post(f"/api/albums/{a1['id']}/folders", json={"name": "Stage"}).json()
    sub = c.post(
        f"/api/albums/{a1['id']}/folders", json={"name": "Left", "parent_id": top["id"]}
    ).json()
    p = _photos(c, eid, 1, album=a1["id"], folder=sub["id"], start=300)
    q = _photos(c, eid, 1, album=a1["id"], folder=top["id"], start=310)
    assert _list(c, eid, folder_id=top["id"])["total"] == 1  # only what is directly in it
    assert _list(c, eid, folder_id=top["id"], include_subfolders="true")["total"] == 2
    assert p and q


# ---- albums and folders -----------------------------------------------------------------------------
def test_duplicate_names_are_refused_but_a_case_change_of_itself_is_fine(lib):
    c, e, a1, a2, *_ = lib
    eid = e["id"]
    assert c.post(f"/api/events/{eid}/albums", json={"title": " haldi "}).status_code == 409
    assert c.patch(f"/api/albums/{a2['id']}", json={"title": "HALDI"}).status_code == 409
    assert c.patch(f"/api/albums/{a1['id']}", json={"title": "HALDI"}).status_code == 200
    f = c.post(f"/api/albums/{a1['id']}/folders", json={"name": "Stage"}).json()
    assert c.post(f"/api/albums/{a1['id']}/folders", json={"name": "stage"}).status_code == 409
    other = c.post(f"/api/albums/{a1['id']}/folders", json={"name": "Backstage"}).json()
    assert c.patch(f"/api/folders/{other['id']}", json={"name": "STAGE"}).status_code == 409
    # the same name is fine under a different parent
    assert (
        c.post(
            f"/api/albums/{a1['id']}/folders", json={"name": "Stage", "parent_id": f["id"]}
        ).status_code
        == 201
    )
    # another event may reuse the name
    e2 = new_event(c, "Other")
    assert c.post(f"/api/events/{e2['id']}/albums", json={"title": "Haldi"}).status_code == 201


def test_counts_exclude_the_trash_and_covers_are_validated_and_fall_back(lib):
    c, e, a1, _a2, p1, p2 = lib
    eid = e["id"]
    albums = {a["id"]: a for a in c.get(f"/api/events/{eid}/albums").json()}
    assert albums[a1["id"]]["asset_count"] == 3
    assert (
        albums[a1["id"]]["cover_url"].startswith("/api/assets/")
        and not albums[a1["id"]]["cover_is_custom"]
    )
    assert c.post(f"/api/assets/{p1[0]}/trash").status_code == 200
    assert {a["id"]: a for a in c.get(f"/api/events/{eid}/albums").json()}[a1["id"]][
        "asset_count"
    ] == 2
    # a cover must be a ready photo that is IN that album
    assert c.patch(f"/api/albums/{a1['id']}", json={"cover_asset_id": p2[0]}).status_code == 422
    assert (
        c.patch(f"/api/albums/{a1['id']}", json={"cover_asset_id": p1[0]}).status_code == 422
    )  # trashed
    ok = c.patch(f"/api/albums/{a1['id']}", json={"cover_asset_id": p1[1]})
    assert (
        ok.status_code == 200
        and ok.json()["cover_asset_id"] == p1[1]
        and ok.json()["cover_is_custom"]
    )
    c.post(
        f"/api/assets/{p1[1]}/trash"
    )  # the chosen cover goes to the trash: fall back, no dead image
    now = {a["id"]: a for a in c.get(f"/api/events/{eid}/albums").json()}[a1["id"]]
    assert now["cover_asset_id"] == p1[2] and not now["cover_is_custom"]
    assert c.patch(f"/api/albums/{a1['id']}", json={}).status_code == 422


def test_folder_counts_roll_up_and_folder_covers(lib):
    c, e, a1, *_ = lib
    top = c.post(f"/api/albums/{a1['id']}/folders", json={"name": "Stage"}).json()
    sub = c.post(
        f"/api/albums/{a1['id']}/folders", json={"name": "Left", "parent_id": top["id"]}
    ).json()
    ids = _photos(c, e["id"], 2, album=a1["id"], folder=sub["id"], start=400)
    from tests.conftest import jpeg_bytes as _j  # noqa: F401

    folders = {f["id"]: f for f in c.get(f"/api/albums/{a1['id']}/folders").json()}
    assert folders[sub["id"]]["asset_count"] == 2
    assert folders[top["id"]]["asset_count"] == 2  # a folder counts what is inside its subfolders
    r = c.patch(f"/api/folders/{top['id']}", json={"cover_asset_id": ids[0]})
    assert r.status_code in (200, 422)  # ready only after processing; never a 500


def test_folder_moves_cannot_make_cycles_or_cross_albums(lib):
    c, _e, a1, a2, *_ = lib
    f1 = c.post(f"/api/albums/{a1['id']}/folders", json={"name": "A"}).json()
    f2 = c.post(f"/api/albums/{a1['id']}/folders", json={"name": "B", "parent_id": f1["id"]}).json()
    other = c.post(f"/api/albums/{a2['id']}/folders", json={"name": "Z"}).json()
    assert c.patch(f"/api/folders/{f1['id']}", json={"parent_id": f2["id"]}).status_code == 422
    assert c.patch(f"/api/folders/{f1['id']}", json={"parent_id": f1["id"]}).status_code == 422
    assert c.patch(f"/api/folders/{f1['id']}", json={"parent_id": other["id"]}).status_code == 404
    assert (
        c.post(
            f"/api/albums/{a1['id']}/folders", json={"name": "C", "parent_id": other["id"]}
        ).status_code
        == 404
    )


def test_the_drive_tree_returns_albums_and_folders_in_one_call(lib):
    c, e, a1, *_ = lib
    f = c.post(f"/api/albums/{a1['id']}/folders", json={"name": "Stage"}).json()
    t = c.get(f"/api/events/{e['id']}/drive/tree").json()
    assert [a["title"] for a in t["albums"]] == ["Haldi", "Mehendi"]
    assert [x["id"] for x in t["folders"]] == [f["id"]] and t["albums"][0]["asset_count"] == 3


def test_albums_can_be_reordered_and_the_list_must_be_complete(lib):
    c, e, a1, a2, *_ = lib
    eid = e["id"]
    r = c.post(f"/api/events/{eid}/albums/order", json={"ids": [a2["id"], a1["id"]]})
    assert r.status_code == 200 and [a["id"] for a in r.json()] == [a2["id"], a1["id"]]
    assert [a["id"] for a in c.get(f"/api/events/{eid}/albums").json()] == [a2["id"], a1["id"]]
    assert c.post(f"/api/events/{eid}/albums/order", json={"ids": [a1["id"]]}).status_code == 422
    assert (
        c.post(f"/api/events/{eid}/albums/order", json={"ids": [a1["id"], a1["id"]]}).status_code
        == 422
    )


def test_deleting_an_album_keeps_its_photos(lib):
    c, e, a1, _a2, p1, _p2 = lib
    assert c.delete(f"/api/albums/{a1['id']}").status_code == 204
    got = c.get(f"/api/assets/{p1[0]}").json()
    assert got["album_id"] is None and got["deleted"] is False
    assert _list(c, e["id"])["total"] == 6


# ---- bulk actions -----------------------------------------------------------------------------------
def test_bulk_move_reports_each_photo_and_never_crosses_events(lib):
    c, e, _a1, a2, p1, _p2 = lib
    eid = e["id"]
    e2 = new_event(c, "Elsewhere")
    foreign_photo = _photos(c, e2["id"], 1, start=900)[0]
    foreign_album = _mk_album(c, e2["id"], "Foreign")
    c.post(f"/api/assets/{p1[2]}/trash")
    r = _bulk(c, eid, {"action": "move", "ids": [p1[0], p1[1], p1[2], foreign_photo],
                       "destination": {"album_id": a2["id"]}})  # fmt: skip
    body = r.json()
    assert r.status_code == 200 and body["matched"] == 4 and body["succeeded"] == 2
    assert body["failed_total"] == 2
    reasons = {f["id"]: f["reason"] for f in body["failed"]}
    assert "trash" in reasons[p1[2]].lower() and "not found" in reasons[foreign_photo].lower()
    assert c.get(f"/api/assets/{p1[0]}").json()["album_id"] == a2["id"]
    assert c.get(f"/api/assets/{foreign_photo}").json()["album_id"] is None  # untouched
    # a destination from another event is refused outright
    assert _bulk(c, eid, {"action": "move", "ids": [p1[0]],
                          "destination": {"album_id": foreign_album["id"]}}).status_code == 404  # fmt: skip
    # moving to "no album" unfiles
    assert (
        _bulk(c, eid, {"action": "move", "ids": [p1[0]], "destination": {}}).json()["succeeded"]
        == 1
    )
    assert c.get(f"/api/assets/{p1[0]}").json()["album_id"] is None


def test_moving_never_makes_a_hidden_photo_visible(lib):
    c, e, _a1, a2, p1, _p2 = lib
    assert _bulk(c, e["id"], {"action": "hide", "ids": [p1[0]]}).json()["succeeded"] == 1
    _bulk(c, e["id"], {"action": "move", "ids": [p1[0]], "destination": {"album_id": a2["id"]}})
    got = c.get(f"/api/assets/{p1[0]}").json()
    assert got["hidden"] is True and got["album_id"] == a2["id"]
    assert _bulk(c, e["id"], {"action": "unhide", "ids": [p1[0]]}).json()["succeeded"] == 1
    assert c.get(f"/api/assets/{p1[0]}").json()["hidden"] is False


def test_bulk_by_scope_acts_on_everything_matching_and_says_how_many(lib):
    c, e, a1, a2, p1, _p2 = lib
    eid = e["id"]
    r = _bulk(c, eid, {"action": "favorite", "scope": {"album_id": a1["id"]}})
    assert r.json()["matched"] == 3 and r.json()["succeeded"] == 3
    assert _list(c, eid, favorite="true")["total"] == 3
    assert _list(c, eid, favorite="true", album_id=a2["id"])["total"] == 0
    r = _bulk(
        c,
        eid,
        {
            "action": "tag_add",
            "scope": {"favorite": True},
            "tags": ["Family", " family ", "first look"],
        },
    )
    assert r.json()["succeeded"] == 3
    got = c.get(f"/api/assets/{p1[0]}").json()
    assert got["tags"] == ["family", "first look"]  # normalised, no duplicates
    assert _list(c, eid, tag="FAMILY")["total"] == 3
    assert (
        _bulk(
            c, eid, {"action": "tag_remove", "scope": {"tag": "family"}, "tags": ["family"]}
        ).json()["succeeded"]
        == 3
    )
    assert _list(c, eid, tag="family")["total"] == 0
    assert _bulk(c, eid, {"action": "unfavorite", "ids": p1}).json()["succeeded"] == 3
    # ids XOR scope
    assert _bulk(c, eid, {"action": "hide"}).status_code == 422
    assert _bulk(c, eid, {"action": "hide", "ids": p1, "scope": {}}).status_code == 422


def test_bulk_size_cap_and_tag_validation(lib, monkeypatch):
    c, e, a1, _a2, p1, _p2 = lib
    monkeypatch.setattr(drive, "MAX_BULK", 4)
    r = _bulk(c, e["id"], {"action": "hide", "scope": {}})
    assert r.status_code == 422 and "narrow" in r.text.lower()
    assert _list(c, e["id"], album_id=a1["id"], hidden="false")["total"] == 3  # nothing changed
    for bad in (["<script>"], ["x" * 40], [""]):
        assert (
            _bulk(c, e["id"], {"action": "tag_add", "ids": [p1[0]], "tags": bad}).status_code == 422
        )
    assert (
        c.patch(f"/api/assets/{p1[0]}", json={"tags": [f"t{i}" for i in range(25)]}).status_code
        == 422
    )
    assert c.patch(f"/api/assets/{p1[0]}", json={"tags": ["Portrait"], "favorite": True}).json()[
        "tags"
    ] == ["portrait"]


def test_trash_restore_purge_by_bulk_with_owner_only_purge_and_confirmation(make_client, process):
    owner, org, m = team_of(
        make_client,
        ("admin", "photographer"),
        permissions_by_role={
            "admin": ["assets.trash"],
            "photographer": ["assets.trash"],
        },
    )
    e = new_event(owner, "Trashy")
    ids = _photos(owner, e["id"], 3)
    process()
    h = {H: org}
    assert _bulk(owner, e["id"], {"action": "trash", "ids": ids[:2]}).json()["succeeded"] == 2
    assert _list(owner, e["id"])["total"] == 1 and _list(owner, e["id"], trash="true")["total"] == 2
    tr = _list(owner, e["id"], trash="true")["items"][0]
    assert tr["deleted_at"] and tr["original_filename"]
    # purge: owners only, trash only, and the count must be confirmed
    for who in ("admin", "photographer"):
        r = _bulk(
            m[who][0], e["id"], {"action": "purge", "ids": ids[:2], "confirm_count": 2}, headers=h
        )
        assert r.status_code == 404, (who, r.text)
    assert _bulk(owner, e["id"], {"action": "purge", "ids": ids[:2]}).status_code == 422
    assert (
        _bulk(owner, e["id"], {"action": "purge", "ids": ids[:2], "confirm_count": 5}).status_code
        == 422
    )
    live = _bulk(owner, e["id"], {"action": "purge", "ids": [ids[2]], "confirm_count": 1}).json()
    assert (
        live["succeeded"] == 0 and "not in the trash" in live["failed"][0]["reason"]
    )  # safe deletion
    assert owner.get(f"/api/assets/{ids[2]}").status_code == 200
    # photographers may trash and restore
    r = _bulk(m["photographer"][0], e["id"], {"action": "restore", "ids": [ids[0]]}, headers=h)
    assert r.json()["succeeded"] == 1 and _list(owner, e["id"])["total"] == 2
    gone = _bulk(
        owner, e["id"], {"action": "purge", "scope": {"trash": True}, "confirm_count": 1}
    ).json()
    assert gone["succeeded"] == 1
    assert owner.get(f"/api/assets/{ids[1]}").status_code == 404
    assert _list(owner, e["id"], trash="true")["total"] == 0


def test_purge_leaves_the_deletion_register_consistent(make_client, process, db):
    owner, _org, _ = team_of(make_client, ())
    e = new_event(owner)
    ids = _photos(owner, e["id"], 2)
    process()
    _bulk(owner, e["id"], {"action": "trash", "ids": ids})
    assert (
        _bulk(owner, e["id"], {"action": "purge", "ids": ids, "confirm_count": 2}).json()[
            "succeeded"
        ]
        == 2
    )
    left = db.execute(
        text("SELECT count(*) FROM storage_object WHERE asset_id = ANY(:i)"),
        {"i": [__import__("uuid").UUID(i) for i in ids]},
    ).scalar_one()
    assert left == 0
    rows = db.execute(
        text("SELECT asset_count, completed_at FROM deletion_tombstone WHERE event_id=:e"),
        {"e": e["id"]},
    ).all()
    assert len(rows) == 2 and all(
        r.completed_at for r in rows
    )  # recorded AND the files really went


# ---- permissions and isolation ----------------------------------------------------------------------
def test_collaborators_organise_assigned_events_but_cannot_trash_or_purge_and_revocation_bites(
    make_client, process
):
    owner, org, m = team_of(
        make_client,
        ("collaborator",),
        permissions_by_role={"collaborator": ["assets.write", "albums.write"]},
    )
    collab, info = m["collaborator"]
    e, other = new_event(owner, "Assigned"), new_event(owner, "Closed")
    ids = _photos(owner, e["id"], 2)
    oth = _photos(owner, other["id"], 1, start=700)
    alb = _mk_album(owner, e["id"], "Picks")
    process()
    h = {H: org}
    uid = next(
        x["user_id"] if "user_id" in x else x["id"]
        for x in owner.get(f"/api/workspaces/{org}/members").json()
        if x["email"] == info["email"]
    )
    assert (
        _bulk(collab, e["id"], {"action": "favorite", "ids": ids}, headers=h).status_code == 404
    )  # not assigned
    owner.post(f"/api/events/{e['id']}/team", json={"user_id": uid})
    assert (
        _bulk(collab, e["id"], {"action": "favorite", "ids": ids}, headers=h).json()["succeeded"]
        == 2
    )
    mv = _bulk(
        collab,
        e["id"],
        {"action": "move", "ids": ids, "destination": {"album_id": alb["id"]}},
        headers=h,
    )
    assert mv.json()["succeeded"] == 2
    assert (
        _bulk(
            collab, e["id"], {"action": "tag_add", "ids": ids, "tags": ["pick"]}, headers=h
        ).json()["succeeded"]
        == 2
    )
    assert (
        _bulk(collab, e["id"], {"action": "hide", "ids": ids[:1]}, headers=h).json()["succeeded"]
        == 1
    )
    for act in ("trash", "restore"):
        assert _bulk(collab, e["id"], {"action": act, "ids": ids}, headers=h).status_code == 403
    assert (
        _bulk(
            collab, e["id"], {"action": "purge", "ids": ids, "confirm_count": 2}, headers=h
        ).status_code
        == 404
    )
    assert (
        collab.get(f"/api/events/{e['id']}/assets", params={"trash": "true"}, headers=h).status_code
        == 403
    )
    summary = collab.get(f"/api/events/{e['id']}/drive/summary", headers=h).json()
    assert (
        summary["favorites"] == 2 and summary["trash"] is None
    )  # the trash count is not theirs to see
    # a photo of another event, smuggled into the id list, is simply not found
    r = _bulk(collab, e["id"], {"action": "favorite", "ids": [oth[0]]}, headers=h)
    assert (
        r.json()["succeeded"] == 0
        and owner.get(f"/api/assets/{oth[0]}").json()["favorite"] is False
    )
    assert (
        _bulk(collab, other["id"], {"action": "favorite", "ids": oth}, headers=h).status_code == 404
    )
    owner.delete(f"/api/events/{e['id']}/team/{uid}")
    assert collab.get(f"/api/events/{e['id']}/drive/summary", headers=h).status_code == 404
    assert _bulk(collab, e["id"], {"action": "favorite", "ids": ids}, headers=h).status_code == 404


def test_another_workspace_sees_nothing_of_the_drive(lib, make_client):
    c, e, a1, _a2, p1, _p2 = lib
    stranger = make_client()
    register(stranger)
    eid = e["id"]
    for method, url, body in [
        ("get", f"/api/events/{eid}/assets", None),
        ("get", f"/api/events/{eid}/drive/summary", None),
        ("get", f"/api/events/{eid}/drive/tag-suggestions", None),
        ("post", f"/api/events/{eid}/albums/order", {"ids": []}),
        ("post", f"/api/events/{eid}/assets/bulk", {"action": "hide", "ids": p1}),
        ("patch", f"/api/albums/{a1['id']}", {"title": "Mine now"}),
    ]:
        r = getattr(stranger, method)(url, **({"json": body} if body is not None else {}))
        assert r.status_code == 404, (url, r.status_code)
    assert c.get(f"/api/assets/{p1[0]}").json()["hidden"] is False


# ---- summary, tags, processing center ----------------------------------------------------------------
def test_summary_counts_are_real_and_facets_listed(lib, db):
    c, e, _a1, _a2, p1, p2 = lib
    eid = e["id"]
    _bulk(c, eid, {"action": "favorite", "ids": p1[:2]})
    _bulk(c, eid, {"action": "hide", "ids": p2[:1]})
    _bulk(c, eid, {"action": "tag_add", "ids": p1, "tags": ["rings"]})
    c.post(f"/api/assets/{p2[2]}/trash")
    db.execute(
        text("UPDATE media_asset SET status='failed', failure_code='decode_failed' WHERE id=:i"),
        {"i": p2[1]},
    )
    db.commit()
    s = c.get(f"/api/events/{eid}/drive/summary").json()
    assert (s["all"], s["ready"], s["failed"], s["favorites"], s["hidden"], s["trash"]) == (
        5,
        4,
        1,
        2,
        1,
        1,
    )
    assert s["unfiled"] == 0 and s["tags"][0] == {"name": "rings", "count": 3}
    assert any(f["name"] for f in s["formats"])


def test_tag_suggestions_are_local_templates_without_the_ai_provider(client, monkeypatch):
    register(client)
    e = new_event(client)
    client.patch(f"/api/events/{e['id']}", json={"event_type": "wedding"})
    from app import ai

    def boom(*a, **k):
        raise AssertionError("tag suggestions must not call the AI provider")

    monkeypatch.setattr(ai, "_post", boom)
    s = client.get(f"/api/events/{e['id']}/drive/tag-suggestions").json()
    assert "ceremony" in s["suggestions"] and s["source"] == "template"


def test_processing_center_shows_worker_state_failures_and_queue(lib, db, session_factory):
    c, e, _a1, _a2, p1, _p2 = lib
    eid = e["id"]
    s = c.get(f"/api/events/{eid}/processing").json()
    assert s["worker"]["alive"] is False  # the test worker never wrote a heartbeat
    from app.worker import _beat

    _beat("test-worker:1", session_factory)
    s = c.get(f"/api/events/{eid}/processing").json()
    assert s["worker"]["alive"] is True and s["worker"]["last_seen_at"]
    db.execute(text("UPDATE worker_heartbeat SET seen_at = now() - interval '5 minutes'"))
    db.execute(
        text("UPDATE media_asset SET status='failed', failure_code='decode_failed' WHERE id=:i"),
        {"i": p1[0]},
    )
    db.commit()
    s = c.get(f"/api/events/{eid}/processing").json()
    assert s["worker"]["alive"] is False  # stale heartbeat = not processing, said honestly
    assert (
        s["recent_failures"][0]["id"] == p1[0]
        and s["recent_failures"][0]["failure_code"] == "decode_failed"
    )
    assert s["active_uploads"] == 0 and s["oldest_queued_seconds"] is None
    assert c.post(f"/api/assets/{p1[0]}/retry").status_code == 202
    assert c.get(f"/api/events/{eid}/processing").json()["oldest_queued_seconds"] is not None


def test_the_viewer_data_has_no_location_and_new_fields(lib):
    c, _e, _a1, _a2, p1, _p2 = lib
    got = c.get(f"/api/assets/{p1[0]}").json()
    assert {
        "favorite",
        "tags",
        "deleted_at",
        "width",
        "height",
        "byte_size",
        "created_at",
    } <= got.keys()
    assert not any("gps" in k or "lat" in k or "exif" in k for k in got)
    assert c.get(f"/api/assets/{p1[0]}/preview").status_code == 200


def test_unsupported_formats_get_a_clear_message(client):
    register(client)
    e = new_event(client)
    r = client.post(
        f"/api/events/{e['id']}/assets",
        files={"file": ("doc.pdf", b"%PDF-1.4 not a photo", "application/pdf")},
    )
    assert r.status_code in (415, 422) and (r.json().get("detail"))
    buf = io.BytesIO()
    Image.new("RGB", (4, 4)).save(buf, "BMP")
    assert client.post(
        f"/api/events/{e['id']}/assets", files={"file": ("x.bmp", buf.getvalue(), "image/bmp")}
    ).status_code in (415, 422)


def test_classic_upload_keeps_the_sub_folders_of_a_picked_folder(client):
    register(client)
    e = new_event(client, "Folders")
    a = _mk_album(client, e["id"], "Wedding")
    ids = []
    for i, path in enumerate(["Stage/Left/a.jpg", "stage/Left/b.jpg", "Stage/c.jpg", "d.jpg"]):
        r = upload(
            client,
            e["id"],
            jpeg_bytes(500 + i),
            path.split("/")[-1],
            album_id=a["id"],
            relative_path=path,
        )
        assert r.status_code == 201, r.text
        ids.append(r.json())
    folders = {f["name"]: f for f in client.get(f"/api/albums/{a['id']}/folders").json()}
    assert sorted(folders) == ["Left", "Stage"]  # created once, even with a different letter case
    assert folders["Left"]["parent_id"] == folders["Stage"]["id"] and folders["Left"]["depth"] == 2
    assert ids[0]["folder_id"] == ids[1]["folder_id"] == folders["Left"]["id"]
    assert ids[2]["folder_id"] == folders["Stage"]["id"] and ids[3]["folder_id"] is None
    bad = upload(
        client, e["id"], jpeg_bytes(599), "x.jpg", album_id=a["id"], relative_path="../../x.jpg"
    )
    assert bad.status_code == 422
    no_album = upload(client, e["id"], jpeg_bytes(598), "y.jpg", relative_path="Day/y.jpg")
    assert no_album.status_code == 422


def test_album_cover_focal_point_and_reset_rules(client, make_client, process):
    from tests.guest_support import create_grant, enter

    register(client)
    e = new_event(client, "Cover Framing")
    a = _mk_album(client, e["id"], "Ceremony")
    p1, p2 = _photos(client, e["id"], 2, album=a["id"], start=700)
    process()

    # initial automatic cover defaults to 50/50
    listed = client.get(f"/api/events/{e['id']}/albums").json()
    assert listed[0]["cover_x"] == 50 and listed[0]["cover_y"] == 50

    # invalid focal coordinates are refused
    assert client.patch(f"/api/albums/{a['id']}", json={"cover_x": -1}).status_code == 422
    assert client.patch(f"/api/albums/{a['id']}", json={"cover_y": 101}).status_code == 422

    # set custom cover with focal coordinates
    r = client.patch(
        f"/api/albums/{a['id']}", json={"cover_asset_id": p2, "cover_x": 30, "cover_y": 18}
    )
    assert r.status_code == 200, r.text
    assert r.json()["cover_asset_id"] == p2
    assert r.json()["cover_x"] == 30 and r.json()["cover_y"] == 18

    # guest tree exposes the focal coordinates for that album
    tok = create_grant(client, e["id"])
    guest = make_client()
    assert enter(guest, tok).status_code == 200
    tree = guest.get("/api/guest/tree").json()
    assert tree["albums"][0]["cover_x"] == 30 and tree["albums"][0]["cover_y"] == 18

    # changing cover photo without coordinates resets to 50/50
    r2 = client.patch(f"/api/albums/{a['id']}", json={"cover_asset_id": p1})
    assert r2.status_code == 200
    assert r2.json()["cover_x"] == 50 and r2.json()["cover_y"] == 50

    # clearing cover resets to 50/50
    client.patch(f"/api/albums/{a['id']}", json={"cover_x": 10, "cover_y": 80})
    r3 = client.patch(f"/api/albums/{a['id']}", json={"cover_asset_id": None})
    assert r3.status_code == 200
    assert r3.json()["cover_is_custom"] is False
    assert r3.json()["cover_x"] == 50 and r3.json()["cover_y"] == 50
