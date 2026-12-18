"""Phase 23: the health check and its alerting rule."""

from __future__ import annotations

import time
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import delete

from app import opscheck
from app.config import get_settings
from app.models import OutboundMessage, WorkerHeartbeat


@pytest.fixture(autouse=True)
def _clean(db, monkeypatch, tmp_path):
    db.execute(delete(WorkerHeartbeat))
    db.commit()
    s = get_settings()
    monkeypatch.setattr(s, "backup_status_dir", "")
    monkeypatch.setattr(s, "backup_offsite_expected", False)
    monkeypatch.setattr(s, "malware_scan_mode", "off")


def named(checks):
    return {c.name: c for c in checks}


def stamp(path, when: datetime):
    path.write_text(str(int(when.timestamp())))


def test_a_healthy_installation_reports_ok_and_says_what_it_skipped(db):
    now = datetime.now(UTC)
    db.add(WorkerHeartbeat(worker_id="w1", started_at=now, seen_at=now))
    db.commit()
    c = named(opscheck.run(db, now))
    assert c["database"].state == "ok" and c["migrations"].state == "ok"
    assert c["worker"].state == "ok" and c["outbox"].state == "ok"
    assert c["backup"].state == "skipped" and c["malware_scanner"].state == "skipped"  # not set up is not "healthy"
    assert opscheck.overall(list(c.values())) in ("ok", "warn")  # disk on the build machine may warn


def test_a_silent_worker_fails_and_a_never_seen_worker_only_warns(db):
    now = datetime.now(UTC)
    assert named(opscheck.run(db, now))["worker"].state == "warn"
    db.add(WorkerHeartbeat(worker_id="w1", started_at=now - timedelta(hours=2), seen_at=now - timedelta(minutes=20)))
    db.commit()
    w = named(opscheck.run(db, now))["worker"]
    assert w.state == "fail" and "20 minutes" in w.detail


def test_old_migrations_are_a_failure(db):
    from sqlalchemy import text

    db.execute(text("UPDATE alembic_version SET version_num = '0001_x'"))
    try:
        m = named(opscheck.run(db))["migrations"]
        assert m.state == "fail" and "0001_x" in m.detail
    finally:
        db.rollback()


def test_backup_freshness_and_the_restore_drill(db, monkeypatch, tmp_path):
    now = datetime.now(UTC)
    monkeypatch.setattr(get_settings(), "backup_status_dir", str(tmp_path))
    c = named(opscheck.run(db, now))
    assert c["backup"].state == "fail" and c["restore_drill"].state == "warn"
    stamp(tmp_path / "last_ok", now - timedelta(hours=3))
    stamp(tmp_path / "last_drill_ok", now - timedelta(days=2))
    c = named(opscheck.run(db, now))
    assert c["backup"].state == "ok" and c["restore_drill"].state == "ok"
    stamp(tmp_path / "last_ok", now - timedelta(hours=40))
    stamp(tmp_path / "last_drill_ok", now - timedelta(days=20))
    c = named(opscheck.run(db, now))
    assert c["backup"].state == "fail" and c["restore_drill"].state == "warn"
    (tmp_path / "last_ok").write_text("garbage")
    assert named(opscheck.run(db, now))["backup"].state == "fail"


def test_an_expected_offsite_copy_that_is_missing_fails(db, monkeypatch, tmp_path):
    now = datetime.now(UTC)
    monkeypatch.setattr(get_settings(), "backup_status_dir", str(tmp_path))
    monkeypatch.setattr(get_settings(), "backup_offsite_expected", True)
    stamp(tmp_path / "last_ok", now)
    assert named(opscheck.run(db, now))["backup_offsite"].state == "fail"
    stamp(tmp_path / "last_offsite_ok", now - timedelta(hours=1))
    assert named(opscheck.run(db, now))["backup_offsite"].state == "ok"


def test_the_scanner_is_checked_only_when_it_is_required(db, monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "malware_scan_mode", "required")
    monkeypatch.setattr(s, "malware_scan_host", "127.0.0.1")
    monkeypatch.setattr(s, "malware_scan_port", 9)  # nothing listens here
    m = named(opscheck.run(db))["malware_scanner"]
    assert m.state == "fail" and "refused" in m.detail


def test_a_stuck_message_warns(db):
    now = datetime.now(UTC)
    db.add(OutboundMessage(kind="x", channel="email", to_email="a@example.com", subject="s", body="b", state="queued", created_at=now - timedelta(hours=2)))
    db.commit()
    try:
        o = named(opscheck.run(db, now))["outbox"]
        assert o.state == "warn" and "1 message" in o.detail
    finally:
        db.execute(delete(OutboundMessage))
        db.commit()


def test_alerts_are_sent_on_change_only():
    assert opscheck.changed(None, "ok") is False  # a first healthy run is not news
    assert opscheck.changed(None, "fail") is True
    assert opscheck.changed("ok", "fail") is True
    assert opscheck.changed("fail", "fail") is False  # no repeats
    assert opscheck.changed("fail", "ok") is True  # recovery is announced
    assert opscheck.changed("ok", "warn") is False and opscheck.changed("warn", "fail") is True


def test_the_message_names_the_problems_and_leaks_nothing_else():
    rep = {"state": "fail", "at": "now", "checks": [{"name": "worker", "state": "fail", "detail": "silent for 9 minutes"}, {"name": "database", "state": "ok", "detail": "up"}]}
    m = opscheck.message(rep, "ok")
    assert "worker: silent for 9 minutes" in m["text"] and "database" not in m["text"]
    assert opscheck.message({"state": "ok", "checks": []}, "fail")["text"] == "EventLens is healthy again"


def test_the_webhook_post_reports_failure_without_raising():
    assert opscheck.post_webhook("http://127.0.0.1:9/never", {"text": "x"}) is False
    assert opscheck.post_webhook("not a url", {"text": "x"}) is False
    time.sleep(0)
