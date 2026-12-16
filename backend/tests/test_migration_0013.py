"""Migration 0013 (Phase 17) against a database that already holds Phase 11-16 data.

A disposable database `afm_test_mig13` is built at revision 0012 with a representative workspace (event,
photo, guest link, proofing), migrated to head, rolled back to 0012 and migrated again. Existing rows
must survive every step, the two invitation tables must exist only above 0012, their constraints must
hold (one invitation per event, a live invitation has a published snapshot, a reply's guest count
matches its answer, an address exists exactly when its state says so) and the models must match the
migrations exactly. It never touches any other database."""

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

MIG_DB = os.environ.get("AFM_TEST_DB", "afm_test") + "_mig13"
NEW_TABLES = {"invitation", "rsvp_response"}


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
        org = c.execute(
            text("INSERT INTO organization (name) VALUES ('Old') RETURNING id")
        ).scalar_one()
        event = c.execute(
            text("INSERT INTO event (org_id, name) VALUES (:o, 'Old wedding') RETURNING id"),
            {"o": org},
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
        c.execute(
            text(
                "INSERT INTO proofing (org_id, event_id, title) VALUES (:o, :e, 'Album')"
            ),
            {"o": org, "e": event},
        )
    return {"org": org, "event": event, "other": other}


def _counts(engine) -> dict[str, int]:
    with engine.connect() as c:
        return {
            t: c.execute(text(f"SELECT count(*) FROM {t}")).scalar_one()
            for t in ("organization", "event", "media_asset", "proofing")
        }


def test_the_migration_is_additive_reversible_and_matches_the_models(mig):
    cfg, engine = mig
    command.upgrade(cfg, "0012")
    assert not (NEW_TABLES & _tables(engine))
    ids = _seed(engine)
    before = _counts(engine)

    command.upgrade(cfg, "head")
    assert NEW_TABLES <= _tables(engine)
    assert _counts(engine) == before  # nothing existing was touched
    with engine.connect() as c:
        diff = compare_metadata(
            MigrationContext.configure(c, opts={"compare_type": True}), Base.metadata
        )
        assert diff == []  # the models and the migration say the same thing

    with engine.begin() as c:  # the new tables work against the old data
        c.execute(
            text("INSERT INTO invitation (event_id, org_id) VALUES (:event, :org)"), ids
        )
        ids["reply"] = c.execute(
            text(
                "INSERT INTO rsvp_response (org_id, event_id, name, attending, guests)"
                " VALUES (:org, :event, 'Asha', 'yes', 2) RETURNING id"
            ),
            ids,
        ).scalar_one()
        row = c.execute(
            text("SELECT live, link_version, rsvp_enabled, max_guests_per_reply, remind_days_before"
                 " FROM invitation WHERE event_id = :event"),
            ids,
        ).one()
        assert tuple(row) == (False, 1, True, 4, 2)  # sensible defaults, not live
    bad = [
        # one invitation per event, and only for a real event of the same workspace
        "INSERT INTO invitation (event_id, org_id) VALUES (:event, :org)",
        "INSERT INTO invitation (event_id, org_id) VALUES (gen_random_uuid(), :org)",
        # a live invitation has something published; the rules stay inside their ranges
        "UPDATE invitation SET live = true WHERE event_id = :event",
        "UPDATE invitation SET link_version = 0 WHERE event_id = :event",
        "UPDATE invitation SET max_guests_per_reply = 11 WHERE event_id = :event",
        "UPDATE invitation SET max_guests_per_reply = 0 WHERE event_id = :event",
        "UPDATE invitation SET capacity_total = 0 WHERE event_id = :event",
        "UPDATE invitation SET capacity_total = 5001 WHERE event_id = :event",
        "UPDATE invitation SET remind_days_before = 15 WHERE event_id = :event",
        # a reply: a known answer, a guest count that matches it, a name, a short note
        "UPDATE rsvp_response SET attending = 'perhaps' WHERE id = :reply",
        "UPDATE rsvp_response SET guests = 0 WHERE id = :reply",
        "UPDATE rsvp_response SET attending = 'no' WHERE id = :reply",  # 'no' means 0 guests
        "UPDATE rsvp_response SET guests = 11 WHERE id = :reply",
        "UPDATE rsvp_response SET name = '   ' WHERE id = :reply",
        "UPDATE rsvp_response SET name = repeat('x', 101) WHERE id = :reply",
        "UPDATE rsvp_response SET note = '' WHERE id = :reply",
        "UPDATE rsvp_response SET note = repeat('x', 301) WHERE id = :reply",
        # an address exists exactly when its state says so
        "UPDATE rsvp_response SET email = 'a@example.com' WHERE id = :reply",
        "UPDATE rsvp_response SET email_state = 'active' WHERE id = :reply",
        "UPDATE rsvp_response SET email = 'a@example.com', email_state = 'maybe' WHERE id = :reply",
        # a reply cannot point at an event that has no invitation
        (
            "INSERT INTO rsvp_response (org_id, event_id, name, attending, guests)"
            " VALUES (:org, :other, 'Nobody', 'yes', 1)"
        ),
    ]
    for sql in bad:
        with pytest.raises(IntegrityError), engine.begin() as c:
            c.execute(text(sql), ids)

    with engine.begin() as c:  # a confirmed address with its state is fine
        c.execute(
            text(
                "UPDATE rsvp_response SET email = 'a@example.com', email_state = 'active'"
                " WHERE id = :reply"
            ),
            ids,
        )
    with engine.begin() as c:  # deleting the event removes the invitation and its replies
        c.execute(text("DELETE FROM event WHERE id = :event"), ids)
        for t in NEW_TABLES:
            assert c.execute(text(f"SELECT count(*) FROM {t}")).scalar_one() == 0

    command.downgrade(cfg, "0012")
    assert not (NEW_TABLES & _tables(engine))
    command.upgrade(cfg, "head")
    assert NEW_TABLES <= _tables(engine)
    command.check(cfg)
