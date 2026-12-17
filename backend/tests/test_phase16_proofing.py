"""Phase 16: client proofing - the studio creates a proofing, invites clients (a private link each),
each client selects / marks Maybe / rejects / favourites / notes photos, submits, and the studio
approves or reopens.

Server rules only; the screens are covered by the portal tests. Every photo is a synthetic JPEG."""

from __future__ import annotations

import threading
import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from sqlalchemy import select, text

from app.models import AuditEvent, ProofClient, ProofSelection, ProofSubmission
from tests.conftest import new_event
from tests.guest_support import add_photo, create_grant, enter
from tests.test_phase8_workspace import H, org_of, team_of


def _in(hours: float = 24) -> str:
    return (datetime.now(UTC) + timedelta(hours=hours)).isoformat()


@pytest.fixture
def world(client, owner, make_client, process):
    """One event with eight ready photos IMG_001.jpg ... IMG_008.jpg and a proofing that wants
    between 3 and 5 of them."""
    ev = new_event(client, "Mehta wedding")
    eid = ev["id"]
    ids = [add_photo(client, eid, [i % 5], name=f"IMG_{i:03d}.jpg") for i in range(1, 9)]
    process()
    w = SimpleNamespace(client=client, make_client=make_client, process=process, eid=eid, ids=ids)
    w.proofing = _proofing(client, eid, min_select=3, max_select=5)
    w.pid = w.proofing["id"]
    return w


# ---- helpers -------------------------------------------------------------------------------------
def _proofing(c, eid, expect=201, headers=None, **body):
    r = c.post(
        f"/api/events/{eid}/proofings",
        json={"title": "Wedding selection", **body},
        headers=headers or {},
    )
    assert r.status_code == expect, r.text
    return r.json()


def _invite(c, pid, name="Asha", expect=201, headers=None, **body):
    r = c.post(f"/api/proofings/{pid}/clients", json={"name": name, **body}, headers=headers or {})
    assert r.status_code == expect, r.text
    return r.json()


def _enter(make_client, created, password=None):
    g = make_client()
    r = enter(g, created, password)
    assert r.status_code == 200, r.text
    return g


def _client_and_guest(w, name="Asha", **body):
    created = _invite(w.client, w.pid, name, **body)
    return created, _enter(w.make_client, created)


def _mark(g, asset_id, expect=200, **body):
    r = g.put(f"/api/guest/proofing/marks/{asset_id}", json=body)
    assert r.status_code == expect, r.text
    return r.json()


def _select(g, ids):
    for i in ids:
        _mark(g, i, choice="selected")


def _code(r) -> str:
    d = r.json()["detail"]
    return d["code"] if isinstance(d, dict) else d


def _state(g) -> dict:
    r = g.get("/api/guest/proofing")
    assert r.status_code == 200, r.text
    return r.json()


def _studio_client(c, pid, cid) -> dict:
    r = c.get(f"/api/proofings/{pid}")
    assert r.status_code == 200, r.text
    return next(x for x in r.json()["clients"] if x["id"] == cid)


def _audit(db, action: str) -> list[AuditEvent]:
    db.expire_all()
    return list(db.scalars(select(AuditEvent).where(AuditEvent.action == action)))


def _count(db, table: str) -> int:
    db.expire_all()
    return db.execute(text(f"SELECT count(*) FROM {table}")).scalar()


# ---- creating and changing a proofing --------------------------------------------------------------
def test_a_proofing_is_created_with_its_rules_and_listed(world):
    p = world.proofing
    assert p["title"] == "Wedding selection" and p["min_select"] == 3 and p["max_select"] == 5
    assert p["total_photos"] == 8 and p["clients"] == [] and p["completion_percent"] is None
    assert p["album_id"] is None and p["collection_id"] is None and p["deadline_passed"] is False
    listed = world.client.get(f"/api/events/{world.eid}/proofings").json()
    assert [x["id"] for x in listed] == [world.pid]
    assert world.client.get(f"/api/proofings/{world.pid}").json()["id"] == world.pid


def test_creating_a_proofing_checks_its_input(world):
    c, eid = world.client, world.eid
    bad = [
        {"min_select": 6, "max_select": 5},
        {"min_select": 0},
        {"title": "  "},
        {"album_id": str(uuid.uuid4()), "collection_id": str(uuid.uuid4())},
        {"deadline_at": "2030-01-01T10:00:00"},  # no time zone
        {"surprise": True},
    ]
    for body in bad:
        assert c.post(f"/api/events/{eid}/proofings", json={"title": "x", **body}).status_code == 422
    assert _proofing(c, eid, expect=422, deadline_at=_in(-1)) is not None
    assert _proofing(c, eid, expect=422, link_expires_at=_in(-1)) is not None
    assert _proofing(c, eid, expect=404, album_id=str(uuid.uuid4())) is not None
    assert _proofing(c, eid, expect=404, collection_id=str(uuid.uuid4())) is not None
    # an album of another event is not this event's album
    other = new_event(c, "Other event")
    foreign = c.post(f"/api/events/{other['id']}/albums", json={"title": "Elsewhere"}).json()
    assert _proofing(c, eid, expect=404, album_id=foreign["id"]) is not None


def test_at_most_twenty_proofings_per_event_and_twenty_clients_each(client, owner, process):
    ev = new_event(client, "Caps")
    add_photo(client, ev["id"], [0])
    process()
    first = _proofing(client, ev["id"])
    for _ in range(19):
        _proofing(client, ev["id"])
    assert client.post(f"/api/events/{ev['id']}/proofings", json={"title": "21st"}).status_code == 409
    for n in range(20):
        _invite(client, first["id"], f"Client {n}")
    r = client.post(f"/api/proofings/{first['id']}/clients", json={"name": "One too many"})
    assert r.status_code == 409


def test_changing_a_proofing_only_changes_what_is_sent(world):
    c = world.client
    r = c.patch(f"/api/proofings/{world.pid}", json={"title": "Final round"})
    assert r.status_code == 200
    assert r.json()["title"] == "Final round" and r.json()["min_select"] == 3
    assert c.patch(f"/api/proofings/{world.pid}", json={"min_select": 6}).status_code == 422
    assert c.patch(f"/api/proofings/{world.pid}", json={"max_select": 2}).status_code == 422
    assert c.patch(f"/api/proofings/{world.pid}", json={"title": None}).status_code == 422
    assert c.patch(f"/api/proofings/{world.pid}", json={"album_id": None}).status_code == 422
    ok = c.patch(f"/api/proofings/{world.pid}", json={"min_select": None, "max_select": 8})
    assert ok.status_code == 200 and ok.json()["min_select"] is None and ok.json()["max_select"] == 8


def test_download_and_expiry_rules_reach_the_links_already_handed_out(world, db):
    created, g = _client_and_guest(world)
    assert g.get("/api/guest/session").json()["can_download"] is False
    r = world.client.patch(f"/api/proofings/{world.pid}", json={"can_download": True})
    assert r.status_code == 200
    assert g.get("/api/guest/session").json()["can_download"] is True
    assert _state(g)["can_download"] is True
    soon = _in(48)
    world.client.patch(f"/api/proofings/{world.pid}", json={"link_expires_at": soon})
    grants = {x["id"]: x for x in world.client.get(f"/api/events/{world.eid}/grants").json()}
    assert grants[created["grant_id"]]["expires_at"] is not None


def test_an_archived_event_takes_no_new_proofing_or_client(world):
    assert world.client.patch(f"/api/events/{world.eid}", json={"state": "archived"}).status_code == 200
    assert world.client.post(f"/api/events/{world.eid}/proofings", json={"title": "x"}).status_code == 409
    assert world.client.post(f"/api/proofings/{world.pid}/clients", json={"name": "A"}).status_code == 409


# ---- who may do what ---------------------------------------------------------------------------------
def _uid(owner, org, email) -> str:
    return next(
        x.get("user_id", x.get("id"))
        for x in owner.get(f"/api/workspaces/{org}/members").json()
        if x["email"] == email
    )


def test_permissions_writers_manage_assigned_collaborators_only_look(make_client, process):
    owner, org, m = team_of(
        make_client,
        ("admin", "photographer", "collaborator", "organizer"),
        permissions_by_role={
            "admin": ["proofing.view", "proofing.manage"],
            "photographer": ["proofing.view", "proofing.manage"],
            "organizer": ["proofing.view", "proofing.manage"],
            "collaborator": ["proofing.view"],
        },
    )
    h = {H: org}
    e = new_event(owner, "Roles")
    eid = e["id"]
    add_photo(owner, eid, [0])
    process()
    pid = _proofing(owner, eid)["id"]
    cid = _invite(owner, pid)["id"]
    # workspace writers manage proofings from the start
    for role in ("admin", "photographer"):
        c, _ = m[role]
        assert c.get(f"/api/events/{eid}/proofings", headers=h).status_code == 200
        assert _proofing(c, eid, headers=h, title=f"By {role}")["title"] == f"By {role}"
    # an editor / organiser who is not on this event cannot even tell that it exists
    for role in ("collaborator", "organizer"):
        c, _ = m[role]
        assert c.get(f"/api/events/{eid}/proofings", headers=h).status_code == 404
        assert c.get(f"/api/proofings/{pid}", headers=h).status_code == 404
    for role in ("collaborator", "organizer"):
        c, info = m[role]
        assert owner.post(
            f"/api/events/{eid}/team", json={"user_id": _uid(owner, org, info["email"])}
        ).status_code < 300
    collab, _ = m["collaborator"]
    org_c, _ = m["organizer"]
    # the editor can look and export, nothing else
    assert collab.get(f"/api/events/{eid}/proofings", headers=h).status_code == 200
    assert collab.get(f"/api/proofings/{pid}/review", headers=h).status_code == 200
    assert collab.get(f"/api/proofings/{pid}/export?format=csv", headers=h).status_code == 200
    assert collab.get(f"/api/proofings/{pid}/export/check", headers=h).status_code == 200
    for call in (
        lambda: collab.post(f"/api/events/{eid}/proofings", json={"title": "x"}, headers=h),
        lambda: collab.patch(f"/api/proofings/{pid}", json={"title": "y"}, headers=h),
        lambda: collab.delete(f"/api/proofings/{pid}", headers=h),
        lambda: collab.post(f"/api/proofings/{pid}/clients", json={"name": "z"}, headers=h),
        lambda: collab.delete(f"/api/proofings/{pid}/clients/{cid}", headers=h),
        lambda: collab.post(f"/api/proofings/{pid}/clients/{cid}/approve", headers=h),
        lambda: collab.post(f"/api/proofings/{pid}/clients/{cid}/reopen", json={}, headers=h),
    ):
        assert call().status_code == 403
    # the organiser manages
    made = _proofing(org_c, eid, headers=h, title="By the organiser")
    assert org_c.post(f"/api/proofings/{made['id']}/clients", json={"name": "Z"}, headers=h).status_code == 201
    assert org_c.delete(f"/api/proofings/{made['id']}", headers=h).status_code == 204


def test_another_workspace_never_sees_a_proofing(world, make_client):
    stranger = make_client()
    from tests.conftest import register

    register(stranger)
    assert stranger.get(f"/api/events/{world.eid}/proofings").status_code == 404
    assert stranger.get(f"/api/proofings/{world.pid}").status_code == 404
    assert stranger.get(f"/api/proofings/{world.pid}/review").status_code == 404
    assert stranger.get(f"/api/proofings/{world.pid}/export").status_code == 404
    assert stranger.post(f"/api/proofings/{world.pid}/clients", json={"name": "x"}).status_code == 404


def test_studio_routes_need_a_login(world, make_client):
    anon = make_client()
    for method, url in (
        ("get", f"/api/events/{world.eid}/proofings"),
        ("get", f"/api/proofings/{world.pid}"),
        ("get", f"/api/proofings/{world.pid}/review"),
        ("get", f"/api/proofings/{world.pid}/export"),
        ("post", f"/api/proofings/{world.pid}/clients"),
    ):
        assert getattr(anon, method)(url).status_code == 401, url


# ---- inviting clients ----------------------------------------------------------------------------------
def test_each_client_gets_a_private_link_shown_once(world):
    a = _invite(world.client, world.pid, "Asha", email="Asha@Example.com")
    assert a["token"] and a["path"] == f"/g/{a['token']}" and a["url"].endswith(a["path"])
    assert a["email"] == "asha@example.com" and a["state"] == "open" and a["link"] == "active"
    assert a["display_state"] == "not_opened" and a["needed"] == 3 and a["percent"] == 0
    got = world.client.get(f"/api/proofings/{world.pid}").json()["clients"][0]
    assert "token" not in got and "path" not in got and "url" not in got
    shared = {x["id"]: x for x in world.client.get(f"/api/events/{world.eid}/grants").json()}
    g = shared[a["grant_id"]]
    assert g["proofing_title"] == "Wedding selection" and g["proof_client"] == "Asha"
    assert "token" not in g
    b = _invite(world.client, world.pid, "Bimal")
    assert b["token"] != a["token"] and b["grant_id"] != a["grant_id"]


def test_a_client_link_can_carry_a_password(world):
    r = world.client.post(
        f"/api/proofings/{world.pid}/clients", json={"name": "Chitra", "kind": "password"}
    )
    assert r.status_code in (400, 422)  # a password link needs a password
    created = _invite(world.client, world.pid, "Chitra", kind="password", password="a long enough secret")
    g = world.make_client()
    assert enter(g, created).status_code in (401, 403, 422)
    assert enter(g, created, "a long enough secret").status_code == 200
    assert _state(g)["client_name"] == "Chitra"


def test_a_client_sees_their_proofing_and_the_photos_it_covers(world):
    created, g = _client_and_guest(world)
    s = _state(g)
    assert s["title"] == "Wedding selection" and s["client_name"] == "Asha"
    assert s["min_select"] == 3 and s["max_select"] == 5 and s["total_photos"] == 8
    assert s["state"] == "open" and s["round"] == 1 and s["lock_reason"] is None
    assert s["counts"]["selected"] == 0 and s["needed"] == 3 and s["can_submit"] is False
    assert g.get("/api/guest/session").json()["proofing"] == {
        "id": world.pid,
        "title": "Wedding selection",
        "state": "open",
    }
    seen = {i["id"] for i in g.get("/api/guest/assets", params={"limit": 50}).json()["items"]}
    assert seen == set(world.ids)
    # opening the page is recorded for the studio
    assert _studio_client(world.client, world.pid, created["id"])["opened_at"] is not None


def test_an_ordinary_link_is_not_a_proofing(world):
    ordinary = create_grant(world.client, world.eid)
    g = _enter(world.make_client, ordinary)
    assert g.get("/api/guest/proofing").status_code == 404
    assert g.get("/api/guest/proofing/marks").status_code == 404
    assert _mark(g, world.ids[0], expect=404, choice="selected")
    assert g.post("/api/guest/proofing/submit", json={}).status_code == 404
    assert g.get("/api/guest/session").json()["proofing"] is None


def test_guest_proofing_routes_need_a_guest_session(world, make_client):
    anon = make_client()
    assert anon.get("/api/guest/proofing").status_code == 401
    assert anon.put(f"/api/guest/proofing/marks/{world.ids[0]}", json={"choice": "selected"}).status_code == 401
    assert anon.post("/api/guest/proofing/submit", json={}).status_code == 401


# ---- marking photos ----------------------------------------------------------------------------------
def test_a_client_selects_maybes_rejects_favourites_and_notes(world):
    _, g = _client_and_guest(world)
    a, b, c, d = world.ids[:4]
    r = _mark(g, a, choice="selected")
    assert r["mark"] == {"asset_id": a, "choice": "selected", "favorite": False, "note": None}
    assert r["progress"]["counts"]["selected"] == 1 and r["progress"]["needed"] == 2
    assert r["progress"]["percent"] == 33
    _mark(g, b, choice="maybe")
    _mark(g, c, choice="rejected")
    _mark(g, d, favorite=True)
    _mark(g, a, note="Please brighten the faces")
    marks = {m["asset_id"]: m for m in g.get("/api/guest/proofing/marks").json()}
    assert marks[a] == {"asset_id": a, "choice": "selected", "favorite": False, "note": "Please brighten the faces"}
    assert marks[b]["choice"] == "maybe" and marks[c]["choice"] == "rejected"
    assert marks[d] == {"asset_id": d, "choice": None, "favorite": True, "note": None}
    k = _state(g)["counts"]
    assert k == {"selected": 1, "maybe": 1, "rejected": 1, "favorites": 1, "noted": 1}


def test_only_the_fields_that_are_sent_change_and_an_empty_mark_disappears(world, db):
    _, g = _client_and_guest(world)
    a = world.ids[0]
    _mark(g, a, choice="selected", favorite=True, note="crop tighter")
    _mark(g, a, choice="maybe")  # the favourite and the note stay
    m = g.get("/api/guest/proofing/marks").json()[0]
    assert m["choice"] == "maybe" and m["favorite"] is True and m["note"] == "crop tighter"
    _mark(g, a, choice=None)  # clears only the choice
    assert g.get("/api/guest/proofing/marks").json()[0]["choice"] is None
    _mark(g, a, favorite=False)
    _mark(g, a, note="")
    r = _mark(g, a, choice=None)
    assert r["mark"] is None and g.get("/api/guest/proofing/marks").json() == []
    assert _count(db, "proof_selection") == 0  # nothing left behind
    assert g.put(f"/api/guest/proofing/marks/{a}", json={}).status_code == 422
    assert g.put(f"/api/guest/proofing/marks/{a}", json={"choice": "love"}).status_code == 422
    assert g.put(f"/api/guest/proofing/marks/{a}", json={"favorite": None}).status_code == 422
    assert g.put(f"/api/guest/proofing/marks/{a}", json={"owner": 1}).status_code == 422


def test_a_note_is_plain_text_of_at_most_500_characters(world):
    _, g = _client_and_guest(world)
    a = world.ids[0]
    r = _mark(g, a, note="  line one\x00\x07\ttab\n\n\n\nline two <b>bold</b>  ")
    assert r["mark"]["note"] == "line one tab\n\nline two <b>bold</b>"  # control characters gone
    _mark(g, a, note="x" * 500)
    assert g.put(f"/api/guest/proofing/marks/{a}", json={"note": "x" * 501}).status_code == 422
    assert g.get("/api/guest/proofing/marks").json()[0]["note"] == "x" * 500


def test_the_maximum_holds_and_changing_a_choice_makes_room(world):
    _, g = _client_and_guest(world)
    first = world.ids[:5]
    _select(g, first)
    r = g.put(f"/api/guest/proofing/marks/{world.ids[5]}", json={"choice": "selected"})
    assert r.status_code == 409 and _code(r) == "max_reached"
    assert r.json()["detail"]["maximum"] == 5
    _mark(g, first[0], choice="selected")  # already selected: no change, no refusal
    _mark(g, world.ids[5], choice="maybe")  # Maybe and Rejected are not limited
    _mark(g, world.ids[6], choice="rejected")
    _mark(g, first[0], choice="maybe")  # frees a place
    _mark(g, world.ids[5], choice="selected")
    assert _state(g)["counts"]["selected"] == 5


def test_two_tabs_cannot_pass_the_maximum_together(world):
    world.client.patch(f"/api/proofings/{world.pid}", json={"max_select": 3, "min_select": None})
    created = _invite(world.client, world.pid)
    tabs = [_enter(world.make_client, created) for _ in range(6)]
    barrier = threading.Barrier(len(tabs))
    results: list[int] = []

    def go(g, asset_id):
        barrier.wait()
        results.append(
            g.put(f"/api/guest/proofing/marks/{asset_id}", json={"choice": "selected"}).status_code
        )

    threads = [threading.Thread(target=go, args=(g, a)) for g, a in zip(tabs, world.ids, strict=False)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(results) == [200, 200, 200, 409, 409, 409]
    assert _state(tabs[0])["counts"]["selected"] == 3


def test_a_client_can_only_mark_photos_their_link_can_show(world):
    _, g = _client_and_guest(world)
    assert _mark(g, str(uuid.uuid4()), expect=404, choice="selected")
    other = new_event(world.client, "Another event")
    stray = add_photo(world.client, other["id"], [1])
    world.process()
    assert _mark(g, stray, expect=404, choice="selected")
    assert g.get("/api/guest/proofing/marks").json() == []


def test_a_photo_hidden_or_trashed_leaves_the_count_and_the_marks(world):
    _, g = _client_and_guest(world)
    _select(g, world.ids[:4])
    assert _state(g)["counts"]["selected"] == 4
    assert world.client.patch(f"/api/assets/{world.ids[0]}", json={"hidden": True}).status_code == 200
    assert world.client.post(f"/api/assets/{world.ids[1]}/trash").status_code in (200, 204)
    s = _state(g)
    assert s["counts"]["selected"] == 2 and s["total_photos"] == 6 and s["needed"] == 1
    assert {m["asset_id"] for m in g.get("/api/guest/proofing/marks").json()} == set(world.ids[2:4])
    assert _mark(g, world.ids[0], expect=404, choice="selected")
    r = g.post("/api/guest/proofing/submit", json={})
    assert r.status_code == 409 and _code(r) == "below_minimum"  # only the two visible ones count


# ---- which photos a proofing covers -----------------------------------------------------------------
def test_a_proofing_for_one_album_covers_only_that_album(world):
    c = world.client
    alb = c.post(f"/api/events/{world.eid}/albums", json={"title": "Ceremony"}).json()
    inside = add_photo(c, world.eid, [2], album_id=alb["id"], name="IN_001.jpg")
    world.process()
    p = _proofing(c, world.eid, title="Ceremony only", album_id=alb["id"])
    assert p["total_photos"] == 1 and p["album_title"] == "Ceremony"
    created = _invite(c, p["id"])
    g = _enter(world.make_client, created)
    _mark(g, inside, choice="selected")
    assert _mark(g, world.ids[0], expect=404, choice="selected")  # a photo of another album


def test_a_private_collection_stays_out_of_an_event_wide_proofing_but_not_its_own(world):
    c = world.client
    private = c.post(
        f"/api/events/{world.eid}/collections", json={"title": "Family only", "private": True}
    ).json()
    assert c.put(
        f"/api/collections/{private['id']}/items", json={"asset_ids": world.ids[:2]}
    ).status_code == 200
    # the event-wide proofing (the fixture's) no longer offers the two private photos
    _, g = _client_and_guest(world)
    assert _state(g)["total_photos"] == 6
    assert _mark(g, world.ids[0], expect=404, choice="selected")
    own = _proofing(c, world.eid, title="Family choice", collection_id=private["id"])
    assert own["total_photos"] == 2 and own["collection_title"] == "Family only"
    g2 = _enter(world.make_client, _invite(c, own["id"]))
    _mark(g2, world.ids[0], choice="selected")
    assert _mark(g2, world.ids[5], expect=404, choice="selected")


def test_an_album_or_collection_a_proofing_uses_cannot_be_deleted(world):
    c = world.client
    alb = c.post(f"/api/events/{world.eid}/albums", json={"title": "Reception"}).json()
    coll = c.post(f"/api/events/{world.eid}/collections", json={"title": "Best"}).json()
    pa = _proofing(c, world.eid, title="By album", album_id=alb["id"])
    pc = _proofing(c, world.eid, title="By collection", collection_id=coll["id"])
    r = c.delete(f"/api/albums/{alb['id']}")
    assert r.status_code == 409 and "By album" in r.json()["detail"]
    r = c.delete(f"/api/collections/{coll['id']}")
    assert r.status_code == 409 and "By collection" in r.json()["detail"]
    assert c.delete(f"/api/proofings/{pa['id']}").status_code == 204
    assert c.delete(f"/api/proofings/{pc['id']}").status_code == 204
    assert c.delete(f"/api/albums/{alb['id']}").status_code in (200, 204)
    assert c.delete(f"/api/collections/{coll['id']}").status_code in (200, 204)


def test_a_photographers_preview_looks_but_never_marks(world):
    created, _ = _client_and_guest(world)
    owner = world.client
    assert owner.post(f"/api/events/{world.eid}/guest-preview", json={}).status_code == 201
    r = owner.put(f"/api/guest/proofing/marks/{world.ids[0]}", json={"choice": "selected"})
    assert r.status_code == 403
    assert owner.post("/api/guest/proofing/submit", json={}).status_code == 403
    assert owner.get("/api/guest/proofing").status_code == 404  # a preview is not a client
    assert _studio_client(owner, world.pid, created["id"])["counts"]["selected"] == 0


# ---- submitting, approving, reopening ----------------------------------------------------------------
def test_submitting_needs_a_selection_inside_the_minimum_and_maximum(world):
    created, g = _client_and_guest(world)
    r = g.post("/api/guest/proofing/submit", json={})
    assert r.status_code == 409 and _code(r) == "nothing_selected"
    _select(g, world.ids[:2])
    r = g.post("/api/guest/proofing/submit", json={})
    assert r.status_code == 409 and _code(r) == "below_minimum"
    assert r.json()["detail"]["needed"] == 1 and "1 more photo" in r.json()["detail"]["message"]
    assert _state(g)["can_submit"] is False
    _mark(g, world.ids[2], choice="selected")
    assert _state(g)["can_submit"] is True
    # the studio lowers the maximum below what the client already chose
    world.client.patch(f"/api/proofings/{world.pid}", json={"max_select": 2, "min_select": None})
    r = g.post("/api/guest/proofing/submit", json={})
    assert r.status_code == 409 and _code(r) == "above_maximum"
    assert _state(g)["can_submit"] is False
    world.client.patch(f"/api/proofings/{world.pid}", json={"max_select": 5})
    r = g.post("/api/guest/proofing/submit", json={"note": "Thank you!"})
    assert r.status_code == 200
    s = r.json()
    assert s["state"] == "submitted" and s["lock_reason"] == "submitted" and s["submitted_at"]
    assert s["counts"]["selected"] == 3 and s["can_submit"] is False
    assert _studio_client(world.client, world.pid, created["id"])["client_note"] == "Thank you!"


def test_a_submitted_selection_is_frozen_until_the_studio_reopens_it(world):
    _, g = _client_and_guest(world)
    _select(g, world.ids[:3])
    assert g.post("/api/guest/proofing/submit", json={}).status_code == 200
    r = g.put(f"/api/guest/proofing/marks/{world.ids[3]}", json={"choice": "selected"})
    assert r.status_code == 409 and _code(r) == "locked" and r.json()["detail"]["state"] == "submitted"
    assert g.put(f"/api/guest/proofing/marks/{world.ids[0]}", json={"choice": "rejected"}).status_code == 409
    assert g.post("/api/guest/proofing/submit", json={}).status_code == 409
    assert _state(g)["counts"]["selected"] == 3
    # reading still works
    assert len(g.get("/api/guest/proofing/marks").json()) == 3


def test_the_submission_is_frozen_with_the_photo_ids_and_names(world, db):
    created, g = _client_and_guest(world)
    _select(g, world.ids[:3])
    _mark(g, world.ids[0], note="soften")
    g.post("/api/guest/proofing/submit", json={})
    db.expire_all()
    sub = db.scalar(select(ProofSubmission).where(ProofSubmission.client_id == uuid.UUID(created["id"])))
    assert sub.round == 1 and sub.selected_count == 3 and sub.resolution is None
    assert {s["asset_id"] for s in sub.snapshot} == set(world.ids[:3])
    by_id = {s["asset_id"]: s for s in sub.snapshot}
    assert by_id[world.ids[0]] == {"asset_id": world.ids[0], "filename": "IMG_001.jpg", "note": "soften"}


def test_the_studio_approves_a_submitted_selection(world):
    created, g = _client_and_guest(world)
    cid = created["id"]
    base = f"/api/proofings/{world.pid}/clients/{cid}"
    assert world.client.post(f"{base}/approve").status_code == 409  # nothing submitted yet
    _select(g, world.ids[:3])
    g.post("/api/guest/proofing/submit", json={})
    r = world.client.post(f"{base}/approve")
    assert r.status_code == 200 and r.json()["state"] == "approved" and r.json()["approved_at"]
    s = _state(g)
    assert s["state"] == "approved" and s["lock_reason"] == "approved"
    assert g.put(f"/api/guest/proofing/marks/{world.ids[4]}", json={"choice": "selected"}).status_code == 409
    assert world.client.post(f"{base}/approve").status_code == 409  # only from submitted
    assert world.client.get(f"/api/proofings/{world.pid}").json()["completion_percent"] == 100


def test_reopening_starts_another_round_with_the_studios_note(world, db):
    created, g = _client_and_guest(world)
    cid = created["id"]
    base = f"/api/proofings/{world.pid}/clients/{cid}"
    assert world.client.post(f"{base}/reopen", json={}).status_code == 409  # already open
    _select(g, world.ids[:3])
    g.post("/api/guest/proofing/submit", json={})
    r = world.client.post(f"{base}/reopen", json={"note": "Please add two group photos"})
    assert r.status_code == 200
    out = r.json()
    assert out["state"] == "open" and out["round"] == 2 and out["display_state"] == "reopened"
    assert out["reopen_note"] == "Please add two group photos"
    s = _state(g)
    assert s["state"] == "open" and s["round"] == 2 and s["reopen_note"] == "Please add two group photos"
    assert s["counts"]["selected"] == 3  # their choices are still there
    _mark(g, world.ids[3], choice="selected")
    _mark(g, world.ids[0], choice="maybe")
    _mark(g, world.ids[4], choice="selected")
    assert g.post("/api/guest/proofing/submit", json={}).status_code == 200
    assert world.client.post(f"{base}/approve").status_code == 200
    assert world.client.post(f"{base}/reopen", json={}).status_code == 200  # approved can be reopened too
    assert _state(g)["round"] == 3
    db.expire_all()
    subs = list(
        db.scalars(
            select(ProofSubmission)
            .where(ProofSubmission.client_id == uuid.UUID(cid))
            .order_by(ProofSubmission.round)
        )
    )
    assert [(s.round, s.selected_count, s.resolution) for s in subs] == [
        (1, 3, "reopened"),
        (2, 4, "reopened"),
    ]
    assert {s["asset_id"] for s in subs[0].snapshot} == set(world.ids[:3])  # round 1 stays as it was
    assert world.client.post(f"{base}/reopen", json={"note": "x" * 301}).status_code == 422


def test_the_state_the_studio_sees_follows_the_client(world):
    created = _invite(world.client, world.pid)
    cid = created["id"]
    seen = lambda: _studio_client(world.client, world.pid, cid)["display_state"]
    assert seen() == "not_opened"
    g = _enter(world.make_client, created)
    assert seen() == "not_opened"  # signing in is not opening the proofing
    _state(g)
    assert seen() == "in_progress"
    _select(g, world.ids[:3])
    g.post("/api/guest/proofing/submit", json={})
    assert seen() == "submitted"
    world.client.post(f"/api/proofings/{world.pid}/clients/{cid}/approve")
    assert seen() == "approved"
    world.client.post(f"/api/proofings/{world.pid}/clients/{cid}/reopen", json={})
    assert seen() == "reopened"
    p = world.client.get(f"/api/proofings/{world.pid}").json()
    assert p["completion_percent"] == 0  # reopened = not done


def test_the_deadline_closes_selection_and_the_studio_can_extend_it(world):
    _, g = _client_and_guest(world)
    _select(g, world.ids[:3])
    r = world.client.patch(f"/api/proofings/{world.pid}", json={"deadline_at": _in(-1)})
    assert r.status_code == 200 and r.json()["deadline_passed"] is True
    s = _state(g)
    assert s["lock_reason"] == "deadline_passed" and s["can_submit"] is False
    r = g.put(f"/api/guest/proofing/marks/{world.ids[4]}", json={"choice": "selected"})
    assert r.status_code == 409 and _code(r) == "deadline_passed"
    assert _code(g.post("/api/guest/proofing/submit", json={})) == "deadline_passed"
    world.client.patch(f"/api/proofings/{world.pid}", json={"deadline_at": _in(48)})
    assert _state(g)["lock_reason"] is None
    _mark(g, world.ids[4], choice="selected")
    assert g.post("/api/guest/proofing/submit", json={}).status_code == 200
    world.client.patch(f"/api/proofings/{world.pid}", json={"deadline_at": None})
    assert world.client.get(f"/api/proofings/{world.pid}").json()["deadline_at"] is None


# ---- one client never reaches another ----------------------------------------------------------------
def test_clients_of_one_proofing_have_separate_selections(world):
    ca, ga = _client_and_guest(world, "Asha")
    cb, gb = _client_and_guest(world, "Bimal")
    _select(ga, world.ids[:3])
    _mark(gb, world.ids[5], choice="selected", note="Bimal's note")
    assert {m["asset_id"] for m in ga.get("/api/guest/proofing/marks").json()} == set(world.ids[:3])
    assert [m["asset_id"] for m in gb.get("/api/guest/proofing/marks").json()] == [world.ids[5]]
    assert _state(ga)["client_name"] == "Asha" and _state(gb)["client_name"] == "Bimal"
    ga.post("/api/guest/proofing/submit", json={})
    assert _state(gb)["state"] == "open"  # Asha's submission does not lock Bimal
    _mark(gb, world.ids[6], choice="selected")
    a = _studio_client(world.client, world.pid, ca["id"])
    b = _studio_client(world.client, world.pid, cb["id"])
    assert (a["counts"]["selected"], b["counts"]["selected"]) == (3, 2)
    # the same photo can be chosen by both
    _mark(gb, world.ids[0], choice="selected")
    assert _state(gb)["counts"]["selected"] == 3


def test_a_client_cannot_name_another_client_or_proofing(world):
    _, ga = _client_and_guest(world, "Asha")
    cb, _ = _client_and_guest(world, "Bimal")
    # nothing in the request chooses the client: they are found from the session's own link
    for url in (
        f"/api/guest/proofing?client={cb['id']}",
        f"/api/guest/proofing/marks?client_id={cb['id']}",
    ):
        assert ga.get(url).status_code == 200
    assert _state(ga)["client_name"] == "Asha"
    assert ga.put(
        f"/api/guest/proofing/marks/{world.ids[0]}",
        json={"choice": "selected", "client_id": cb["id"]},
    ).status_code == 422
    assert _studio_client(world.client, world.pid, cb["id"])["counts"]["selected"] == 0


def test_clients_of_different_proofings_never_meet(world):
    other = _proofing(world.client, world.eid, title="Engagement")
    _, ga = _client_and_guest(world, "Asha")
    gb = _enter(world.make_client, _invite(world.client, other["id"], "Chitra"))
    _mark(ga, world.ids[0], choice="selected")
    assert gb.get("/api/guest/proofing/marks").json() == []
    assert _state(gb)["title"] == "Engagement" and _state(ga)["title"] == "Wedding selection"


# ---- links ------------------------------------------------------------------------------------------
def test_replacing_a_clients_link_keeps_their_selection(world):
    created, g = _client_and_guest(world)
    cid = created["id"]
    _select(g, world.ids[:3])
    _mark(g, world.ids[0], note="keep me")
    r = world.client.post(f"/api/grants/{created['grant_id']}/replace", json={"confirm_text": "REPLACE"})
    assert r.status_code == 201
    new = r.json()
    assert new["proofing_title"] == "Wedding selection" and new["proof_client"] == "Asha"
    assert g.get("/api/guest/proofing").status_code in (401, 403, 404)  # the old link signed out
    assert enter(world.make_client(), created).status_code != 200  # and no longer opens
    g2 = _enter(world.make_client, new)
    s = _state(g2)
    assert s["counts"]["selected"] == 3 and s["client_name"] == "Asha"
    notes = {m["asset_id"]: m["note"] for m in g2.get("/api/guest/proofing/marks").json()}
    assert notes[world.ids[0]] == "keep me"
    c = _studio_client(world.client, world.pid, cid)
    assert c["grant_id"] == new["id"] and c["link"] == "active"
    # still one client, and the new link is the one the Sharing tab shows
    assert len(world.client.get(f"/api/proofings/{world.pid}").json()["clients"]) == 1


def test_revoking_a_link_ends_access_but_keeps_what_was_chosen(world):
    created, g = _client_and_guest(world)
    _select(g, world.ids[:3])
    assert world.client.post(f"/api/grants/{created['grant_id']}/revoke", json={"confirm_text": "REVOKE"}).status_code == 204
    assert g.get("/api/guest/proofing").status_code in (401, 403, 404)
    c = _studio_client(world.client, world.pid, created["id"])
    assert c["link"] == "ended" and c["counts"]["selected"] == 3
    # the studio can still review and export it
    rv = world.client.get(f"/api/proofings/{world.pid}/review", params={"client": created["id"]})
    assert rv.json()["total"] == 3
    # replacing the ended link gives the same client a new one, with the selection intact
    r = world.client.post(f"/api/grants/{created['grant_id']}/replace", json={"confirm_text": "REPLACE"})
    assert r.status_code == 201 and r.json()["proof_client"] == "Asha"
    g2 = _enter(world.make_client, r.json())
    assert _state(g2)["counts"]["selected"] == 3
    assert _studio_client(world.client, world.pid, created["id"])["link"] == "active"


def test_removing_a_client_deletes_their_selection_and_ends_their_link(world, db):
    created, g = _client_and_guest(world)
    _select(g, world.ids[:3])
    other = _invite(world.client, world.pid, "Bimal")
    assert world.client.delete(f"/api/proofings/{world.pid}/clients/{created['id']}").status_code == 204
    assert g.get("/api/guest/proofing").status_code in (401, 403, 404)
    assert _count(db, "proof_client") == 1 and _count(db, "proof_selection") == 0
    assert [c["id"] for c in world.client.get(f"/api/proofings/{world.pid}").json()["clients"]] == [other["id"]]
    assert world.client.delete(f"/api/proofings/{world.pid}/clients/{created['id']}").status_code == 404
    grants = {x["id"]: x for x in world.client.get(f"/api/events/{world.eid}/grants").json()}
    assert grants[created["grant_id"]]["revoked_at"] is not None


def test_deleting_a_proofing_ends_every_client_link_and_removes_the_selections(world, db):
    _, ga = _client_and_guest(world, "Asha")
    _, gb = _client_and_guest(world, "Bimal")
    _select(ga, world.ids[:3])
    assert world.client.delete(f"/api/proofings/{world.pid}").status_code == 204
    for g in (ga, gb):
        assert g.get("/api/guest/proofing").status_code in (401, 403, 404)
    for table in ("proofing", "proof_client", "proof_selection", "proof_submission"):
        assert _count(db, table) == 0, table
    grants = world.client.get(f"/api/events/{world.eid}/grants").json()
    assert all(x["revoked_at"] is not None for x in grants)
    assert world.client.get(f"/api/proofings/{world.pid}").status_code == 404
    assert len(_audit(db, "proofing.delete")) == 1


def test_deleting_an_event_takes_the_proofings_with_it(world, db):
    _, g = _client_and_guest(world)
    _select(g, world.ids[:3])
    g.post("/api/guest/proofing/submit", json={})
    assert world.client.patch(f"/api/events/{world.eid}", json={"state": "archived"}).status_code == 200
    r = world.client.post(f"/api/events/{world.eid}/delete", json={"confirm_name": "Mehta wedding"})
    assert r.status_code == 204, r.text
    for table in ("proofing", "proof_client", "proof_selection", "proof_submission"):
        assert _count(db, table) == 0, table


# ---- reviewing --------------------------------------------------------------------------------------
def _review(c, pid, expect=200, **q):
    r = c.get(f"/api/proofings/{pid}/review", params=q)
    assert r.status_code == expect, r.text
    return r.json()


def test_the_studio_reviews_one_clients_choices_by_kind(world):
    created, g = _client_and_guest(world)
    ids = world.ids
    _select(g, ids[:3])
    _mark(g, ids[3], choice="maybe")
    _mark(g, ids[4], choice="rejected")
    _mark(g, ids[5], favorite=True)
    _mark(g, ids[0], note="soften")
    cid = created["id"]
    names = lambda **q: [i["filename"] for i in _review(world.client, world.pid, client=cid, **q)["items"]]
    assert names(choice="selected") == ["IMG_001.jpg", "IMG_002.jpg", "IMG_003.jpg"]
    assert names(choice="maybe") == ["IMG_004.jpg"] and names(choice="rejected") == ["IMG_005.jpg"]
    assert names(choice="favorite") == ["IMG_006.jpg"] and names(choice="noted") == ["IMG_001.jpg"]
    assert len(names(choice="all")) == 6
    assert names(choice="selected", q="img_002") == ["IMG_002.jpg"]
    assert names(choice="selected", q="%") == []  # a wildcard is not a wildcard
    page = _review(world.client, world.pid, client=cid, choice="selected", limit=2, offset=2)
    assert page["total"] == 3 and [i["filename"] for i in page["items"]] == ["IMG_003.jpg"]
    first = _review(world.client, world.pid, client=cid, choice="selected")["items"][0]
    assert first["asset_id"] == ids[0] and first["available"] is True and first["thumb_url"].endswith("/thumb")
    assert first["marks"] == [
        {"client_id": cid, "client_name": "Asha", "choice": "selected", "favorite": False, "note": "soften"}
    ]
    assert _review(world.client, world.pid, expect=404, client=str(uuid.uuid4()))
    assert _review(world.client, world.pid, expect=404, client="nonsense")
    assert _review(world.client, world.pid, expect=422, choice="everything")


def test_the_combined_view_shows_every_clients_marks_and_what_all_of_them_chose(world):
    _, ga = _client_and_guest(world, "Asha")
    _, gb = _client_and_guest(world, "Bimal")
    _select(ga, world.ids[:3])
    _select(gb, world.ids[2:5])
    both = _review(world.client, world.pid, client="all", choice="selected_all")
    assert [i["filename"] for i in both["items"]] == ["IMG_003.jpg"]
    anyone = _review(world.client, world.pid, client="all", choice="selected")
    assert [i["filename"] for i in anyone["items"]] == [f"IMG_00{n}.jpg" for n in range(1, 6)]
    third = next(i for i in anyone["items"] if i["filename"] == "IMG_003.jpg")
    assert sorted(m["client_name"] for m in third["marks"]) == ["Asha", "Bimal"]
    assert {c["name"] for c in anyone["clients"]} == {"Asha", "Bimal"}


def test_a_renamed_or_removed_photo_is_flagged_not_silently_lost(world, db):
    created, g = _client_and_guest(world)
    _select(g, world.ids[:3])
    g.post("/api/guest/proofing/submit", json={})
    # the studio renames one file after the submission, and hides another
    db.execute(
        text("UPDATE media_asset SET original_filename = 'IMG_001_edit.jpg' WHERE id = :i"),
        {"i": world.ids[0]},
    )
    db.commit()
    world.client.patch(f"/api/assets/{world.ids[1]}", json={"hidden": True})
    items = {
        i["asset_id"]: i
        for i in _review(world.client, world.pid, client=created["id"], choice="all")["items"]
    }
    assert items[world.ids[0]]["renamed_since_submission"] is True  # same photo, new name
    assert items[world.ids[0]]["filename"] == "IMG_001_edit.jpg"
    assert items[world.ids[1]]["available"] is False
    assert items[world.ids[2]]["available"] is True and items[world.ids[2]]["renamed_since_submission"] is False
    gone = _review(world.client, world.pid, client=created["id"], choice="unavailable")
    assert [i["asset_id"] for i in gone["items"]] == [world.ids[1]]
    # the choice is tied to the photo, not the name
    marks = g.get("/api/guest/proofing/marks").json()
    assert world.ids[0] in {m["asset_id"] for m in marks}


# ---- notification, audit, privacy ------------------------------------------------------------------------
def test_the_studio_is_told_when_a_client_submits_without_naming_the_client(world, mailbox):
    _, g = _client_and_guest(world, "Asha Mehta")
    _select(g, world.ids[:3])
    g.post("/api/guest/proofing/submit", json={"note": "secret note"})
    items = [n for n in world.client.get("/api/notifications").json()["items"] if n["kind"] == "proofing.submitted"]
    assert len(items) == 1
    n = items[0]
    assert n["link"] == f"/app/events/{world.eid}/proofing/{world.pid}"
    assert n["title"] == "A client submitted their photo selection"
    assert "Asha" not in str(n) and "secret" not in str(n)
    mailbox.deliver()
    assert all("Asha" not in str(m) and "secret" not in str(m) for m in mailbox.messages)


def test_the_notification_category_can_be_switched_off(world):
    prefs = world.client.get("/api/account/preferences").json()["notifications"]
    assert prefs["proofing"] is True
    r = world.client.patch("/api/account/preferences", json={"notifications": {"proofing": False}})
    assert r.status_code == 200 and r.json()["notifications"]["proofing"] is False
    _, g = _client_and_guest(world)
    _select(g, world.ids[:3])
    g.post("/api/guest/proofing/submit", json={})
    assert [n for n in world.client.get("/api/notifications").json()["items"] if n["kind"] == "proofing.submitted"] == []


def test_the_audit_trail_records_what_happened_but_never_names_notes_or_files(world, db):
    created, g = _client_and_guest(world, "Asha Mehta", email="asha@example.com")
    _select(g, world.ids[:3])
    _mark(g, world.ids[0], note="a very private note")
    g.post("/api/guest/proofing/submit", json={"note": "another private note"})
    base = f"/api/proofings/{world.pid}/clients/{created['id']}"
    world.client.post(f"{base}/approve")
    world.client.post(f"{base}/reopen", json={"note": "studio note"})
    world.client.patch(f"/api/proofings/{world.pid}", json={"title": "Renamed"})
    world.client.get(f"/api/proofings/{world.pid}/export", params={"format": "csv"})
    db.expire_all()
    rows = list(db.scalars(select(AuditEvent).where(AuditEvent.action.like("proofing.%"))))
    actions = {r.action for r in rows}
    assert actions >= {
        "proofing.create", "proofing.update", "proofing.client_add", "proofing.submit",
        "proofing.approve", "proofing.reopen", "proofing.export",
    }  # fmt: skip
    blob = " ".join(f"{r.action} {r.object_type} {r.object_id} {r.meta}" for r in rows)
    for secret in ("Asha", "private note", "studio note", "Renamed", "IMG_00", "asha@example.com", created["token"]):
        assert secret not in blob, secret
    submit = next(r for r in rows if r.action == "proofing.submit")
    assert submit.actor_user_id is None and submit.meta["selected"] == 3
    exported = next(r for r in rows if r.action == "proofing.export")
    assert exported.meta == {"format": "csv", "include": "selected", "scope": "all", "rows": 3}


def test_proofing_events_appear_under_sharing_in_the_activity_page(world):
    _invite(world.client, world.pid)
    r = world.client.get("/api/activity", params={"event_id": world.eid, "category": "sharing"})
    assert r.status_code == 200
    assert any(i["action"] == "proofing.client_add" for i in r.json()["items"])


def test_the_client_rows_belong_to_the_event_and_a_selection_names_its_photo(world, db):
    created, g = _client_and_guest(world)
    _mark(g, world.ids[0], choice="selected")
    db.expire_all()
    row = db.scalar(select(ProofSelection))
    c = db.get(ProofClient, uuid.UUID(created["id"]))
    assert str(row.asset_id) == world.ids[0] and row.client_id == c.id
    assert str(c.event_id) == world.eid and c.grant_id is not None
    assert str(c.org_id) == org_of(world.client)
