"""Phase 15: the gallery design with its draft and published versions.

The promise under test: what a photographer edits changes only the DRAFT; guests (and the live links)
keep seeing the published look until it is published, and a gallery nobody ever designed looks exactly
as it did before this feature existed."""

from __future__ import annotations

import uuid
from types import SimpleNamespace

import pytest
from sqlalchemy import text

from app import gallery_design
from tests.conftest import new_event, register
from tests.guest_support import add_photo, create_grant, enter
from tests.test_phase8_workspace import H, team_of

CLASSIC = {
    "theme": "classic",
    "cover_layout": "full",
    "cover_x": 50,
    "cover_y": 50,
    "headline": None,
    "description": None,
    "heading_font": "theme",
    "body_font": "theme",
    "accent": None,
    "mode": "theme",
    "photo_layout": "grid",
    "photo_size": "medium",
    "photo_gap": "normal",
    "allow_layout_switch": True,
    "show_date": True,
    "show_location": True,
    "slideshow": True,
    "slideshow_seconds": 5,
    "allow_sharing": True,
    "featured_collection_ids": [],
}


def _url(eid):
    return f"/api/events/{eid}/design"


def _put(c, eid, expect=200, **body):
    r = c.put(_url(eid), json=body)
    assert r.status_code == expect, r.text
    return r.json()


def _publish(c, eid, expect=200):
    r = c.post(f"{_url(eid)}/publish")
    assert r.status_code == expect, r.text
    return r.json()


def _look(guest) -> dict:
    r = guest.get("/api/guest/session")
    assert r.status_code == 200, r.text
    return r.json()


@pytest.fixture
def gal(client, owner, make_client, process):
    """An event with three ready photos, a public and a private collection, and a live guest link."""
    ev = new_event(client, "Mehta wedding")
    eid = ev["id"]
    ids = [add_photo(client, eid, [i]) for i in range(3)]
    process()
    pub = client.post(f"/api/events/{eid}/collections", json={"title": "Family"}).json()
    priv = client.post(
        f"/api/events/{eid}/collections", json={"title": "Private", "private": True}
    ).json()
    client.put(f"/api/collections/{pub['id']}/items", json={"asset_ids": [ids[0]]})
    client.put(f"/api/collections/{priv['id']}/items", json={"asset_ids": [ids[2]]})
    wide = create_grant(client, eid)
    priv_link = create_grant(client, eid, collection_id=priv["id"])
    live = make_client()
    assert enter(live, wide).status_code == 200
    priv_guest = make_client()
    assert enter(priv_guest, priv_link).status_code == 200
    return SimpleNamespace(
        ev=ev, eid=eid, ids=ids, pub=pub, priv=priv, wide=wide, live=live, priv_guest=priv_guest
    )


# ---- nothing designed: today's look -----------------------------------------------------------------
def test_a_gallery_nobody_designed_keeps_the_classic_look_and_says_so(client, gal):
    state = client.get(_url(gal.eid)).json()
    assert state["status"] == "never_published" and state["published"] is None
    assert state["has_draft"] is False and state["has_previous"] is False and state["version"] == 0
    assert state["working"]["theme"] == "classic" and state["working"]["cover_layout"] == "full"
    session = _look(gal.live)
    assert session["design"] == CLASSIC
    assert set(session["design"]) == set(CLASSIC)  # no internal fields (no photo ids, no version)
    assert session["event"]["cover_url"].startswith("/api/guest/assets/")  # the old automatic cover


# ---- what a design may contain ----------------------------------------------------------------------
@pytest.mark.parametrize(
    "bad",
    [
        {"theme": "neon"},
        {"cover_layout": "wide"},
        {"cover_x": -1},
        {"cover_x": 101},
        {"cover_y": -5},
        {"cover_y": 150},
        {"photo_layout": "carousel"},
        {"heading_font": "Comic Sans"},
        {"body_font": "oswald"},  # a heading-only family
        {"mode": "auto"},
        {"accent": "red"},
        {"accent": "#12345"},
        {"accent": "#gggggg"},
        {"accent": "url(javascript:alert(1))"},
        {"headline": "x" * 121},
        {"description": "x" * 1501},
        {"slideshow_seconds": 2},
        {"slideshow_seconds": 11},
        {"featured_collection_ids": [str(uuid.uuid4()) for _ in range(7)]},
        {"v": 2},
        {"css": "body{display:none}"},  # unknown keys are refused, never ignored
        {"html": "<b>x</b>"},
        {"allow_sharing": "maybe"},
    ],
)
def test_a_design_is_refused_if_it_is_not_one_of_the_fixed_choices(client, gal, bad):
    _put(client, gal.eid, expect=422, **bad)
    assert client.get(_url(gal.eid)).json()["has_draft"] is False  # nothing was stored


def test_choices_are_normalised_and_text_stays_plain_text(client, gal):
    got = _put(
        client,
        gal.eid,
        theme="fine_art",
        accent="#7A4B2A",
        headline="  <script>alert(1)</script>  ",
        description="   ",
        featured_collection_ids=[gal.pub["id"], gal.priv["id"], gal.pub["id"]],
    )["working"]
    assert got["accent"] == "#7a4b2a"  # lower-cased
    assert got["headline"] == "<script>alert(1)</script>"  # trimmed, never interpreted
    assert got["description"] is None  # blank means "use the event's own"
    assert got["featured_collection_ids"] == [
        gal.pub["id"],
        gal.priv["id"],
    ]  # no repeats, order kept
    assert gallery_design.parse({"theme": "nope"}) == gallery_design.DEFAULT


def test_the_cover_and_featured_collections_must_belong_to_this_event(client, gal, process):
    other = new_event(client, "Elsewhere")
    foreign = add_photo(client, other["id"], [0])
    foreign_set = client.post(f"/api/events/{other['id']}/collections", json={"title": "X"}).json()
    process()
    for bad in (
        {"cover_asset_id": foreign},
        {"cover_asset_id": str(uuid.uuid4())},
        {"featured_collection_ids": [foreign_set["id"]]},
        {"featured_collection_ids": [str(uuid.uuid4())]},
    ):
        _put(client, gal.eid, expect=422, **bad)
    pending = add_photo(client, gal.eid, [4])  # uploaded, not processed yet
    _put(client, gal.eid, expect=422, cover_asset_id=pending)
    client.post(f"/api/events/{gal.eid}/assets/bulk", json={"action": "trash", "ids": [gal.ids[1]]})
    _put(client, gal.eid, expect=422, cover_asset_id=gal.ids[1])  # in the trash
    _put(client, gal.eid, cover_asset_id=gal.ids[0], featured_collection_ids=[gal.pub["id"]])


# ---- draft versus published --------------------------------------------------------------------------
def test_saving_changes_only_the_draft_until_it_is_published(client, gal):
    state = _put(
        client, gal.eid, theme="cinematic", headline="Aarav & Mira", photo_layout="masonry"
    )
    assert state["status"] == "draft" and state["has_draft"] and state["published"] is None
    assert state["working"]["theme"] == "cinematic" and state["draft_updated_at"]
    assert _look(gal.live)["design"] == CLASSIC  # the live link is untouched
    assert client.get(_url(gal.eid)).json()["working"]["headline"] == "Aarav & Mira"
    pub = _publish(client, gal.eid)
    assert pub["status"] == "published" and pub["version"] == 1 and pub["has_draft"] is False
    assert pub["published"]["theme"] == "cinematic" and pub["published_at"]
    live = _look(gal.live)["design"]
    assert (
        live["theme"] == "cinematic"
        and live["headline"] == "Aarav & Mira"
        and live["photo_layout"] == "masonry"
    )
    # a new draft on top of the published one does not touch what is live either
    _put(client, gal.eid, theme="modern_corporate")
    assert _look(gal.live)["design"]["theme"] == "cinematic"
    assert client.get(_url(gal.eid)).json()["status"] == "draft"
    # saving exactly what is published is not "unpublished changes"
    same = _put(client, gal.eid, theme="cinematic", headline="Aarav & Mira", photo_layout="masonry")
    assert same["status"] == "published"


def test_publish_discard_and_restore_have_clear_rules(client, gal):
    assert _publish(client, gal.eid, expect=409)  # nothing to publish
    assert (
        client.post(f"{_url(gal.eid)}/restore-previous").status_code == 409
    )  # nothing to go back to
    assert client.post(f"{_url(gal.eid)}/discard").json()["status"] == "never_published"  # harmless
    _put(client, gal.eid, theme="fine_art")
    assert client.post(f"{_url(gal.eid)}/discard").json()["has_draft"] is False
    assert _publish(client, gal.eid, expect=409)  # the draft is gone
    assert _look(gal.live)["design"] == CLASSIC

    _put(client, gal.eid, theme="fine_art")
    first = _publish(client, gal.eid)
    assert first["has_previous"] is True  # the look it replaced (the built-in one) can be restored
    _put(client, gal.eid, theme="wedding_editorial", cover_layout="split")
    second = _publish(client, gal.eid)
    assert second["version"] == 2
    assert _look(gal.live)["design"]["theme"] == "wedding_editorial"
    _put(client, gal.eid, theme="cinematic")  # a draft in progress while restoring
    back = client.post(f"{_url(gal.eid)}/restore-previous").json()
    assert back["version"] == 3 and back["published"]["theme"] == "fine_art"
    assert (
        back["has_draft"] is True and back["working"]["theme"] == "cinematic"
    )  # the draft is left alone
    assert (
        _look(gal.live)["design"]["theme"] == "fine_art"
        and _look(gal.live)["design"]["cover_layout"] == "full"
    )
    again = client.post(f"{_url(gal.eid)}/restore-previous").json()  # and it can be undone
    assert again["published"]["theme"] == "wedding_editorial"
    client.post(f"{_url(gal.eid)}/discard")
    _put(client, gal.eid)  # a plain default draft
    _publish(client, gal.eid)
    assert _look(gal.live)["design"] == CLASSIC


def test_the_first_publish_can_be_undone_back_to_the_built_in_look(client, gal):
    _put(client, gal.eid, theme="cinematic", mode="dark")
    _publish(client, gal.eid)
    assert _look(gal.live)["design"]["mode"] == "dark"
    r = client.post(f"{_url(gal.eid)}/restore-previous")
    assert r.status_code == 200 and r.json()["published"]["theme"] == "classic"
    assert _look(gal.live)["design"] == CLASSIC


def test_a_publish_is_refused_if_the_draft_points_at_a_photo_that_is_gone(client, gal):
    _put(client, gal.eid, cover_asset_id=gal.ids[1])
    client.post(f"/api/events/{gal.eid}/assets/bulk", json={"action": "trash", "ids": [gal.ids[1]]})
    r = client.post(f"{_url(gal.eid)}/publish")
    assert r.status_code == 422
    assert _look(gal.live)["design"] == CLASSIC  # nothing half-published


def test_one_event_design_never_touches_another(client, gal, make_client, process):
    other = new_event(client, "Another wedding")
    add_photo(client, other["id"], [0])
    process()
    g2 = create_grant(client, other["id"])
    guest2 = make_client()
    assert enter(guest2, g2).status_code == 200
    _put(client, gal.eid, theme="cinematic")
    _publish(client, gal.eid)
    assert _look(guest2)["design"] == CLASSIC
    assert client.get(_url(other["id"])).json()["status"] == "never_published"


# ---- the photographer's own preview ------------------------------------------------------------------
def test_a_preview_shows_the_draft_only_when_asked_to(client, gal):
    _put(client, gal.eid, theme="cinematic", headline="Draft headline")
    url = f"/api/events/{gal.eid}/guest-preview"
    out = client.post(url, json={"design": "draft"})
    assert out.status_code == 201 and out.json()["design"] == "draft"
    seen = _look(client)
    assert seen["design"]["theme"] == "cinematic" and seen["access"]["preview"] is True
    out = client.post(url, json={})
    assert out.json()["design"] == "published"  # the default is what guests really see
    assert _look(client)["design"] == CLASSIC
    out = client.post(url, json={"grant_id": gal.wide["id"], "design": "draft"})
    assert _look(client)["design"]["headline"] == "Draft headline"
    assert client.post(url, json={"design": "later"}).status_code == 422
    assert _look(gal.live)["design"] == CLASSIC  # the real guest never saw any of it


def test_a_draft_preview_with_nothing_drafted_shows_the_published_design(client, gal):
    _put(client, gal.eid, theme="fine_art")
    _publish(client, gal.eid)
    client.post(f"/api/events/{gal.eid}/guest-preview", json={"design": "draft"})
    assert _look(client)["design"]["theme"] == "fine_art"


# ---- a design can never make a photo visible to the wrong link -----------------------------------------
def test_the_design_cover_is_used_only_where_the_guest_may_see_that_photo(client, gal):
    cover = lambda g: _look(g)["event"]["cover_url"]
    wide_before = cover(gal.live)
    _put(client, gal.eid, cover_asset_id=gal.ids[1])
    assert cover(gal.live) == wide_before  # a draft changes nothing
    _publish(client, gal.eid)
    assert cover(gal.live) == f"/api/guest/assets/{gal.ids[1]}/preview"
    # a cover that lives in a private collection never shows on the event-wide link ...
    _put(client, gal.eid, cover_asset_id=gal.ids[2])
    _publish(client, gal.eid)
    assert gal.ids[2] not in cover(gal.live)
    # ... and shows on the link made for that collection
    assert cover(gal.priv_guest) == f"/api/guest/assets/{gal.ids[2]}/preview"
    # a hidden cover falls back instead of failing or leaking
    _put(client, gal.eid, cover_asset_id=gal.ids[1])
    _publish(client, gal.eid)
    client.post(f"/api/events/{gal.eid}/assets/bulk", json={"action": "hide", "ids": [gal.ids[1]]})
    c = cover(gal.live)
    assert c is not None and gal.ids[1] not in c


def test_featured_collections_reach_a_guest_only_if_that_guest_can_open_them(client, gal):
    _put(client, gal.eid, featured_collection_ids=[gal.priv["id"], gal.pub["id"]])
    _publish(client, gal.eid)
    assert _look(gal.live)["design"]["featured_collection_ids"] == [gal.pub["id"]]  # no private id
    assert _look(gal.priv_guest)["design"]["featured_collection_ids"] == [gal.priv["id"]]
    _put(client, gal.eid, featured_collection_ids=[gal.pub["id"], gal.priv["id"]])
    _publish(client, gal.eid)
    assert _look(gal.live)["design"]["featured_collection_ids"] == [gal.pub["id"]]


def test_a_stored_design_that_no_longer_validates_never_breaks_the_guest_page(client, gal, db):
    _put(client, gal.eid, theme="cinematic")
    _publish(client, gal.eid)
    db.execute(
        text("UPDATE gallery_design SET published = CAST(:p AS jsonb), draft = CAST(:p AS jsonb)"),
        {"p": '{"v": 1, "theme": "removed_theme", "css": "x"}'},
    )
    db.commit()
    assert _look(gal.live)["design"] == CLASSIC
    state = client.get(_url(gal.eid))
    assert state.status_code == 200 and state.json()["working"]["theme"] == "classic"


# ---- who may design ------------------------------------------------------------------------------------
def test_designing_is_for_workspace_writers_in_their_own_workspace(make_client):
    owner, org, m = team_of(
        make_client,
        ("admin", "photographer", "collaborator"),
        permissions_by_role={
            "admin": ["design.manage"],
            "photographer": ["design.manage"],
        },
    )
    eid = new_event(owner, "Design")["id"]
    h = {H: org}
    for role in ("admin", "photographer"):
        c, _ = m[role]
        assert c.get(_url(eid), headers=h).status_code == 200, role
        assert c.put(_url(eid), json={"theme": "fine_art"}, headers=h).status_code == 200, role
        assert c.post(f"{_url(eid)}/publish", headers=h).status_code == 200, role
    collab, info = m["collaborator"]
    uid = next(
        x.get("user_id", x.get("id"))
        for x in owner.get(f"/api/workspaces/{org}/members").json()
        if x["email"] == info["email"]
    )
    assert owner.post(f"/api/events/{eid}/team", json={"user_id": uid}).status_code < 300
    for call in (
        lambda: collab.get(_url(eid), headers=h),
        lambda: collab.put(_url(eid), json={"theme": "cinematic"}, headers=h),
        lambda: collab.post(f"{_url(eid)}/publish", headers=h),
        lambda: collab.post(f"{_url(eid)}/discard", headers=h),
        lambda: collab.post(f"{_url(eid)}/restore-previous", headers=h),
    ):
        assert call().status_code in (
            403,
            404,
        )  # assigned or not, publishing the look is not theirs
    stranger = make_client()
    assert stranger.get(_url(eid)).status_code == 401
    register(stranger)
    assert stranger.get(_url(eid)).status_code == 404
    assert stranger.put(_url(eid), json={"theme": "cinematic"}).status_code == 404
    assert owner.get(_url(eid)).json()["published"]["theme"] == "fine_art"


def test_the_audit_trail_records_that_a_design_changed_but_not_what_it_says(client, gal, db):
    _put(client, gal.eid, theme="fine_art", headline="Secret headline text", accent="#123456")
    _publish(client, gal.eid)
    _put(client, gal.eid, theme="cinematic")
    client.post(f"{_url(gal.eid)}/discard")
    client.post(f"{_url(gal.eid)}/restore-previous")
    rows = db.execute(
        text("SELECT action, meta::text FROM audit_event WHERE action LIKE 'design.%' ORDER BY id")
    ).all()
    assert [r[0] for r in rows] == [
        "design.draft_saved",
        "design.publish",
        "design.draft_saved",
        "design.discard",
        "design.restore",
    ]
    blob = " ".join(r[1] for r in rows).lower()
    for secret in ("secret headline", "123456", "fine_art", "cinematic", gal.ids[0]):
        assert secret not in blob


def test_cover_focal_point_saves_in_draft_and_reaches_guests_on_publish(client, gal):
    draft = _put(client, gal.eid, cover_asset_id=gal.ids[0], cover_x=25, cover_y=15)
    assert draft["working"]["cover_x"] == 25 and draft["working"]["cover_y"] == 15
    assert _look(gal.live)["design"]["cover_x"] == 50
    assert _look(gal.live)["design"]["cover_y"] == 50
    _publish(client, gal.eid)
    live = _look(gal.live)["design"]
    assert live["cover_x"] == 25 and live["cover_y"] == 15
