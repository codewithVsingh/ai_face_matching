"""Phase 12: the AI Delivery control center - scan health per event, photos needing attention,
re-scan, and what guests got out of face matching (counts only)."""

from __future__ import annotations

import pytest
from sqlalchemy import text

from app import delivery
from tests.conftest import new_event
from tests.guest_support import add_photo, create_grant, enter, selfie
from tests.test_phase8_workspace import H, org_of, team_of

NO_FACE, LOWQ = None, "lowq"


def _sql(db, sql, **p):
    db.execute(text(sql), p)
    db.commit()
    db.expire_all()


def _url(ev, tail=""):
    return f"/api/events/{ev['id']}/ai-delivery{tail}"


@pytest.fixture
def world(client, owner, make_client, scripted_engine, process, db):
    ev = new_event(client, "Reception")
    client.patch(f"/api/events/{ev['id']}", json={"face_search_enabled": True})

    class W:
        pass

    w = W()
    w.client, w.ev, w.make_client, w.process, w.db = client, ev, make_client, process, db
    return w


def _summary(w):
    r = w.client.get(_url(w.ev))
    assert r.status_code == 200, r.text
    return r.json()


# ---- states and counts ----------------------------------------------------------------------
def test_every_photo_is_counted_in_exactly_one_state_and_the_trash_is_not_counted(world):
    w = world
    ok = add_photo(w.client, w.ev["id"], [0])
    both = add_photo(w.client, w.ev["id"], [0, 1])
    none = add_photo(w.client, w.ev["id"], NO_FACE)
    weak = add_photo(w.client, w.ev["id"], LOWQ)
    partial = add_photo(w.client, w.ev["id"], [2])
    skipped = add_photo(w.client, w.ev["id"], [3])
    gone = add_photo(w.client, w.ev["id"], [4])
    w.process()
    _sql(w.db, "UPDATE media_asset SET faces_detected=2, faces_indexed=1 WHERE id=:i", i=partial)
    assert (
        w.client.patch(f"/api/assets/{skipped}", json={"faces_excluded": True}).status_code == 200
    )
    w.client.post(f"/api/events/{w.ev['id']}/assets/bulk", json={"action": "trash", "ids": [gone]})
    s = _summary(w)
    assert s["states"] == {
        "excluded": 1,
        "waiting": 0,
        "failed": 0,
        "unscanned": 0,
        "no_face": 1,
        "no_usable": 1,
        "partial": 1,
        "scanned": 2,
    }
    assert s["photos"] == 6 == sum(s["states"].values())  # the trashed photo is not counted
    assert s["faces"] == 4  # ok, both (2), partial (its stored face); excluded and weak keep none
    assert s["models"] and ok and both and none and weak


def test_a_hidden_photo_is_still_scanned_and_counted(world):
    w = world
    a = add_photo(w.client, w.ev["id"], [0])
    w.process()
    w.client.patch(f"/api/assets/{a}", json={"hidden": True})
    assert _summary(w)["states"]["scanned"] == 1


def test_a_failed_scan_is_reported_with_its_code_and_can_be_scanned_again(world):
    w = world
    a = add_photo(w.client, w.ev["id"], [0])
    w.process()
    _sql(w.db, "UPDATE media_asset SET faces_detected=NULL, faces_indexed=NULL WHERE id=:i", i=a)
    assert w.client.post(_url(w.ev, "/rescan"), json={"scope": "unscanned"}).json()["queued"] == 1
    _sql(
        w.db,
        "UPDATE processing_job SET state='failed', failure_code='corrupt_image' "
        "WHERE asset_id=:i AND kind='index_faces'",
        i=a,
    )
    s = _summary(w)
    assert s["states"]["failed"] == 1 and s["readiness"]["verdict"] == "attention"
    item = w.client.get(_url(w.ev, "/attention")).json()["items"][0]
    assert item["state"] == "failed" and item["failure_code"] == "corrupt_image"
    assert item["thumb_url"] == f"/api/assets/{a}/thumb" and item["can_rescan"]
    r = w.client.post(_url(w.ev, "/rescan"), json={"scope": "failed"})
    assert r.status_code == 202 and r.json()["queued"] == 1
    assert _summary(w)["states"]["waiting"] == 1
    w.process()
    s = _summary(w)
    assert s["states"]["scanned"] == 1 and s["readiness"]["verdict"] == "ready"


# ---- readiness ------------------------------------------------------------------------------
def test_readiness_follows_the_event_from_empty_to_scanning_to_ready(world):
    w = world
    assert _summary(w)["readiness"]["verdict"] == "empty"
    add_photo(w.client, w.ev["id"], [0])
    s = _summary(w)
    assert s["readiness"]["verdict"] == "scanning" and s["not_processed"] == 1
    w.process()
    assert _summary(w)["readiness"]["verdict"] == "ready"


def test_an_event_whose_photos_hold_no_searchable_face_is_not_called_ready(world):
    w = world
    add_photo(w.client, w.ev["id"], None)  # no person in the picture
    w.process()
    s = _summary(w)
    assert s["faces"] == 0 and s["states"]["no_face"] == 1
    assert (
        s["readiness"]["verdict"] == "attention"
        and "will not find anything" in s["readiness"]["text"]
    )


def test_face_matching_off_and_archived_events_report_that_instead_of_counts(world):
    w = world
    add_photo(w.client, w.ev["id"], [0])
    w.process()
    w.client.patch(f"/api/events/{w.ev['id']}", json={"face_search_enabled": False})
    s = _summary(w)
    assert s["enabled"] is False and s["readiness"]["verdict"] == "off"
    assert s["photos"] == 0 and s["faces"] == 0
    assert s["thresholds"]["min_face_px"] == 60  # the rules are still visible
    assert w.client.get(_url(w.ev, "/attention")).json() == {"total": 0, "items": []}
    r = w.client.post(_url(w.ev, "/rescan"), json={})
    assert r.status_code == 409 and "off" in r.text
    w.client.patch(f"/api/events/{w.ev['id']}", json={"face_search_enabled": True})
    w.client.patch(f"/api/events/{w.ev['id']}", json={"state": "archived"})
    assert _summary(w)["readiness"]["verdict"] == "archived"
    assert w.client.post(_url(w.ev, "/rescan"), json={}).status_code == 409


def test_the_thresholds_shown_are_the_ones_in_use_and_nothing_can_change_them_here(world):
    t = _summary(world)["thresholds"]
    assert t == delivery.thresholds()
    assert world.client.put(_url(world.ev), json={"match_threshold": 0.1}).status_code == 405
    assert world.client.patch(_url(world.ev), json={"match_threshold": 0.1}).status_code == 405


# ---- attention list -------------------------------------------------------------------------
def test_the_attention_list_filters_by_state_pages_and_never_lists_good_photos(world):
    w = world
    add_photo(w.client, w.ev["id"], [0])
    none = [add_photo(w.client, w.ev["id"], NO_FACE) for _ in range(3)]
    weak = add_photo(w.client, w.ev["id"], LOWQ)
    w.process()
    r = w.client.get(_url(w.ev, "/attention")).json()
    assert r["total"] == 4 and len(r["items"]) == 4
    assert {i["state"] for i in r["items"]} == {"no_face", "no_usable"}
    only = w.client.get(_url(w.ev, "/attention"), params={"state": "no_face"}).json()
    assert only["total"] == 3 and {i["asset_id"] for i in only["items"]} == set(none)
    page = w.client.get(_url(w.ev, "/attention"), params={"state": "no_face", "limit": 2})
    assert len(page.json()["items"]) == 2
    page2 = w.client.get(
        _url(w.ev, "/attention"), params={"state": "no_face", "limit": 2, "offset": 2}
    )
    assert len(page2.json()["items"]) == 1
    assert w.client.get(_url(w.ev, "/attention"), params={"state": "bogus"}).status_code == 422
    assert weak


# ---- re-scan --------------------------------------------------------------------------------
def test_rescan_skips_waiting_and_excluded_photos_and_reports_why(world):
    w = world
    a = add_photo(w.client, w.ev["id"], [0])
    b = add_photo(w.client, w.ev["id"], [1])
    c = add_photo(w.client, w.ev["id"], [2])
    w.process()
    w.client.patch(f"/api/assets/{c}", json={"faces_excluded": True})
    r = w.client.post(_url(w.ev, "/rescan"), json={"scope": "all"}).json()
    assert r == {"queued": 2, "skipped_waiting": 0, "skipped_excluded": 1}
    again = w.client.post(_url(w.ev, "/rescan"), json={"scope": "all"}).json()
    assert again["queued"] == 0 and again["skipped_waiting"] == 2  # already queued: not doubled
    w.process()
    s = _summary(w)
    assert s["states"]["scanned"] == 2 and s["states"]["excluded"] == 1
    assert a and b


def test_an_excluded_photo_gets_no_faces_even_when_named_in_a_rescan(world):
    w = world
    a = add_photo(w.client, w.ev["id"], [0])
    w.process()
    w.client.patch(f"/api/assets/{a}", json={"faces_excluded": True})
    r = w.client.post(_url(w.ev, "/rescan"), json={"asset_ids": [a]}).json()
    assert r["queued"] == 0 and r["skipped_excluded"] == 1
    w.process()
    assert _summary(w)["faces"] == 0


def test_rescan_never_reaches_photos_of_another_event(world):
    w = world
    other = new_event(w.client, "Other")
    w.client.patch(f"/api/events/{other['id']}", json={"face_search_enabled": True})
    foreign = add_photo(w.client, other["id"], [0])
    w.process()
    r = w.client.post(_url(w.ev, "/rescan"), json={"asset_ids": [foreign]}).json()
    assert r == {"queued": 0, "skipped_waiting": 0, "skipped_excluded": 0}


def test_a_rescan_larger_than_the_cap_is_refused(world, monkeypatch):
    w = world
    for _ in range(3):
        add_photo(w.client, w.ev["id"], NO_FACE)
    w.process()
    monkeypatch.setattr(delivery, "MAX_RESCAN", 2)
    r = w.client.post(_url(w.ev, "/rescan"), json={"scope": "all"})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "too_many"


def test_rescan_is_audited_without_photo_ids(world):
    w = world
    add_photo(w.client, w.ev["id"], [0])
    w.process()
    w.client.post(_url(w.ev, "/rescan"), json={"scope": "all"})
    row = w.db.execute(
        text("SELECT meta, object_type FROM audit_event WHERE action='event.ai.rescan'")
    ).one()
    assert row.meta == {"scope": "all", "queued": 1}


# ---- authorisation --------------------------------------------------------------------------
def test_only_workspace_writers_can_use_it_and_other_workspaces_get_404(
    client, owner, make_client, scripted_engine, process
):
    ev = new_event(client, "Mine")
    stranger = make_client()
    from tests.conftest import register

    register(stranger)
    assert stranger.get(_url(ev)).status_code == 404
    assert stranger.post(_url(ev, "/rescan"), json={}).status_code == 404
    assert stranger.get(_url(ev, "/attention")).status_code == 404

    own, org, m = team_of(
        make_client,
        ("photographer", "collaborator"),
        permissions_by_role={"photographer": ["ai.rescan"]},
    )
    team_ev = new_event(own, "Team")
    photog, _ = m["photographer"]
    collab, info = m["collaborator"]
    h = {H: org}
    assert photog.get(_url(team_ev), headers=h).status_code == 200
    uid = next(
        x["user_id"] if "user_id" in x else x["id"]
        for x in own.get(f"/api/workspaces/{org}/members").json()
        if x["email"] == info["email"]
    )
    own.post(f"/api/events/{team_ev['id']}/team", json={"user_id": uid})
    for call in (
        collab.get(_url(team_ev), headers=h),
        collab.get(_url(team_ev, "/attention"), headers=h),
        collab.post(_url(team_ev, "/rescan"), json={}, headers=h),
    ):
        assert call.status_code == 403  # an assigned collaborator is not a delivery manager
    assert org_of(own) == org


# ---- guest results: counts only -------------------------------------------------------------
def test_guest_results_are_counts_only_and_a_preview_is_not_a_guest(world):
    w = world
    add_photo(w.client, w.ev["id"], [0])
    w.process()
    g = w.make_client()
    assert enter(g, create_grant(w.client, w.ev["id"])).status_code == 200
    assert selfie(g, [0]).status_code == 200  # finds the photo
    assert selfie(g, [7]).status_code == 200  # a face that is not in the event: zero results
    pv = w.client.post(f"/api/events/{w.ev['id']}/guest-preview", json={})
    assert pv.status_code == 201
    s = _summary(w)
    assert s["guests"] == {
        "searches": 2,
        "searches_with_results": 1,
        "searches_without_results": 1,
        "consents_given": 1,
        "consents_withdrawn": 0,
        "enough_data": False,  # two searches say nothing about a rate
    }
    blob = w.client.get(_url(w.ev)).text
    for forbidden in ("embedding", "selfie", "session_id", "guest_session", "email"):
        assert forbidden not in blob.lower()
    g.post("/api/guest/consent/withdraw")
    assert _summary(w)["guests"]["consents_withdrawn"] == 1


def test_nothing_in_the_responses_carries_a_face_vector_or_a_path(world):
    w = world
    add_photo(w.client, w.ev["id"], [0, 1])
    add_photo(w.client, w.ev["id"], LOWQ)
    w.process()
    for url in (_url(w.ev), _url(w.ev, "/attention")):
        text_ = w.client.get(url).text
        assert "embedding" not in text_ and "storage_key" not in text_ and "/data/" not in text_


def test_the_owner_chosen_match_threshold_is_the_default(world):
    t = _summary(world)["thresholds"]
    assert t["match_threshold"] == 0.40  # chosen 2026-12-15 from the Phase 12 labelled run
