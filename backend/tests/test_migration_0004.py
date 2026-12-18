"""Migration 0004 (Phase 6) against a database that already holds Phase 5 data.

A disposable database `afm_test_mig` is built at revision 0003, filled with a representative
workspace (user, event, a ready photo with its three stored objects, a finished job, an export), then
migrated to head, rolled back to 0003 and migrated again. Existing rows must survive every step,
existing behaviour must stay (legacy local provider, nothing trashed), and the models must match the
migrations. It never touches any other database.
"""

from __future__ import annotations

import os

import pytest
from alembic.config import Config
from sqlalchemy import create_engine, inspect, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from alembic import command
from app.config import get_settings
from app.models import MediaAsset, Organization, StorageObject
from tests.conftest import BACKEND

MIG_DB = os.environ.get("AFM_TEST_DB", "afm_test") + "_mig"
NEW_TABLES = {"upload_session", "usage_ledger", "storage_migration", "storage_migration_item"}
NEW_COLUMNS = {
    "media_asset": {
        "deleted_at",
        "deleted_by",
        "hidden_by_trash",
        "camera_make",
        "camera_model",
        "exif_orientation",
        "image_format",
        "failure_code",
    },
    "storage_object": {"bucket", "version_id", "etag", "checksum_source", "recipe"},
    "processing_job": {"lease_token", "failure_code", "started_at", "finished_at"},
    "organization": {"storage_quota_bytes"},
    "export_job": {"storage_backend"},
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


def _seed_phase5_data(engine) -> dict:
    """What a Phase 5 installation looks like: one photo, three stored files, a job, an export."""
    with engine.begin() as c:
        org = c.execute(
            text("INSERT INTO organization (name) VALUES ('Old Studio') RETURNING id")
        ).scalar_one()
        user = c.execute(
            text(
                "INSERT INTO app_user (email, password_hash, display_name) "
                "VALUES ('old@example.com', 'x', 'Old') RETURNING id"
            )
        ).scalar_one()
        c.execute(
            text("INSERT INTO membership (org_id, user_id, role) VALUES (:o, :u, 'owner')"),
            {"o": org, "u": user},
        )
        event = c.execute(
            text("INSERT INTO event (org_id, name) VALUES (:o, 'Old wedding') RETURNING id"),
            {"o": org},
        ).scalar_one()
        asset = c.execute(
            text(
                "INSERT INTO media_asset (org_id, event_id, original_filename, content_type, byte_size, sha256, status) "
                "VALUES (:o, :e, 'IMG_0001.jpg', 'image/jpeg', 1234, :h, 'ready') RETURNING id"
            ),
            {"o": org, "e": event, "h": "a" * 64},
        ).scalar_one()
        for kind, ext in (("original", "jpg"), ("thumb", "jpg"), ("preview", "jpg")):
            c.execute(
                text(
                    "INSERT INTO storage_object (org_id, asset_id, kind, key, content_type, byte_size, sha256) "
                    "VALUES (:o, :a, :k, :key, 'image/jpeg', 100, :h)"
                ),
                {
                    "o": org,
                    "a": asset,
                    "k": kind,
                    "key": f"{org}/{event}/{asset}/{kind}.{ext}",
                    "h": "b" * 64,
                },
            )
        c.execute(
            text(
                "INSERT INTO processing_job (kind, dedupe_key, org_id, event_id, asset_id, state) "
                "VALUES ('process_asset', 'old-1', :o, :e, :a, 'succeeded')"
            ),
            {"o": org, "e": event, "a": asset},
        )
        c.execute(
            text(
                "INSERT INTO export_job (org_id, event_id, user_id, scope, quality, expires_at) "
                "VALUES (:o, :e, :u, 'all', 'original', now() + interval '1 day')"
            ),
            {"o": org, "e": event, "u": user},
        )
    return {"org": org, "event": event, "asset": asset}


def _counts(engine) -> dict[str, int]:
    tables = (
        "organization",
        "app_user",
        "membership",
        "event",
        "media_asset",
        "storage_object",
        "processing_job",
        "export_job",
    )
    with engine.connect() as c:
        return {t: c.execute(text(f"SELECT count(*) FROM {t}")).scalar_one() for t in tables}


def _columns(engine, table: str) -> set[str]:
    return {col["name"] for col in inspect(engine).get_columns(table)}


def test_phase5_data_survives_upgrade_downgrade_and_reupgrade(mig):
    cfg, engine = mig
    command.upgrade(cfg, "0003")
    ids = _seed_phase5_data(engine)
    before = _counts(engine)
    assert before["media_asset"] == 1 and before["storage_object"] == 3

    # ---- upgrade to head ---------------------------------------------------------------------
    command.upgrade(cfg, "head")
    assert _counts(engine) == before, "an upgrade must not add, drop or rewrite rows"
    insp = inspect(engine)
    assert NEW_TABLES <= set(insp.get_table_names())
    for table, cols in NEW_COLUMNS.items():
        assert cols <= _columns(engine, table), (
            f"{table} is missing {cols - _columns(engine, table)}"
        )

    with Session(engine) as db:  # the CURRENT models read the migrated old data
        asset = db.get(MediaAsset, ids["asset"])
        assert (
            asset.status == "ready" and asset.deleted_at is None and asset.hidden_by_trash is False
        )
        assert asset.failure_code is None and asset.exif_orientation is None
        objects = db.scalars(
            select(StorageObject).where(StorageObject.asset_id == ids["asset"])
        ).all()
        assert {o.kind for o in objects} == {"original", "thumb", "preview"}
        for o in objects:
            assert o.backend == "local", "existing files stay on the legacy provider"
            assert o.bucket is None and o.version_id is None and o.recipe is None
        assert db.get(Organization, ids["org"]).storage_quota_bytes is None  # no quota unless set

    with engine.connect() as c:
        for table in NEW_TABLES:
            assert c.execute(text(f"SELECT count(*) FROM {table}")).scalar_one() == 0

    # the new constraints really exist and bite
    with pytest.raises(IntegrityError), engine.begin() as c:
        c.execute(text("UPDATE media_asset SET exif_orientation = 9"))
    with pytest.raises(IntegrityError), engine.begin() as c:
        c.execute(text("UPDATE organization SET storage_quota_bytes = -1"))

    # models and migrations agree (no drift): alembic reports nothing left to generate
    command.check(cfg)

    # ---- roll back to 0003: Phase 6 structures go, Phase 5 data stays -----------------------------
    command.downgrade(cfg, "0003")
    assert _counts(engine) == before
    insp = inspect(engine)
    assert not (NEW_TABLES & set(insp.get_table_names()))
    for table, cols in NEW_COLUMNS.items():
        assert not (cols & _columns(engine, table)), (
            f"{table} kept {cols & _columns(engine, table)}"
        )
    with engine.connect() as c:
        row = c.execute(
            text("SELECT original_filename, byte_size, sha256, status FROM media_asset")
        ).one()
        assert tuple(row) == ("IMG_0001.jpg", 1234, "a" * 64, "ready")
        keys = {r[0] for r in c.execute(text("SELECT key FROM storage_object"))}
        assert keys == {
            f"{ids['org']}/{ids['event']}/{ids['asset']}/{k}.jpg"
            for k in ("original", "thumb", "preview")
        }

    # ---- and forward again ----------------------------------------------------------------------
    command.upgrade(cfg, "head")
    assert _counts(engine) == before
    assert NEW_TABLES <= set(inspect(engine).get_table_names())
    command.check(cfg)


def _at_revision(cfg, engine, rev: str) -> None:
    """The module-scoped database may have been left at any revision by an earlier test."""
    now = _current(engine) if "alembic_version" in _tables(engine) else None
    if now in ("0005", "0006", "0007", "0008", "0009", "0010", "0011", "0012", "0013", "0014", "0015", "0016", "0017", "0018", "0019", "0020", "0021", "0022", "0023", "0024", "0025", "0026", "0027", "0028", "0029", "0030") and rev == "0004":
        command.downgrade(cfg, "0004")  # 0005-0025 only add tables and columns
    else:
        command.upgrade(cfg, rev)


def _current(engine) -> str:
    with engine.connect() as c:
        return c.execute(text("SELECT version_num FROM alembic_version")).scalar_one()


def test_downgrade_refuses_to_discard_phase6_data_unless_forced(mig, monkeypatch):
    """Phase 6.5 guard: a downgrade after real Phase 6 use must not silently lose trash state,
    cloud-routing information or unfinished uploads."""
    cfg, engine = mig
    _at_revision(cfg, engine, "0004")  # this guard belongs to 0004; 0005 has its own test
    monkeypatch.delenv("AFM_ALLOW_LOSSY_DOWNGRADE", raising=False)
    assert _current(engine) == "0004"

    def refused(fragment: str) -> None:
        with pytest.raises(RuntimeError, match=fragment):
            command.downgrade(cfg, "0003")
        # nothing was changed: still at head, new columns still there (the guard runs first)
        assert _current(engine) == "0004"
        assert "deleted_at" in _columns(engine, "media_asset")

    # 1. a trashed photo
    with engine.begin() as c:
        c.execute(
            text(
                "UPDATE media_asset SET deleted_at = now(), hidden_at = now(), hidden_by_trash = true"
            )
        )
    refused("trashed photo")
    # 2. an object stored outside the local disk
    with engine.begin() as c:
        c.execute(
            text(
                "UPDATE media_asset SET deleted_at = NULL, hidden_at = NULL, hidden_by_trash = false"
            )
        )
        c.execute(
            text(
                "UPDATE storage_object SET backend = 'local_s3', bucket = 'b' WHERE kind = 'original'"
            )
        )
    refused("outside the local disk")
    # 3. an unfinished upload session
    with engine.begin() as c:
        c.execute(text("UPDATE storage_object SET backend = 'local', bucket = NULL"))
        c.execute(
            text(
                "INSERT INTO upload_session (org_id, event_id, idempotency_key, request_hash, display_filename,"
                " declared_size, declared_content_type, mode, provider, staging_key, expires_at)"
                " SELECT org_id, id, 'k', 'h', 'x.jpg', 10, 'image/jpeg', 'single', 'local_s3', 'v1/staging/x',"
                " now() + interval '1 hour' FROM event"
            )
        )
    refused("unfinished upload")

    # with nothing in use the downgrade is allowed again
    with engine.begin() as c:
        c.execute(text("UPDATE upload_session SET state = 'canceled', reserved_bytes = 0"))
    # (a finished session is history, not in-flight work: the plain downgrade is allowed)
    command.downgrade(cfg, "0003")
    assert _current(engine) == "0003"
    command.upgrade(cfg, "head")


def test_forced_downgrade_keeps_a_trashed_photo_hidden_from_guests(mig, monkeypatch):
    cfg, engine = mig
    command.upgrade(cfg, "head")
    with engine.begin() as c:
        c.execute(
            text(
                "UPDATE media_asset SET deleted_at = now(), hidden_at = now(), hidden_by_trash = true"
            )
        )
    monkeypatch.setenv("AFM_ALLOW_LOSSY_DOWNGRADE", "1")
    command.downgrade(cfg, "0003")
    with engine.connect() as c:
        # the trash marker is gone, but the photo was hidden when it was trashed and stays hidden:
        # a guest never sees a photo that was in the trash
        assert c.execute(text("SELECT hidden_at IS NOT NULL FROM media_asset")).scalar_one() is True
    command.upgrade(cfg, "head")


def test_0005_adds_only_two_empty_tables_and_downgrades_cleanly(mig):
    """Phase 7 migration: additive (rate-limit counters, register progress); existing data untouched."""
    cfg, engine = mig
    _at_revision(cfg, engine, "0004")
    with engine.begin() as c:
        c.execute(text("INSERT INTO organization (id, name) VALUES (gen_random_uuid(), 'Keep me')"))
        orgs = c.execute(text("SELECT count(*) FROM organization")).scalar_one()
    before = _tables(engine)
    command.upgrade(cfg, "0005")
    assert _tables(engine) - before == {"rate_limit_counter", "register_applied"}
    with engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM organization")).scalar_one() == orgs
        assert c.execute(text("SELECT count(*) FROM rate_limit_counter")).scalar_one() == 0
    command.downgrade(cfg, "0004")
    assert _tables(engine) == before
    with engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM organization")).scalar_one() == orgs


def _tables(engine) -> set[str]:
    with engine.connect() as c:
        return {
            r[0]
            for r in c.execute(text("SELECT tablename FROM pg_tables WHERE schemaname='public'"))
        }


def test_0006_is_additive_keeps_existing_workspaces_completed_and_guards_the_downgrade(mig):
    """Phase 8 migration: profile columns, wider roles, invitations, notifications."""
    cfg, engine = mig
    _at_revision(cfg, engine, "0004")
    command.upgrade(cfg, "0005")
    with engine.begin() as c:
        c.execute(
            text("DELETE FROM app_user WHERE email = 'old@example.com'")
        )  # aborted-run leftovers
        c.execute(text("DELETE FROM organization WHERE name = 'Legacy'"))
        c.execute(text("INSERT INTO organization (id, name) VALUES (gen_random_uuid(), 'Legacy')"))
        c.execute(
            text(
                "INSERT INTO app_user (id, email, password_hash, display_name) VALUES (gen_random_uuid(), 'old@example.com', 'x', 'Old')"
            )
        )
        c.execute(
            text(
                "INSERT INTO membership (org_id, user_id, role) SELECT o.id, u.id, 'owner' FROM organization o, app_user u WHERE o.name='Legacy' AND u.email='old@example.com'"
            )
        )
    before = _tables(engine)
    command.upgrade(cfg, "0006")
    assert _tables(engine) - before == {"workspace_invitation", "notification"}
    with engine.connect() as c:  # existing workspaces are NOT pushed through onboarding
        assert (
            c.execute(
                text("SELECT onboarding_status FROM organization WHERE name='Legacy'")
            ).scalar_one()
            == "completed"
        )
        assert (
            c.execute(text("SELECT count(*) FROM membership WHERE role='owner'")).scalar_one() >= 1
        )
    with engine.begin() as c:
        c.execute(
            text(
                "UPDATE membership SET role='admin' WHERE org_id=(SELECT id FROM organization WHERE name='Legacy')"
            )
        )
    with pytest.raises(RuntimeError, match="refusing to downgrade"):
        command.downgrade(cfg, "0005")
    assert _current(engine) == "0006"
    with engine.begin() as c:
        c.execute(text("UPDATE membership SET role='photographer' WHERE role='admin'"))
    command.downgrade(cfg, "0005")
    assert _current(engine) == "0005"
    assert "notification" not in _tables(engine)
    command.upgrade(cfg, "head")


def test_0007_is_additive_keeps_existing_events_private_and_downgrades_cleanly(mig):
    """Phase 9 migration: event details, cover photo, event assignments, AI usage ledger."""
    cfg, engine = mig
    _at_revision(cfg, engine, "0004")
    command.upgrade(cfg, "0006")
    with engine.begin() as c:
        c.execute(text("DELETE FROM app_user WHERE email = 'old9@example.com'"))
        c.execute(text("DELETE FROM organization WHERE name = 'Legacy9'"))
        org = c.execute(
            text("INSERT INTO organization (id, name) VALUES (gen_random_uuid(), 'Legacy9') RETURNING id")
        ).scalar_one()
        c.execute(
            text("INSERT INTO event (org_id, name) VALUES (:o, 'Old Wedding')"), {"o": org}
        )
    before = _tables(engine)
    command.upgrade(cfg, "0007")
    assert _tables(engine) - before == {"event_assignment", "ai_usage"}
    with engine.connect() as c:
        row = c.execute(
            text(
                "SELECT event_type, end_date, location, description, client_name, client_email, "
                "client_phone, internal_notes, cover_asset_id, state FROM event WHERE name='Old Wedding'"
            )
        ).one()
        assert row[:9] == (None,) * 9  # nothing invented for existing events
        assert row[9] == "active"
        # no live guest link was created: the existing private event stays private
        assert c.execute(text("SELECT count(*) FROM access_grant")).scalar_one() == 0
    command.downgrade(cfg, "0006")
    assert _current(engine) == "0006"
    assert {"event_assignment", "ai_usage"}.isdisjoint(_tables(engine))
    with engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM event WHERE name='Old Wedding'")).scalar_one() == 1
    command.upgrade(cfg, "head")
    command.upgrade(cfg, "head")
    command.check(cfg)  # models and migrations agree (0007 is no longer the head)


def test_0008_is_additive_keeps_photos_and_albums_and_downgrades_cleanly(mig):
    """Phase 10 migration: favorites, tags, album/folder covers, worker heartbeat."""
    cfg, engine = mig
    _at_revision(cfg, engine, "0004")
    command.upgrade(cfg, "0007")
    with engine.begin() as c:
        c.execute(text("DELETE FROM organization WHERE name = 'Legacy10'"))
        org = c.execute(
            text("INSERT INTO organization (id, name) VALUES (gen_random_uuid(), 'Legacy10') RETURNING id")
        ).scalar_one()
        ev = c.execute(
            text("INSERT INTO event (org_id, name) VALUES (:o, 'Old Event') RETURNING id"), {"o": org}
        ).scalar_one()
        c.execute(
            text("INSERT INTO album (org_id, event_id, title, position) VALUES (:o, :e, 'Haldi', 1)"),
            {"o": org, "e": ev},
        )
    before = _tables(engine)
    command.upgrade(cfg, "0008")
    assert _tables(engine) - before == {"worker_heartbeat"}
    assert {"favorite", "tags"} <= _columns(engine, "media_asset")
    assert "cover_asset_id" in _columns(engine, "album") | _columns(engine, "folder")
    with engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM album WHERE title='Haldi'")).scalar_one() == 1
        assert c.execute(text("SELECT cover_asset_id FROM album WHERE title='Haldi'")).scalar_one() is None
    command.downgrade(cfg, "0007")
    assert _current(engine) == "0007"
    assert "worker_heartbeat" not in _tables(engine)
    assert not ({"favorite", "tags"} & _columns(engine, "media_asset"))
    with engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM album WHERE title='Haldi'")).scalar_one() == 1
    command.upgrade(cfg, "head")
    command.check(cfg)


def test_0009_is_additive_keeps_links_and_downloads_and_downgrades_cleanly(mig):
    """Phase 11 migration: highlights, preview grants, the 'selected' download scope."""
    cfg, engine = mig
    _at_revision(cfg, engine, "0004")
    command.upgrade(cfg, "0008")
    with engine.begin() as c:
        c.execute(text("DELETE FROM organization WHERE name = 'Legacy11'"))
        org = c.execute(
            text("INSERT INTO organization (id, name) VALUES (gen_random_uuid(), 'Legacy11') RETURNING id")
        ).scalar_one()
        ev = c.execute(
            text("INSERT INTO event (org_id, name) VALUES (:o, 'Old Event') RETURNING id"), {"o": org}
        ).scalar_one()
        c.execute(
            text(
                "INSERT INTO access_grant (org_id, event_id, kind, token_hash, can_download, download_quality) "
                "VALUES (:o, :e, 'invite', 'h-legacy11', true, 'web')"
            ),
            {"o": org, "e": ev},
        )
    before = _tables(engine)
    command.upgrade(cfg, "0009")
    assert _tables(engine) - before == {"event_highlight"}
    assert {"preview", "preview_of_kind"} <= _columns(engine, "access_grant")
    with engine.connect() as c:
        row = c.execute(text("SELECT preview, preview_of_kind, can_download FROM access_grant WHERE token_hash='h-legacy11'")).one()
        assert row == (False, None, True)  # an existing link stays an ordinary link
    # (0009 is no longer the head, so the models-vs-migrations check runs at head below)
    command.downgrade(cfg, "0008")
    assert _current(engine) == "0008"
    assert "event_highlight" not in _tables(engine)
    assert not ({"preview"} & _columns(engine, "access_grant"))
    with engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM access_grant WHERE token_hash='h-legacy11'")).scalar_one() == 1
    command.upgrade(cfg, "head")
    command.check(cfg)
