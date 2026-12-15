"""A disposable, private stack for browser testing (Phase 6.5).

    python scripts/phase65_e2e_stack.py start --state STATE.json     # database, bucket, API, worker
    python scripts/phase65_e2e_stack.py stop  --state STATE.json     # stops ONLY what `start` started

`start` creates the database `afm_p65_e2e` (never the development database `afm`), the bucket
`afm-p65-e2e` on the local S3-compatible substitute, a private storage folder, and runs its own API on
port 8032 and its own worker. It registers one throwaway account (an @example.com address and a random
password, written only to the state file, which belongs outside the repository). `stop` terminates the
processes it recorded (checking each command line first), empties and removes the bucket, drops the
database and deletes the private folder. Nothing else on the machine is touched.
"""

from __future__ import annotations

import argparse
import json
import os
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(Path(__file__).resolve().parent))

DB = "afm_p65_e2e"
BUCKET = "afm-p65-e2e"
PORT = int(os.environ.get("AFM_P65_E2E_PORT", "8032"))


def _admin():
    from sqlalchemy import create_engine
    from sqlalchemy.engine import make_url

    from app.config import get_settings

    base = make_url(get_settings().database_url)
    return base, create_engine(base.set(database="postgres"), isolation_level="AUTOCOMMIT")


def _s3():
    from dataclasses import replace

    import boto3

    from app.storage.providers import PROFILES, _env, load_s3_config

    cfg = load_s3_config(PROFILES["local_s3"], _env())
    if cfg is None:
        sys.exit("the local S3 substitute is not configured (.env.local)")
    if not any(h in cfg.endpoint for h in ("127.0.0.1", "localhost", "[::1]")):
        sys.exit("refusing: the local S3 endpoint is not loopback")
    cfg = replace(cfg, bucket=BUCKET)
    client = boto3.client(
        "s3",
        endpoint_url=cfg.endpoint,
        region_name=cfg.region,
        aws_access_key_id=cfg.access_key_id,
        aws_secret_access_key=cfg.secret_access_key,
    )
    return cfg, client


def start(state_path: Path) -> int:
    from alembic.config import Config
    from sqlalchemy import text

    from alembic import command

    base, admin = _admin()
    with admin.connect() as c:
        c.execute(text(f'DROP DATABASE IF EXISTS "{DB}" WITH (FORCE)'))
        c.execute(text(f'CREATE DATABASE "{DB}"'))
    admin.dispose()
    url = base.set(database=DB).render_as_string(hide_password=False)
    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    os.environ["AFM_DATABASE_URL"] = url
    command.upgrade(cfg, "head")

    _, s3 = _s3()
    s3.create_bucket(Bucket=BUCKET)
    s3.put_bucket_cors(  # what a real bucket needs for browser uploads (PHASE_06_CLOUD_PROVIDER_VALIDATION)
        Bucket=BUCKET,
        CORSConfiguration={
            "CORSRules": [
                {
                    "AllowedOrigins": ["http://localhost:5174"],
                    "AllowedMethods": ["PUT", "GET", "HEAD"],
                    "AllowedHeaders": ["*"],
                    "ExposeHeaders": ["ETag"],
                    "MaxAgeSeconds": 600,
                }
            ]
        },
    )
    work = Path(tempfile.mkdtemp(prefix="afm-p65-e2e-"))
    (work / "tmp").mkdir()
    env = {
        **os.environ,
        "AFM_DATABASE_URL": url,
        "AFM_STORAGE_ROOT": str(work / "storage"),
        "AFM_STORAGE_DEFAULT_PROVIDER": "local_s3",
        "AFM_STORAGE_LOCAL_S3_BUCKET": BUCKET,
        "AFM_ENV": "dev",
        "TMP": str(work / "tmp"),
        "TEMP": str(work / "tmp"),
    }
    flags = subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0
    api = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "app.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(PORT),
            "--log-level",
            "warning",
        ],
        cwd=BACKEND,
        env=env,
        creationflags=flags,
        stdout=open(work / "api.log", "wb"),  # noqa: SIM115 - kept open for the child
        stderr=subprocess.STDOUT,
    )
    worker = subprocess.Popen(
        [sys.executable, "-m", "app.worker"],
        cwd=BACKEND,
        env=env,
        creationflags=flags,
        stdout=open(work / "worker.log", "wb"),  # noqa: SIM115
        stderr=subprocess.STDOUT,
    )
    base_url = f"http://127.0.0.1:{PORT}"
    for _ in range(150):
        try:
            if httpx.get(base_url + "/healthz", timeout=2).status_code == 200:
                break
        except httpx.HTTPError:
            time.sleep(0.2)
    else:
        print("API did not start", file=sys.stderr)
        return 1
    email = f"e2e-{secrets.token_hex(4)}@example.com"
    password = secrets.token_urlsafe(14) + "Aa1!"
    httpx.post(
        base_url + "/api/auth/register",
        json={"email": email, "password": password, "display_name": "E2E Owner"},
    ).raise_for_status()
    state_path.parent.mkdir(parents=True, exist_ok=True)
    state_path.write_text(
        json.dumps(
            {
                "api_pid": api.pid,
                "worker_pid": worker.pid,
                "work": str(work),
                "port": PORT,
                "email": email,
                "password": password,
            }
        ),
        encoding="utf-8",
    )
    print(f"stack is up: API {base_url}, worker pid {worker.pid}, state {state_path}")
    return 0


def _kill(pid: int, needle: str) -> None:
    """Stop `pid` and its children, but only if its command line is the one we started."""
    out = subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-Command",
            f"(Get-CimInstance Win32_Process -Filter 'ProcessId={pid}').CommandLine",
        ],
        capture_output=True,
        check=False,
        text=True,
    ).stdout
    if needle not in out:
        print(f"pid {pid} is not ours any more; left alone")
        return
    subprocess.run(["taskkill", "/F", "/T", "/PID", str(pid)], capture_output=True, check=False)


def stop(state_path: Path) -> int:
    from sqlalchemy import text

    st = json.loads(state_path.read_text(encoding="utf-8"))
    _kill(st["api_pid"], "uvicorn")
    _kill(st["worker_pid"], "app.worker")
    time.sleep(1)
    _, admin = _admin()
    with admin.connect() as c:
        c.execute(text(f'DROP DATABASE IF EXISTS "{DB}" WITH (FORCE)'))
    admin.dispose()
    try:
        _, s3 = _s3()
        removed = 0
        for page in s3.get_paginator("list_object_versions").paginate(Bucket=BUCKET):
            for v in [*page.get("Versions", []), *page.get("DeleteMarkers", [])]:
                s3.delete_object(Bucket=BUCKET, Key=v["Key"], VersionId=v["VersionId"])
                removed += 1
        s3.delete_bucket(Bucket=BUCKET)
        print(f"removed {removed} object versions and the bucket {BUCKET}")
    except Exception as exc:  # noqa: BLE001 - report and carry on cleaning
        print("bucket cleanup:", type(exc).__name__)
    shutil.rmtree(st["work"], ignore_errors=True)
    state_path.unlink(missing_ok=True)
    print("stack removed")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("action", choices=["start", "stop"])
    ap.add_argument("--state", type=Path, required=True)
    args = ap.parse_args()
    return start(args.state) if args.action == "start" else stop(args.state)


if __name__ == "__main__":
    raise SystemExit(main())
