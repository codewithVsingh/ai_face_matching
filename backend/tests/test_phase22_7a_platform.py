"""22.7 (platform items): time-limited and bulk assignments, workspace name history, hidden studio
details, the browser list for push, the worker alert and the database's own name uniqueness."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

from app import ops_health, team
from app.config import get_settings
from app.models import (
    EventAssignment,
    OutboundMessage,
    PlatformSetting,
    PushSubscription,
    User,
    WorkerHeartbeat,
)
from tests.conftest import new_event
from tests.crm_support import loose_limits
from tests.test_phase8_workspace import H, org_of, team_of
from tests.test_phase9_events import _uid


@pytest.fixture(autouse=True)
def _limits(monkeypatch):
    loose_limits(monkeypatch, "workspace.create")


def future(days=3):
    return (datetime.now(UTC) + timedelta(days=days)).isoformat()


def test_a_time_limited_assignment_ends_by_itself(make_client, db):
    owner, org, m = team_of(make_client, ("collaborator",))
    collab, info = m["collaborator"]
    e = new_event(owner, "Weekend")
    uid = _uid(owner, org, info["email"])
    h = {H: org}
    assert owner.post(f"/api/events/{e['id']}/team", json={"user_id": uid, "expires_at": (datetime.now(UTC) - timedelta(days=1)).isoformat()}).status_code == 422
    assert owner.post(f"/api/events/{e['id']}/team", json={"user_id": uid, "expires_at": future(900)}).status_code == 422
    assert owner.post(f"/api/events/{e['id']}/team", json={"user_id": uid, "expires_at": future(3)}).status_code == 201
    assert collab.get(f"/api/events/{e['id']}", headers=h).status_code == 200
    seen = next(x for x in owner.get(f"/api/events/{e['id']}/team").json()["members"] if x["user_id"] == uid)
    assert seen["until"]
    row = db.scalar(select(EventAssignment).where(EventAssignment.user_id == uuid.UUID(uid)))
    row.expires_at = datetime.now(UTC) - timedelta(minutes=1)  # the end date passes
    db.commit()
    assert collab.get(f"/api/events/{e['id']}", headers=h).status_code == 404  # refused the moment it passes
    assert team.expire_assignments(db) == 1
    assert db.scalar(select(EventAssignment).where(EventAssignment.user_id == uuid.UUID(uid))) is None
    assert team.expire_assignments(db) == 0
    # a person can be given the event again
    assert owner.post(f"/api/events/{e['id']}/team", json={"user_id": uid}).json()["created"] is True
    assert collab.get(f"/api/events/{e['id']}", headers=h).status_code == 200


def test_an_end_date_can_be_changed_on_an_existing_assignment(make_client, db):
    owner, org, m = team_of(make_client, ("collaborator",))
    _collab, info = m["collaborator"]
    e = new_event(owner)
    uid = _uid(owner, org, info["email"])
    owner.post(f"/api/events/{e['id']}/team", json={"user_id": uid})
    r = owner.post(f"/api/events/{e['id']}/team", json={"user_id": uid, "expires_at": future(5)})
    assert r.json()["created"] is False
    assert db.scalar(select(EventAssignment.expires_at).where(EventAssignment.user_id == uuid.UUID(uid)))


def test_several_people_are_assigned_to_several_events_at_once(make_client, db):
    owner, org, m = team_of(make_client, ("collaborator", "organizer"))
    ids = [_uid(owner, org, m[r][1]["email"]) for r in ("collaborator", "organizer")]
    events = [new_event(owner, n)["id"] for n in ("A", "B", "C")]
    r = owner.post("/api/event-assignments", json={"user_ids": ids, "event_ids": events, "expires_at": future(10)})
    assert r.status_code == 201 and r.json() == {"created": 6, "already_assigned": 0}
    again = owner.post("/api/event-assignments", json={"user_ids": ids, "event_ids": events})
    assert again.json() == {"created": 0, "already_assigned": 6}
    assert db.scalar(select(EventAssignment.expires_at).where(EventAssignment.event_id == uuid.UUID(events[0])).limit(1)) is None  # end date cleared
    assert owner.post("/api/event-assignments", json={"user_ids": [], "event_ids": events}).status_code == 422


def test_bulk_assignment_is_all_or_nothing_and_stays_inside_the_callers_workspaces(make_client, db):
    owner, org, m = team_of(make_client, ("collaborator",))
    uid = _uid(owner, org, m["collaborator"][1]["email"])
    mine = new_event(owner, "Mine")["id"]
    stranger = make_client()
    from tests.conftest import register

    register(stranger, "someone@example.com")
    theirs = new_event(stranger, "Theirs")["id"]
    r = owner.post("/api/event-assignments", json={"user_ids": [uid], "event_ids": [mine, theirs]})
    assert r.status_code in (403, 404)
    db.rollback()
    assert db.scalar(select(EventAssignment.id).where(EventAssignment.event_id == uuid.UUID(mine))) is None
    # owners and admins already reach every event: not assignable
    owner_id = db.scalar(select(User.id).where(User.email == owner.get("/api/auth/me").json()["email"]))
    assert owner.post("/api/event-assignments", json={"user_ids": [str(owner_id)], "event_ids": [mine]}).status_code == 422


def test_a_rename_is_remembered(client, owner):
    org = org_of(client)
    assert client.patch(f"/api/workspaces/{org}", json={"name": "Second Name"}).status_code == 200
    assert client.patch(f"/api/workspaces/{org}", json={"name": "Second Name"}).status_code == 200  # no change, no entry
    client.patch(f"/api/workspaces/{org}", json={"name": "Third Name"})
    got = client.get(f"/api/workspaces/{org}/name-history").json()
    assert [(x["old_name"], x["new_name"]) for x in got][:2] == [("Second Name", "Third Name"), (got[1]["old_name"], "Second Name")]
    assert len(got) == 2 and got[0]["changed_by"]


def test_the_history_is_for_people_who_manage_the_workspace(make_client):
    _owner, org, m = team_of(make_client, ("collaborator",))
    collab, _ = m["collaborator"]
    assert collab.get(f"/api/workspaces/{org}/name-history", headers={H: org}).status_code == 403


def test_studio_details_can_be_kept_from_guests(client, owner, db):
    from tests.guest_support import create_grant, enter

    org = org_of(client)
    client.patch(f"/api/workspaces/{org}", json={"website": "https://studio.example.com", "social_links": {"instagram": "https://instagram.com/x", "facebook": "https://facebook.com/x"}})
    e = new_event(client, "Wedding")
    grant = create_grant(client, e["id"])
    seen = enter(client, grant).json()
    assert seen["studio"]["website"] and set(seen["studio"]["social_links"]) == {"instagram", "facebook"}
    assert client.patch(f"/api/workspaces/{org}", json={"guest_hidden": ["website", "social:facebook"]}).json()["guest_hidden"] == ["social:facebook", "website"]
    seen = enter(client, grant).json()
    assert seen["studio"]["website"] is None and set(seen["studio"]["social_links"]) == {"instagram"}
    assert client.patch(f"/api/workspaces/{org}", json={"guest_hidden": ["contact_email"]}).status_code == 422


def test_a_person_sees_and_removes_their_notification_browsers(client, owner, db):
    me = db.scalar(select(User).where(User.email == client.get("/api/auth/me").json()["email"]))
    mine = PushSubscription(user_id=me.id, endpoint="https://push.example.com/send/mine-1234567890", p256dh="p" * 20, auth="a" * 12, label="Firefox on Windows")
    other_user = User(email="other@example.com", display_name="Other", password_hash="x")
    db.add_all([mine, other_user])
    db.flush()
    theirs = PushSubscription(user_id=other_user.id, endpoint="https://push.example.com/send/theirs-1234567890", p256dh="p" * 20, auth="a" * 12)
    db.add(theirs)
    db.commit()
    listed = client.get("/api/account/push/browsers").json()
    assert [b["label"] for b in listed] == ["Firefox on Windows"]
    assert client.delete(f"/api/account/push/browsers/{theirs.id}").status_code == 404  # not theirs to remove
    assert client.delete(f"/api/account/push/browsers/{mine.id}").status_code == 204
    assert client.get("/api/account/push/browsers").json() == []


def test_administrators_are_told_once_when_the_worker_goes_silent_and_once_when_it_returns(db, monkeypatch):
    monkeypatch.setattr(get_settings(), "smtp_host", "smtp.example.com")
    monkeypatch.setattr(get_settings(), "mail_from_address", "noreply@example.com")
    db.execute(text("DELETE FROM worker_heartbeat"))
    now = datetime.now(UTC)
    assert ops_health.check(db, now) == "unknown"  # no worker ever seen: nothing to report
    db.add(User(email="boss@example.com", display_name="Boss", password_hash="x", is_platform_admin=True, is_active=True))
    db.add(WorkerHeartbeat(worker_id="w1", started_at=now - timedelta(hours=1), seen_at=now - timedelta(seconds=20)))
    db.commit()
    assert ops_health.check(db, now) == "ok"
    later = now + timedelta(minutes=10)
    assert ops_health.check(db, later) == "down"
    assert ops_health.check(db, later + timedelta(minutes=5)) == "still_down"  # not told again
    sent = db.scalars(select(OutboundMessage).where(OutboundMessage.kind == "ops.worker_down")).all()
    assert len(sent) == 1 and sent[0].to_email == "boss@example.com"
    db.execute(text("UPDATE worker_heartbeat SET seen_at = :t"), {"t": later + timedelta(minutes=6)})
    db.commit()
    assert ops_health.check(db, later + timedelta(minutes=6)) == "back"
    assert ops_health.check(db, later + timedelta(minutes=7)) == "ok"
    assert len(db.scalars(select(OutboundMessage).where(OutboundMessage.kind == "ops.worker_back")).all()) == 1
    assert db.get(PlatformSetting, 1).worker_alert_state == "ok"


def test_the_database_itself_refuses_two_albums_or_folders_with_the_same_name(client, owner, db):
    e = new_event(client, "Names")
    a = client.post(f"/api/events/{e['id']}/albums", json={"title": "Ceremony"}).json()
    assert client.post(f"/api/events/{e['id']}/albums", json={"title": "  ceremony "}).status_code == 409  # the application says so
    org = org_of(client)
    with pytest.raises(IntegrityError):  # and so does the database, even past the application
        db.execute(text("INSERT INTO album (id, org_id, event_id, title) VALUES (gen_random_uuid(), :o, :e, 'CEREMONY')"), {"o": org, "e": e["id"]})
        db.commit()
    db.rollback()
    f = client.post(f"/api/albums/{a['id']}/folders", json={"name": "Rings"})
    assert f.status_code in (200, 201), f.text
    with pytest.raises(IntegrityError):
        db.execute(text("INSERT INTO folder (id, event_id, album_id, name) VALUES (gen_random_uuid(), :e, :a, 'rings')"), {"e": e["id"], "a": a["id"]})
        db.commit()
    db.rollback()
