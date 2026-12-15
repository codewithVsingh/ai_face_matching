"""Restore rehearsal: can the system be rebuilt from a database dump + the object store?

    python scripts/phase6_restore_rehearsal.py --source-db afm_phase6_e2e --sample 300

What it does (all against DISPOSABLE data; it refuses to touch the database named in your normal
`.env` unless you say --allow-default-db, and it only READS the object store):

  1. pg_dump the source database (custom format, inside the database container - nothing is written
     to the host);
  2. create a brand-new database `<source>_restore`, pg_restore the dump into it;
  3. check that the restored database has the same row counts as the source;
  4. read EVERY (or a --sample of) storage_object recorded in the restored database back from the
     object store and compare size and SHA-256 with what the database says;
  5. report the measured durations (these are the numbers behind an RTO statement) and the age of
     the dump relative to the last write in the source (the RPO this particular rehearsal had).

Nothing is estimated. The restored database is dropped at the end unless --keep is given.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from app.config import get_settings
from app.storage.base import StorageError
from app.storage.providers import build_registry

CONTAINER = "afm_db"
TABLES = (
    "organization",
    "event",
    "media_asset",
    "storage_object",
    "upload_session",
    "usage_ledger",
)


def sh(*cmd: str) -> str:
    out = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if out.returncode:
        raise RuntimeError(f"{cmd[0]} {cmd[1]} failed: {out.stderr.strip()[:300]}")
    return out.stdout


def psql(db: str, sql: str) -> str:
    user = make_url(get_settings().database_url).username
    return sh("docker", "exec", CONTAINER, "psql", "-U", user, "-d", db, "-tA", "-c", sql).strip()


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--source-db", required=True)
    p.add_argument("--sample", type=int, default=0, help="verify only N random objects (0 = all)")
    p.add_argument("--keep", action="store_true")
    p.add_argument("--allow-default-db", action="store_true")
    args = p.parse_args(argv)

    base = make_url(get_settings().database_url)
    if args.source_db == base.database and not args.allow_default_db:
        print(
            f"refusing: {args.source_db!r} is the database named in your normal configuration",
            file=sys.stderr,
        )
        return 2
    user, restored = base.username, f"{args.source_db}_restore"
    report: dict = {"source": args.source_db, "restored": restored}

    # the source may be written to until the dump starts; remember its newest write
    last_write = psql(args.source_db, "select coalesce(max(created_at), now()) from media_asset")

    t = time.perf_counter()
    sh(
        "docker",
        "exec",
        CONTAINER,
        "pg_dump",
        "-U",
        user,
        "-Fc",
        "-f",
        "/tmp/rehearsal.dump",
        args.source_db,
    )
    report["dump_seconds"] = round(time.perf_counter() - t, 2)
    report["dump_bytes"] = int(
        sh("docker", "exec", CONTAINER, "stat", "-c", "%s", "/tmp/rehearsal.dump").strip()
    )
    report["rpo_this_rehearsal"] = (
        "data written after the dump starts is not in it; newest photo in the source was created at "
        + last_write
    )

    try:
        t = time.perf_counter()
        sh("docker", "exec", CONTAINER, "dropdb", "-U", user, "--if-exists", restored)
        sh("docker", "exec", CONTAINER, "createdb", "-U", user, restored)
        sh(
            "docker",
            "exec",
            CONTAINER,
            "pg_restore",
            "-U",
            user,
            "-d",
            restored,
            "--no-owner",
            "/tmp/rehearsal.dump",
        )
        report["restore_seconds"] = round(time.perf_counter() - t, 2)

        counts = {}
        for table in TABLES:
            a, b = (
                int(psql(args.source_db, f"select count(*) from {table}")),
                int(psql(restored, f"select count(*) from {table}")),
            )
            counts[table] = {"source": a, "restored": b, "equal": a == b}
        report["row_counts"] = counts

        engine = create_engine(base.set(database=restored))
        registry = build_registry()
        with engine.connect() as c:
            rows = c.execute(
                text(
                    "select backend, bucket, key, byte_size, sha256 from storage_object where backend <> 'local' order by key"
                )
            ).all()
            local_rows = c.execute(
                text("select count(*) from storage_object where backend = 'local'")
            ).scalar_one()
        if args.sample and args.sample < len(rows):
            rows = random.Random(1).sample(rows, args.sample)
        t = time.perf_counter()
        ok = missing = wrong_size = wrong_hash = errors = 0
        nbytes = 0
        for backend, bucket, key, size, sha in rows:
            try:
                store = registry.for_backend(backend, bucket)
                h, n = hashlib.sha256(), 0
                for chunk in store.iter_chunks(key):
                    h.update(chunk)
                    n += len(chunk)
            except StorageError as exc:
                if exc.code == "not_found":
                    missing += 1
                else:
                    errors += 1
                continue
            nbytes += n
            if n != size:
                wrong_size += 1
            elif h.hexdigest() != sha:
                wrong_hash += 1
            else:
                ok += 1
        report["verification"] = {
            "objects_checked": len(rows),
            "ok": ok,
            "missing": missing,
            "wrong_size": wrong_size,
            "wrong_sha256": wrong_hash,
            "errors": errors,
            "bytes_read": nbytes,
            "seconds": round(time.perf_counter() - t, 2),
            "legacy_local_objects_not_checked": local_rows,
            "sampled": bool(args.sample),
        }
        engine.dispose()
        good = (
            all(v["equal"] for v in counts.values())
            and missing == wrong_size == wrong_hash == errors == 0
        )
        report["result"] = "PASS" if good else "FAIL"
    finally:
        sh("docker", "exec", CONTAINER, "rm", "-f", "/tmp/rehearsal.dump")
        if not args.keep:
            sh("docker", "exec", CONTAINER, "dropdb", "-U", user, "--if-exists", restored)
    print(json.dumps(report, indent=2))
    return 0 if report.get("result") == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
