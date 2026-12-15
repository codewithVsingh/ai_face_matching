"""Phase 15: standalone galleries. A gallery is the same engine as an event (uploads, albums,
collections, links, design) with no face matching; it is told apart by `kind` and nothing else."""

from __future__ import annotations

from tests.conftest import new_event
from tests.guest_support import add_photo, create_grant, enter, selfie


def _gallery(c, name="Studio portfolio", **body):
    r = c.post("/api/events", json={"name": name, "kind": "gallery", **body})
    assert r.status_code == 201, r.text
    return r.json()


def test_an_event_is_an_event_unless_it_is_made_a_gallery(client, owner):
    plain = new_event(client, "Wedding")
    assert plain["kind"] == "event"
    g = _gallery(client)
    assert g["kind"] == "gallery" and g["face_search_enabled"] is False and g["state"] == "active"
    assert client.get(f"/api/events/{g['id']}").json()["kind"] == "gallery"
    assert client.post("/api/events", json={"name": "Odd", "kind": "album"}).status_code == 422
    both = {e["id"]: e["kind"] for e in client.get("/api/events").json()}
    assert both == {plain["id"]: "event", g["id"]: "gallery"}
    only = lambda kind: [e["id"] for e in client.get("/api/events", params={"kind": kind}).json()]
    assert only("gallery") == [g["id"]] and only("event") == [plain["id"]]
    assert client.get("/api/events", params={"kind": "other"}).status_code == 422


def test_the_kind_cannot_be_changed_afterwards(client, owner):
    g = _gallery(client)
    r = client.patch(f"/api/events/{g['id']}", json={"kind": "event", "name": "Renamed"})
    assert r.status_code == 200 and r.json()["name"] == "Renamed" and r.json()["kind"] == "gallery"
    e = new_event(client, "Wedding")
    client.patch(f"/api/events/{e['id']}", json={"kind": "gallery"})
    assert client.get(f"/api/events/{e['id']}").json()["kind"] == "event"


def test_a_gallery_has_no_face_matching_anywhere(client, owner, make_client, process):
    g = _gallery(client)
    on = client.patch(f"/api/events/{g['id']}", json={"face_search_enabled": True})
    assert on.status_code == 409 and "face matching" in on.text
    assert (
        client.patch(f"/api/events/{g['id']}", json={"face_search_enabled": False}).status_code
        == 200
    )
    add_photo(client, g["id"], [0])
    process()
    guest = make_client()
    assert enter(guest, create_grant(client, g["id"])).status_code == 200
    session = guest.get("/api/guest/session").json()
    assert session["face_search"]["available"] is False
    r = selfie(guest, [0])
    assert r.status_code == 409 and r.json()["detail"]["code"] == "face_search_disabled"
    assert (
        guest.get("/api/guest/assets").json()["total"] == 1
    )  # the photos themselves work as usual
    # an event can still turn it on
    e = new_event(client, "Wedding")
    assert (
        client.patch(f"/api/events/{e['id']}", json={"face_search_enabled": True}).status_code
        == 200
    )


def test_a_gallery_uses_collections_and_designs_like_any_event(client, owner, make_client, process):
    g = _gallery(client, description="Selected work")
    ids = [add_photo(client, g["id"], [i]) for i in range(2)]
    process()
    c = client.post(f"/api/events/{g['id']}/collections", json={"title": "Portraits"}).json()
    client.put(f"/api/collections/{c['id']}/items", json={"asset_ids": ids[:1]})
    client.put(
        f"/api/events/{g['id']}/design",
        json={
            "theme": "fine_art",
            "featured_collection_ids": [c["id"]],
            "photo_layout": "editorial",
        },
    )
    assert client.post(f"/api/events/{g['id']}/design/publish").status_code == 200
    guest = make_client()
    assert enter(guest, create_grant(client, g["id"])).status_code == 200
    s = guest.get("/api/guest/session").json()
    assert s["design"]["theme"] == "fine_art" and s["design"]["photo_layout"] == "editorial"
    assert s["design"]["featured_collection_ids"] == [c["id"]] and s["collections_count"] == 1
    assert s["event"]["description"] == "Selected work"


def test_the_dashboard_counts_events_and_galleries_apart_but_photos_together(
    client, owner, process
):
    base = client.get("/api/dashboard").json()
    assert base["events_total"] == 0 and base["galleries_total"] == 0
    e, g = new_event(client, "Wedding"), _gallery(client)
    add_photo(client, e["id"], [0])
    add_photo(client, g["id"], [1])
    process()
    d = client.get("/api/dashboard").json()
    assert d["events_total"] == 1 and d["galleries_total"] == 1 and d["events_active"] == 1
    assert d["photos_total"] == 2
    assert {x["id"] for x in d["recent_events"]} == {e["id"], g["id"]}
    client.patch(f"/api/events/{g['id']}", json={"state": "archived"})
    d = client.get("/api/dashboard").json()
    assert (
        d["galleries_total"] == 1 and d["events_archived"] == 0
    )  # archived galleries are not events
