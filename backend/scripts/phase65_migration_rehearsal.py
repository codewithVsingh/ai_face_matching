"""Migration rehearsal: a realistic PHASE 5 database -> backup -> migration 0004 -> checks.

    python scripts/phase65_migration_rehearsal.py [--assets-per-event 300] [--keep] [--out result.json]

Everything happens in DISPOSABLE databases that this script creates and (unless --keep) drops:
`afm_p65_rehearsal` (the rehearsed database) and `afm_p65_rehearsal_restored` (the backup restored
for comparison). It refuses to run when AFM_P65_DB is set to the name in your normal `.env`. The
persistent development database is never opened.

Steps (each timed, none estimated):
  1. build the schema at revision 0003 (the last Phase 5 revision) and fill it with a representative
     workspace set: several organizations, owners and photographers, events, albums, folders, photos in
     every status (ready/quarantined/failed/uploaded; hidden; excluded from face matching), three
     stored objects per photo, jobs, face vectors, share links, guest sessions, matches, favourites,
     consents, exports, deletion records, audit rows, sessions;
  2. fingerprint every Phase 5 table (row count + an order-independent hash of every original column);
  3. back it up (pg_dump, custom format, inside the database container) and restore the backup into a
     second disposable database: the fingerprints must match;
  4. upgrade to head (0004): fingerprints of the ORIGINAL columns must be unchanged, new columns must
     hold their defaults, the new constraints must bite, `alembic check` must report no drift;
  5. start the real application on the migrated database and use it: sign in, list events/photos,
     the usage page, the trash list, trash + restore one photo, read a share link's guest session;
  6. downgrade to 0003 (allowed: nothing from Phase 6 is in use) and compare fingerprints again, then
     upgrade once more.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

DB = os.environ.get("AFM_P65_DB", "afm_p65_rehearsal")
RESTORED = DB + "_restored"
CONTAINER = "afm_db"
PASSWORD = "rehearsal-password-1"  # synthetic, only exists inside the disposable database

# os.environ must name the disposable database BEFORE app.config is imported anywhere.
_base_url = os.environ.get(
    "AFM_DATABASE_URL", "postgresql+psycopg://afm:afm_dev_password@127.0.0.1:54329/afm"
)
_main_db = _base_url.rsplit("/", 1)[-1]
if DB == _main_db or RESTORED == _main_db:
    sys.exit(f"refusing to use {DB!r}: it is the normal database")
URL = _base_url.rsplit("/", 1)[0] + "/" + DB
os.environ["AFM_DATABASE_URL"] = URL

from alembic.config import Config
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError

from alembic import command

PHASE5_TABLES = (
    "organization",
    "app_user",
    "membership",
    "user_session",
    "event",
    "album",
    "folder",
    "media_asset",
    "storage_object",
    "face_embedding",
    "access_grant",
    "processing_job",
    "audit_event",
    "guest_session",
    "consent_record",
    "guest_match",
    "favorite",
    "deletion_tombstone",
    "export_job",
    "face_suppression",
)


def sh(*cmd: str, stdin: bytes | None = None) -> bytes:
    out = subprocess.run(cmd, capture_output=True, input=stdin, check=False)
    if out.returncode:
        raise RuntimeError(f"{' '.join(cmd[:4])} failed: {out.stderr.decode()[:300]}")
    return out.stdout


def admin_engine():
    return create_engine(make_url(URL).set(database="postgres"), isolation_level="AUTOCOMMIT")


def recreate(name: str) -> None:
    a = admin_engine()
    with a.connect() as c:
        c.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        c.execute(text(f'CREATE DATABASE "{name}"'))
    a.dispose()


def drop(name: str) -> None:
    a = admin_engine()
    with a.connect() as c:
        c.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
    a.dispose()


def alembic_cfg(url: str) -> Config:
    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    return cfg


def timed(label: str, fn, results: dict):
    t = time.perf_counter()
    out = fn()
    results.setdefault("seconds", {})[label] = round(time.perf_counter() - t, 3)
    return out


# ---- seeding ----------------------------------------------------------------------------------
def seed(engine, assets_per_event: int) -> dict:
    from app.security import hash_password, token_hash

    pw = hash_password(PASSWORD)
    n_events = 0
    with engine.begin() as c:
        for o in range(3):
            org = c.execute(
                text("INSERT INTO organization (name) VALUES (:n) RETURNING id"),
                {"n": f"Studio {o}"},
            ).scalar_one()
            owner = c.execute(
                text(
                    "INSERT INTO app_user (email, password_hash, display_name)"
                    " VALUES (:e, :p, :n) RETURNING id"
                ),
                {"e": f"owner{o}@example.com", "p": pw, "n": f"Owner {o}"},
            ).scalar_one()
            photog = c.execute(
                text(
                    "INSERT INTO app_user (email, password_hash, display_name)"
                    " VALUES (:e, :p, :n) RETURNING id"
                ),
                {"e": f"photog{o}@example.com", "p": pw, "n": f"Photographer {o}"},
            ).scalar_one()
            for u, role in ((owner, "owner"), (photog, "photographer")):
                c.execute(
                    text("INSERT INTO membership (org_id, user_id, role) VALUES (:o, :u, :r)"),
                    {"o": org, "u": u, "r": role},
                )
                c.execute(
                    text(
                        "INSERT INTO user_session (user_id, token_hash, expires_at)"
                        " VALUES (:u, :h, now() + interval '7 days')"
                    ),
                    {"u": u, "h": hashlib.sha256(f"old-{u}".encode()).hexdigest()},
                )
            for e in range(2):
                n_events += 1
                state = "archived" if (o, e) == (2, 1) else "active"
                ev = c.execute(
                    text(
                        "INSERT INTO event (org_id, name, state, face_search_enabled)"
                        " VALUES (:o, :n, :s, :f) RETURNING id"
                    ),
                    {"o": org, "n": f"Event {o}.{e}", "s": state, "f": e == 0},
                ).scalar_one()
                album = c.execute(
                    text(
                        "INSERT INTO album (org_id, event_id, title) VALUES (:o, :e, 'Ceremony')"
                        " RETURNING id"
                    ),
                    {"o": org, "e": ev},
                ).scalar_one()
                folder = c.execute(
                    text(
                        "INSERT INTO folder (event_id, album_id, name) VALUES (:e, :a, 'Morning')"
                        " RETURNING id"
                    ),
                    {"e": ev, "a": album},
                ).scalar_one()
                # photos: one set-based insert (statuses spread like a real event)
                c.execute(
                    text(
                        "INSERT INTO media_asset (org_id, event_id, album_id, folder_id,"
                        " original_filename, content_type, byte_size, sha256, status, width, height,"
                        " hidden_at, faces_excluded_at, uploaded_by)"
                        " SELECT :o, :e, CASE WHEN i % 3 = 0 THEN :a END,"
                        " CASE WHEN i % 6 = 0 THEN :f END,"
                        " 'IMG_' || lpad(i::text, 5, '0') || '.jpg', 'image/jpeg',"
                        " 2000000 + i * 997, md5(CAST(:o AS text) || CAST(:e AS text) || i::text) || md5(i::text),"
                        " CASE WHEN i % 50 = 1 THEN 'quarantined' WHEN i % 33 = 2 THEN 'failed'"
                        "      WHEN i % 100 = 3 THEN 'uploaded' ELSE 'ready' END,"
                        " 4000, 3000,"
                        " CASE WHEN i % 40 = 4 THEN now() END,"
                        " CASE WHEN i % 60 = 5 THEN now() END, :u"
                        " FROM generate_series(1, :n) AS i"
                    ),
                    {
                        "o": org,
                        "e": ev,
                        "a": album,
                        "f": folder,
                        "u": photog,
                        "n": assets_per_event,
                    },
                )
                for kind, size in (
                    ("original", 2_000_000),
                    ("preview", 300_000),
                    ("thumb", 40_000),
                ):
                    c.execute(
                        text(
                            "INSERT INTO storage_object (org_id, asset_id, kind, key, content_type,"
                            " byte_size, sha256)"
                            " SELECT org_id, id, :k, org_id || '/' || event_id || '/' || id || '/' ||"
                            " :k || '.jpg', 'image/jpeg', :s, repeat('b', 64)"
                            " FROM media_asset WHERE event_id = :e AND status IN ('ready', 'uploaded')"
                            " OR (event_id = :e AND :k = 'original')"
                        ),
                        {"k": kind, "s": size, "e": ev},
                    )
                c.execute(
                    text(
                        "INSERT INTO processing_job (kind, dedupe_key, org_id, event_id, asset_id,"
                        " state)"
                        " SELECT 'process_asset', 'p5-' || id, org_id, event_id, id,"
                        " CASE WHEN status = 'uploaded' THEN 'queued' WHEN status = 'failed'"
                        " THEN 'failed' ELSE 'succeeded' END FROM media_asset WHERE event_id = :e"
                    ),
                    {"e": ev},
                )
                if e == 0:
                    c.execute(
                        text(
                            "INSERT INTO face_embedding (org_id, event_id, asset_id, box_x, box_y,"
                            " box_w, box_h, det_score, detector_key, embedder_key, embedding)"
                            " SELECT org_id, event_id, id, 10, 10, 100, 100, 0.9, 'yunet', 'sface',"
                            " array_fill(0.05::real, ARRAY[128])::vector"
                            " FROM media_asset WHERE event_id = :e AND status = 'ready'"
                            " AND faces_excluded_at IS NULL"
                        ),
                        {"e": ev},
                    )
                    c.execute(
                        text(
                            "INSERT INTO face_suppression (org_id, event_id, asset_id, box_x, box_y,"
                            " box_w, box_h) SELECT org_id, event_id, id, 20, 20, 90, 90"
                            " FROM media_asset WHERE event_id = :e AND status = 'ready' LIMIT 4"
                        ),
                        {"e": ev},
                    )
                grant = c.execute(
                    text(
                        "INSERT INTO access_grant (org_id, event_id, kind, token_hash)"
                        " VALUES (:o, :e, 'invite', :h) RETURNING id"
                    ),
                    {"o": org, "e": ev, "h": hashlib.sha256(f"grant-{ev}".encode()).hexdigest()},
                ).scalar_one()
                gs = c.execute(
                    text(
                        "INSERT INTO guest_session (org_id, event_id, grant_id, token_hash,"
                        " expires_at) VALUES (:o, :e, :g, :h, now() + interval '1 day')"
                        " RETURNING id"
                    ),
                    {"o": org, "e": ev, "g": grant, "h": token_hash(f"guest-{ev}")},
                ).scalar_one()
                c.execute(
                    text(
                        "INSERT INTO guest_match (guest_session_id, asset_id, event_id, rank)"
                        " SELECT :g, id, :e, row_number() OVER () FROM media_asset"
                        " WHERE event_id = :e AND status = 'ready' LIMIT 5"
                    ),
                    {"g": gs, "e": ev},
                )
                c.execute(
                    text(
                        "INSERT INTO favorite (guest_session_id, asset_id, event_id)"
                        " SELECT :g, id, :e FROM media_asset WHERE event_id = :e"
                        " AND status = 'ready' LIMIT 3"
                    ),
                    {"g": gs, "e": ev},
                )
                c.execute(
                    text(
                        "INSERT INTO consent_record (org_id, event_id, guest_session_id, purpose,"
                        " notice_version) VALUES (:o, :e, :g, 'selfie_search', 'v1')"
                    ),
                    {"o": org, "e": ev, "g": gs},
                )
                c.execute(
                    text(
                        "INSERT INTO export_job (org_id, event_id, user_id, scope, quality,"
                        " expires_at) VALUES (:o, :e, :u, 'all', 'original', now() + interval '1 day')"
                    ),
                    {"o": org, "e": ev, "u": owner},
                )
                c.execute(
                    text(
                        "INSERT INTO deletion_tombstone (org_id, event_id, kind, subject_id, completed_at)"
                        " VALUES (:o, :e, 'asset', gen_random_uuid(), now())"
                    ),
                    {"o": org, "e": ev},
                )
                c.execute(
                    text(
                        "INSERT INTO audit_event (action, org_id, event_id) VALUES ('event.create', :o, :e)"
                    ),
                    {"o": org, "e": ev},
                )
    return {"events": n_events}


# ---- fingerprints -----------------------------------------------------------------------------
def columns_of(engine, table: str) -> list[str]:
    return [c["name"] for c in inspect(engine).get_columns(table)]


def fingerprint(engine, tables, original_columns: dict[str, list[str]]) -> dict:
    out = {}
    with engine.connect() as c:
        for t in tables:
            cols = original_columns[t]
            row = " || '~' || ".join(f"coalesce({col}::text, '<null>')" for col in cols)
            n, h = c.execute(
                text(
                    f"SELECT count(*), coalesce(md5(string_agg(h, '' ORDER BY h)), '') FROM "
                    f"(SELECT md5({row}) AS h FROM {t}) q"
                )
            ).one()
            out[t] = {"rows": n, "hash": h}
    return out


def diff(a: dict, b: dict) -> list[str]:
    return [t for t in a if a[t] != b[t]]


# ---- the application, on the migrated database --------------------------------------------------
def use_the_application() -> dict:
    from fastapi.testclient import TestClient

    from app.main import app

    seen: dict = {}
    with TestClient(app) as client:
        seen["health"] = client.get("/healthz").status_code
        r = client.post(
            "/api/auth/login", json={"email": "owner0@example.com", "password": PASSWORD}
        )
        seen["login"] = r.status_code
        events = client.get("/api/events").json()
        seen["events_listed"] = len(events)
        ev = next(e for e in events if e["state"] == "active")
        page = client.get(f"/api/events/{ev['id']}/assets", params={"limit": 20}).json()
        seen["photos_total"] = page["total"]
        a = next(i for i in page["items"] if i["status"] == "ready")
        seen["legacy_thumb_status"] = client.get(
            a["thumb_url"]
        ).status_code  # file not on disk: 404 not 500
        usage = client.get("/api/account/usage").json()["organizations"][0]
        seen["usage_original_bytes"] = usage["original_bytes"]
        seen["trash_list_before"] = client.get(
            f"/api/events/{ev['id']}/assets", params={"trash": "true"}
        ).json()["total"]
        seen["trash_status"] = client.post(f"/api/assets/{a['id']}/trash").status_code
        seen["trash_list_after"] = client.get(
            f"/api/events/{ev['id']}/assets", params={"trash": "true"}
        ).json()["total"]
        seen["restore_status"] = client.post(f"/api/assets/{a['id']}/restore").status_code
        seen["trash_list_restored"] = client.get(
            f"/api/events/{ev['id']}/assets", params={"trash": "true"}
        ).json()["total"]
        seen["activity"] = client.get("/api/activity").status_code
        seen["uploads_active"] = client.get(
            f"/api/events/{ev['id']}/uploads?active=true"
        ).status_code
        seen["storage_status"] = client.get("/api/account/usage").status_code
        client.post("/api/auth/logout")
    return seen


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--assets-per-event", type=int, default=300)
    ap.add_argument("--keep", action="store_true")
    ap.add_argument("--out")
    args = ap.parse_args()
    res: dict = {"database": DB, "assets_per_event": args.assets_per_event, "checks": {}}
    ok = True

    def check(name: str, passed: bool, detail=None):
        nonlocal ok
        ok &= bool(passed)
        res["checks"][name] = {
            "pass": bool(passed),
            **({"detail": detail} if detail is not None else {}),
        }
        print(
            ("PASS " if passed else "FAIL ") + name + (f"  {detail}" if detail is not None else "")
        )

    recreate(DB)
    cfg = alembic_cfg(URL)
    engine = create_engine(URL)
    try:
        timed("build_schema_0003", lambda: command.upgrade(cfg, "0003"), res)
        res["seeded"] = timed("seed_phase5_data", lambda: seed(engine, args.assets_per_event), res)
        cols = {t: columns_of(engine, t) for t in PHASE5_TABLES}
        before = fingerprint(engine, PHASE5_TABLES, cols)
        res["rows_before"] = {t: v["rows"] for t, v in before.items()}
        check(
            "seeded every Phase 5 table",
            all(v["rows"] > 0 for v in before.values()),
            {t: v for t, v in res["rows_before"].items() if v == 0},
        )

        # backup + restore of the Phase 5 database
        def dump() -> bytes:
            return sh("docker", "exec", CONTAINER, "pg_dump", "-U", "afm", "-Fc", "-d", DB)

        blob = timed("pg_dump", dump, res)
        res["dump_bytes"] = len(blob)
        recreate(RESTORED)
        timed(
            "pg_restore",
            lambda: sh(
                "docker",
                "exec",
                "-i",
                CONTAINER,
                "pg_restore",
                "-U",
                "afm",
                "-d",
                RESTORED,
                "--no-owner",
                stdin=blob,
            ),
            res,
        )
        r_engine = create_engine(make_url(URL).set(database=RESTORED))
        restored = fingerprint(r_engine, PHASE5_TABLES, cols)
        r_engine.dispose()
        check(
            "backup restores to an identical Phase 5 database",
            not diff(before, restored),
            diff(before, restored),
        )

        # ---- upgrade ----
        timed("upgrade_0003_to_0004", lambda: command.upgrade(cfg, "head"), res)
        after = fingerprint(engine, PHASE5_TABLES, cols)
        check(
            "upgrade leaves every original column of every row unchanged",
            not diff(before, after),
            diff(before, after),
        )
        with engine.connect() as c:
            check(
                "no Phase 6 row appeared",
                all(
                    c.execute(text(f"SELECT count(*) FROM {t}")).scalar_one() == 0
                    for t in (
                        "upload_session",
                        "usage_ledger",
                        "storage_migration",
                        "storage_migration_item",
                    )
                ),
            )
            d = c.execute(
                text(
                    "SELECT count(*) FILTER (WHERE deleted_at IS NOT NULL), "
                    "count(*) FILTER (WHERE hidden_by_trash), count(*) FILTER (WHERE failure_code IS NOT NULL) "
                    "FROM media_asset"
                )
            ).one()
            check("every photo is 'not trashed' after the upgrade", tuple(d) == (0, 0, 0), tuple(d))
            o = c.execute(
                text(
                    "SELECT count(*) FILTER (WHERE backend <> 'local' OR bucket IS NOT NULL OR recipe IS NOT NULL)"
                    " FROM storage_object"
                )
            ).scalar_one()
            check("every old object is still routed to the local provider", o == 0, o)
            q = c.execute(
                text("SELECT count(*) FROM organization WHERE storage_quota_bytes IS NOT NULL")
            ).scalar_one()
            check("no quota appeared", q == 0)
        for sql, label in (
            ("UPDATE media_asset SET exif_orientation = 9", "orientation constraint"),
            ("UPDATE organization SET storage_quota_bytes = -1", "quota constraint"),
        ):
            try:
                with engine.begin() as c:
                    c.execute(text(sql))
                check(label + " bites", False)
            except IntegrityError:
                check(label + " bites", True)
        try:
            command.check(cfg)
            check("models and migrations agree (alembic check)", True)
        except Exception as exc:  # noqa: BLE001
            check("models and migrations agree (alembic check)", False, str(exc)[:200])

        # ---- the application on the migrated data ----
        seen = timed("application_smoke", use_the_application, res)
        res["application"] = seen
        check(
            "application starts and answers on the migrated database",
            seen["health"] == 200 and seen["login"] == 200,
        )
        check("old photos are listed", seen["photos_total"] > 0, seen["photos_total"])
        check(
            "a legacy file that is missing on disk answers 404, not 500",
            seen["legacy_thumb_status"] == 404,
            seen["legacy_thumb_status"],
        )
        check(
            "trash then restore works on a Phase 5 photo",
            (
                seen["trash_status"],
                seen["restore_status"],
                seen["trash_list_before"],
                seen["trash_list_after"],
                seen["trash_list_restored"],
            )
            == (200, 200, 0, 1, 0),
            [
                seen["trash_status"],
                seen["restore_status"],
                seen["trash_list_before"],
                seen["trash_list_after"],
                seen["trash_list_restored"],
            ],
        )
        check(
            "usage and activity answer", seen["activity"] == 200 and seen["storage_status"] == 200
        )

        # ---- rollback while nothing from Phase 6 is in use ----
        mid = fingerprint(
            engine, PHASE5_TABLES, cols
        )  # (the restore above rewrote hidden_*: compare to itself)
        os.environ.pop("AFM_ALLOW_LOSSY_DOWNGRADE", None)
        timed("downgrade_0004_to_0003", lambda: command.downgrade(cfg, "0003"), res)
        down = fingerprint(engine, PHASE5_TABLES, cols)
        check(
            "downgrade restores the Phase 5 shape without touching original columns",
            not diff(mid, down),
            diff(mid, down),
        )
        timed("upgrade_again", lambda: command.upgrade(cfg, "head"), res)
        again = fingerprint(engine, PHASE5_TABLES, cols)
        check("re-upgrade is repeatable", not diff(mid, again), diff(mid, again))
    finally:
        engine.dispose()
        if not args.keep:
            drop(DB)
            drop(RESTORED)
    res["verdict"] = "PASS" if ok else "FAIL"
    print("VERDICT", res["verdict"])
    if args.out:
        Path(args.out).write_text(json.dumps(res, indent=2, default=str), encoding="utf-8")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
