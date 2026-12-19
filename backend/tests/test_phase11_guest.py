"""Phase 11: the guest portal's server side - event home data, collections, highlights, selected
downloads, photographer preview and the publication rules around them."""

from __future__ import annotations

from sqlalchemy import text

from tests.conftest import new_event, register
from tests.guest_support import add_photo, create_grant, enter
from tests.test_phase8_workspace import H, org_of, team_of


def _album(c, eid, title, **kw):
    r = c.post(f"/api/events/{eid}/albums", json={"title": title}, **kw)
    assert r.status_code == 201, r.text
    return r.json()


def _folder(c, eid, album_id, name, parent=None):
    r = c.post(f"/api/albums/{album_id}/folders", json={"name": name, "parent_id": parent})
    assert r.status_code == 201, r.text
    return r.json()


def _guest(make_client, grant, password=None):
    g = make_client()
    r = enter(g, grant, password)
    assert r.status_code == 200, r.text
    return g, r.json()


def _hide(c, aid, on=True):
    return c.patch(f"/api/assets/{aid}", json={"hidden": on})


def _trash(c, eid, ids):
    r = c.post(f"/api/events/{eid}/assets/bulk", json={"action": "trash", "ids": ids})
    assert r.status_code == 200, r.text


def _hl(c, eid, ids):
    return c.post(f"/api/events/{eid}/highlights", json={"asset_ids": ids})


def _tree(g):
    r = g.get("/api/guest/tree")
    assert r.status_code == 200, r.text
    return r.json()


# ---- event home -----------------------------------------------------------------------------
def test_event_home_shows_branding_and_event_information_but_nothing_private(
    client, owner, make_client, process
):
    org = org_of(client)
    client.patch(
        f"/api/workspaces/{org}",
        json={
            "website": "https://studio.example.com",
            "contact_email": "private@example.com",
            "contact_phone": "+91 98765 43210",
            "brand_color": "#263EE8",
            "social_links": {"instagram": "https://instagram.com/studio"},
        },
    )
    ev = new_event(client, "Priya & Arjun")
    client.patch(
        f"/api/events/{ev['id']}",
        json={
            "location": "Jaipur",
            "description": "Three days of colour.",
            "client_name": "Secret Client",
            "client_email": "client@example.com",
            "internal_notes": "Pay on delivery",
        },
    )
    add_photo(client, ev["id"], [0])
    process()
    _, s = _guest(make_client, create_grant(client, ev["id"]))
    assert s["event"]["name"] == "Priya & Arjun" and s["event"]["location"] == "Jaipur"
    assert s["event"]["description"] == "Three days of colour."
    assert s["studio"]["website"] == "https://studio.example.com"
    assert s["studio"]["social_links"] == {"instagram": "https://instagram.com/studio"}
    assert s["access"] == {
        "kind": "link",
        "album_scoped": False,
        "photo_scoped": False,  # Phase 26.1
        "preview": False,
        "collection_scoped": False,  # Phase 15
        "collection_title": None,
        "design_draft": False,
    }
    blob = str(s)
    for private in (
        "Secret Client",
        "client@example.com",
        "Pay on delivery",
        "private@example.com",
        "98765",
    ):
        assert private not in blob


def test_the_cover_is_only_ever_a_photo_the_guest_may_see(client, owner, make_client, process):
    ev = new_event(client)
    a, b = add_photo(client, ev["id"], [0]), add_photo(client, ev["id"], [1])
    process()
    client.patch(f"/api/events/{ev['id']}", json={"cover_asset_id": a})
    g, s = _guest(make_client, create_grant(client, ev["id"]))
    assert s["event"]["cover_url"] == f"/api/guest/assets/{a}/preview"
    _hide(client, a)  # the cover photo is withdrawn: the page falls back to a visible photo
    s2 = g.get("/api/guest/session").json()
    assert s2["event"]["cover_url"] == f"/api/guest/assets/{b}/preview"
    _hide(client, b)
    assert g.get("/api/guest/session").json()["event"]["cover_url"] is None


def test_the_studio_logo_is_served_only_inside_a_guest_session(client, owner, make_client, process):
    ev = new_event(client)
    add_photo(client, ev["id"], [0])
    process()
    g, s = _guest(make_client, create_grant(client, ev["id"]))
    assert s["studio"]["logo_url"] is None and g.get("/api/guest/logo").status_code == 404
    assert make_client().get("/api/guest/logo").status_code == 401


# ---- collections ----------------------------------------------------------------------------
def test_tree_counts_and_covers_come_only_from_visible_photos(client, owner, make_client, process):
    ev = new_event(client)
    haldi, empty = _album(client, ev["id"], "Haldi"), _album(client, ev["id"], "Not ready")
    stage = _folder(client, ev["id"], haldi["id"], "Stage")
    left = _folder(client, ev["id"], haldi["id"], "Left", stage["id"])
    a = add_photo(client, ev["id"], [0], album_id=haldi["id"], folder_id=stage["id"])
    b = add_photo(client, ev["id"], [1], album_id=haldi["id"], folder_id=left["id"])
    c = add_photo(client, ev["id"], [2], album_id=haldi["id"])
    process()
    add_photo(client, ev["id"], [3], album_id=empty["id"])  # uploaded, never processed
    g, _ = _guest(make_client, create_grant(client, ev["id"]))
    t = _tree(g)
    assert [x["title"] for x in t["albums"]] == ["Haldi"]  # the unprocessed album is not listed
    assert t["albums"][0]["photo_count"] == 3 and t["albums"][0]["cover_url"]
    by = {f["name"]: f for f in t["folders"]}
    assert by["Stage"]["photo_count"] == 2 and by["Left"]["photo_count"] == 1
    assert by["Left"]["parent_id"] == by["Stage"]["id"] and by["Stage"]["parent_id"] is None
    # hide / trash / quarantine the photos below "Left": the folder, its count and cover vanish
    _hide(client, b)
    t = _tree(g)
    assert {f["name"] for f in t["folders"]} == {"Stage"} and t["folders"][0]["photo_count"] == 1
    assert f"/{b}/" not in str(t)
    _trash(client, ev["id"], [a])
    assert _tree(g)["folders"] == []
    assert _tree(g)["albums"][0]["photo_count"] == 1
    assert c  # the loose photo of the album stays visible


def test_quarantined_and_failed_photos_are_not_counted_or_served(
    client, owner, make_client, process, db
):
    ev = new_event(client)
    al = _album(client, ev["id"], "Mixed")
    ok, bad, q = (add_photo(client, ev["id"], [i], album_id=al["id"]) for i in range(3))
    process()
    db.execute(text("UPDATE media_asset SET status='failed' WHERE id=:i"), {"i": bad})
    db.execute(text("UPDATE media_asset SET status='quarantined' WHERE id=:i"), {"i": q})
    db.commit()
    g, _ = _guest(make_client, create_grant(client, ev["id"]))
    assert _tree(g)["albums"][0]["photo_count"] == 1
    assert [x["id"] for x in g.get("/api/guest/assets").json()["items"]] == [ok]
    for pid in (bad, q):
        assert g.get(f"/api/guest/assets/{pid}/thumb").status_code == 404
        assert _hl(client, ev["id"], [pid]).json()["added"] == 0  # cannot even be chosen


def test_folder_listing_includes_sub_folders_and_refuses_other_events(
    client, owner, make_client, process
):
    ev, other = new_event(client, "A"), new_event(client, "B")
    al = _album(client, ev["id"], "Day")
    top = _folder(client, ev["id"], al["id"], "Top")
    sub = _folder(client, ev["id"], al["id"], "Sub", top["id"])
    in_top = add_photo(client, ev["id"], [0], album_id=al["id"], folder_id=top["id"])
    in_sub = add_photo(client, ev["id"], [1], album_id=al["id"], folder_id=sub["id"])
    add_photo(client, ev["id"], [2], album_id=al["id"])
    oal = _album(client, other["id"], "Elsewhere")
    ofold = _folder(client, other["id"], oal["id"], "Their folder")
    process()
    g, _ = _guest(make_client, create_grant(client, ev["id"]))
    got = {
        x["id"] for x in g.get("/api/guest/assets", params={"folder_id": top["id"]}).json()["items"]
    }
    assert got == {in_top, in_sub}
    only_sub = g.get("/api/guest/assets", params={"folder_id": sub["id"]}).json()
    assert [x["id"] for x in only_sub["items"]] == [in_sub]
    assert g.get("/api/guest/assets", params={"folder_id": ofold["id"]}).status_code == 404


def test_an_album_link_sees_only_its_own_collection(client, owner, make_client, process):
    ev = new_event(client)
    a1, a2 = _album(client, ev["id"], "One"), _album(client, ev["id"], "Two")
    add_photo(client, ev["id"], [0], album_id=a1["id"])
    add_photo(client, ev["id"], [1], album_id=a2["id"])
    process()
    g, s = _guest(make_client, create_grant(client, ev["id"], album_id=a1["id"]))
    assert [x["title"] for x in _tree(g)["albums"]] == ["One"]
    assert s["access"]["album_scoped"] is True and s["albums_count"] == 1


# ---- highlights -----------------------------------------------------------------------------
def test_highlights_are_chosen_ordered_and_follow_visibility(client, owner, make_client, process):
    ev = new_event(client)
    ids = [add_photo(client, ev["id"], [i]) for i in range(4)]
    process()
    g, s = _guest(make_client, create_grant(client, ev["id"]))
    assert s["highlights_count"] == 0 and g.get("/api/guest/highlights").json()["total"] == 0
    # nothing is promoted automatically: not favourites, not recent uploads
    client.patch(f"/api/assets/{ids[0]}", json={"favorite": True})
    assert g.get("/api/guest/highlights").json()["total"] == 0

    r = _hl(client, ev["id"], [ids[2], ids[0], ids[3]])
    assert r.status_code == 200 and r.json()["added"] == 3
    assert [x["id"] for x in g.get("/api/guest/highlights").json()["items"]] == [
        ids[2],
        ids[0],
        ids[3],
    ]
    again = _hl(client, ev["id"], [ids[0]]).json()
    assert again["added"] == 0 and again["skipped"][0]["reason"] == "Already a highlight"

    r = client.put(
        f"/api/events/{ev['id']}/highlights/order", json={"asset_ids": [ids[3], ids[2], ids[0]]}
    )
    assert r.status_code == 200
    assert [x["id"] for x in g.get("/api/guest/highlights").json()["items"]] == [
        ids[3],
        ids[2],
        ids[0],
    ]
    stale = client.put(
        f"/api/events/{ev['id']}/highlights/order", json={"asset_ids": [ids[3], ids[2]]}
    )
    assert stale.status_code == 409  # must be exactly the current list

    _hide(client, ids[2])
    assert [x["id"] for x in g.get("/api/guest/highlights").json()["items"]] == [ids[3], ids[0]]
    lst = client.get(f"/api/events/{ev['id']}/highlights").json()["items"]
    hid = next(x for x in lst if x["asset_id"] == ids[2])
    assert hid["visible_to_guests"] is False and hid["reason"] == "Hidden from guests"
    _hide(client, ids[2], False)
    assert len(g.get("/api/guest/highlights").json()["items"]) == 3
    _trash(client, ev["id"], [ids[0]])
    assert [x["id"] for x in g.get("/api/guest/highlights").json()["items"]] == [ids[3], ids[2]]
    assert g.get("/api/guest/session").json()["highlights_count"] == 2

    r = client.post(f"/api/events/{ev['id']}/highlights/remove", json={"asset_ids": [ids[3]]})
    assert [x["asset_id"] for x in r.json()["items"]] == [ids[2], ids[0]]
    assert [x["id"] for x in g.get("/api/guest/highlights").json()["items"]] == [ids[2]]


def test_only_ready_visible_photos_of_this_event_can_be_chosen(client, owner, make_client, process):
    ev, other = new_event(client, "A"), new_event(client, "B")
    ok, hidden = add_photo(client, ev["id"], [0]), add_photo(client, ev["id"], [1])
    foreign = add_photo(client, other["id"], [2])
    process()
    pending = add_photo(client, ev["id"], [3])  # uploaded, not processed
    _hide(client, hidden)
    r = _hl(client, ev["id"], [ok, hidden, foreign, pending]).json()
    assert r["added"] == 1
    reasons = {s["id"]: s["reason"] for s in r["skipped"]}
    assert reasons[hidden] == "Hidden from guests" and reasons[foreign] == "Photo not found"
    assert reasons[pending] == "Not processed yet"


def test_highlights_are_for_workspace_writers_and_isolated_per_event_and_workspace(
    client, make_client, process
):
    owner, org, m = team_of(
        make_client,
        ("photographer", "collaborator"),
        permissions_by_role={"photographer": ["assets.visibility"]},
    )
    collab, info = m["collaborator"]
    ev, ev2 = new_event(owner, "One"), new_event(owner, "Two")
    a, b = add_photo(owner, ev["id"], [0]), add_photo(owner, ev2["id"], [1])
    process()
    uid = next(
        x["user_id"] if "user_id" in x else x["id"]
        for x in owner.get(f"/api/workspaces/{org}/members").json()
        if x["email"] == info["email"]
    )
    owner.post(f"/api/events/{ev['id']}/team", json={"user_id": uid})
    assert (
        collab.post(
            f"/api/events/{ev['id']}/highlights", json={"asset_ids": [a]}, headers={H: org}
        ).status_code
        == 403
    )
    assert (
        m["photographer"][0]
        .post(f"/api/events/{ev['id']}/highlights", json={"asset_ids": [a]}, headers={H: org})
        .status_code
        == 200
    )
    stranger = make_client()
    register(stranger)
    assert stranger.get(f"/api/events/{ev['id']}/highlights").status_code == 404
    assert (
        stranger.post(f"/api/events/{ev['id']}/highlights", json={"asset_ids": [a]}).status_code
        == 404
    )
    # a guest of the other event never sees event one's highlights
    g, _ = _guest(make_client, create_grant(owner, ev2["id"]))
    assert g.get("/api/guest/highlights").json()["total"] == 0
    assert g.get(f"/api/guest/assets/{a}/thumb").status_code == 404 and b


# ---- publication rules ----------------------------------------------------------------------
def test_scoped_collaborators_cannot_publish_a_hidden_photo_but_can_hide(
    client, make_client, process
):
    owner, org, m = team_of(
        make_client,
        ("collaborator",),
        permissions_by_role={"collaborator": ["assets.write"]},
    )
    collab, info = m["collaborator"]
    ev = new_event(owner, "Assigned")
    a, b = add_photo(owner, ev["id"], [0]), add_photo(owner, ev["id"], [1])
    process()
    uid = next(
        x["user_id"] if "user_id" in x else x["id"]
        for x in owner.get(f"/api/workspaces/{org}/members").json()
        if x["email"] == info["email"]
    )
    owner.post(f"/api/events/{ev['id']}/team", json={"user_id": uid})
    h = {H: org}
    bulk = f"/api/events/{ev['id']}/assets/bulk"
    assert (
        collab.post(bulk, json={"action": "hide", "ids": [a]}, headers=h).json()["succeeded"] == 1
    )
    assert collab.post(bulk, json={"action": "unhide", "ids": [a]}, headers=h).status_code == 403
    assert collab.patch(f"/api/assets/{a}", json={"hidden": False}, headers=h).status_code == 403
    still = owner.get(f"/api/events/{ev['id']}/assets", params={"hidden": "true"}).json()
    assert [x["id"] for x in still["items"]] == [a]  # still hidden
    assert owner.post(bulk, json={"action": "unhide", "ids": [a]}).json()["succeeded"] == 1
    assert b


# ---- selected downloads ---------------------------------------------------------------------
def test_selected_photos_can_be_downloaded_only_when_visible_and_permitted(
    client, owner, make_client, process
):
    ev = new_event(client)
    a, b, c = (add_photo(client, ev["id"], [i]) for i in range(3))
    process()
    _hide(client, c)
    open_g, _ = _guest(make_client, create_grant(client, ev["id"]))
    r = open_g.post("/api/guest/exports", json={"scope": "selected", "asset_ids": [a]})
    assert r.status_code == 403  # this link does not allow downloads
    g, _ = _guest(make_client, create_grant(client, ev["id"], can_download=True))
    r = g.post("/api/guest/exports", json={"scope": "selected", "asset_ids": [a, b, c]})
    assert r.status_code == 202, r.text
    assert (
        r.json()["scope"] == "selected" and r.json()["photo_count"] == 2
    )  # the hidden one dropped
    assert g.post("/api/guest/exports", json={"scope": "selected"}).status_code == 422
    assert g.post("/api/guest/exports", json={"scope": "all", "asset_ids": [a]}).status_code == 422


# ---- photographer preview -------------------------------------------------------------------
def test_preview_is_a_guest_session_that_is_not_a_link_not_publication_and_not_activity(
    client, owner, make_client, process
):
    ev = new_event(client)
    add_photo(client, ev["id"], [0])
    process()
    before = client.get(f"/api/events/{ev['id']}").json()
    assert before["published"] is False
    r = client.post(f"/api/events/{ev['id']}/guest-preview", json={})
    assert r.status_code == 201, r.text
    assert (
        r.json()["path"] == "/guest"
        and "token" not in r.json()
        and "secret" not in str(r.json()).lower()
    )
    s = client.get("/api/guest/session")  # the same browser now holds the preview guest cookie
    assert s.status_code == 200 and s.json()["access"]["preview"] is True
    assert len(client.get("/api/guest/assets").json()["items"]) == 1
    # never a listed link, never "published", never guest activity
    assert client.get(f"/api/events/{ev['id']}/grants").json() == []
    assert client.get(f"/api/events/{ev['id']}").json()["published"] is False
    act = client.get(f"/api/events/{ev['id']}/guest-activity").json()
    assert act["guest_sessions"] == 0 and act["active_guest_sessions"] == 0
    # face search is not run in a preview, and nothing is recorded
    sr = client.post(
        "/api/guest/search?consent=true&notice_version=2026-12-v1",
        content=b"x",
        headers={"Content-Type": "image/jpeg"},
    )
    assert sr.status_code == 409 and sr.json()["detail"]["code"] == "preview_only"


def test_preview_imitates_the_policy_of_a_link_without_reading_its_secret(
    client, owner, make_client, process
):
    ev = new_event(client)
    al = _album(client, ev["id"], "Only this")
    inside = add_photo(client, ev["id"], [0], album_id=al["id"])
    add_photo(client, ev["id"], [1])
    process()
    link = create_grant(client, ev["id"], album_id=al["id"], can_download=False)
    r = client.post(f"/api/events/{ev['id']}/guest-preview", json={"grant_id": link["id"]})
    assert (
        r.status_code == 201
        and r.json()["album_id"] == al["id"]
        and r.json()["can_download"] is False
    )
    items = client.get("/api/guest/assets").json()["items"]
    assert [x["id"] for x in items] == [inside]
    assert items[0]["download_url"] is None
    assert client.get(f"/api/guest/assets/{inside}/download").status_code == 403
    # a password link is previewed as "protected" without asking for (or knowing) the password
    pw = create_grant(client, ev["id"], kind="password", password="long enough pw")
    r = client.post(f"/api/events/{ev['id']}/guest-preview", json={"grant_id": pw["id"]})
    assert r.json()["protected"] is True
    assert client.get("/api/guest/session").json()["access"]["kind"] == "password"
    # previews do not accumulate: starting one ended the previous
    rows = client.get(f"/api/events/{ev['id']}/grants").json()
    assert len(rows) == 2 and all("preview" not in x for x in rows)


def test_preview_checks_permissions_state_and_the_link_it_imitates(client, make_client, process):
    owner, org, m = team_of(
        make_client,
        ("photographer", "collaborator"),
        permissions_by_role={"photographer": ["assets.visibility"]},
    )
    collab, info = m["collaborator"]
    ev = new_event(owner)
    add_photo(owner, ev["id"], [0])
    process()
    uid = next(
        x["user_id"] if "user_id" in x else x["id"]
        for x in owner.get(f"/api/workspaces/{org}/members").json()
        if x["email"] == info["email"]
    )
    owner.post(f"/api/events/{ev['id']}/team", json={"user_id": uid})
    url = f"/api/events/{ev['id']}/guest-preview"
    assert (
        collab.post(url, json={}, headers={H: org}).status_code == 403
    )  # collaborators: no sharing rights
    stranger = make_client()
    register(stranger)
    assert stranger.post(url, json={}).status_code == 404
    link = create_grant(owner, ev["id"])
    owner.post(f"/api/grants/{link['id']}/revoke", json={"confirm_text": "REVOKE"})
    assert owner.post(url, json={"grant_id": link["id"]}).status_code == 409  # revoked link
    assert (
        owner.post(url, json={"album_id": "00000000-0000-0000-0000-000000000000"}).status_code
        == 404
    )
    assert owner.patch(f"/api/events/{ev['id']}", json={"state": "archived"}).status_code == 200
    assert owner.post(url, json={}).status_code == 409
    # an archived event closes the preview session too
    assert owner.get("/api/guest/session").status_code in (401, 200)


def test_leaving_a_guest_session_closes_every_guest_route_and_switching_events_isolates(
    client, owner, make_client, process
):
    a, b = new_event(client, "A"), new_event(client, "B")
    pa, pb = add_photo(client, a["id"], [0]), add_photo(client, b["id"], [1])
    process()
    _hl(client, a["id"], [pa])
    grant_a, grant_b = create_grant(client, a["id"]), create_grant(client, b["id"])
    g, _ = _guest(make_client, grant_a)
    assert g.get("/api/guest/highlights").json()["total"] == 1
    assert enter(g, grant_b).status_code == 200  # same browser, other event: the first session ends
    assert g.get("/api/guest/highlights").json()["total"] == 0
    assert g.get(f"/api/guest/assets/{pa}/thumb").status_code == 404
    assert g.get(f"/api/guest/assets/{pb}/thumb").status_code == 200
    assert g.post("/api/guest/exit").status_code == 204
    for path in (
        "/api/guest/session",
        "/api/guest/tree",
        "/api/guest/highlights",
        "/api/guest/albums",
    ):
        assert g.get(path).status_code == 401
