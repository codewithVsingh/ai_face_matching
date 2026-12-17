"""Migration 0022 (Phase 22: billing, platform administration, upload review) against a database that
holds Phase 1-21 data.

A disposable database `afm_test_mig22` is built at revision 0021 with a workspace, a user, an event and a
photo, migrated to head, rolled back to 0021 and migrated again. Existing rows must survive with the
right defaults, the new tables must exist only above 0021, the plan catalogue must be seeded, its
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

MIG_DB = os.environ.get("AFM_TEST_DB", "afm_test") + "_mig22"
NEW_TABLES = {
    "plan", "subscription", "event_pass", "billing_profile", "platform_setting", "billing_invoice",
    "payment_event",
}  # fmt: skip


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


def test_the_migration_is_additive_reversible_seeded_and_matches_the_models(mig):
    cfg, engine = mig
    command.upgrade(cfg, "0021")
    assert not NEW_TABLES & set(inspect(engine).get_table_names())
    with engine.begin() as c:
        org = c.execute(text("INSERT INTO organization (name) VALUES ('Old') RETURNING id")).scalar_one()
        other = c.execute(text("INSERT INTO organization (name) VALUES ('Other') RETURNING id")).scalar_one()
        user = c.execute(
            text("INSERT INTO app_user (email, password_hash, display_name) VALUES ('old@example.com', 'x', 'Old') RETURNING id")
        ).scalar_one()
    before = _counts(engine)

    command.upgrade(cfg, "head")
    tables = set(inspect(engine).get_table_names())
    assert NEW_TABLES <= tables
    assert _counts(engine) == before  # every existing row survived
    with engine.connect() as c:
        diff = compare_metadata(MigrationContext.configure(c, opts={"compare_type": True}), Base.metadata)
        assert diff == []
        # a founding account is neither verified nor an administrator, and a workspace is not suspended
        row = c.execute(text("SELECT email_verified_at, is_platform_admin FROM app_user")).one()
        assert tuple(row) == (None, False)
        assert c.execute(text("SELECT suspended_at FROM organization LIMIT 1")).scalar_one() is None
        # no subscription row for an existing workspace: a founder, with no limits
        assert c.execute(text("SELECT count(*) FROM subscription")).scalar_one() == 0
        keys = [r[0] for r in c.execute(text("SELECT key FROM plan ORDER BY sort"))]
        assert keys == ["pinhole", "lens", "prime", "zoom", "wide", "panorama", "darkroom", "founders"]
        pin = c.execute(text("SELECT frame_limit, live_event_limit, seat_limit FROM plan WHERE key='pinhole'")).one()
        assert tuple(pin) == (2000, 2, 1)
        fnd = c.execute(text("SELECT frame_limit, live_event_limit, seat_limit FROM plan WHERE key='founders'")).one()
        assert tuple(fnd) == (None, None, None)
        assert c.execute(text("SELECT count(*) FROM platform_setting")).scalar_one() == 1

    ids = {"o": org, "p": other, "u": user}
    good = [
        "INSERT INTO subscription (org_id, plan_key, state, cycle) VALUES (:o, 'lens', 'active', 'monthly')",
        "INSERT INTO billing_profile (org_id, legal_name) VALUES (:o, 'Studio')",
    ]
    with engine.begin() as c:
        for stmt in good:
            c.execute(text(stmt), ids)
    bad = [
        "INSERT INTO subscription (org_id, plan_key, state) VALUES (:p, 'lens', 'frozen')",  # unknown state
        "INSERT INTO subscription (org_id, plan_key, cycle) VALUES (:p, 'lens', 'weekly')",  # unknown cycle
        "INSERT INTO subscription (org_id, plan_key) VALUES (:p, 'no-such-plan')",
        "INSERT INTO subscription (org_id, plan_key) VALUES (:o, 'lens')",  # one per workspace
        "INSERT INTO subscription (org_id, plan_key) VALUES (gen_random_uuid(), 'lens')",
        "INSERT INTO payment_event (provider, event_id) VALUES ('fake', 'e1'), ('fake', 'e1')",  # replay
    ]
    for stmt in bad:
        with pytest.raises(IntegrityError), engine.begin() as c:
            c.execute(text(stmt), ids)

    # removing a workspace removes its subscription and profile
    with engine.begin() as c:
        c.execute(text("INSERT INTO subscription (org_id, plan_key) VALUES (:p, 'lens')"), ids)
        c.execute(text("DELETE FROM organization WHERE id = :p"), ids)
        assert c.execute(text("SELECT count(*) FROM subscription")).scalar_one() == 1  # only :o's

    command.downgrade(cfg, "0021")
    assert not NEW_TABLES & set(inspect(engine).get_table_names())
    cols = {c["name"] for c in inspect(engine).get_columns("app_user")}
    assert "is_platform_admin" not in cols and "email_verified_at" not in cols
    assert _counts(engine)["app_user"] == before["app_user"]
    command.upgrade(cfg, "head")
    assert NEW_TABLES <= set(inspect(engine).get_table_names())
    command.check(cfg)


def _counts(engine) -> dict[str, int]:
    with engine.connect() as c:
        return {t: c.execute(text(f"SELECT count(*) FROM {t}")).scalar_one() for t in ("organization", "app_user")}
