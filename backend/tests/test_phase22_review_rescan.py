"""Phase 22: the approval queue for new uploads (P11-8), automatic re-scan (P12-5) and the saved QR poster
design (P13-2). Synthetic photos and @example.com addresses only."""

from __future__ import annotations

import uuid
from types import SimpleNamespace

import pytest
from sqlalchemy import select, text

from app import rescan
from app.config import get_settings
from app.models import AuditEvent, Event, MediaAsset
from tests.conftest import new_event, register
from tests.guest_support import add_photo, create_grant, enter
from tests.test_phase8_workspace import H, team_of
from tests.test_phase9_events import _uid
from tests.uploads.helpers import jpeg_bytes


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "new_workspace_plan", "founders")
    monkeypatch.setattr(s, "billing_provider", "none")


# ---- the approval queue ---------------------------------------------------------------------------
@pytest.fixture
def desk(make_client, process):
    """An owner, an admin, a photographer, a collaborator and an organizer on one event that asks for review first."""
    up = ["assets.upload"]
    owner, org, team = team_of(
        make_client, ("admin", "photographer", "collaborator", "organizer"),
        permissions_by_role={"admin": ["uploads.review"], "photographer": up, "collaborator": up, "organizer": up},
    )  # fmt: skip
    collab, _ = team["collaborator"]
    pho, _ = team["photographer"]
    admin, _ = team["admin"]
    org_c, _ = team["organizer"]
    uids = [_uid(owner, org, team[r][1]["email"]) for r in ("collaborator", "organizer", "photographer")]
    ev = owner.post("/api/events", json={"name": "Wedding", "assign_user_ids": uids}).json()
    assert owner.patch(f"/api/events/{ev['id']}", json={"review_new_uploads": True}).status_code == 200
    guest = make_client()
    assert enter(guest, create_grant(owner, ev["id"])).status_code == 200
    return SimpleNamespace(owner=owner, admin=admin, org=org, ev=ev, collab=collab, pho=pho, organizer=org_c, guest=guest,
                           process=process, make_client=make_client)  # fmt: skip


def guest_ids(d):
    return [x["id"] for x in d.guest.get("/api/guest/assets").json()["items"]]


def hdr(d):
    return {H: d.org}


def put(c, d, seed):
    r = c.post(
        f"/api/events/{d.ev['id']}/assets", files={"file": (f"{seed}.jpg", jpeg_bytes(seed), "image/jpeg")},
        headers=hdr(d),
    )
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_a_collaborators_photo_waits_hidden_and_a_photographers_does_not(desk):
    d = desk
    mine = put(d.owner, d, 1)
    theirs = put(d.collab, d, 2)
    from_pho = put(d.pho, d, 3)
    other_role = put(d.organizer, d, 4)
    d.process()
    assert set(guest_ids(d)) == {mine, from_pho}  # the two waiting photos are not shown to guests
    r = d.owner.get(f"/api/events/{d.ev['id']}/review").json()
    assert r["enabled"] is True and r["pending"] == 2
    assert {i["id"] for i in r["items"]} == {theirs, other_role}
    assert d.owner.get(f"/api/events/{d.ev['id']}").json()["pending_review"] == 2
    for pid in (theirs, other_role):  # not served to a guest by direct address either
        assert d.guest.get(f"/api/guest/assets/{pid}/thumb").status_code == 404


def test_the_setting_only_affects_uploads_after_it_is_turned_on(desk):
    d = desk
    d.owner.patch(f"/api/events/{d.ev['id']}", json={"review_new_uploads": False})
    before = put(d.collab, d, 5)
    d.process()
    assert guest_ids(d) == [before]
    d.owner.patch(f"/api/events/{d.ev['id']}", json={"review_new_uploads": True})
    assert d.owner.get(f"/api/events/{d.ev['id']}/review").json()["pending"] == 0
    assert guest_ids(d) == [before]  # turning it on never hides what was already shown


def test_approving_shows_the_photo_and_rejecting_trashes_it_and_a_restore_goes_back_in_the_queue(desk, db):
    d = desk
    a, b, c = put(d.collab, d, 6), put(d.collab, d, 7), put(d.collab, d, 8)
    d.process()
    url = f"/api/events/{d.ev['id']}/review"
    assert d.owner.post(f"{url}/approve", json={"ids": [a]}).json() == {"approved": 1, "pending": 2}
    assert guest_ids(d) == [a]
    assert d.owner.post(f"{url}/reject", json={"ids": [b]}).json() == {"rejected": 1, "pending": 1}
    db.expire_all()
    assert db.get(MediaAsset, uuid.UUID(b)).deleted_at is not None
    assert guest_ids(d) == [a]
    assert d.owner.post(f"/api/assets/{b}/restore").status_code == 200  # back in the queue, never live
    assert guest_ids(d) == [a]
    assert d.owner.get(url).json()["pending"] == 2
    assert d.owner.post(f"{url}/approve", json={"all": True}).json() == {"approved": 2, "pending": 0}
    assert set(guest_ids(d)) == {a, b, c}
    assert d.owner.post(f"{url}/approve", json={}).status_code == 422  # say what to approve
    assert d.owner.post(f"{url}/approve", json={"ids": [a]}).json()["approved"] == 0  # nothing waiting: a no-op
    names = [x.action for x in db.scalars(select(AuditEvent).where(AuditEvent.action.like("asset.review_%")))]
    assert sorted(names) == ["asset.review_approved", "asset.review_approved", "asset.review_rejected"]


def test_unhiding_a_waiting_photo_counts_as_approving_it(desk, db):
    d = desk
    a = put(d.collab, d, 9)
    d.process()
    assert d.owner.patch(f"/api/assets/{a}", json={"hidden": False}).status_code == 200
    assert guest_ids(d) == [a]
    db.expire_all()
    assert db.get(MediaAsset, uuid.UUID(a)).review_state == "approved"
    assert d.owner.get(f"/api/events/{d.ev['id']}/review").json()["pending"] == 0


def test_only_those_who_may_review_see_or_decide(desk):
    d = desk
    a = put(d.collab, d, 10)
    url = f"/api/events/{d.ev['id']}/review"
    for c in (d.collab, d.organizer):  # event-scoped roles never review, not even their own
        assert c.get(url).status_code == 403
        assert c.post(f"{url}/approve", json={"ids": [a]}).status_code == 403
        assert c.post(f"{url}/reject", json={"ids": [a]}).status_code == 403
    assert d.pho.get(url).status_code == 403  # an upload grant is not a review grant
    assert d.admin.get(url).status_code == 200
    stranger = d.make_client()
    register(stranger)
    assert stranger.get(url).status_code == 404
    assert d.guest.get(url).status_code in (401, 403, 404)
    assert d.collab.patch(f"/api/events/{d.ev['id']}", json={"review_new_uploads": False}).status_code == 403


def test_the_setting_is_audited_and_each_event_keeps_its_own(desk, db):
    d = desk
    other = new_event(d.owner, "Other")
    assert d.owner.get(f"/api/events/{other['id']}").json()["review_new_uploads"] is False
    got = d.owner.get(f"/api/events/{d.ev['id']}").json()
    assert got["review_new_uploads"] is True
    acts = [a for a in db.scalars(select(AuditEvent).where(AuditEvent.action == "event.review_setting"))]
    assert len(acts) == 1 and acts[0].meta.get("on") is True


# ---- automatic re-scan ---------------------------------------------------------------------------------
@pytest.fixture
def scanned(client, owner, process, db, monkeypatch):
    monkeypatch.setattr(rescan, "current_models", lambda: "fake-det+fake-emb")  # the test engine's keys
    ev = new_event(client, "Reception")
    client.patch(f"/api/events/{ev['id']}", json={"face_search_enabled": True})
    ids = [add_photo(client, ev["id"], [i]) for i in range(3)]
    process()
    db.expire_all()
    return SimpleNamespace(c=client, ev=ev, ids=ids, process=process, db=db)


def queued(db, event_id):
    db.expire_all()
    return db.scalar(
        text("SELECT count(*) FROM job WHERE type = 'index_faces' AND state IN ('queued','leased')")
    )


def test_a_fresh_scan_records_the_models_and_the_gate_and_is_current(scanned):
    s = scanned
    rows = s.db.scalars(select(MediaAsset).where(MediaAsset.event_id == uuid.UUID(s.ev["id"]))).all()
    assert all(r.face_index_gate == rescan.current_gate() for r in rows)
    assert all(r.face_index_models == rescan.current_models() for r in rows)
    assert rescan.stale_count(s.db, uuid.UUID(s.ev["id"])) == 0
    assert rescan.sweep(s.db) == {"events": 0, "queued": 0}
    assert s.c.get(f"/api/events/{s.ev['id']}/ai-delivery").json()["updating"] == 0


def test_photos_scanned_with_an_older_gate_are_scanned_again_and_only_once(scanned):
    s, db = scanned, scanned.db
    eid = uuid.UUID(s.ev["id"])
    db.execute(text("UPDATE media_asset SET face_index_gate = 'g1:oldoldoldold' WHERE event_id = :e"), {"e": eid})
    db.commit()
    assert rescan.stale_count(db, eid) == 3
    assert s.c.get(f"/api/events/{s.ev['id']}/ai-delivery").json()["updating"] == 3
    assert rescan.sweep(db) == {"events": 1, "queued": 3}
    assert rescan.sweep(db) == {"events": 0, "queued": 0}  # they are waiting: nothing piles up
    s.process()
    db.expire_all()
    assert rescan.stale_count(db, eid) == 0  # the worker stamped the current gate
    assert rescan.sweep(db) == {"events": 0, "queued": 0}
    audits = list(db.scalars(select(AuditEvent).where(AuditEvent.action == "event.ai.auto_rescan")))
    assert len(audits) == 1 and audits[0].meta["queued"] == 3 and audits[0].actor_user_id is None


def test_other_models_count_as_stale_but_unstamped_old_photos_do_not(scanned):
    s, db = scanned, scanned.db
    eid = uuid.UUID(s.ev["id"])
    db.execute(text("UPDATE media_asset SET face_index_gate = NULL WHERE event_id = :e"), {"e": eid})
    db.commit()
    assert rescan.stale_count(db, eid) == 0  # indexed before this phase: nothing to compare
    db.execute(text("UPDATE media_asset SET face_index_models = 'old-det+old-emb' WHERE id = :i"), {"i": s.ids[0]})
    db.commit()
    assert rescan.stale_count(db, eid) == 1


def test_a_pass_is_bounded_skips_inactive_events_and_excluded_photos(scanned, monkeypatch):
    s, db = scanned, scanned.db
    eid = uuid.UUID(s.ev["id"])
    db.execute(text("UPDATE media_asset SET face_index_gate = 'g1:oldoldoldold' WHERE event_id = :e"), {"e": eid})
    db.execute(text("UPDATE media_asset SET faces_excluded_at = now() WHERE id = :i"), {"i": s.ids[2]})
    db.commit()
    monkeypatch.setattr(rescan, "BATCH_PER_EVENT", 1)
    assert rescan.sweep(db) == {"events": 1, "queued": 1}  # one photo per event per pass
    s.c.patch(f"/api/events/{s.ev['id']}", json={"face_search_enabled": False})
    assert rescan.sweep(db) == {"events": 0, "queued": 0}  # face matching is off for this event
    db.expire_all()
    assert db.get(Event, eid).face_search_enabled is False


# ---- the QR poster design -----------------------------------------------------------------------------
@pytest.fixture
def poster(client, owner, process):
    ev = new_event(client, "Poster event")
    a = add_photo(client, ev["id"], [1])
    process()
    return SimpleNamespace(c=client, ev=ev, a=a, url=f"/api/events/{ev['id']}/poster-design")


def test_a_poster_design_is_saved_per_event_and_read_back(poster):
    p = poster
    assert p.c.get(p.url).json() == {"design": None}
    body = {"template": "frame", "size": "a5", "headline": "  Scan to find your photos ", "accent": "#A1B2C3",
            "font": "playfair", "show_date": False, "background_asset_id": p.a}  # fmt: skip
    r = p.c.put(p.url, json=body)
    assert r.status_code == 200
    d = p.c.get(p.url).json()["design"]
    assert d["template"] == "frame" and d["headline"] == "Scan to find your photos" and d["accent"] == "#a1b2c3"
    assert d["background_asset_id"] == p.a and d["show_date"] is False and d["show_studio"] is True
    other = new_event(p.c, "Other")
    assert p.c.get(f"/api/events/{other['id']}/poster-design").json() == {"design": None}


def test_a_poster_design_refuses_anything_unexpected(poster):
    p = poster
    other = new_event(p.c, "Other")
    foreign = add_photo(p.c, other["id"], [2])
    for bad in (
        {"template": "neon"}, {"size": "poster"}, {"font": "comic"}, {"accent": "red"}, {"accent": "#12345"},
        {"headline": "x" * 61}, {"unknown": 1}, {"background_asset_id": foreign},
        {"background_asset_id": str(uuid.uuid4())},
    ):  # fmt: skip
        assert p.c.put(p.url, json=bad).status_code == 422, bad
    assert p.c.get(p.url).json() == {"design": None}


def test_only_those_who_may_make_links_save_a_design(make_client):
    owner, org, team = team_of(make_client, ("photographer", "collaborator"))
    ev = new_event(owner, "Event")
    url = f"/api/events/{ev['id']}/poster-design"
    assert owner.put(url, json={"template": "stripe"}).status_code == 200
    assert team["collaborator"][0].put(url, json={"template": "minimal"}, headers={H: org}).status_code in (403, 404)
    assert team["collaborator"][0].get(url, headers={H: org}).status_code in (403, 404)
    assert make_client().get(url).status_code == 401
