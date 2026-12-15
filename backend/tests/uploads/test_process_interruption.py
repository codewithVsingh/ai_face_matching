"""Phase 6.5: REAL process interruption. The API and the worker run as separate operating-system
processes against the test database and the local S3-compatible store; a process is killed outright
(`taskkill /F /T` / SIGKILL - no clean shutdown, no `finally`) in the middle of its work, started
again, and the system must converge: every photo exactly once, nothing lost, nothing double-charged.

What is simulated: only the passing of time for a stale `finalizing` lease (the session's
`updated_at` is moved back, because the real lease is five minutes). Everything else is real.
Timing: the kill is triggered when the database shows the work in progress (polled every few ms),
so it lands inside the operation; the assertions do not depend on exactly which step it hit.
"""

from __future__ import annotations

import hashlib
import io
import os
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx
import numpy as np
import pytest
from PIL import Image
from sqlalchemy import text

from tests.conftest import register
from tests.uploads.helpers import MIB, new_event, run_cleanup, start, upload_parts, upload_single

BACKEND = Path(__file__).resolve().parents[2]


def _photo(seed: int, w=3000, h=2000) -> bytes:
    arr = np.random.default_rng(seed).integers(0, 256, (h, w, 3), dtype="uint8")
    buf = io.BytesIO()
    Image.fromarray(arr).save(buf, "JPEG", quality=88)
    return buf.getvalue()


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Proc:
    def __init__(self, args: list[str], env: dict[str, str]):
        self.p = subprocess.Popen(
            [sys.executable, *args],
            cwd=BACKEND,
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

    def kill(self) -> None:
        """Hard kill of the whole process tree (the venv launcher has a child on Windows)."""
        if os.name == "nt":
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(self.p.pid)], capture_output=True, check=False
            )
        else:
            os.kill(self.p.pid, signal.SIGKILL)
        self.p.wait(timeout=20)


@pytest.fixture
def stack_env(test_db_url, s3_store, tmp_path):
    return {
        **os.environ,
        "AFM_DATABASE_URL": test_db_url,
        "AFM_STORAGE_ROOT": str(tmp_path / "disk"),
        "AFM_STORAGE_DEFAULT_PROVIDER": "local_s3",
        "AFM_STORAGE_LOCAL_S3_BUCKET": s3_store.bucket,
        "AFM_JOB_LEASE_SECONDS": "3",  # a killed worker's job is taken over after 3 s
        "AFM_ENV": "dev",
    }


@pytest.fixture
def procs():
    live: list[Proc] = []
    yield live
    for pr in live:
        if pr.p.poll() is None:
            pr.kill()


def _start_api(stack_env, procs) -> tuple[httpx.Client, Proc]:
    port = _free_port()
    pr = Proc(
        [
            "-m",
            "uvicorn",
            "app.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
            "--log-level",
            "error",
        ],
        stack_env,
    )
    procs.append(pr)
    client = httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=120)
    for _ in range(150):
        try:
            if client.get("/healthz").status_code == 200:
                return client, pr
        except httpx.HTTPError:
            pass
        time.sleep(0.2)
    raise AssertionError("the API process did not come up")


def _poll(db, sql: str, predicate, timeout: float, every: float = 0.01):
    end = time.time() + timeout
    while time.time() < end:
        db.rollback()  # see other processes' commits
        row = db.execute(text(sql)).all()
        if predicate(row):
            return row
        time.sleep(every)
    return None


def test_a_worker_killed_mid_job_is_replaced_and_every_photo_is_processed_exactly_once(
    stack_env, procs, db, session_factory, registry, s3_store
):
    api, _ = _start_api(stack_env, procs)
    register(api)
    ev = new_event(api)
    originals = {}
    for i in range(4):
        data = _photo(300 + i)
        a = upload_single(api, ev["id"], data)["asset"]
        originals[a["id"]] = data
    # nothing processed yet (no worker): jobs are queued
    assert (
        db.execute(text("SELECT count(*) FROM processing_job WHERE state='queued'")).scalar() == 4
    )

    w1 = Proc(["-m", "app.worker"], stack_env)
    procs.append(w1)
    hit = _poll(
        db, "SELECT id FROM processing_job WHERE state = 'leased'", lambda r: len(r) > 0, 60
    )
    assert hit, "the worker never leased a job"
    w1.kill()  # no cleanup of any kind runs

    db.rollback()
    stuck = db.execute(text("SELECT count(*) FROM processing_job WHERE state = 'leased'")).scalar()
    assert stuck >= 1  # the dead worker still "holds" its lease in the database

    w2 = Proc(["-m", "app.worker"], stack_env)
    procs.append(w2)
    done = _poll(
        db,
        "SELECT count(*) FROM media_asset WHERE status = 'ready'",
        lambda r: r[0][0] == 4,
        90,
        every=0.25,
    )
    assert done, "the replacement worker did not finish all photos"
    w2.kill()

    db.rollback()
    states = {
        r[0]: r[1]
        for r in db.execute(text("SELECT state, count(*) FROM processing_job GROUP BY 1"))
    }
    assert states == {"succeeded": 4}
    # exactly one thumbnail and one preview per photo, all readable and valid images
    rows = db.execute(
        text("SELECT asset_id::text, kind, count(*) FROM storage_object GROUP BY 1, 2")
    ).all()
    per = {}
    for asset_id, kind, n in rows:
        per.setdefault(asset_id, {})[kind] = n
    assert set(per) == set(originals)
    assert all(v == {"original": 1, "thumb": 1, "preview": 1} for v in per.values()), per
    for aid, data in originals.items():
        assert api.get(f"/api/assets/{aid}/original").content == data
        thumb = api.get(f"/api/assets/{aid}/thumb").content
        assert Image.open(io.BytesIO(thumb)).size[0] <= 480
    # the killed attempt may have left a derivative nobody refers to: cleanup finds it, nothing else
    before = db.execute(text("SELECT count(*) FROM storage_object")).scalar()
    run_cleanup(session_factory, registry, apply=True)
    db.rollback()
    assert db.execute(text("SELECT count(*) FROM storage_object")).scalar() == before
    for aid in originals:
        assert api.get(f"/api/assets/{aid}/preview").status_code == 200


def test_an_api_killed_during_finalize_can_finish_the_same_upload_after_a_restart(
    stack_env, procs, db, session_factory, registry, s3_store
):
    api, api_proc = _start_api(stack_env, procs)
    register(api)
    ev = new_event(api)
    data = _photo(
        401, w=7000, h=4600
    )  # > 16 MiB: a multipart upload, so finalize has real work to do
    assert len(data) > 17 * MIB, len(data)
    key = "interrupt-" + hashlib.sha256(data).hexdigest()[:12]
    sess = start(api, ev["id"], data, key=key).json()
    assert sess["mode"] == "multipart"
    upload_parts(api, sess, data)

    # fire `complete` without waiting, and kill the API as soon as the database says "finalizing"
    # (a thread would be heavier than a plain connection that we simply abandon)
    c2 = httpx.Client(base_url=str(api.base_url), cookies=api.cookies, timeout=1)
    try:
        c2.post(f"/api/uploads/{sess['id']}/complete")
    except httpx.HTTPError:
        pass  # the client gave up after 1 s; the server keeps working on it

    seen = _poll(
        db,
        f"SELECT state FROM upload_session WHERE id = '{sess['id']}'",
        lambda r: r and r[0][0] in ("finalizing", "verified"),
        30,
        every=0.005,
    )
    assert seen
    api_proc.kill()
    db.rollback()
    state_after_kill = db.execute(
        text("SELECT state FROM upload_session WHERE id = :i"), {"i": sess["id"]}
    ).scalar()
    assert state_after_kill in ("finalizing", "verified")
    assert db.execute(text("SELECT count(*) FROM media_asset")).scalar() <= 1

    # time passes: the dead API's finalize lease goes stale (simulated by moving updated_at back)
    db.execute(
        text(
            "UPDATE upload_session SET updated_at = now() - interval '10 minutes' WHERE id = :i AND state = 'finalizing'"
        ),
        {"i": sess["id"]},
    )
    db.commit()

    api2, _ = _start_api(stack_env, procs)
    api2.cookies.update(api.cookies)  # the browser still has its session
    again = api2.post(f"/api/uploads/{sess['id']}/complete")
    assert again.status_code == 200, again.text
    asset = again.json()["asset"]

    db.rollback()
    assert db.execute(text("SELECT count(*) FROM media_asset")).scalar() == 1  # once, not twice
    assert api2.get(f"/api/assets/{asset['id']}/original").content == data
    ledger = {
        r[0]: r[1] for r in db.execute(text("SELECT entry, count(*) FROM usage_ledger GROUP BY 1"))
    }
    assert ledger.get("commit") == 1 and ledger.get("reserve") == 1
    assert (
        db.execute(
            text("SELECT reserved_bytes FROM upload_session WHERE id=:i"), {"i": sess["id"]}
        ).scalar()
        == 0
    )
    assert api2.get("/api/account/usage").json()["organizations"][0]["reserved_bytes"] == 0

    # whatever the killed attempt left behind (a canonical copy nobody refers to, or leftovers in
    # staging) is an orphan: reported by a dry run, removed on request, the photo untouched
    dry = run_cleanup(session_factory, registry)
    assert dry.dry_run and dry.deleted == 0
    run_cleanup(session_factory, registry, apply=True)
    assert api2.get(f"/api/assets/{asset['id']}/original").content == data
    assert run_cleanup(session_factory, registry).orphan_objects == 0
