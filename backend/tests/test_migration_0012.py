"""Migration 0012 (Phase 16) against a database that already holds Phase 11-15 data.

A disposable database `afm_test_mig12` is built at revision 0011 with a representative workspace (event,
album, collection, photos, guest link), migrated to head, rolled back to 0011 and migrated again.
Existing rows must survive every step, the four proofing tables must exist only above 0011, their
constraints must hold (a selection needs something to say, a client's photo must be from the same event,
min <= max, an album or collection that a proofing uses cannot be deleted behind its back) and the
models must match the migrations exactly. It never touches any other database."""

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

MIG_DB = os.environ.get("AFM_TEST_DB", "afm_test") + "_mig12"
NEW_TABLES = {"proofing", "proof_client", "proof_selection", "proof_submission"}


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
        album = c.execute(
            text(
                "INSERT INTO album (org_id, event_id, title) VALUES (:o, :e, 'Haldi') RETURNING id"
            ),
            {"o": org, "e": event},
        ).scalar_one()
        coll = c.execute(
            text(
                "INSERT INTO collection (org_id, event_id, title) VALUES (:o, :e, 'Best') RETURNING id"
            ),
            {"o": org, "e": event},
        ).scalar_one()
        asset = c.execute(
            text(
                "INSERT INTO media_asset (org_id, event_id, original_filename, content_type, byte_size,"
                " sha256, status) VALUES (:o, :e, 'a.jpg', 'image/jpeg', 10, :h, 'ready') RETURNING id"
            ),
            {"o": org, "e": event, "h": "a" * 64},
        ).scalar_one()
        foreign = c.execute(
            text(
                "INSERT INTO media_asset (org_id, event_id, original_filename, content_type, byte_size,"
                " sha256, status) VALUES (:o, :e, 'b.jpg', 'image/jpeg', 10, :h, 'ready') RETURNING id"
            ),
            {"o": org, "e": other, "h": "b" * 64},
        ).scalar_one()
        grant = c.execute(
            text(
                "INSERT INTO access_grant (org_id, event_id, kind, token_hash)"
                " VALUES (:o, :e, 'invite', :t) RETURNING id"
            ),
            {"o": org, "e": event, "t": "t" * 64},
        ).scalar_one()
    return {
        "org": org,
        "event": event,
        "other": other,
        "album": album,
        "coll": coll,
        "asset": asset,
        "foreign": foreign,
        "grant": grant,
    }


def _counts(engine) -> dict[str, int]:
    with engine.connect() as c:
        return {
            t: c.execute(text(f"SELECT count(*) FROM {t}")).scalar_one()
            for t in ("organization", "event", "album", "collection", "media_asset", "access_grant")
        }


def test_the_migration_is_additive_reversible_and_matches_the_models(mig):
    cfg, engine = mig
    command.upgrade(cfg, "0011")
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
        ids["proofing"] = c.execute(
            text(
                "INSERT INTO proofing (org_id, event_id, title, collection_id, min_select, max_select)"
                " VALUES (:org, :event, 'Album', :coll, 2, 5) RETURNING id"
            ),
            ids,
        ).scalar_one()
        ids["client"] = c.execute(
            text(
                "INSERT INTO proof_client (org_id, event_id, proofing_id, name, grant_id)"
                " VALUES (:org, :event, :proofing, 'Asha', :grant) RETURNING id"
            ),
            ids,
        ).scalar_one()
        c.execute(
            text(
                "INSERT INTO proof_selection (client_id, asset_id, event_id, choice)"
                " VALUES (:client, :asset, :event, 'selected')"
            ),
            ids,
        )
        c.execute(
            text(
                "INSERT INTO proof_submission (client_id, event_id, round, selected_count)"
                " VALUES (:client, :event, 1, 1)"
            ),
            ids,
        )
    bad = [
        # a selection must say something: a choice, a favourite or a note
        "UPDATE proof_selection SET choice = NULL, favorite = false, note = NULL WHERE client_id = :client",
        # an unknown choice, an empty or over-long note
        "UPDATE proof_selection SET choice = 'love' WHERE client_id = :client",
        "UPDATE proof_selection SET note = '' WHERE client_id = :client",
        "UPDATE proof_selection SET note = repeat('x', 501) WHERE client_id = :client",
        # a client chooses among the photos of their own event only
        (
            "INSERT INTO proof_selection (client_id, asset_id, event_id, choice)"
            " VALUES (:client, :foreign, :event, 'selected')"
        ),
        # min <= max, both positive, one scope, a real quality
        "UPDATE proofing SET min_select = 9 WHERE id = :proofing",
        "UPDATE proofing SET min_select = 0 WHERE id = :proofing",
        "UPDATE proofing SET album_id = :album WHERE id = :proofing",
        "UPDATE proofing SET download_quality = 'raw' WHERE id = :proofing",
        "UPDATE proofing SET title = '  ' WHERE id = :proofing",
        # a client belongs to a proofing of the same event, has a state and a name
        (
            "INSERT INTO proof_client (org_id, event_id, proofing_id, name)"
            " VALUES (:org, :other, :proofing, 'Wrong event')"
        ),
        "UPDATE proof_client SET state = 'lost' WHERE id = :client",
        "UPDATE proof_client SET name = '' WHERE id = :client",
        # one link identifies one client; one submission per client and round
        (
            "INSERT INTO proof_client (org_id, event_id, proofing_id, name, grant_id)"
            " VALUES (:org, :event, :proofing, 'Same link', :grant)"
        ),
        (
            "INSERT INTO proof_submission (client_id, event_id, round, selected_count)"
            " VALUES (:client, :event, 1, 3)"
        ),
        "UPDATE proof_submission SET resolution = 'maybe' WHERE client_id = :client",
        # the collection a proofing uses cannot be deleted behind its back
        "DELETE FROM collection WHERE id = :coll",
    ]
    for sql in bad:
        with pytest.raises(IntegrityError), engine.begin() as c:
            c.execute(text(sql), ids)

    with engine.begin() as c:  # deleting the link keeps the client and the selection
        c.execute(text("DELETE FROM access_grant WHERE id = :grant"), ids)
        row = c.execute(
            text("SELECT grant_id FROM proof_client WHERE id = :client"), ids
        ).one()
        assert row.grant_id is None
        assert c.execute(text("SELECT count(*) FROM proof_selection")).scalar_one() == 1
    with engine.begin() as c:  # deleting the photo takes its choices with it, not the client
        c.execute(text("DELETE FROM media_asset WHERE id = :asset"), ids)
        assert c.execute(text("SELECT count(*) FROM proof_selection")).scalar_one() == 0
        assert c.execute(text("SELECT count(*) FROM proof_client")).scalar_one() == 1
    with engine.begin() as c:  # deleting the event removes the whole proofing
        c.execute(text("DELETE FROM event WHERE id = :event"), ids)
        for t in NEW_TABLES:
            assert c.execute(text(f"SELECT count(*) FROM {t}")).scalar_one() == 0

    command.downgrade(cfg, "0011")
    assert not (NEW_TABLES & _tables(engine))
    command.upgrade(cfg, "head")
    assert NEW_TABLES <= _tables(engine)
    command.check(cfg)
