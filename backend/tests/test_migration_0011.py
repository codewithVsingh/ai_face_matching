"""Migration 0011 (Phase 15) against a database that already holds Phase 11-14 data.

A disposable database `afm_test_mig11` is built at revision 0010 with a representative workspace (user,
event, album, photo, guest link and a guest session), migrated to head, rolled back to 0010 and migrated
again. Existing rows must survive every step and keep their meaning (every existing event is an
"event", no gallery design exists so every gallery keeps today's look), the new tables and columns must
exist only above 0010, their constraints must hold, and the models must match the migrations exactly.
It never touches any other database."""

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

MIG_DB = os.environ.get("AFM_TEST_DB", "afm_test") + "_mig11"
NEW_TABLES = {"gallery_design", "collection", "collection_item"}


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


def _columns(engine, table: str) -> set[str]:
    return {c["name"] for c in inspect(engine).get_columns(table)}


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
                "INSERT INTO access_grant (org_id, event_id, album_id, kind, token_hash)"
                " VALUES (:o, :e, :a, 'invite', :t) RETURNING id"
            ),
            {"o": org, "e": event, "a": album, "t": "t" * 64},
        ).scalar_one()
    return {
        "org": org,
        "event": event,
        "other": other,
        "album": album,
        "asset": asset,
        "foreign": foreign,
        "grant": grant,
    }


def _counts(engine) -> dict[str, int]:
    with engine.connect() as c:
        return {
            t: c.execute(text(f"SELECT count(*) FROM {t}")).scalar_one()
            for t in ("organization", "event", "album", "media_asset", "access_grant")
        }


def test_the_migration_is_additive_reversible_and_matches_the_models(mig):
    cfg, engine = mig
    command.upgrade(cfg, "0010")
    assert not (NEW_TABLES & _tables(engine))
    assert "kind" not in _columns(engine, "event")
    ids = _seed(engine)
    before = _counts(engine)

    command.upgrade(cfg, "head")
    assert NEW_TABLES <= _tables(engine)
    assert {"collection_id", "preview_draft"} <= _columns(engine, "access_grant")
    assert _counts(engine) == before  # nothing existing was touched
    with engine.connect() as c:
        diff = compare_metadata(
            MigrationContext.configure(c, opts={"compare_type": True}), Base.metadata
        )
        assert diff == []  # the models and the migration say the same thing
        # existing rows keep their meaning: every event is an "event", no design, no collection
        assert c.execute(text("SELECT count(*) FROM event WHERE kind <> 'event'")).scalar_one() == 0
        assert c.execute(text("SELECT count(*) FROM gallery_design")).scalar_one() == 0
        assert c.execute(text("SELECT count(*) FROM collection")).scalar_one() == 0
        g = c.execute(
            text("SELECT collection_id, preview_draft FROM access_grant WHERE id = :grant"), ids
        ).one()
        assert g.collection_id is None and g.preview_draft is False

    with engine.begin() as c:  # the new tables work against the old data
        coll = c.execute(
            text(
                "INSERT INTO collection (org_id, event_id, title, private) VALUES (:org, :event, 'Family', true)"
                " RETURNING id"
            ),
            ids,
        ).scalar_one()
        ids["coll"] = coll
        c.execute(
            text(
                "INSERT INTO collection_item (collection_id, asset_id, event_id) VALUES (:coll, :asset, :event)"
            ),
            ids,
        )
        c.execute(
            text(
                "INSERT INTO gallery_design (event_id, org_id, draft) VALUES (:event, :org, '{\"v\": 1}')"
            ),
            ids,
        )
        c.execute(
            text(
                "INSERT INTO access_grant (org_id, event_id, collection_id, kind, token_hash)"
                " VALUES (:org, :event, :coll, 'invite', :t)"
            ),
            {**ids, "t": "u" * 64},
        )
        c.execute(
            text(
                "INSERT INTO collection (org_id, event_id, title, kind, tag) VALUES (:org, :event, 'VIP', 'tag', 'vip')"
            ),
            ids,
        )
    bad = [
        # a standalone-gallery kind must be a known one
        "UPDATE event SET kind = 'album' WHERE id = :event",
        # a tag collection needs a tag, a manual one must not have one
        "INSERT INTO collection (org_id, event_id, title, kind) VALUES (:org, :event, 'No tag', 'tag')",
        "INSERT INTO collection (org_id, event_id, title, kind, tag) VALUES (:org, :event, 'Odd', 'manual', 'x')",
        "INSERT INTO collection (org_id, event_id, title) VALUES (:org, :event, '   ')",
        # a collection holds photos of its own event only
        "INSERT INTO collection_item (collection_id, asset_id, event_id) VALUES (:coll, :foreign, :event)",
        # a link is scoped to an album OR a collection, never both
        (
            "INSERT INTO access_grant (org_id, event_id, album_id, collection_id, kind, token_hash)"
            " VALUES (:org, :event, :album, :coll, 'invite', 'v')"
        ),
        # ... and to a collection of its own event
        (
            "INSERT INTO access_grant (org_id, event_id, collection_id, kind, token_hash)"
            " VALUES (:org, :other, :coll, 'invite', 'w')"
        ),
    ]
    for sql in bad:
        with pytest.raises(IntegrityError), engine.begin() as c:
            c.execute(text(sql), ids)

    with engine.begin() as c:  # deleting a collection ends the links made for it
        c.execute(text("DELETE FROM collection WHERE id = :coll"), ids)
        assert (
            c.execute(text("SELECT count(*) FROM access_grant")).scalar_one()
            == before["access_grant"]
        )
        assert (
            c.execute(text("SELECT count(*) FROM media_asset")).scalar_one()
            == before["media_asset"]
        )

    command.downgrade(cfg, "0010")
    assert not (NEW_TABLES & _tables(engine))
    assert "kind" not in _columns(engine, "event")
    assert not ({"collection_id", "preview_draft"} & _columns(engine, "access_grant"))
    # one grant created while at head was a collection link and went away with the collection
    assert _counts(engine) == before
    command.upgrade(cfg, "head")
    assert NEW_TABLES <= _tables(engine)
    assert _counts(engine) == before
