"""Migration 0014 (Phase 18) against a database that already holds Phase 11-17 data.

A disposable database `afm_test_mig14` is built at revision 0013 with a workspace, events and finished
outbox rows, migrated to head, rolled back to 0013 and migrated again. Existing rows must survive, the six
new tables must exist only above 0013, their constraints must hold, the e-mail rollup must be back-filled
from the outbox rows that still exist, and the models must match the migrations exactly. It never touches
any other database."""

from __future__ import annotations

import os

import pytest
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError, OperationalError

from alembic import command
from app.config import get_settings
from app.db import Base
from tests.conftest import BACKEND

MIG_DB = os.environ.get("AFM_TEST_DB", "afm_test") + "_mig14"
NEW_TABLES = {
    "event_metric_day",
    "event_report_link",
    "event_sponsor",
    "event_overlay",
    "lead_capture",
    "lead",
}


@pytest.fixture(scope="module")
def mig():
    base = make_url(get_settings().database_url)
    admin = create_engine(base.set(database="postgres"), isolation_level="AUTOCOMMIT")
    try:
        with admin.connect() as c:
            c.execute(text(f'DROP DATABASE IF EXISTS "{MIG_DB}" WITH (FORCE)'))
            c.execute(text(f'CREATE DATABASE "{MIG_DB}"'))
    except OperationalError:
        pytest.skip("PostgreSQL not reachable - run: docker compose up -d db")
    url = base.set(database=MIG_DB).render_as_string(hide_password=False)
    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    engine = create_engine(url)
    try:
        yield cfg, engine
    finally:
        engine.dispose()
        with admin.connect() as c:
            c.execute(text(f'DROP DATABASE IF EXISTS "{MIG_DB}" WITH (FORCE)'))
        admin.dispose()


def _tables(engine) -> set[str]:
    return set(inspect(engine).get_table_names())


def _seed(engine) -> dict:
    with engine.begin() as c:
        org = c.execute(text("INSERT INTO organization (name) VALUES ('Old') RETURNING id")).scalar_one()
        event = c.execute(
            text("INSERT INTO event (org_id, name) VALUES (:o, 'Old wedding') RETURNING id"), {"o": org}
        ).scalar_one()
        other = c.execute(
            text("INSERT INTO event (org_id, name) VALUES (:o, 'Another') RETURNING id"), {"o": org}
        ).scalar_one()
        c.execute(
            text(
                "INSERT INTO media_asset (org_id, event_id, original_filename, content_type, byte_size,"
                " sha256, status) VALUES (:o, :e, 'a.jpg', 'image/jpeg', 10, :h, 'ready')"
            ),
            {"o": org, "e": event, "h": "a" * 64},
        )
        # finished e-mails that exist today: two sent on one day, one failed, one that ran out of time,
        # one still queued (not counted), one with no event (not counted)
        for kind, state, code, when in (
            ("guest.alert", "sent", None, "2026-12-01 10:00+00"),
            ("guest.alert", "sent", None, "2026-12-01 23:30+00"),
            ("invitation.rsvp", "sent", None, "2026-12-02 08:00+00"),
            ("guest.alert", "failed", "refused", "2026-12-02 09:00+00"),
            ("guest.alert", "failed", "expired", "2026-12-02 09:30+00"),
        ):
            c.execute(
                text(
                    "INSERT INTO outbound_message (org_id, event_id, kind, to_email, subject, state,"
                    " failure_code, finished_at) VALUES (:o, :e, :k, 'x@example.com', 's', :s, :c, :w)"
                ),
                {"o": org, "e": event, "k": kind, "s": state, "c": code, "w": when},
            )
        c.execute(
            text(
                "INSERT INTO outbound_message (org_id, event_id, kind, to_email, subject, state)"
                " VALUES (:o, :e, 'guest.alert', 'x@example.com', 's', 'queued')"
            ),
            {"o": org, "e": event},
        )
        c.execute(
            text(
                "INSERT INTO outbound_message (org_id, kind, to_email, subject, state, finished_at)"
                " VALUES (:o, 'team.invitation', 'x@example.com', 's', 'sent', now())"
            ),
            {"o": org},
        )
    return {"org": org, "event": event, "other": other}


def _counts(engine) -> dict[str, int]:
    with engine.connect() as c:
        return {
            t: c.execute(text(f"SELECT count(*) FROM {t}")).scalar_one()
            for t in ("organization", "event", "media_asset", "outbound_message")
        }


def test_the_migration_is_additive_reversible_and_matches_the_models(mig):
    cfg, engine = mig
    command.upgrade(cfg, "0013")
    assert not (NEW_TABLES & _tables(engine))
    ids = _seed(engine)
    before = _counts(engine)

    command.upgrade(cfg, "head")
    assert NEW_TABLES <= _tables(engine)
    assert _counts(engine) == before  # nothing existing was touched
    with engine.connect() as c:
        diff = compare_metadata(MigrationContext.configure(c, opts={"compare_type": True}), Base.metadata)
        assert diff == []  # the models and the migration say the same thing

    # the mail rollup was back-filled from the finished rows, grouped by UTC day and mail family
    with engine.connect() as c:
        rolled = {
            (str(d), m): v
            for d, m, v in c.execute(
                text("SELECT day, metric, value FROM event_metric_day WHERE event_id = :event"), ids
            )
        }
    assert rolled == {
        ("2026-12-01", "mail.sent.guest"): 2,
        ("2026-12-02", "mail.sent.invitation"): 1,
        ("2026-12-02", "mail.failed.guest"): 1,
        ("2026-12-02", "mail.expired.guest"): 1,
    }

    with engine.begin() as c:  # defaults on old events: not paused
        row = c.execute(
            text("SELECT guest_paused_at, guest_pause_note FROM event WHERE id = :event"), ids
        ).one()
        assert tuple(row) == (None, None)
        ids["sponsor"] = c.execute(
            text("INSERT INTO event_sponsor (org_id, event_id, name) VALUES (:org, :event, 'Globex') RETURNING id"),
            ids,
        ).scalar_one()
        c.execute(text("INSERT INTO event_overlay (org_id, event_id) VALUES (:org, :event)"), ids)
        c.execute(text("INSERT INTO lead_capture (org_id, event_id) VALUES (:org, :event)"), ids)
        c.execute(text("INSERT INTO event_report_link (org_id, event_id) VALUES (:org, :event)"), ids)
        ids["lead"] = c.execute(
            text(
                "INSERT INTO lead (org_id, event_id, email, notice_version, notice_text)"
                " VALUES (:org, :event, 'A@Example.com', 1, 'n') RETURNING id"
            ),
            ids,
        ).scalar_one()
        row = c.execute(
            text(
                "SELECT text_position, text_opacity, logo_source, logo_position, logo_opacity, logo_scale"
                " FROM event_overlay WHERE event_id = :event"
            ),
            ids,
        ).one()
        assert tuple(row) == ("tiled", 59, "none", "bottom_right", 85, 18)  # today's look, unchanged

    bad = [
        # sponsors: a name, https links only
        "UPDATE event_sponsor SET name = '  ' WHERE id = :sponsor",
        "UPDATE event_sponsor SET name = repeat('x', 81) WHERE id = :sponsor",
        "UPDATE event_sponsor SET url = 'http://example.com' WHERE id = :sponsor",
        "UPDATE event_sponsor SET url = 'javascript:alert(1)' WHERE id = :sponsor",
        # overlay: only known positions and sensible ranges; one row per event
        "UPDATE event_overlay SET text_position = 'upside_down' WHERE event_id = :event",
        "UPDATE event_overlay SET logo_position = 'nowhere' WHERE event_id = :event",
        "UPDATE event_overlay SET logo_source = 'url' WHERE event_id = :event",
        "UPDATE event_overlay SET text_opacity = 9 WHERE event_id = :event",
        "UPDATE event_overlay SET logo_opacity = 101 WHERE event_id = :event",
        "UPDATE event_overlay SET logo_scale = 7 WHERE event_id = :event",
        "UPDATE event_overlay SET logo_scale = 41 WHERE event_id = :event",
        "INSERT INTO event_overlay (org_id, event_id) VALUES (:org, :event)",
        # a sponsor from another event cannot be named
        (
            "UPDATE event_overlay SET sponsor_id = :sponsor WHERE event_id = :event;"
            " INSERT INTO event_overlay (org_id, event_id, sponsor_id) VALUES (:org, :other, :sponsor)"
        ),
        "INSERT INTO lead_capture (org_id, event_id, share_with_sponsor_id) VALUES (:org, :other, :sponsor)",
        # lead card: wording lengths and version
        "UPDATE lead_capture SET headline = '' WHERE event_id = :event",
        "UPDATE lead_capture SET headline = repeat('x', 81) WHERE event_id = :event",
        "UPDATE lead_capture SET purpose = repeat('x', 201) WHERE event_id = :event",
        "UPDATE lead_capture SET recipient_label = repeat('x', 81) WHERE event_id = :event",
        "UPDATE lead_capture SET notice_version = 0 WHERE event_id = :event",
        # leads: a known state, short fields, one row per address (any capitalisation) per event
        "UPDATE lead SET state = 'maybe' WHERE id = :lead",
        "UPDATE lead SET name = '' WHERE id = :lead",
        "UPDATE lead SET company = repeat('x', 101) WHERE id = :lead",
        (
            "INSERT INTO lead (org_id, event_id, email, notice_version, notice_text)"
            " VALUES (:org, :event, 'a@example.COM', 1, 'n')"
        ),
        # the report link and the pause note
        "UPDATE event_report_link SET link_version = 0 WHERE event_id = :event",
        "UPDATE event SET guest_pause_note = repeat('x', 201) WHERE id = :event",
        "INSERT INTO event_metric_day (event_id, day, metric, value) VALUES (:event, '2026-12-01', 'mail.sent.guest', -1)",
        # nothing may point at an event of another workspace
        (
            "INSERT INTO lead (org_id, event_id, email, notice_version, notice_text)"
            " VALUES (gen_random_uuid(), :event, 'z@example.com', 1, 'n')"
        ),
    ]
    for sql in bad:
        with pytest.raises(IntegrityError), engine.begin() as c:
            for stmt in sql.split(";"):
                c.execute(text(stmt), ids)

    with engine.begin() as c:  # the same address on another event is fine; a note of 200 characters too
        c.execute(
            text(
                "INSERT INTO lead (org_id, event_id, email, notice_version, notice_text)"
                " VALUES (:org, :other, 'a@example.com', 1, 'n')"
            ),
            ids,
        )
        c.execute(text("UPDATE event SET guest_pause_note = repeat('x', 200) WHERE id = :event"), ids)

    with engine.begin() as c:  # deleting a sponsor frees the overlay and the card, it does not delete them
        c.execute(
            text("UPDATE event_overlay SET logo_source = 'none', sponsor_id = :sponsor WHERE event_id = :event"),
            ids,
        )
        c.execute(text("DELETE FROM event_sponsor WHERE id = :sponsor"), ids)
        assert c.execute(
            text("SELECT sponsor_id, logo_source FROM event_overlay WHERE event_id = :event"), ids
        ).one() == (None, "none")

    with engine.begin() as c:  # deleting the event removes everything that belongs to it
        c.execute(text("DELETE FROM event WHERE id = :event"), ids)
        for t in NEW_TABLES - {"lead"}:
            assert c.execute(text(f"SELECT count(*) FROM {t} WHERE event_id = :event"), ids).scalar_one() == 0
        assert c.execute(text("SELECT count(*) FROM lead WHERE event_id = :event"), ids).scalar_one() == 0
        assert c.execute(text("SELECT count(*) FROM lead WHERE event_id = :other"), ids).scalar_one() == 1

    command.downgrade(cfg, "0013")
    assert not (NEW_TABLES & _tables(engine))
    columns = {col["name"] for col in inspect(engine).get_columns("event")}
    assert not ({"guest_paused_at", "guest_pause_note"} & columns)
    command.upgrade(cfg, "head")
    assert NEW_TABLES <= _tables(engine)
    command.check(cfg)
