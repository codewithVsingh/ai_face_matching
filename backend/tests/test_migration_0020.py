"""Migration 0020 (Phase 20: desktop uploader device pairing) against a database that holds Phase 1-19 data.

A disposable database `afm_test_mig20` is built at revision 0019 with a workspace member, migrated to
head, rolled back to 0019 and migrated again. Existing rows must survive, the two new tables must exist
only above 0019, their constraints must hold, removing a member must remove their computers, and the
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

MIG_DB = os.environ.get("AFM_TEST_DB", "afm_test") + "_mig20"
NEW_TABLES = {"desktop_pairing", "desktop_device"}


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


def test_the_migration_is_additive_reversible_and_matches_the_models(mig):
    cfg, engine = mig
    command.upgrade(cfg, "0019")
    assert not (NEW_TABLES & _tables(engine))
    with engine.begin() as c:
        org = c.execute(text("INSERT INTO organization (name) VALUES ('Old') RETURNING id")).scalar_one()
        user = c.execute(
            text("INSERT INTO app_user (email, password_hash, display_name) VALUES ('old@example.com', 'x', 'Old') RETURNING id")
        ).scalar_one()
        c.execute(
            text("INSERT INTO membership (org_id, user_id, role) VALUES (:o, :u, 'photographer')"),
            {"o": org, "u": user},
        )
    ids = {"org": org, "user": user}

    command.upgrade(cfg, "head")
    assert NEW_TABLES <= _tables(engine)
    with engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM membership")).scalar_one() == 1
        diff = compare_metadata(MigrationContext.configure(c, opts={"compare_type": True}), Base.metadata)
        assert diff == []

    with engine.begin() as c:
        c.execute(
            text(
                "INSERT INTO desktop_device (org_id, user_id, label, token_hash, expires_at)"
                " VALUES (:org, :user, 'Laptop', 'h1', now() + interval '1 day')"
            ),
            ids,
        )
        c.execute(
            text(
                "INSERT INTO desktop_pairing (org_id, user_id, code_hash, expires_at)"
                " VALUES (:org, :user, 'c1', now() + interval '10 minutes')"
            ),
            ids,
        )
    bad = [
        # a blank or over-long name
        "INSERT INTO desktop_device (org_id, user_id, label, token_hash, expires_at) VALUES (:org, :user, '  ', 'h2', now())",
        "INSERT INTO desktop_device (org_id, user_id, label, token_hash, expires_at) VALUES (:org, :user, repeat('x', 61), 'h3', now())",
        # a token or code can exist once
        "INSERT INTO desktop_device (org_id, user_id, label, token_hash, expires_at) VALUES (:org, :user, 'Again', 'h1', now())",
        "INSERT INTO desktop_pairing (org_id, user_id, code_hash, expires_at) VALUES (:org, :user, 'c1', now())",
        # only a member of that workspace can own a computer or a code
        "INSERT INTO desktop_device (org_id, user_id, label, token_hash, expires_at) VALUES (:org, gen_random_uuid(), 'x', 'h4', now())",
        "INSERT INTO desktop_pairing (org_id, user_id, code_hash, expires_at) VALUES (gen_random_uuid(), :user, 'c2', now())",
    ]
    for stmt in bad:
        with pytest.raises(IntegrityError), engine.begin() as c:
            c.execute(text(stmt), ids)

    # removing the member removes their computers and codes; the workspace stays
    with engine.begin() as c:
        c.execute(text("DELETE FROM membership WHERE org_id = :org AND user_id = :user"), ids)
        for t in NEW_TABLES:
            assert c.execute(text(f"SELECT count(*) FROM {t}")).scalar_one() == 0
        assert c.execute(text("SELECT count(*) FROM organization WHERE id = :org"), ids).scalar_one() == 1

    command.downgrade(cfg, "0019")
    assert not (NEW_TABLES & _tables(engine))
    with engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM organization")).scalar_one() >= 1
    command.upgrade(cfg, "head")
    assert NEW_TABLES <= _tables(engine)
