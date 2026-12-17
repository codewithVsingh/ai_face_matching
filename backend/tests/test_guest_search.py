"""Selfie search: ranking inside what the guest may already see, consent, privacy, limits.

Faces are scripted (see tests/guest_support.py): person p is the unit vector e_p, so two different
people have cosine 0 and the same person has cosine 1."""

from __future__ import annotations

import tempfile
from pathlib import Path

import pytest
from sqlalchemy import text

from app.config import get_settings
from app.ratelimit import search_limiter
from tests.conftest import new_event, register
from tests.guest_support import (
    add_photo,
    create_grant,
    enter,
    photo_bytes,
    selfie,
    width_for_similarity,
)

SEARCH_KEYS = {"count", "matches"}


@pytest.fixture
def world(client, owner, make_client, scripted_engine, process):
    """An event with face search ON and photos of persons 0, 1, 2 (plus one with no face)."""
    ev = new_event(client)
    assert (
        client.patch(f"/api/events/{ev['id']}", json={"face_search_enabled": True}).status_code
        == 200
    )

    class W:
        pass

    w = W()
    w.client, w.event, w.make_client, w.engine, w.process = (
        client,
        ev,
        make_client,
        scripted_engine,
        process,
    )
    w.p0a = add_photo(client, ev["id"], [0])
    w.p0b = add_photo(client, ev["id"], [0])
    w.group01 = add_photo(client, ev["id"], [0, 1])
    w.p1 = add_photo(client, ev["id"], [1])
    w.p2 = add_photo(client, ev["id"], [2])
    w.nobody = add_photo(client, ev["id"], [])
    process()

    def guest(**grant_kw):
        g = make_client()
        assert enter(g, create_grant(client, ev["id"], **grant_kw)).status_code == 200
        return g

    w.guest = guest
    return w


def ids(r) -> list[str]:
    return [m["id"] for m in r.json()["matches"]]


# ---- the happy path ---------------------------------------------------------------------------
def test_search_finds_exactly_the_photos_with_my_face(world):
    g = world.guest()
    r = selfie(g, [0])
    assert r.status_code == 200
    assert set(ids(r)) == {world.p0a, world.p0b, world.group01}  # not p1, p2, nobody
    assert r.json()["count"] == 3
    # the guest learns nothing beyond the photos: no scores, boxes, vectors, other people
    assert set(r.json()) == SEARCH_KEYS
    assert set(r.json()["matches"][0]) == {
        "id", "album_id", "width", "height", "captured_at",
        "thumb_url", "preview_url", "download_url", "favorite",
    }  # fmt: skip
    for m in r.json()["matches"]:
        assert g.get(m["thumb_url"]).status_code == 200  # and the photos open


def test_a_person_who_is_in_no_photo_gets_an_empty_list_not_an_error(world):
    r = selfie(world.guest(), [7])
    assert r.status_code == 200 and r.json() == {"count": 0, "matches": []}


def test_a_photo_with_two_matching_faces_is_returned_once(world, client):
    twice = add_photo(client, world.event["id"], [3, 3])
    world.process()
    r = selfie(world.guest(), [3])
    assert ids(r) == [twice]


def test_results_are_ranked_best_match_first(world, client):
    ev = world.event["id"]
    weak = add_photo(client, ev, width=width_for_similarity(0.45))
    strong = add_photo(client, ev, width=width_for_similarity(0.95))
    mid = add_photo(client, ev, width=width_for_similarity(0.70))
    world.process()
    r = selfie(world.guest(), [0])
    order = ids(r)
    assert [i for i in order if i in (strong, mid, weak)] == [strong, mid, weak]
    assert set(order[:3]) == {world.p0a, world.p0b, world.group01}  # exact matches first


def test_weak_resemblance_below_the_threshold_is_never_shown(world, client, monkeypatch):
    ev = world.event["id"]
    just_over = add_photo(client, ev, width=width_for_similarity(0.40))
    just_under = add_photo(client, ev, width=width_for_similarity(0.30))
    world.process()
    g = world.guest()
    got = set(ids(selfie(g, [0])))
    assert just_over in got and just_under not in got  # default threshold 0.363

    monkeypatch.setattr(get_settings(), "match_threshold", 0.25)  # operators can tune it
    assert just_under in set(ids(selfie(g, [0])))
    monkeypatch.setattr(get_settings(), "match_threshold", 0.99)
    assert set(ids(selfie(g, [0]))) == {world.p0a, world.p0b, world.group01}


def test_matches_persist_for_the_session_and_each_search_replaces_the_last(world):
    g = world.guest()
    assert g.get("/api/guest/matches").json()["count"] == 0
    first = selfie(g, [0])
    assert ids(g.get("/api/guest/matches")) == ids(first)
    second = selfie(g, [1])
    assert set(ids(second)) == {world.group01, world.p1}
    assert ids(g.get("/api/guest/matches")) == ids(second)  # the old list is gone
    others = world.guest()
    assert others.get("/api/guest/matches").json()["count"] == 0  # per session


# ---- scope: never beyond what the guest may see ------------------------------------------------
def test_search_never_returns_hidden_or_unready_photos(world, client, db):
    client.patch(f"/api/assets/{world.p0a}", json={"hidden": True})
    db.execute(text("UPDATE media_asset SET status='processing' WHERE id = :i"), {"i": world.p0b})
    db.commit()
    got = set(ids(selfie(world.guest(), [0])))
    assert got == {world.group01}


def test_hiding_a_photo_after_the_search_removes_it_from_my_matches(world, client):
    g = world.guest()
    selfie(g, [0])
    client.patch(f"/api/assets/{world.p0a}", json={"hidden": True})
    assert world.p0a not in ids(g.get("/api/guest/matches"))


def test_search_through_an_album_link_stays_inside_that_album(world, client):
    ev = world.event["id"]
    album = client.post(f"/api/events/{ev}/albums", json={"title": "Ceremony"}).json()["id"]
    inside = add_photo(client, ev, [0], album_id=album)
    world.process()
    g = world.guest(album_id=album)
    assert ids(selfie(g, [0])) == [inside]  # the other three photos of person 0 are out of scope


def test_search_is_scoped_to_the_event_even_if_the_person_is_in_another(world, client, make_client):
    other_event = new_event(client, "Other wedding")
    client.patch(f"/api/events/{other_event['id']}", json={"face_search_enabled": True})
    secret = add_photo(client, other_event["id"], [0])  # the SAME person, elsewhere
    world.process()

    g = world.guest()
    r = selfie(g, [0])
    assert secret not in ids(r) and r.json()["count"] == 3
    assert g.get(f"/api/guest/assets/{secret}/thumb").status_code == 404
    # and the other event's own guest does not see this event's photos either
    h = make_client()
    enter(h, create_grant(client, other_event["id"]))
    assert ids(selfie(h, [0])) == [secret]


def test_search_is_scoped_across_organizations(world, make_client, scripted_engine):
    stranger = make_client()
    register(stranger)  # another studio, same person in its photos
    ev = new_event(stranger, "Stranger's event")
    stranger.patch(f"/api/events/{ev['id']}", json={"face_search_enabled": True})
    theirs = add_photo(stranger, ev["id"], [0])
    world.process()
    r = selfie(world.guest(), [0])
    assert theirs not in ids(r) and r.json()["count"] == 3


def test_embeddings_from_a_different_model_are_never_compared(world, db):
    db.execute(text("UPDATE face_embedding SET embedder_key = 'some-other-model'"))
    db.commit()
    assert selfie(world.guest(), [0]).json()["count"] == 0


# ---- consent ----------------------------------------------------------------------------------
def test_consent_notice_is_public_and_versioned(world, make_client):
    n = make_client().get("/api/guest/consent-notice").json()
    assert n["version"] == "2026-12-v1" and n["purpose"] == "selfie_search"
    assert "discarded" in n["text"] and "withdraw" in n["text"]


def test_no_biometric_processing_happens_before_consent(world, db):
    g = world.guest()
    r = selfie(g, [0], consent=False)
    assert r.status_code == 422 and r.json()["detail"]["code"] == "consent_required"
    r = selfie(g, [0], consent=True, notice_version="some-old-version")
    assert r.status_code == 409 and r.json()["detail"]["code"] == "notice_changed"
    assert world.engine.selfie_calls == 0  # the selfie was never even looked at
    assert db.execute(text("SELECT count(*) FROM consent_record")).scalar() == 0
    assert g.get("/api/guest/session").json()["face_search"]["consent_given"] is False


def test_consent_is_recorded_with_the_notice_version_and_covers_later_searches(world, db):
    g = world.guest()
    assert selfie(g, [0]).status_code == 200
    row = db.execute(
        text("SELECT purpose, notice_version, withdrawn_at, guest_session_id FROM consent_record")
    ).one()
    assert (row.purpose, row.notice_version, row.withdrawn_at) == (
        "selfie_search",
        "2026-12-v1",
        None,
    )
    assert row.guest_session_id is not None
    assert g.get("/api/guest/session").json()["face_search"]["consent_given"] is True
    assert selfie(g, [1], consent=False).status_code == 200  # no re-prompt inside the session
    assert db.execute(text("SELECT count(*) FROM consent_record")).scalar() == 1


def test_consent_is_per_guest_session(world):
    a, b = world.guest(), world.guest()
    assert selfie(a, [0]).status_code == 200
    assert selfie(b, [0], consent=False).status_code == 422  # a's consent is not b's


def test_withdrawing_consent_deletes_my_matches_and_stops_face_search(world, db):
    g = world.guest()
    selfie(g, [0])
    assert g.get("/api/guest/matches").json()["count"] == 3

    assert g.post("/api/guest/consent/withdraw").status_code == 204
    assert g.get("/api/guest/matches").json()["count"] == 0
    assert db.execute(text("SELECT count(*) FROM guest_match")).scalar() == 0
    assert db.execute(text("SELECT withdrawn_at IS NOT NULL FROM consent_record")).scalar() is True
    assert g.get("/api/guest/session").json()["face_search"]["consent_given"] is False
    calls = world.engine.selfie_calls
    r = selfie(g, [0], consent=False)
    assert r.status_code == 422 and world.engine.selfie_calls == calls  # processing really stopped
    assert g.get("/api/guest/assets").json()["total"] == 6  # browsing is unaffected
    actions = {r[0] for r in db.execute(text("SELECT action FROM audit_event"))}
    assert {"guest.consent_granted", "guest.consent_withdrawn"} <= actions


def test_the_guest_can_consent_again_after_withdrawing(world, db):
    g = world.guest()
    selfie(g, [0])
    g.post("/api/guest/consent/withdraw")
    assert selfie(g, [0]).status_code == 200
    assert db.execute(text("SELECT count(*) FROM consent_record")).scalar() == 2


# ---- the feature switch ----------------------------------------------------------------------
def test_search_is_refused_when_the_event_has_face_search_off(
    client, owner, make_client, scripted_engine, process
):
    ev = new_event(client)  # default: OFF
    add_photo(client, ev["id"], [0])
    process()
    g = make_client()
    enter(g, create_grant(client, ev["id"]))
    assert g.get("/api/guest/session").json()["face_search"]["available"] is False
    r = selfie(g, [0])
    assert r.status_code == 409 and r.json()["detail"]["code"] == "face_search_disabled"
    assert scripted_engine.selfie_calls == 0
    assert g.get("/api/guest/assets").json()["total"] == 1  # the gallery still works


def test_switching_face_search_off_deletes_guest_match_lists(world, client, db):
    g = world.guest()
    selfie(g, [0])
    assert db.execute(text("SELECT count(*) FROM guest_match")).scalar() == 3
    assert (
        client.patch(
            f"/api/events/{world.event['id']}", json={"face_search_enabled": False}
        ).status_code
        == 200
    )
    assert db.execute(text("SELECT count(*) FROM guest_match")).scalar() == 0
    assert db.execute(text("SELECT count(*) FROM face_embedding")).scalar() == 0
    assert selfie(g, [0]).status_code == 409


def test_revoking_the_link_deletes_matches_and_ends_consent(world, client, db):
    ev = world.event["id"]
    grant = create_grant(client, ev)
    g = world.make_client()
    enter(g, grant)
    selfie(g, [0])
    client.post(f"/api/grants/{grant['id']}/revoke", json={"confirm_text": "REVOKE"})
    assert db.execute(text("SELECT count(*) FROM guest_match")).scalar() == 0
    assert db.execute(text("SELECT withdrawn_at IS NOT NULL FROM consent_record")).scalar() is True
    assert selfie(g, [0]).status_code == 401


# ---- the selfie itself ----------------------------------------------------------------------
@pytest.mark.parametrize(
    ("faces", "reason"),
    [([], "no_face"), ([0, 1], "multiple_faces"), ("lowq", "low_quality")],
)
def test_unusable_selfies_say_why(world, faces, reason):
    r = selfie(world.guest(), faces)
    assert r.status_code == 422
    d = r.json()["detail"]
    assert d["code"] == "selfie_rejected" and d["reason"] == reason and d["message"]


def test_a_non_image_is_rejected_cleanly(world):
    g = world.guest()
    r = g.post(
        "/api/guest/search?consent=true&notice_version=2026-12-v1",
        content=b"this is not an image at all",
        headers={"Content-Type": "image/jpeg"},
    )
    assert r.status_code == 422 and r.json()["detail"]["reason"] == "bad_image"


def test_the_selfie_must_be_sent_as_an_image_body(world):
    g = world.guest()
    url = "/api/guest/search?consent=true&notice_version=2026-12-v1"
    assert (
        g.post(
            url, content=photo_bytes([0]), headers={"Content-Type": "application/json"}
        ).status_code
        == 415
    )
    assert g.post(url, files={"file": ("s.jpg", photo_bytes([0]), "image/jpeg")}).status_code == 415
    assert g.post(url, content=b"", headers={"Content-Type": "image/jpeg"}).status_code == 400


def test_oversized_selfies_are_refused_before_decoding(world, monkeypatch):
    monkeypatch.setattr(get_settings(), "max_selfie_bytes", 500)
    big = photo_bytes(width=400 + 50)
    assert len(big) > 500
    g = world.guest()
    r = g.post(
        "/api/guest/search?consent=true&notice_version=2026-12-v1",
        content=big,
        headers={"Content-Type": "image/jpeg"},
    )
    assert r.status_code == 413 and world.engine.selfie_calls == 0


def test_the_selfie_is_never_stored_anywhere(world, tmp_path, monkeypatch, storage, db):
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(scratch))  # any temp file would land here
    files_before = sorted(p for p in Path(storage.root).rglob("*") if p.is_file())

    g = world.guest()
    body = photo_bytes([0])
    r = g.post(
        "/api/guest/search?consent=true&notice_version=2026-12-v1",
        content=body,
        headers={"Content-Type": "image/jpeg"},
    )
    assert r.status_code == 200

    assert list(scratch.iterdir()) == []  # no spooled upload, no temp file
    assert sorted(p for p in Path(storage.root).rglob("*") if p.is_file()) == files_before
    # nothing in the database resembles the selfie or a vector either
    dump = "".join(
        r[0]
        for t in ("guest_session", "guest_match", "consent_record", "audit_event", "favorite")
        for r in db.execute(text(f"SELECT row_to_json(x)::text FROM {t} x"))
    )
    dump = dump.replace("selfie_search", "")  # the consent purpose label is legitimate
    assert "embedding" not in dump and "selfie" not in dump
    assert body[:64].hex() not in dump
    meta = db.execute(
        text("SELECT meta::text FROM audit_event WHERE action = 'guest.search'")
    ).scalar()
    # Phase 18 added the link id (never the session, a face or the selfie) so per-link numbers outlive the session
    import json as _json

    assert set(_json.loads(meta)) == {"grant", "result_count"}
    assert _json.loads(meta)["result_count"] == 3


# ---- abuse limits -----------------------------------------------------------------------------
def test_unauthenticated_and_foreign_sessions_cannot_search(world, client, make_client):
    assert selfie(make_client(), [0]).status_code == 401  # no cookie at all
    assert selfie(client, [0]).status_code == 401  # a photographer session is not a guest session
    assert world.engine.selfie_calls == 0


def test_each_guest_session_has_a_search_budget(world, monkeypatch):
    monkeypatch.setattr(get_settings(), "guest_max_searches_per_session", 3)
    g = world.guest()
    codes = [selfie(g, [0]).status_code for _ in range(4)]
    assert codes == [200, 200, 200, 429]
    assert g.get("/api/guest/session").json()["face_search"]["searches_remaining"] == 0


def test_bad_selfies_use_up_the_budget_too(world, monkeypatch):
    monkeypatch.setattr(get_settings(), "guest_max_searches_per_session", 2)
    g = world.guest()
    assert [selfie(g, [], consent=True).status_code for _ in range(3)] == [422, 422, 429]


def test_a_link_has_an_overall_search_budget_across_its_sessions(world, client, monkeypatch):
    monkeypatch.setattr(get_settings(), "guest_max_searches_per_grant", 3)
    grant = create_grant(client, world.event["id"])
    guests = [world.make_client() for _ in range(3)]
    for g in guests:
        enter(g, grant)
    codes = [selfie(guests[i % 3], [0]).status_code for i in range(5)]
    assert codes == [200, 200, 200, 429, 429]  # a fresh session does not reset the link's budget


def test_searches_per_client_are_rate_limited(world, monkeypatch):
    monkeypatch.setattr(search_limiter, "max_failures", 2)
    codes = []
    for _ in range(3):
        codes.append(selfie(world.guest(), [0]).status_code)  # a new session each time
    assert codes == [200, 200, 429]
