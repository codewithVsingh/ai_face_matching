"""Migration 0021 (Phase 21: photographer portfolio) against a database that holds Phase 1-20 data.

A disposable database `afm_test_mig21` is built at revision 0020 with a workspace and a lead, migrated to
head, rolled back to 0020 and migrated again. Existing rows must survive, the new table must exist only
above 0020, its constraints must hold, a lead that came from a portfolio must be rewritten (not lost) on
the way down, and the models must match the migrations exactly. It never touches any other database."""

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

MIG_DB = os.environ.get("AFM_TEST_DB", "afm_test") + "_mig21"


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


def test_the_migration_is_additive_reversible_and_matches_the_models(mig):
    cfg, engine = mig
    command.upgrade(cfg, "0020")
    assert "portfolio" not in inspect(engine).get_table_names()
    with engine.begin() as c:
        org = c.execute(text("INSERT INTO organization (name) VALUES ('Old') RETURNING id")).scalar_one()
        other = c.execute(text("INSERT INTO organization (name) VALUES ('Other') RETURNING id")).scalar_one()
        c.execute(
            text("INSERT INTO crm_lead (org_id, name, source) VALUES (:o, 'Old lead', 'manual')"),
            {"o": org},
        )
        with pytest.raises(IntegrityError), c.begin_nested():  # the new source is not allowed before 0021
            c.execute(
                text("INSERT INTO crm_lead (org_id, name, source) VALUES (:o, 'x', 'portfolio')"),
                {"o": org},
            )

    command.upgrade(cfg, "head")
    assert "portfolio" in inspect(engine).get_table_names()
    with engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM crm_lead")).scalar_one() == 1
        diff = compare_metadata(MigrationContext.configure(c, opts={"compare_type": True}), Base.metadata)
        assert diff == []

    ids = {"o": org, "p": other}
    with engine.begin() as c:
        c.execute(text("INSERT INTO portfolio (org_id, slug) VALUES (:o, 'asha-rao')"), ids)
        c.execute(
            text("INSERT INTO crm_lead (org_id, name, source) VALUES (:o, 'From the page', 'portfolio')"),
            ids,
        )
        row = c.execute(text("SELECT live, indexable, enquiry_enabled FROM portfolio")).one()
        assert tuple(row) == (False, False, True)  # off, not indexed, enquiries on, until chosen
    bad = [
        "INSERT INTO portfolio (org_id, slug) VALUES (:p, 'asha-rao')",  # a slug is unique
        "INSERT INTO portfolio (org_id, slug) VALUES (:p, 'Upper')",  # lower-case only
        "INSERT INTO portfolio (org_id, slug) VALUES (:p, 'ab')",  # too short
        "INSERT INTO portfolio (org_id, slug) VALUES (:p, '-bad-')",  # no edge hyphens
        "INSERT INTO portfolio (org_id, slug) VALUES (:p, 'has space')",
        "INSERT INTO portfolio (org_id, slug) VALUES (:p, repeat('a', 41))",  # too long
        "INSERT INTO portfolio (org_id, slug, live) VALUES (:p, 'live-none', true)",  # live needs a snapshot
        "INSERT INTO portfolio (org_id, slug, custom_domain) VALUES (:p, 'domain-up', 'Photos.Example.com')",
        "INSERT INTO portfolio (org_id, slug) VALUES (gen_random_uuid(), 'no-such-org')",
    ]
    for stmt in bad:
        with pytest.raises(IntegrityError), engine.begin() as c:
            c.execute(text(stmt), ids)

    # removing the workspace removes its portfolio
    with engine.begin() as c:
        c.execute(text("DELETE FROM portfolio WHERE org_id = :o"), ids)
        c.execute(text("INSERT INTO portfolio (org_id, slug) VALUES (:p, 'goes-away')"), ids)
        c.execute(text("DELETE FROM organization WHERE id = :p"), ids)
        assert c.execute(text("SELECT count(*) FROM portfolio")).scalar_one() == 0

    command.downgrade(cfg, "0020")
    assert "portfolio" not in inspect(engine).get_table_names()
    with engine.connect() as c:
        rows = c.execute(text("SELECT name, source, source_detail FROM crm_lead ORDER BY name")).all()
        assert [tuple(r) for r in rows] == [
            ("From the page", "other", "portfolio"),  # rewritten, not lost
            ("Old lead", "manual", None),
        ]
    command.upgrade(cfg, "head")
    assert "portfolio" in inspect(engine).get_table_names()
