"""Phase 15: collections (hand-picked or by tag, public or private) and the one rule that matters:
a photo in a private collection is shown only through a link made for a private collection that holds it.

Server rules only; the screens are covered by the portal tests."""

from __future__ import annotations

import uuid
from types import SimpleNamespace

import pytest
from sqlalchemy import select, text

from app import alerts
from app.guest_deps import scope_filter, visible_filter
from app.models import MediaAsset
from tests.conftest import new_event, register
from tests.guest_support import add_photo, create_grant, enter, selfie
from tests.test_phase8_workspace import H, team_of

PEOPLE = range(5)


def _coll(c, eid, title="Family", expect=201, **body):
    r = c.post(f"/api/events/{eid}/collections", json={"title": title, **body})
    assert r.status_code == expect, r.text
    return r.json()


def _put(c, cid, ids, **kw):
    return c.put(f"/api/collections/{cid}/items", json={"asset_ids": ids}, **kw)


def _album(c, eid, title):
    r = c.post(f"/api/events/{eid}/albums", json={"title": title})
    assert r.status_code == 201, r.text
    return r.json()


def _tag(c, asset_id, *tags):
    r = c.patch(f"/api/assets/{asset_id}", json={"tags": list(tags)})
    assert r.status_code == 200, r.text


def _guest(make_client, grant):
    g = make_client()
    assert enter(g, grant).status_code == 200
    return g


def _seen(guest, **q) -> set[str]:
    r = guest.get("/api/guest/assets", params={"limit": 200, **q})
    assert r.status_code == 200, r.text
    return {i["id"] for i in r.json()["items"]}


@pytest.fixture
def world(client, owner, make_client, process):
    """One event, five ready photos (person i is in photo i) and six links.

    p0 album A, in nothing           -> every ordinary link
    p1 album A, in the public set    -> ordinary links and the public-set link
    p2 album A, in the private set   -> only the private-set link
    p3 album B, in BOTH sets         -> only the private-set link (a public link never shows it)
    p4 album B, tagged "vip" (a private tag set) -> only the vip link
    """
    ev = new_event(client, "Mehta wedding")
    eid = ev["id"]
    assert client.patch(f"/api/events/{eid}", json={"face_search_enabled": True}).status_code == 200
    alb_a, alb_b = _album(client, eid, "Ceremony"), _album(client, eid, "Reception")
    ids = [
        add_photo(client, eid, [0], album_id=alb_a["id"]),
        add_photo(client, eid, [1], album_id=alb_a["id"]),
        add_photo(client, eid, [2], album_id=alb_a["id"]),
        add_photo(client, eid, [3], album_id=alb_b["id"]),
        add_photo(client, eid, [4], album_id=alb_b["id"]),
    ]
    process()
    pub = _coll(client, eid, "Family")
    priv = _coll(client, eid, "Private", private=True)
    vip = _coll(client, eid, "VIP", kind="tag", tag="vip", private=True)
    assert _put(client, pub["id"], [ids[1], ids[3]]).json()["changed"] == 2
    assert _put(client, priv["id"], [ids[2], ids[3]]).json()["changed"] == 2
    _tag(client, ids[4], "vip")
    for i in ids:  # the photographer's highlights and the download permission cover every photo
        assert (
            client.post(f"/api/events/{eid}/highlights", json={"asset_ids": [i]}).status_code == 200
        )
    links = {
        "wide": create_grant(client, eid, can_download=True),
        "album_a": create_grant(client, eid, album_id=alb_a["id"], can_download=True),
        "album_b": create_grant(client, eid, album_id=alb_b["id"], can_download=True),
        "pub": create_grant(client, eid, collection_id=pub["id"], can_download=True),
        "priv": create_grant(client, eid, collection_id=priv["id"], can_download=True),
        "vip": create_grant(client, eid, collection_id=vip["id"], can_download=True),
    }
    expected = {
        "wide": {ids[0], ids[1]},
        "album_a": {ids[0], ids[1]},
        "album_b": set(),  # everything in album B is in a private set
        "pub": {ids[1]},
        "priv": {ids[2], ids[3]},
        "vip": {ids[4]},
    }
    return SimpleNamespace(
        ev=ev,
        eid=eid,
        ids=ids,
        alb_a=alb_a,
        alb_b=alb_b,
        pub=pub,
        priv=priv,
        vip=vip,
        links=links,
        expected=expected,
        guests={k: _guest(make_client, g) for k, g in links.items()},
    )


# ---- the private rule, on every guest surface ------------------------------------------------------
def test_a_private_photo_reaches_only_links_made_for_a_private_set_that_holds_it(world):
    for name, guest in world.guests.items():
        assert _seen(guest) == world.expected[name], name


def test_file_urls_favourites_removal_requests_and_downloads_follow_the_same_rule(world):
    for name, guest in world.guests.items():
        for i in world.ids:
            ok = i in world.expected[name]
            for kind in ("thumb", "preview", "download"):
                code = guest.get(f"/api/guest/assets/{i}/{kind}").status_code
                assert code == (200 if ok else 404), (name, i, kind, code)
            assert guest.put(f"/api/guest/favorites/{i}").status_code == (204 if ok else 404), name
            r = guest.post(f"/api/guest/assets/{i}/removal-request", json={})
            assert r.status_code == (201 if ok else 404), (name, i, r.text)
        mine = {x["id"] for x in guest.get("/api/guest/favorites").json()["items"]}
        assert mine == world.expected[name], name  # a hidden photo cannot even be favourited


def test_highlights_tree_pulse_and_exports_show_only_what_the_link_may(world):
    for name, guest in world.guests.items():
        want = world.expected[name]
        got = {x["id"] for x in guest.get("/api/guest/highlights").json()["items"]}
        assert got == want, name
        assert guest.get("/api/guest/pulse").json()["photos"] == len(want), name
        tree = guest.get("/api/guest/tree").json()
        in_albums = sum(a["photo_count"] for a in tree["albums"])
        assert in_albums == len(want), name  # every photo of this event sits in an album
        r = guest.post("/api/guest/exports", json={"scope": "selected", "asset_ids": world.ids})
        if want:
            assert r.status_code == 202 and r.json()["photo_count"] == len(want), (name, r.text)
        else:
            assert r.status_code == 422, name  # nothing to download: not "the photos were hidden"


def test_face_search_cannot_find_a_photo_the_link_may_not_show(world):
    for name, guest in world.guests.items():
        found = set()
        for person in PEOPLE:
            r = selfie(guest, [person])
            assert r.status_code == 200, (name, person, r.text)
            found |= {m["id"] for m in r.json()["matches"]}
        assert found == world.expected[name], name
        again = {m["id"] for m in guest.get("/api/guest/matches").json()["matches"]}
        assert again <= world.expected[name], name


def test_the_shared_visibility_filter_agrees_with_the_http_surface(world, db):
    """`visible_filter` is the single definition behind every route: check it directly as well."""
    eid = uuid.UUID(world.eid)
    for name, grant in world.links.items():
        album = uuid.UUID(grant["album_id"]) if grant["album_id"] else None
        coll = uuid.UUID(grant["collection_id"]) if grant["collection_id"] else None
        rows = db.scalars(select(MediaAsset.id).where(*visible_filter(eid, album, coll)))
        assert {str(i) for i in rows} == world.expected[name], name
        # the scope part alone (no processing state) never shows more than the full filter
        scope = db.scalars(select(MediaAsset.id).where(*scope_filter(eid, album, coll)))
        assert {str(i) for i in scope} >= world.expected[name], name
        assert alerts.visible_count(db, eid, album, coll) == len(world.expected[name]), name


def test_hidden_and_trashed_photos_stay_hidden_through_a_collection_link(client, world):
    priv_guest = world.guests["priv"]
    client.post(
        f"/api/events/{world.eid}/assets/bulk", json={"action": "hide", "ids": [world.ids[2]]}
    )
    assert _seen(priv_guest) == {world.ids[3]}
    client.post(
        f"/api/events/{world.eid}/assets/bulk", json={"action": "trash", "ids": [world.ids[3]]}
    )
    assert _seen(priv_guest) == set()
    client.post(
        f"/api/events/{world.eid}/assets/bulk", json={"action": "unhide", "ids": [world.ids[2]]}
    )
    assert _seen(priv_guest) == {world.ids[2]}


def test_taking_a_photo_out_of_the_last_private_set_makes_it_visible_at_once(client, world):
    wide = world.guests["wide"]
    assert world.ids[2] not in _seen(wide)
    r = client.post(
        f"/api/collections/{world.priv['id']}/items/remove", json={"asset_ids": [world.ids[2]]}
    )
    assert r.status_code == 200 and r.json()["changed"] == 1
    assert world.ids[2] in _seen(wide)
    assert world.ids[3] not in _seen(wide)  # p3 is still in the private set
    # making the whole set public lets the event-wide link see what is left of it
    assert (
        client.patch(f"/api/collections/{world.priv['id']}", json={"private": False}).status_code
        == 200
    )
    assert world.ids[3] in _seen(wide)


def test_removing_the_tag_publishes_a_photo_and_putting_it_back_hides_it_again(client, world):
    wide = world.guests["wide"]
    assert world.ids[4] not in _seen(wide)
    _tag(client, world.ids[4])  # no tags
    assert world.ids[4] in _seen(wide) and _seen(world.guests["vip"]) == set()
    _tag(client, world.ids[4], "Vip")  # tags are normalised: the same tag again
    assert world.ids[4] not in _seen(wide) and _seen(world.guests["vip"]) == {world.ids[4]}


# ---- what guests may learn about collections ---------------------------------------------------------
def test_a_private_collection_is_not_even_listed_for_a_link_that_cannot_open_it(world):
    titles = lambda g: {c["title"] for c in g.get("/api/guest/collections").json()}
    assert titles(world.guests["wide"]) == {"Family"}
    assert titles(world.guests["album_b"]) == set()  # nothing visible: no title either
    assert titles(world.guests["pub"]) == {"Family"}
    assert titles(world.guests["priv"]) == {"Private"}
    assert titles(world.guests["vip"]) == {"VIP"}
    wide = world.guests["wide"]
    for hidden in (world.priv, world.vip):
        r = wide.get("/api/guest/assets", params={"collection_id": hidden["id"]})
        assert r.status_code == 404, (
            r.text
        )  # indistinguishable from a collection that does not exist
    assert (
        wide.get("/api/guest/assets", params={"collection_id": str(uuid.uuid4())}).status_code
        == 404
    )
    assert _seen(wide, collection_id=world.pub["id"]) == {world.ids[1]}
    # a link made for one collection cannot open another one
    assert (
        world.guests["pub"]
        .get("/api/guest/assets", params={"collection_id": world.priv["id"]})
        .status_code
        == 404
    )


def test_the_guest_payload_never_carries_tags_or_hidden_titles(world):
    body = world.guests["wide"].get("/api/guest/collections").text
    assert "vip" not in body.lower() and "Private" not in body
    for guest in world.guests.values():
        assert "vip" not in guest.get("/api/guest/assets", params={"limit": 200}).text.lower()


def test_the_session_says_what_the_link_was_made_for(world):
    wide = world.guests["wide"].get("/api/guest/session").json()
    assert (
        wide["access"]["collection_scoped"] is False and wide["access"]["collection_title"] is None
    )
    assert wide["collections_count"] == 1  # the public one; the private ones do not count
    priv = world.guests["priv"].get("/api/guest/session").json()
    assert (
        priv["access"]["collection_scoped"] is True
        and priv["access"]["collection_title"] == "Private"
    )
    assert priv["collections_count"] == 1 and priv["albums_count"] == 2


def test_the_photographer_preview_obeys_the_same_rule_for_a_collection_or_a_link(client, world):
    url = f"/api/events/{world.eid}/guest-preview"

    def preview(**body):  # the preview session lives in the photographer's own browser
        r = client.post(url, json=body)
        assert r.status_code == 201, r.text
        return r.json()

    # a preview made for the private collection sees it; one imitating the wide link does not
    out = preview(collection_id=world.priv["id"])
    assert out["collection_id"] == world.priv["id"] and _seen(client) == world.expected["priv"]
    preview(grant_id=world.links["wide"]["id"])
    assert _seen(client) == world.expected["wide"]
    out = preview(grant_id=world.links["vip"]["id"])
    assert out["collection_id"] == world.vip["id"] and _seen(client) == world.expected["vip"]
    both = {"album_id": world.alb_a["id"], "collection_id": world.pub["id"]}
    assert client.post(url, json=both).status_code == 422
    assert client.post(url, json={"collection_id": str(uuid.uuid4())}).status_code == 404


# ---- links made for a collection ---------------------------------------------------------------------
def test_a_link_is_for_an_album_or_a_collection_of_its_own_event_never_both(client, world):
    eid = world.eid
    both = {"kind": "invite", "album_id": world.alb_a["id"], "collection_id": world.pub["id"]}
    assert client.post(f"/api/events/{eid}/grants", json=both).status_code == 422
    other = new_event(client, "Another event")
    foreign = _coll(client, other["id"], "Elsewhere")
    r = client.post(
        f"/api/events/{eid}/grants", json={"kind": "invite", "collection_id": foreign["id"]}
    )
    assert r.status_code == 404
    r = client.post(
        f"/api/events/{eid}/grants", json={"kind": "invite", "collection_id": str(uuid.uuid4())}
    )
    assert r.status_code == 404


def test_the_links_list_and_a_replacement_keep_the_collection(client, make_client, world):
    listed = {g["id"]: g for g in client.get(f"/api/events/{world.eid}/grants").json()}
    assert listed[world.links["priv"]["id"]]["collection_id"] == world.priv["id"]
    assert listed[world.links["wide"]["id"]]["collection_id"] is None
    r = client.post(
        f"/api/grants/{world.links['priv']['id']}/replace", json={"confirm_text": "REPLACE"}
    )
    assert r.status_code == 201 and r.json()["collection_id"] == world.priv["id"]
    new = _guest(make_client, r.json())
    assert _seen(new) == world.expected["priv"]
    assert world.guests["priv"].get("/api/guest/session").status_code == 401  # the old link is over
    counts = {
        c["id"]: c["link_count"] for c in client.get(f"/api/events/{world.eid}/collections").json()
    }
    assert counts[world.priv["id"]] == 1  # the revoked one no longer counts


def test_deleting_a_collection_ends_its_links_and_never_touches_the_photos(client, db, world):
    r = client.delete(f"/api/collections/{world.priv['id']}")
    assert r.status_code == 204
    assert world.guests["priv"].get("/api/guest/session").status_code == 401
    assert world.guests["priv"].get("/api/guest/assets").status_code == 401
    listed = {g["id"] for g in client.get(f"/api/events/{world.eid}/grants").json()}
    assert world.links["priv"]["id"] not in listed
    rows = db.execute(
        text(
            "SELECT meta->>'reason' FROM audit_event WHERE action = 'grant.revoke' AND object_id = :g"
        ),
        {"g": world.links["priv"]["id"]},
    ).all()
    assert [r[0] for r in rows] == ["collection_deleted"]
    assert (
        db.execute(
            text("SELECT count(*) FROM media_asset WHERE event_id = :e"), {"e": world.eid}
        ).scalar()
        == 5
    )
    # p2 and p3 left the only private set they were in (p3 is still in the public one)
    assert _seen(world.guests["wide"]) == {world.ids[0], world.ids[1], world.ids[2], world.ids[3]}
    assert (
        world.guests["wide"].get("/api/guest/session").status_code == 200
    )  # other links are untouched
    assert client.delete(f"/api/collections/{world.priv['id']}").status_code == 404


# ---- building collections ----------------------------------------------------------------------------
def test_creating_validating_renaming_and_ordering_collections(client, owner, monkeypatch):
    eid = new_event(client, "Plain")["id"]
    a = _coll(client, eid, "  Family  ", description="  The people who matter ")
    assert a["title"] == "Family" and a["description"] == "The people who matter"
    assert a["kind"] == "manual" and a["tag"] is None and a["private"] is False
    assert a["asset_count"] == 0 and a["cover_url"] is None and a["link_count"] == 0
    assert _coll(client, eid, "family", expect=409)  # titles are unique per gallery, any case
    assert _coll(client, eid, "Tag only", kind="tag", expect=422)  # a tag collection needs its tag
    assert _coll(client, eid, "Odd", tag="x", expect=422)  # a manual one must not have a tag
    assert _coll(client, eid, "Bad tag", kind="tag", tag="<script>", expect=422)
    assert _coll(client, eid, "", expect=422) and _coll(client, eid, "x" * 101, expect=422)
    t = _coll(client, eid, "Candid", kind="tag", tag="  Candid Shots ")
    assert t["tag"] == "candid shots"  # normalised like photo tags
    b = _coll(client, eid, "Details")
    r = client.patch(f"/api/collections/{b['id']}", json={"title": "FAMILY"})
    assert r.status_code == 409
    r = client.patch(f"/api/collections/{b['id']}", json={"title": "Rings", "description": None})
    assert r.status_code == 200 and r.json()["title"] == "Rings" and r.json()["description"] is None
    assert client.patch(f"/api/collections/{b['id']}", json={}).status_code == 422
    assert client.patch(f"/api/collections/{b['id']}", json={"private": None}).status_code == 422
    assert (
        client.patch(f"/api/collections/{b['id']}", json={"tag": "x"}).status_code == 422
    )  # not a tag set
    assert (
        client.patch(f"/api/collections/{t['id']}", json={"tag": "posed"}).json()["tag"] == "posed"
    )
    ids = [a["id"], t["id"], b["id"]]
    listed = [c["id"] for c in client.get(f"/api/events/{eid}/collections").json()]
    assert listed == ids  # creation order to begin with
    r = client.post(f"/api/events/{eid}/collections/order", json={"ids": ids[::-1]})
    assert r.status_code == 200 and [c["id"] for c in r.json()] == ids[::-1]
    for bad in (ids[:2], ids + ids[:1], [*ids[:2], str(uuid.uuid4())]):
        assert (
            client.post(f"/api/events/{eid}/collections/order", json={"ids": bad}).status_code
            == 422
        )
    monkeypatch.setattr("app.api.collections.MAX_COLLECTIONS", 3)
    assert _coll(client, eid, "One too many", expect=409)


def test_items_are_idempotent_event_local_and_a_tag_set_fills_itself(client, owner, process):
    eid, other = new_event(client, "A")["id"], new_event(client, "B")["id"]
    mine = [add_photo(client, eid, [i]) for i in range(3)]
    theirs = add_photo(client, other, [0])
    process()
    c = _coll(client, eid, "Picks")
    r = _put(client, c["id"], [mine[0], mine[1], mine[0], theirs])
    assert r.status_code == 200 and r.json()["changed"] == 2 and r.json()["total"] == 2
    assert [s["id"] for s in r.json()["skipped"]] == [theirs]  # another event's photo: skipped
    assert _put(client, c["id"], [mine[0]]).json()["changed"] == 0  # already in: no change
    got = {x["id"]: x for x in client.get(f"/api/events/{eid}/collections").json()}[c["id"]]
    assert (
        got["asset_count"] == 2
        and got["visible_count"] == 2
        and got["cover_url"].startswith("/api/assets/")
    )
    # the photographer can choose the cover, but only a photo of the collection
    assert (
        client.patch(f"/api/collections/{c['id']}", json={"cover_asset_id": mine[2]}).status_code
        == 422
    )
    r = client.patch(f"/api/collections/{c['id']}", json={"cover_asset_id": mine[1]})
    assert r.json()["cover_url"] == f"/api/assets/{mine[1]}/thumb"
    r = client.post(
        f"/api/collections/{c['id']}/items/remove", json={"asset_ids": [mine[1], mine[2]]}
    )
    assert r.json()["changed"] == 1 and r.json()["total"] == 1
    got = {x["id"]: x for x in client.get(f"/api/events/{eid}/collections").json()}[c["id"]]
    assert got["cover_url"] == f"/api/assets/{mine[0]}/thumb"  # the chosen cover left: first photo
    # a tag set: members are the photos carrying the tag, nothing is added by hand
    t = _coll(client, eid, "Candid", kind="tag", tag="candid")
    assert _put(client, t["id"], mine).status_code == 409
    assert (
        client.post(
            f"/api/collections/{t['id']}/items/remove", json={"asset_ids": mine}
        ).status_code
        == 409
    )
    _tag(client, mine[2], "Candid", "other")
    one = {x["id"]: x for x in client.get(f"/api/events/{eid}/collections").json()}[t["id"]]
    assert one["asset_count"] == 1
    assert (
        client.post(
            f"/api/events/{eid}/assets/bulk",
            json={"action": "tag_add", "ids": mine[:2], "tags": ["candid"]},
        ).json()["succeeded"]
        == 2
    )
    two = {x["id"]: x for x in client.get(f"/api/events/{eid}/collections").json()}[t["id"]]
    assert two["asset_count"] == 3
    assert client.delete(f"/api/collections/{c['id']}").status_code == 204
    assert client.get(f"/api/events/{eid}/assets").json()["total"] == 3  # the photos stayed


def test_photo_drive_adds_removes_and_filters_by_collection(client, owner, process):
    eid = new_event(client, "Drive")["id"]
    ids = [add_photo(client, eid, [i]) for i in range(4)]
    process()
    c = _coll(client, eid, "Picks")
    bulk = lambda body: client.post(f"/api/events/{eid}/assets/bulk", json=body)
    r = bulk({"action": "collection_add", "collection_id": c["id"], "ids": ids[:3]})
    assert r.status_code == 200 and r.json()["succeeded"] == 3
    assert (
        bulk({"action": "collection_add", "collection_id": c["id"], "ids": ids[:3]}).json()[
            "succeeded"
        ]
        == 3
    )
    listed = client.get(f"/api/events/{eid}/assets", params={"collection_id": c["id"]}).json()
    assert {a["id"] for a in listed["items"]} == set(ids[:3]) and listed["total"] == 3
    # "everything matching these filters" also works with the collection
    r = bulk(
        {
            "action": "collection_remove",
            "collection_id": c["id"],
            "scope": {"collection_id": c["id"], "favorite": False},
        }
    )
    assert r.json()["succeeded"] == 3
    assert (
        client.get(f"/api/events/{eid}/assets", params={"collection_id": c["id"]}).json()["total"]
        == 0
    )
    for body in (
        {"action": "collection_add", "ids": ids},
        {"action": "collection_add", "collection_id": str(uuid.uuid4()), "ids": ids},
    ):
        assert bulk(body).status_code == 404
    other = _coll(client, new_event(client, "Else")["id"], "Else")
    assert (
        bulk({"action": "collection_add", "collection_id": other["id"], "ids": ids}).status_code
        == 404
    )
    tag = _coll(client, eid, "Tagged", kind="tag", tag="t")
    assert (
        bulk({"action": "collection_add", "collection_id": tag["id"], "ids": ids}).status_code
        == 409
    )
    # a collection of another event matches nothing in this event's drive
    assert (
        client.get(f"/api/events/{eid}/assets", params={"collection_id": other["id"]}).json()[
            "total"
        ]
        == 0
    )


# ---- who may do what ---------------------------------------------------------------------------------
def test_collaborators_build_public_collections_but_never_decide_who_sees_a_photo(
    make_client, process
):
    owner, org, m = team_of(
        make_client,
        ("collaborator", "photographer"),
        permissions_by_role={
            "collaborator": ["albums.write", "assets.write"],
            "photographer": ["albums.write", "assets.visibility"],
        },
    )
    collab, info = m["collaborator"]
    photog, _ = m["photographer"]
    e = new_event(owner, "Assigned")
    eid = e["id"]
    ids = [add_photo(owner, eid, [i]) for i in range(3)]
    process()
    h = {H: org}
    pub, priv = _coll(owner, eid, "Public"), _coll(owner, eid, "Hidden", private=True)
    _put(owner, priv["id"], [ids[2]])
    uid = next(
        x.get("user_id", x.get("id"))
        for x in owner.get(f"/api/workspaces/{org}/members").json()
        if x["email"] == info["email"]
    )
    # not assigned to this event yet: nothing is reachable, not even its existence
    assert collab.get(f"/api/events/{eid}/collections", headers=h).status_code == 404
    assert _put(collab, pub["id"], ids[:1], headers=h).status_code == 404
    assert owner.post(f"/api/events/{eid}/team", json={"user_id": uid}).status_code < 300
    made = collab.post(f"/api/events/{eid}/collections", json={"title": "Mine"}, headers=h)
    assert made.status_code == 201
    assert _put(collab, made.json()["id"], ids[:2], headers=h).json()["changed"] == 2
    assert _put(collab, pub["id"], ids[:1], headers=h).json()["changed"] == 1
    assert collab.get(f"/api/events/{eid}/collections", headers=h).status_code == 200
    # ... but anything about a private collection, or making one public, is for writers only
    for call in (
        lambda: collab.post(
            f"/api/events/{eid}/collections", json={"title": "Secret", "private": True}, headers=h
        ),
        lambda: _put(collab, priv["id"], ids[:1], headers=h),
        lambda: collab.post(
            f"/api/collections/{priv['id']}/items/remove", json={"asset_ids": ids[2:]}, headers=h
        ),
        lambda: collab.patch(f"/api/collections/{priv['id']}", json={"private": False}, headers=h),
        lambda: collab.patch(f"/api/collections/{pub['id']}", json={"private": True}, headers=h),
        lambda: collab.delete(f"/api/collections/{pub['id']}", headers=h),
        lambda: collab.post(
            f"/api/events/{eid}/assets/bulk",
            json={"action": "collection_add", "collection_id": priv["id"], "ids": ids[:1]},
            headers=h,
        ),
    ):
        assert call().status_code in (403, 404)
    assert owner.get(f"/api/events/{eid}/collections").json()[1]["asset_count"] == 1  # unchanged
    r = collab.post(
        f"/api/events/{eid}/assets/bulk",
        json={"action": "collection_add", "collection_id": pub["id"], "ids": ids[1:2]},
        headers=h,
    )
    assert r.status_code == 200 and r.json()["succeeded"] == 1
    # a photographer is a workspace writer: private collections, privacy changes and deletion are theirs
    assert (
        photog.patch(f"/api/collections/{priv['id']}", json={"private": False}).status_code == 200
    )
    assert photog.delete(f"/api/collections/{made.json()['id']}").status_code == 204


def test_taking_a_tag_off_that_keeps_a_photo_private_is_for_writers_only(make_client, process):
    owner, org, m = team_of(
        make_client,
        ("collaborator",),
        permissions_by_role={"collaborator": ["assets.write"]},
    )
    collab, info = m["collaborator"]
    eid = new_event(owner, "Tags")["id"]
    ids = [add_photo(owner, eid, [i]) for i in range(2)]
    process()
    h = {H: org}
    _coll(owner, eid, "VIP", kind="tag", tag="vip", private=True)
    _tag(owner, ids[0], "vip", "rings")
    uid = next(
        x.get("user_id", x.get("id"))
        for x in owner.get(f"/api/workspaces/{org}/members").json()
        if x["email"] == info["email"]
    )
    owner.post(f"/api/events/{eid}/team", json={"user_id": uid})
    one = collab.patch(f"/api/assets/{ids[0]}", json={"tags": ["rings"]}, headers=h)
    assert one.status_code == 403  # would publish the photo
    bulk = collab.post(
        f"/api/events/{eid}/assets/bulk",
        json={"action": "tag_remove", "ids": ids[:1], "tags": ["VIP"]},
        headers=h,
    )
    assert bulk.status_code == 403
    assert (
        collab.patch(
            f"/api/assets/{ids[0]}", json={"tags": ["vip", "rings", "extra"]}, headers=h
        ).status_code
        == 200
    )
    assert (
        collab.patch(f"/api/assets/{ids[0]}", json={"tags": ["vip"]}, headers=h).status_code == 200
    )  # other tags: fine
    added = collab.post(  # adding the tag only restricts: allowed
        f"/api/events/{eid}/assets/bulk",
        json={"action": "tag_add", "ids": ids[1:], "tags": ["vip"]},
        headers=h,
    )
    assert added.status_code == 200 and added.json()["succeeded"] == 1
    assert (
        owner.patch(f"/api/assets/{ids[0]}", json={"tags": []}).status_code == 200
    )  # a writer may


def test_other_workspaces_and_strangers_cannot_see_or_change_collections(
    client, owner, make_client
):
    eid = new_event(client, "Mine")["id"]
    c = _coll(client, eid, "Mine")
    stranger = make_client()
    assert stranger.get(f"/api/events/{eid}/collections").status_code == 401  # not signed in
    register(stranger)
    for call in (
        lambda: stranger.get(f"/api/events/{eid}/collections"),
        lambda: stranger.post(f"/api/events/{eid}/collections", json={"title": "x"}),
        lambda: stranger.patch(f"/api/collections/{c['id']}", json={"title": "x"}),
        lambda: stranger.delete(f"/api/collections/{c['id']}"),
        lambda: _put(stranger, c["id"], [str(uuid.uuid4())]),
        lambda: stranger.post(
            f"/api/events/{eid}/grants", json={"kind": "invite", "collection_id": c["id"]}
        ),
    ):
        assert call().status_code == 404
    assert client.get(f"/api/events/{eid}/collections").json()[0]["title"] == "Mine"


def test_changes_are_audited_without_photo_content(client, db, world):
    client.patch(f"/api/collections/{world.pub['id']}", json={"title": "Family and friends"})
    client.patch(f"/api/collections/{world.pub['id']}", json={"private": True})
    client.delete(f"/api/collections/{world.vip['id']}")
    rows = db.execute(
        text(
            "SELECT action, meta::text FROM audit_event WHERE action LIKE 'collection.%' ORDER BY id"
        )
    ).all()
    actions = [r[0] for r in rows]
    for want in (
        "collection.create",
        "collection.items_add",
        "collection.update",
        "collection.privacy",
        "collection.delete",
    ):
        assert want in actions, want
    blob = " ".join(r[1] for r in rows).lower()
    assert "family and friends" not in blob and "vip" not in blob  # no titles, no tags
    assert str(world.ids[0]) not in blob  # no photo ids either
