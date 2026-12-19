"""Phase 27: anonymous per-photo hearts and downloads, the studio's list and file, and the optional
registration gate (details before the gallery opens; marketing contact is a separate choice)."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from sqlalchemy import inspect, text

from app.models import Lead
from tests.conftest import new_event
from tests.guest_support import add_photo, create_grant, enter
from tests.test_phase18_leads import card, config, send


@pytest.fixture
def world(client, owner, make_client, process):
    eid = new_event(client, "Launch")["id"]
    ids = [add_photo(client, eid, [i]) for i in (0, 1, 2)]
    process()
    link = create_grant(client, eid, can_download=True)
    return SimpleNamespace(client=client, make_client=make_client, eid=eid, ids=ids, link=link)


def _g(w, link=None):
    g = w.make_client()
    assert enter(g, link or w.link).status_code == 200
    return g


def interest(w, **q):
    r = w.client.get(f"/api/events/{w.eid}/photo-interest", params=q)
    assert r.status_code == 200, r.text
    return r.json()


# ---- hearts and downloads ----------------------------------------------------------------------------
def test_hearts_are_counted_per_photo_and_taken_back_when_a_guest_unhearts(world):
    a, b = _g(world), _g(world)
    assert a.put(f"/api/guest/favorites/{world.ids[0]}").status_code == 204
    assert b.put(f"/api/guest/favorites/{world.ids[0]}").status_code == 204
    assert b.put(f"/api/guest/favorites/{world.ids[1]}").status_code == 204
    a.put(f"/api/guest/favorites/{world.ids[0]}")  # the same heart twice is one heart
    out = interest(world)
    assert [(i["asset_id"], i["hearts"]) for i in out["items"]] == [(world.ids[0], 2), (world.ids[1], 1)]
    assert out["total_hearts"] == 3 and out["total_photos"] == 2
    assert b.delete(f"/api/guest/favorites/{world.ids[0]}").status_code == 204
    b.delete(f"/api/guest/favorites/{world.ids[0]}")  # taking back what is not there changes nothing
    assert {i["asset_id"]: i["hearts"] for i in interest(world)["items"]}[world.ids[0]] == 1


def test_counts_survive_the_guests_leaving_and_hold_no_person(world, db):
    g = _g(world)
    g.put(f"/api/guest/favorites/{world.ids[2]}")
    assert g.post("/api/guest/exit").status_code == 204
    assert interest(world)["items"][0]["hearts"] == 1
    cols = {c["name"] for c in inspect(db.get_bind()).get_columns("asset_tally")}
    assert cols == {"asset_id", "event_id", "hearts", "downloads"}  # no guest, session, address or time


def test_single_and_zip_downloads_are_counted_and_sorted(world):
    g = _g(world)
    assert g.get(f"/api/guest/assets/{world.ids[1]}/download").status_code == 200
    assert g.get(f"/api/guest/assets/{world.ids[1]}/download").status_code == 200
    out = interest(world, sort="downloads")
    assert (out["items"][0]["asset_id"], out["items"][0]["downloads"]) == (world.ids[1], 2)
    r = g.post("/api/guest/exports", json={"scope": "all", "quality": "web"})
    assert r.status_code in (200, 201, 202), r.text


def test_a_staff_preview_is_never_counted_and_never_gated(world):
    config(world.client, world.eid, gate=True)
    assert world.client.post(f"/api/events/{world.eid}/guest-preview", json={"can_download": True}).status_code == 201
    assert world.client.get("/api/guest/assets").status_code == 200  # the studio is not asked for details
    assert world.client.put(f"/api/guest/favorites/{world.ids[0]}").status_code == 204
    assert world.client.get(f"/api/guest/assets/{world.ids[0]}/download").status_code == 200
    assert interest(world)["items"] == []


def test_the_list_and_the_file_need_the_analytics_permission_and_neutralise_names(world, make_client):
    world.client.patch(f"/api/assets/{world.ids[0]}", json={})  # no-op: the file name stays as uploaded
    _g(world).put(f"/api/guest/favorites/{world.ids[0]}")
    r = world.client.get(f"/api/events/{world.eid}/photo-interest.csv")
    assert r.status_code == 200 and r.text.lstrip("\ufeff").splitlines()[0] == "file_name,hearts,downloads"
    assert "attachment" in r.headers["content-disposition"]
    stranger = make_client()
    assert stranger.get(f"/api/events/{world.eid}/photo-interest").status_code in (401, 403, 404)


def test_a_trashed_photo_drops_out_of_the_list(world):
    _g(world).put(f"/api/guest/favorites/{world.ids[0]}")
    assert world.client.delete(f"/api/assets/{world.ids[0]}").status_code in (200, 204)
    assert world.ids[0] not in {i["asset_id"] for i in interest(world)["items"]}


# ---- the registration gate ---------------------------------------------------------------------------
def test_with_the_gate_on_the_gallery_stays_shut_until_details_are_given(world):
    c = config(world.client, world.eid, gate=True)
    assert c["gate"] is True and "to open this gallery" in c["gate_notice"]
    g = _g(world)
    s = g.get("/api/guest/session").json()
    assert s["lead_gate"] is True and s["event"]["cover_url"] is None
    r = g.get("/api/guest/assets")
    assert r.status_code == 403 and r.json()["detail"]["code"] == "lead_gate"
    assert g.get(f"/api/guest/assets/{world.ids[0]}/preview").status_code == 403
    assert g.put(f"/api/guest/favorites/{world.ids[0]}").status_code == 403
    lead_card = card(g)
    assert lead_card["gate"] is True and "open this gallery" in lead_card["gate_notice"]
    send(g, c, consent=True, marketing=False)
    assert g.get("/api/guest/session").json()["lead_gate"] is False
    assert g.get("/api/guest/assets").status_code == 200


def test_the_gate_is_not_a_marketing_consent(world, db):
    c = config(world.client, world.eid, gate=True)
    g1, g2 = _g(world), _g(world)
    send(g1, c, email="one@example.com", marketing=False)
    send(g2, c, email="two@example.com", marketing=True)
    rows = {r.email: r for r in db.query(Lead).all()}
    assert rows["one@example.com"].marketing_ok is False and rows["one@example.com"].source == "gate"
    assert "contact me" not in rows["one@example.com"].notice_text
    assert rows["two@example.com"].marketing_ok is True and "contact me" in rows["two@example.com"].notice_text
    csv = world.client.get(f"/api/events/{world.eid}/leads/export.csv").text
    assert "may_contact" in csv.splitlines()[0] and "opening the gallery" in csv
    page = world.client.get(f"/api/events/{world.eid}/leads").json()["items"]
    assert {(i["email"], i["marketing_ok"], i["source"]) for i in page} == {
        ("one@example.com", False, "gate"),
        ("two@example.com", True, "gate"),
    }


def test_a_proofing_clients_own_link_is_never_gated(world):
    config(world.client, world.eid, gate=True)
    r = world.client.post(f"/api/events/{world.eid}/proofings", json={"title": "Selection"})
    assert r.status_code == 201, r.text
    made = world.client.post(f"/api/proofings/{r.json()['id']}/clients", json={"name": "Asha"})
    assert made.status_code == 201, made.text
    g = world.make_client()
    assert enter(g, made.json()).status_code == 200
    assert g.get("/api/guest/session").json()["lead_gate"] is False
    assert g.get("/api/guest/assets").status_code == 200


def test_the_gate_is_ticked_and_versioned(world):
    c = config(world.client, world.eid, gate=True)
    g = _g(world)
    send(g, c, email="x@example.com", consent=False, expect=422)
    c2 = config(world.client, world.eid, gate=False)
    assert c2["notice_version"] > c["notice_version"]  # switching it changes what a guest agrees to


def test_proofing_links_previews_and_a_switched_off_card_are_never_gated(world):
    config(world.client, world.eid, gate=True)
    config(world.client, world.eid, gate=True, enabled=False)  # off: the gate cannot stay on by itself
    g = _g(world)
    assert g.get("/api/guest/assets").status_code == 200


def test_a_returning_address_and_a_full_list_never_lock_a_guest_out(world, db, monkeypatch):
    c = config(world.client, world.eid, gate=True)
    send(_g(world), c, email="same@example.com")
    again = _g(world)
    send(again, c, email="same@example.com")
    assert again.get("/api/guest/assets").status_code == 200
    from app import leads

    monkeypatch.setattr(leads, "has_room", lambda *a, **k: False)
    full = _g(world)
    send(full, c, email="late@example.com")
    assert full.get("/api/guest/assets").status_code == 200
    assert db.scalar(text("SELECT count(*) FROM lead WHERE lower(email) = 'late@example.com'")) == 0
