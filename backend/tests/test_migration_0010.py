"""Migration 0010 (Phase 14) against a database that already holds Phase 11-13 data.

A disposable database `afm_test_mig10` is built at revision 0009 with a representative workspace (user,
event, photo, guest link and a guest session), migrated to head, rolled back to 0009 and migrated
again. Existing rows must survive every step, the three new tables must exist only above 0009, their
constraints must hold, and the models must match the migrations exactly. It never touches any other
database."""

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

MIG_DB = os.environ.get("AFM_TEST_DB", "afm_test") + "_mig10"
NEW_TABLES = {"outbound_message", "photo_removal_request", "guest_subscription"}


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
        asset = c.execute(
            text(
                "INSERT INTO media_asset (org_id, event_id, original_filename, content_type, byte_size,"
                " sha256, status) VALUES (:o, :e, 'a.jpg', 'image/jpeg', 10, :h, 'ready') RETURNING id"
            ),
            {"o": org, "e": event, "h": "a" * 64},
        ).scalar_one()
        grant = c.execute(
            text(
                "INSERT INTO access_grant (org_id, event_id, kind, token_hash)"
                " VALUES (:o, :e, 'invite', :t) RETURNING id"
            ),
            {"o": org, "e": event, "t": "t" * 64},
        ).scalar_one()
        session = c.execute(
            text(
                "INSERT INTO guest_session (org_id, event_id, grant_id, token_hash, expires_at)"
                " VALUES (:o, :e, :g, :t, now() + interval '1 day') RETURNING id"
            ),
            {"o": org, "e": event, "g": grant, "t": "s" * 64},
        ).scalar_one()
    return {"org": org, "event": event, "asset": asset, "grant": grant, "session": session}


def _counts(engine) -> dict[str, int]:
    with engine.connect() as c:
        return {
            t: c.execute(text(f"SELECT count(*) FROM {t}")).scalar_one()
            for t in ("organization", "event", "media_asset", "access_grant", "guest_session")
        }


def test_the_migration_is_additive_reversible_and_matches_the_models(mig):
    cfg, engine = mig
    command.upgrade(cfg, "0009")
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
            text(
                "INSERT INTO photo_removal_request (org_id, event_id, asset_id, guest_session_id, reason)"
                " VALUES (:org, :event, :asset, :session, 'please')"
            ),
            ids,
        )
        c.execute(
            text(
                "INSERT INTO guest_subscription (org_id, event_id, grant_id, email)"
                " VALUES (:org, :event, :grant, 'Fan@Example.com')"
            ),
            ids,
        )
    with pytest.raises(IntegrityError), engine.begin() as c:  # one open request per guest per photo
        c.execute(
            text(
                "INSERT INTO photo_removal_request (org_id, event_id, asset_id, guest_session_id)"
                " VALUES (:org, :event, :asset, :session)"
            ),
            ids,
        )
    with pytest.raises(IntegrityError), engine.begin() as c:  # one address per event, any case
        c.execute(
            text(
                "INSERT INTO guest_subscription (org_id, event_id, grant_id, email)"
                " VALUES (:org, :event, :grant, 'fan@example.com')"
            ),
            ids,
        )
    with pytest.raises(IntegrityError), engine.begin() as c:  # a photo of another event is refused
        c.execute(
            text(
                "INSERT INTO photo_removal_request (org_id, event_id, asset_id)"
                " VALUES (:org, gen_random_uuid(), :asset)"
            ),
            ids,
        )
    with pytest.raises(IntegrityError), engine.begin() as c:
        c.execute(
            text(
                "INSERT INTO outbound_message (kind, to_email, subject, state)"
                " VALUES ('k', 'a@example.com', 's', 'bogus')"
            )
        )

    command.downgrade(cfg, "0009")
    assert not (NEW_TABLES & _tables(engine))
    assert _counts(engine) == before
    command.upgrade(cfg, "head")
    assert NEW_TABLES <= _tables(engine)
    assert _counts(engine) == before
