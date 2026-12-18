# ruff: noqa: F811
"""22.7: proofing - one selection shared by a couple, the earlier rounds, and a studio preview of one client's page."""

from __future__ import annotations

from tests.test_phase16_proofing import (  # noqa: F401  (the fixture is reused as it is)
    _client_and_guest,
    _enter,
    _invite,
    _mark,
    _select,
    world,
)


def _studio(w):
    return w.client.get(f"/api/proofings/{w.pid}").json()


def test_a_second_person_marks_the_same_selection(world):
    asha, g1 = _client_and_guest(world, "Asha")
    ravi_link = _invite(world.client, world.pid, "Ravi", joint_with=asha["id"])
    g2 = _enter(world.make_client, ravi_link)
    _select(g1, world.ids[:2])
    _mark(g2, world.ids[2], choice="selected")
    # both see all three, whoever marked them
    for g in (g1, g2):
        marks = g.get("/api/guest/proofing/marks").json()
        assert {m["asset_id"] for m in marks if m["choice"] == "selected"} == set(world.ids[:3])
    assert g2.get("/api/guest/proofing").json()["client_name"] == "Asha & Ravi"
    # the studio sees two links but one decision
    p = _studio(world)
    assert len(p["clients"]) == 2
    shared = next(c for c in p["clients"] if c["name"] == "Ravi")
    assert shared["joint_with"] == asha["id"] and shared["joint_with_name"] == "Asha"
    assert shared["counts"]["selected"] == 3
    review = world.client.get(f"/api/proofings/{world.pid}/review", params={"client": "all"}).json()
    assert [c["name"] for c in review["clients"]] == ["Asha"]


def test_either_person_submits_and_both_are_locked(world):
    asha, g1 = _client_and_guest(world, "Asha")
    ravi = _invite(world.client, world.pid, "Ravi", joint_with=asha["id"])
    g2 = _enter(world.make_client, ravi)
    _select(g1, world.ids[:3])
    assert g2.post("/api/guest/proofing/submit", json={"note": "from Ravi"}).status_code == 200
    assert g1.get("/api/guest/proofing").json()["state"] == "submitted"
    assert _mark(g1, world.ids[5], expect=409, choice="selected")["detail"]["code"] == "locked"
    p = _studio(world)
    assert {c["state"] for c in p["clients"]} == {"submitted"}
    assert p["completion_percent"] == 100  # one decision, not two
    # approving through the second person's row approves the shared selection
    assert world.client.post(f"/api/proofings/{world.pid}/clients/{ravi['id']}/approve").status_code == 200
    assert g1.get("/api/guest/proofing").json()["state"] == "approved"


def test_a_reopened_round_reopens_for_both(world):
    asha, g1 = _client_and_guest(world, "Asha")
    ravi = _invite(world.client, world.pid, "Ravi", joint_with=asha["id"])
    g2 = _enter(world.make_client, ravi)
    _select(g1, world.ids[:3])
    g1.post("/api/guest/proofing/submit", json={})
    assert world.client.post(f"/api/proofings/{world.pid}/clients/{asha['id']}/reopen", json={"note": "two more"}).status_code == 200
    state = g2.get("/api/guest/proofing").json()
    assert state["state"] == "open" and state["round"] == 2 and state["reopen_note"] == "two more"


def test_sharing_rules(world):
    asha, _ = _client_and_guest(world, "Asha")
    ravi = _invite(world.client, world.pid, "Ravi", joint_with=asha["id"])
    # a second person cannot own a third: add them to the first
    assert _invite(world.client, world.pid, "Mira", expect=422, joint_with=ravi["id"])
    assert _invite(world.client, world.pid, "Nobody", expect=404, joint_with="00000000-0000-0000-0000-000000000000")
    _invite(world.client, world.pid, "Two", joint_with=asha["id"])
    _invite(world.client, world.pid, "Three", joint_with=asha["id"])
    assert _invite(world.client, world.pid, "Four", expect=409, joint_with=asha["id"])


def test_removing_the_first_person_ends_everyones_link(world):
    asha, g1 = _client_and_guest(world, "Asha")
    ravi = _invite(world.client, world.pid, "Ravi", joint_with=asha["id"])
    g2 = _enter(world.make_client, ravi)
    assert world.client.delete(f"/api/proofings/{world.pid}/clients/{asha['id']}").status_code == 204
    assert _studio(world)["clients"] == []
    assert g2.get("/api/guest/proofing").status_code in (401, 403, 404)
    assert g1.get("/api/guest/proofing").status_code in (401, 403, 404)


def test_earlier_rounds_are_listed_as_they_were(world):
    asha, g1 = _client_and_guest(world, "Asha")
    _select(g1, world.ids[:3])
    g1.post("/api/guest/proofing/submit", json={"note": "first"})
    world.client.post(f"/api/proofings/{world.pid}/clients/{asha['id']}/reopen", json={"note": "again"})
    _mark(g1, world.ids[3], choice="selected")
    g1.post("/api/guest/proofing/submit", json={"note": "second"})
    rounds = world.client.get(f"/api/proofings/{world.pid}/clients/{asha['id']}/rounds").json()
    assert [r["round"] for r in rounds] == [2, 1]
    assert [r["selected_count"] for r in rounds] == [4, 3]
    assert rounds[1]["resolution"] == "reopened" and rounds[1]["client_note"] == "first"
    assert rounds[0]["resolution"] is None
    assert all(p["available"] and p["thumb_url"] for p in rounds[1]["photos"])
    assert world.client.get(f"/api/proofings/{world.pid}/clients/00000000-0000-0000-0000-000000000000/rounds").status_code == 404


def test_the_studio_previews_a_clients_page_read_only(world):
    asha, g1 = _client_and_guest(world, "Asha")
    _select(g1, world.ids[:2])
    r = world.client.post(f"/api/events/{world.eid}/guest-preview", json={"proof_client_id": asha["id"]})
    assert r.status_code == 201, r.text
    # the studio's own browser now holds the preview session
    state = world.client.get("/api/guest/proofing")
    assert state.status_code == 200 and state.json()["client_name"] == "Asha"
    marks = world.client.get("/api/guest/proofing/marks").json()
    assert {m["asset_id"] for m in marks} == set(world.ids[:2])
    assert world.client.put(f"/api/guest/proofing/marks/{world.ids[4]}", json={"choice": "selected"}).status_code == 403
    assert world.client.post("/api/guest/proofing/submit", json={}).status_code == 403
    # nothing changed for the client
    assert g1.get("/api/guest/proofing").json()["counts"]["selected"] == 2


def test_a_preview_of_a_client_of_another_event_is_refused(world, client):
    from tests.conftest import new_event

    other = new_event(client, "Other")
    r = client.post(f"/api/events/{other['id']}/guest-preview", json={"proof_client_id": "00000000-0000-0000-0000-000000000000"})
    assert r.status_code == 404
