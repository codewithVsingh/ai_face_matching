# ruff: noqa: F811
"""22.7: the report link - an optional password and end date, and a summary e-mailed on a schedule
to chosen members of the team."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select, update

from app import report_mail
from app.config import get_settings
from app.models import EventReportLink, OutboundMessage
from tests.conftest import new_event
from tests.crm_support import in_days, loose_limits
from tests.test_phase8_workspace import H, team_of
from tests.test_phase18_analytics import world  # noqa: F401


@pytest.fixture(autouse=True)
def _limits(monkeypatch):
    loose_limits(monkeypatch, "report.view", "message.send")


@pytest.fixture
def mail_on(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "smtp_host", "mail.example.com")
    monkeypatch.setattr(s, "mail_from_address", "noreply@example.com")
    monkeypatch.setattr(s, "quiet_hours_start", 0)
    monkeypatch.setattr(s, "quiet_hours_end", 0)


def _on(world):
    c, base = world.client, f"/api/events/{world.eid}"
    path = c.post(f"{base}/report-link").json()["path"]
    return c, base, path[len("/r/"):]


# ---- password and end date ---------------------------------------------------------------------------------------
def test_a_password_hides_the_report_until_unlocked(world, make_client):
    c, base, token = _on(world)
    anon = make_client()
    assert anon.get(f"/api/report/{token}").status_code == 200
    assert c.put(f"{base}/report-link/settings", json={"password": "correct horse"}).json()["has_password"] is True
    shut = anon.get(f"/api/report/{token}")
    assert shut.status_code == 401 and shut.json()["detail"]["code"] == "password_required"
    assert "visits" not in shut.text
    assert anon.post(f"/api/report/{token}/unlock", json={"password": "wrong one"}).status_code == 403
    pass_ = anon.post(f"/api/report/{token}/unlock", json={"password": "correct horse"}).json()["pass"]
    assert anon.get(f"/api/report/{token}", headers={"X-Report-Pass": pass_}).status_code == 200
    assert anon.get(f"/api/report/{token}", headers={"X-Report-Pass": "1.abc"}).status_code == 401
    c.put(f"{base}/report-link/settings", json={"password": "another one"})  # a new password ends the old pass
    assert anon.get(f"/api/report/{token}", headers={"X-Report-Pass": pass_}).status_code == 401
    c.put(f"{base}/report-link/settings", json={"remove_password": True})
    assert anon.get(f"/api/report/{token}").status_code == 200


def test_an_end_date_stops_the_report_and_needs_the_link_first(world, make_client, db):
    c, base = world.client, f"/api/events/{world.eid}"
    assert c.put(f"{base}/report-link/settings", json={}).status_code == 409  # the link is not switched on
    _c, _b, token = _on(world)
    assert c.put(f"{base}/report-link/settings", json={"expires_on": in_days(-1)}).status_code == 422
    assert c.put(f"{base}/report-link/settings", json={"expires_on": in_days(3)}).json()["expires_at"]
    anon = make_client()
    assert anon.get(f"/api/report/{token}").status_code == 200
    db.execute(update(EventReportLink).values(expires_at=datetime.now(UTC) - timedelta(minutes=1)))
    db.commit()
    assert anon.get(f"/api/report/{token}").status_code == 404
    c.put(f"{base}/report-link/settings", json={})
    assert anon.get(f"/api/report/{token}").status_code == 200


# ---- the scheduled summary -------------------------------------------------------------------------------------------
def test_the_summary_goes_to_chosen_members_once_per_period(world, mail_on, db):
    c, base, _token = _on(world)
    me = c.get("/api/auth/me").json()["id"]
    out = c.put(f"{base}/report-link/settings", json={"schedule": "weekly", "recipients": [me]}).json()
    assert out["schedule"] == "weekly" and out["recipients"] == [me] and out["last_sent_at"] is None
    now = datetime.now(UTC)
    assert report_mail.sweep(db, now=now) == 1
    msgs = list(db.scalars(select(OutboundMessage).where(OutboundMessage.kind == "event_report")))
    assert len(msgs) == 1 and msgs[0].to_email.endswith("@example.com")
    assert "Guest activity" in msgs[0].subject and "Visits:" in msgs[0].body and "/r/" in msgs[0].body
    assert report_mail.sweep(db, now=now + timedelta(days=2)) == 0  # not due yet
    assert report_mail.sweep(db, now=now + timedelta(days=7)) == 1  # the next week
    link = c.get(f"{base}/report-link/settings").json()
    assert link["last_sent_at"] is not None


def test_nothing_is_marked_sent_without_a_mail_server(world, monkeypatch, db):
    monkeypatch.setattr(get_settings(), "smtp_host", "")
    c, base, _t = _on(world)
    me = c.get("/api/auth/me").json()["id"]
    c.put(f"{base}/report-link/settings", json={"schedule": "monthly", "recipients": [me]})
    assert report_mail.sweep(db) == 0
    assert c.get(f"{base}/report-link/settings").json()["last_sent_at"] is None
    assert c.get(f"{base}/report-link/settings").json()["mail_available"] is False


def test_recipients_must_be_members_and_a_schedule_needs_someone(world, make_client):
    c, base, _t = _on(world)
    stranger = make_client()
    from tests.conftest import register

    register(stranger)
    sid = stranger.get("/api/auth/me").json()["id"]
    assert c.put(f"{base}/report-link/settings", json={"schedule": "weekly", "recipients": [sid]}).status_code == 422
    assert c.put(f"{base}/report-link/settings", json={"schedule": "weekly", "recipients": []}).status_code == 422
    assert c.put(f"{base}/report-link/settings", json={"schedule": "daily", "recipients": []}).status_code == 422
    assert c.put(f"{base}/report-link/settings", json={"schedule": None, "recipients": []}).status_code == 200


def test_who_may_change_the_report_settings(make_client, process):
    owner, org, team = team_of(
        make_client, ("photographer", "collaborator"),
        permissions_by_role={"photographer": ["analytics.view", "analytics.manage"], "collaborator": ["analytics.view"]},
    )
    eid = new_event(owner, "Gala")["id"]
    base = f"/api/events/{eid}"
    owner.post(f"{base}/report-link")
    assert owner.get(f"{base}/report-link/settings").status_code == 200
    h = {H: org}
    assert team["photographer"][0].get(f"{base}/report-link/settings", headers=h).status_code == 200
    assert team["collaborator"][0].get(f"{base}/report-link/settings", headers=h).status_code in (403, 404)
    assert team["collaborator"][0].put(f"{base}/report-link/settings", json={"password": "correct horse"}, headers=h).status_code in (403, 404)
