"""Disaster-recovery rehearsal on DISPOSABLE data (Phase 6.5).

    python scripts/phase65_recovery_rehearsal.py --out ../docs/phases/evidence/phase65/recovery_rehearsal.json

Everything is created and removed by the script: a database `afm_p65_rec` (never `afm`), a primary bucket
`afm-p65-rec` and an INDEPENDENT backup bucket `afm-p65-rec-bak` on the local S3-compatible substitute
(loopback only), synthetic photographs only.

Timeline
  T0  8 photographs (6 through the standard upload, 2 through direct upload), processed; one is in the trash.
      -> database dump (pg_dump -Fc) and object backup (every object copied to the backup bucket, SHA-256
         recorded while copying).
  T1  AFTER the backup: 3 more photographs, one photograph from T0 deleted for good, another trashed.
Scenarios (each starts from the state at the end of T1)
  A  the database is lost, the primary bucket survives: restore the dump into a new database, verify every
     object byte for byte, then re-adopt the objects the old dump does not know.
  B  the primary bucket is lost, the database survives: restore the objects from the backup bucket and verify
     byte for byte against the current database. Shows what the backup does NOT contain.
  C  both are lost: restore the dump and the objects from the backup and verify.
The script reports measured durations and what was lost in each case; nothing is estimated.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import secrets
import subprocess
import sys
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

DB = "afm_p65_rec"
PRIMARY = "afm-p65-rec"
BACKUP = "afm-p65-rec-bak"
CONTAINER = "afm_db"


def sh(*cmd: str) -> str:
    out = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if out.returncode:
        raise RuntimeError(f"{cmd[0]} {cmd[1]} failed: {out.stderr.strip()[:300]}")
    return out.stdout


def photo(seed: int) -> bytes:
    import numpy as np
    from PIL import Image

    rng = np.random.default_rng(seed)
    arr = rng.integers(0, 255, (240, 320, 3), dtype=np.uint8)
    arr[:, : 80 + seed % 100] = (seed * 23 % 255, 90, 160)
    buf = io.BytesIO()
    Image.fromarray(arr).save(buf, "JPEG", quality=85)
    return buf.getvalue()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path)
    args = ap.parse_args()

    from sqlalchemy import create_engine, text
    from sqlalchemy.engine import make_url
    from sqlalchemy.orm import sessionmaker

    from app.config import get_settings

    base = make_url(get_settings().database_url)
    if base.database == DB:
        sys.exit("refusing: configuration points at the rehearsal database")
    user = base.username
    admin = create_engine(base.set(database="postgres"), isolation_level="AUTOCOMMIT")

    def recreate(name: str) -> None:
        with admin.connect() as c:
            c.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
            c.execute(text(f'CREATE DATABASE "{name}"'))

    def drop(name: str) -> None:
        with admin.connect() as c:
            c.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))

    url = base.set(database=DB).render_as_string(hide_password=False)
    # The application must be pointed at the rehearsal database BEFORE anything imports it: the migration
    # environment imports `app.db`, which builds its engine from the settings at import time.
    os.environ.update(
        {
            "AFM_DATABASE_URL": url,
            "AFM_STORAGE_DEFAULT_PROVIDER": "local_s3",
            "AFM_STORAGE_LOCAL_S3_BUCKET": PRIMARY,
            "AFM_ENV": "dev",
        }
    )
    get_settings.cache_clear()  # the settings were read once above, before the rehearsal database was named
    if make_url(get_settings().database_url).database != DB:
        sys.exit("refusing: the application is not pointed at the rehearsal database")
    if "app.db" in sys.modules:
        sys.exit("refusing: app.db was imported before the rehearsal database was selected")

    from alembic.config import Config

    from alembic import command

    recreate(DB)
    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    command.upgrade(cfg, "head")
    import boto3
    import httpx

    from app.storage.providers import PROFILES, _env, load_s3_config

    s3cfg = load_s3_config(PROFILES["local_s3"], _env())
    if s3cfg is None or not any(h in s3cfg.endpoint for h in ("127.0.0.1", "localhost", "[::1]")):
        sys.exit("the local S3 substitute is not configured or not on loopback")
    s3 = boto3.client(
        "s3",
        endpoint_url=s3cfg.endpoint,
        region_name=s3cfg.region,
        aws_access_key_id=s3cfg.access_key_id,
        aws_secret_access_key=s3cfg.secret_access_key,
    )
    for b in (PRIMARY, BACKUP):
        s3.create_bucket(Bucket=b)

    report: dict = {"started": datetime.now(UTC).isoformat(), "scenarios": {}}
    cleanup_dbs = [DB]
    try:
        from fastapi.testclient import TestClient

        from app import storageops
        from app.main import app
        from app.storage.providers import build_registry
        from app.worker import Pipeline, run_one

        registry = build_registry()
        engine = create_engine(url)
        sf = sessionmaker(engine, expire_on_commit=False)
        pipeline = Pipeline(registry, engine_factory=lambda: None)  # face matching is off

        def drain() -> None:
            while run_one(sf, pipeline, "p65-rec"):
                pass

        client = TestClient(app)
        client.post(
            "/api/auth/register",
            json={
                "email": f"rec-{secrets.token_hex(4)}@example.com",
                "password": secrets.token_urlsafe(14) + "Aa1!",
                "display_name": "Rec",
            },
        ).raise_for_status()
        ev = client.post("/api/events", json={"name": "Recovery"}).json()

        def classic(seed: int) -> str:
            r = client.post(
                f"/api/events/{ev['id']}/assets",
                files={"file": (f"synthetic-{seed}.jpg", photo(seed), "image/jpeg")},
            )
            r.raise_for_status()
            return r.json()["id"]

        def direct(seed: int) -> str:
            data = photo(seed)
            s = client.post(
                f"/api/events/{ev['id']}/uploads",
                json={
                    "filename": f"synthetic-{seed}.jpg",
                    "size": len(data),
                    "content_type": "image/jpeg",
                },
                headers={"Idempotency-Key": secrets.token_hex(12)},
            ).json()
            u = s["uploads"][0]
            httpx.put(u["url"], content=data, headers=u["headers"], timeout=60).raise_for_status()
            done = client.post(f"/api/uploads/{s['id']}/complete")
            done.raise_for_status()
            return done.json()["asset"]["id"]

        t0_ids = [classic(s) for s in range(1, 7)] + [direct(s) for s in range(7, 9)]
        drain()
        client.post(f"/api/assets/{t0_ids[0]}/trash").raise_for_status()

        # ---- T0 backups ----------------------------------------------------------------------
        t = time.perf_counter()
        sh("docker", "exec", CONTAINER, "pg_dump", "-U", user, "-Fc", "-f", "/tmp/p65rec.dump", DB)
        report["dump_seconds"] = round(time.perf_counter() - t, 2)
        report["dump_bytes"] = int(
            sh("docker", "exec", CONTAINER, "stat", "-c", "%s", "/tmp/p65rec.dump").strip()
        )

        def objects(bucket: str) -> dict[str, dict]:
            out: dict[str, dict] = {}
            for page in s3.get_paginator("list_objects_v2").paginate(Bucket=bucket):
                for o in page.get("Contents", []):
                    out[o["Key"]] = {"size": o["Size"]}
            return out

        def sha_of(bucket: str, key: str) -> str:
            h = hashlib.sha256()
            body = s3.get_object(Bucket=bucket, Key=key)["Body"]
            for chunk in iter(lambda: body.read(1 << 20), b""):
                h.update(chunk)
            return h.hexdigest()

        t = time.perf_counter()
        copied, backup_sha = 0, {}
        for key in objects(PRIMARY):
            data = s3.get_object(Bucket=PRIMARY, Key=key)["Body"].read()
            backup_sha[key] = hashlib.sha256(data).hexdigest()
            s3.put_object(Bucket=BACKUP, Key=key, Body=data)
            copied += 1
        report["object_backup"] = {"objects": copied, "seconds": round(time.perf_counter() - t, 2)}
        # the backup is verified independently by reading it back
        bad = [k for k, h in backup_sha.items() if sha_of(BACKUP, k) != h]
        report["object_backup"]["verified_by_readback"] = not bad
        report["object_backup"]["mismatches"] = len(bad)

        # ---- T1: activity after the backup --------------------------------------------------
        t1_ids = [classic(s) for s in range(20, 23)]
        drain()
        victim = t0_ids[1]  # deleted for good AFTER the backup
        client.delete(f"/api/assets/{victim}").raise_for_status()
        client.post(f"/api/assets/{t0_ids[2]}/trash").raise_for_status()
        with sf() as db:
            current = db.execute(
                text("select id::text, deleted_at is not null from media_asset order by created_at")
            ).all()
        report["state_after_t1"] = {
            "photos_in_database": len(current),
            "post_backup_photos": len(t1_ids),
            "deleted_for_good_after_backup": 1,
        }

        def verify_db(dbname: str, bucket: str) -> dict:
            """Read EVERY object the database names from the bucket, compare size and SHA-256."""
            eng = create_engine(base.set(database=dbname))
            ok = missing = mismatch = 0
            missing_assets: set[str] = set()
            with eng.connect() as c:
                rows = c.execute(
                    text(
                        "select asset_id::text, key, byte_size, sha256 from storage_object where backend='local_s3'"
                    )
                ).all()
            for asset_id, key, size, sha in rows:
                try:
                    got = sha_of(bucket, key)
                except Exception:  # noqa: BLE001 - a missing object is the thing being measured
                    missing += 1
                    missing_assets.add(asset_id)
                    continue
                if got == sha:
                    ok += 1
                else:
                    mismatch += 1
            eng.dispose()
            return {
                "objects_checked": len(rows),
                "byte_identical": ok,
                "missing": missing,
                "wrong_bytes": mismatch,
                "photos_with_a_missing_file": len(missing_assets),
            }

        def restore_dump(name: str) -> float:
            recreate(name)
            cleanup_dbs.append(name)
            t = time.perf_counter()
            sh(
                "docker",
                "exec",
                CONTAINER,
                "pg_restore",
                "-U",
                user,
                "-d",
                name,
                "--no-owner",
                "/tmp/p65rec.dump",
            )
            return round(time.perf_counter() - t, 2)

        # ---- A: database lost, bucket survives -------------------------------------------------
        a_name = f"{DB}_a"
        a = {"database_restore_seconds": restore_dump(a_name)}
        a["verification_before_adoption"] = verify_db(a_name, PRIMARY)
        eng_a = create_engine(base.set(database=a_name))
        sf_a = sessionmaker(eng_a, expire_on_commit=False)
        far = datetime.now(UTC) + timedelta(seconds=5)
        with sf_a() as db:
            org_id = db.execute(text("select id from organization")).scalar()
            t = time.perf_counter()
            dry = storageops.adopt_orphans(
                db, registry, provider="local_s3", grace=timedelta(0), org_id=org_id, now=far
            )
            a["adopt_dry_run"] = {
                "candidates": dry.candidates,
                "adopted": dry.adopted,
                "seconds": round(time.perf_counter() - t, 2),
            }
            done = storageops.adopt_orphans(
                db,
                registry,
                provider="local_s3",
                grace=timedelta(0),
                apply=True,
                org_id=org_id,
                now=far,
            )
            a["adopt_applied"] = {
                "adopted": done.adopted,
                "duplicate": done.duplicate,
                "pending_deletion": done.pending_deletion,
            }
        a["verification_after_adoption"] = verify_db(a_name, PRIMARY)
        with sf_a() as db:
            a["adopted_photos_state"] = [
                {"trashed": bool(r[0]), "hidden": bool(r[1])}
                for r in db.execute(
                    text(
                        "select deleted_at is not null, hidden_at is not null from media_asset where original_filename like 'recovered-%'"
                    )
                )
            ]
            a["deleted_after_backup_photo_row_back"] = bool(
                db.execute(
                    text("select count(*) from media_asset where id = :i"), {"i": victim}
                ).scalar()
            )
        eng_a.dispose()
        report["scenarios"]["A_database_lost_bucket_intact"] = a

        # ---- B: bucket lost, database intact ---------------------------------------------------
        t = time.perf_counter()
        lost = 0
        for key in list(objects(PRIMARY)):
            s3.delete_object(Bucket=PRIMARY, Key=key)
            lost += 1
        for key in objects(BACKUP):
            data = s3.get_object(Bucket=BACKUP, Key=key)["Body"].read()
            s3.put_object(Bucket=PRIMARY, Key=key, Body=data)
        b = {
            "objects_destroyed": lost,
            "restore_from_backup_seconds": round(time.perf_counter() - t, 2),
        }
        b["verification_against_current_database"] = verify_db(DB, PRIMARY)
        with sf() as db:
            referenced = {r[0] for r in db.execute(text("select key from storage_object"))}
        back = set(objects(PRIMARY))
        b["objects_restored_that_no_database_row_names"] = len(back - referenced)
        report["scenarios"]["B_bucket_lost_database_intact"] = b

        # ---- C: both lost ----------------------------------------------------------------------
        c_name = f"{DB}_c"
        c = {"database_restore_seconds": restore_dump(c_name)}
        c["verification"] = verify_db(c_name, PRIMARY)
        report["scenarios"]["C_both_lost"] = c
        report["conclusions"] = {
            "backup_age": "taken at T0; everything written afterwards is absent from both backups",
            "post_backup_photos_recoverable_in_A": a["adopt_applied"]["adopted"],
            "post_backup_photos_lost_in_B_and_C": len(t1_ids),
        }
    finally:
        # cleanup: databases, buckets
        for name in cleanup_dbs:
            drop(name)
        for b in (PRIMARY, BACKUP):
            try:
                for page in s3.get_paginator("list_object_versions").paginate(Bucket=b):
                    for v in [*page.get("Versions", []), *page.get("DeleteMarkers", [])]:
                        s3.delete_object(Bucket=b, Key=v["Key"], VersionId=v["VersionId"])
                s3.delete_bucket(Bucket=b)
            except Exception as exc:  # noqa: BLE001 - keep cleaning, but say so
                print("bucket cleanup:", b, type(exc).__name__)
        try:
            sh("docker", "exec", CONTAINER, "rm", "-f", "/tmp/p65rec.dump")
        except RuntimeError:
            pass
        admin.dispose()
    text_out = json.dumps(report, indent=2)
    print(text_out)
    if args.out:
        args.out.write_text(text_out, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
