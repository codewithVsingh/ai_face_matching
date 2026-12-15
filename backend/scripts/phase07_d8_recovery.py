"""D8 recovery validation on DISPOSABLE data (Phase 7): deleted photos, revoked links, withdrawn
consent and ended sessions must NOT come back when an OLDER database and OLDER object storage are
restored.

    python scripts/phase07_d8_recovery.py --out ../docs/phases/evidence/phase07_d8_recovery.json

Everything is created and removed here: database `afm_p7_d8` (never `afm`), a temporary local-disk
storage root, a temporary register directory. Synthetic images only. The real application code runs
(HTTP API through TestClient, the worker pipeline, `afm register`-equivalent reconcile); the backup
and restore are real `pg_dump -Fc` / `pg_restore` and a real directory copy.

Workflow (the ten steps of the Phase 7 prompt)
 1 photographs + authorised access (two links, three guests)        6 older object storage restored
 2 backup: database dump + object copy                               7 reconciliation (first interrupted by
 3 later: two photographs deleted for good                              a hard process kill, then completed)
 4 later: one link revoked, one consent withdrawn, password changed  8 deleted photographs inaccessible
 5 older database restored                                           9 revoked / withdrawn stay invalid
                                                                    10 unaffected photographs and access work
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

DB = "afm_p7_d8"
CONTAINER = "afm_db"
PASSWORD = "a long synthetic password 1"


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
    buf = io.BytesIO()
    Image.fromarray(arr).save(buf, "JPEG", quality=85)
    return buf.getvalue()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path)
    args = ap.parse_args()

    from sqlalchemy import create_engine, text
    from sqlalchemy.engine import make_url

    from app.config import get_settings

    base = make_url(get_settings().database_url)
    if base.database == DB:
        sys.exit("refusing: configuration points at the rehearsal database")
    admin = create_engine(base.set(database="postgres"), isolation_level="AUTOCOMMIT")
    work = Path(tempfile.mkdtemp(prefix="afm-p7-d8-"))
    storage_root, backup_root, reg_dir = work / "primary", work / "backup", work / "register"
    url = base.set(database=DB).render_as_string(hide_password=False)
    # The application must be pointed at the disposable targets BEFORE anything imports it.
    os.environ.update(
        {
            "AFM_DATABASE_URL": url,
            "AFM_STORAGE_ROOT": str(storage_root),
            "AFM_STORAGE_DEFAULT_PROVIDER": "local",
            "AFM_REGISTER_DIR": str(reg_dir),
            "AFM_REGISTER_KEY": "d8-rehearsal-key-" + "k" * 24,
            "AFM_ENV": "dev",
            "AFM_RATE_LIMIT_ENABLED": "false",
            "AFM_MALWARE_SCAN_MODE": "off",
        }
    )
    get_settings.cache_clear()
    s = get_settings()
    if (
        make_url(s.database_url).database != DB
        or Path(s.storage_root).resolve() != storage_root.resolve()
    ):
        sys.exit("refusing: the application is not pointed at the disposable database/storage")
    if "app.db" in sys.modules:
        sys.exit("refusing: app.db was imported before the disposable targets were selected")

    def recreate() -> None:
        with admin.connect() as c:
            c.execute(text(f'DROP DATABASE IF EXISTS "{DB}" WITH (FORCE)'))
            c.execute(text(f'CREATE DATABASE "{DB}"'))

    recreate()
    from alembic.config import Config

    from alembic import command

    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    command.upgrade(cfg, "head")

    from fastapi.testclient import TestClient

    from app import consent as consent_notice
    from app import reconcile, register
    from app.db import SessionLocal, engine
    from app.main import app
    from app.storage import get_storage
    from app.worker import Pipeline, run_one

    storage = get_storage()
    ev_log: list[dict] = []
    results: dict[str, bool] = {}

    def check(name: str, ok: bool, **detail) -> None:
        results[name] = bool(ok)
        ev_log.append({"check": name, "ok": bool(ok), **detail})
        print(("PASS " if ok else "FAIL ") + name)

    def client() -> TestClient:
        return TestClient(app)

    def drain() -> None:
        pipe = Pipeline(storage)
        while run_one(SessionLocal, pipe, "d8"):
            pass

    def q(sql: str, **p):
        with SessionLocal() as db:
            return db.execute(text(sql), p).all()

    def n(sql: str, **p) -> int:
        return int(q(sql, **p)[0][0])

    # ---- 1. photographs and authorised access --------------------------------------------------
    owner = client()
    email = "owner.d8@example.com"
    r = owner.post(
        "/api/auth/register", json={"email": email, "password": PASSWORD, "display_name": "D8"}
    )
    assert r.status_code == 201, r.text
    ev = owner.post("/api/events", json={"name": "D8 rehearsal"}).json()
    owner.patch(f"/api/events/{ev['id']}", json={"face_search_enabled": True})
    assets = []
    for seed in range(1, 5):
        up = owner.post(
            f"/api/events/{ev['id']}/assets",
            files={"file": (f"s{seed}.jpg", photo(seed), "image/jpeg")},
        )
        assert up.status_code == 201, up.text
        assets.append(up.json()["id"])
    drain()
    keep1, doomed1, doomed2, keep2 = assets
    g_revoked = owner.post(
        f"/api/events/{ev['id']}/grants", json={"kind": "invite", "label": "to revoke"}
    ).json()
    g_kept = owner.post(
        f"/api/events/{ev['id']}/grants", json={"kind": "invite", "label": "stays"}
    ).json()

    def enter(grant) -> TestClient:
        g = client()
        assert g.post("/api/guest/enter", json={"token": grant["token"]}).status_code == 200
        return g

    guest_revoked, guest_withdraw, guest_stays = enter(g_revoked), enter(g_kept), enter(g_kept)

    def consent_search(
        g: TestClient,
    ) -> None:  # records consent (the synthetic image has no face: 4xx is fine)
        g.post(
            "/api/guest/search",
            params={"consent": "true", "notice_version": consent_notice.NOTICE_VERSION},
            content=photo(99),
            headers={"Content-Type": "image/jpeg"},
        )

    consent_search(guest_withdraw)
    consent_search(guest_stays)
    check(
        "1 setup: consents recorded",
        n("SELECT count(*) FROM consent_record WHERE withdrawn_at IS NULL") == 2,
    )
    original_hash = {
        k: hashlib.sha256(storage.read_bytes(k)).hexdigest()
        for (k,) in q("SELECT key FROM storage_object")
    }
    keep_keys = [
        k
        for (k,) in q("SELECT key FROM storage_object WHERE asset_id IN (:a, :b)", a=keep1, b=keep2)
    ]
    doomed_keys = [
        k
        for (k,) in q(
            "SELECT key FROM storage_object WHERE asset_id IN (:a, :b)", a=doomed1, b=doomed2
        )
    ]

    # ---- 2. backup (database dump + object copy); the REGISTER is deliberately not part of it -----
    sh(
        "docker",
        "exec",
        CONTAINER,
        "pg_dump",
        "-U",
        base.username,
        "-Fc",
        "-d",
        DB,
        "-f",
        "/tmp/p7_d8.dump",
    )
    dump_local = (work / "older.dump").as_posix()
    sh("docker", "cp", f"{CONTAINER}:/tmp/p7_d8.dump", dump_local)
    shutil.copytree(storage_root, backup_root)
    check("2 backup taken", Path(dump_local).stat().st_size > 0 and any(backup_root.rglob("*")))

    # ---- 3/4. later: deletions, revocation, withdrawal, password change ------------------------
    second_login = client()
    second_login.post("/api/auth/login", json={"email": email, "password": PASSWORD})
    for a in (doomed1, doomed2):
        assert owner.post(f"/api/assets/{a}/trash").status_code == 200
        assert owner.delete(f"/api/assets/{a}").status_code == 204
    assert owner.delete(f"/api/grants/{g_revoked['id']}").status_code == 204
    assert guest_withdraw.post("/api/guest/consent/withdraw").status_code == 204
    assert (
        owner.post(
            "/api/auth/password",
            json={"current_password": PASSWORD, "new_password": PASSWORD + "2"},
        ).status_code
        == 204
    )
    check(
        "3 deleted photographs gone before the disaster",
        not any(storage.exists(k) for k in doomed_keys),
    )
    check(
        "4 revoked link / withdrawn consent / old session dead before the disaster",
        guest_revoked.get("/api/guest/assets").status_code == 401
        and second_login.get("/api/auth/me").status_code == 401,
    )
    records_before = sorted(rec.id for rec in register.load()[0])

    # ---- 5/6. disaster: OLDER database and OLDER object storage are restored -------------------
    engine.dispose()
    recreate()
    sh("docker", "cp", dump_local, f"{CONTAINER}:/tmp/p7_restore.dump")
    sh(
        "docker",
        "exec",
        CONTAINER,
        "pg_restore",
        "-U",
        base.username,
        "-d",
        DB,
        "--no-owner",
        "/tmp/p7_restore.dump",
    )
    shutil.rmtree(storage_root)
    shutil.copytree(backup_root, storage_root)
    register._invalidate()
    resurrected = {
        "rows": n("SELECT count(*) FROM media_asset WHERE id IN (:a, :b)", a=doomed1, b=doomed2),
        "files": sum(storage.exists(k) for k in doomed_keys),
        "revoked_grant_valid": n(
            "SELECT count(*) FROM access_grant WHERE id = :g AND revoked_at IS NULL",
            g=g_revoked["id"],
        ),
        "active_consents": n("SELECT count(*) FROM consent_record WHERE withdrawn_at IS NULL"),
    }
    check(
        "5/6 the restore DID resurrect everything (the problem is real)",
        resurrected["rows"] == 2
        and resurrected["files"] == len(doomed_keys)
        and resurrected["revoked_grant_valid"] == 1
        and resurrected["active_consents"] == 2,
        **resurrected,
    )

    # ---- guests are locked out until reconciliation succeeds -----------------------------------
    gates = {
        "stays_guest_listing": guest_stays.get("/api/guest/assets").status_code,
        "resurrected_photo_thumb": guest_stays.get(
            f"/api/guest/assets/{doomed1}/thumb"
        ).status_code,
        "revoked_guest_listing": guest_revoked.get("/api/guest/assets").status_code,
        "revoked_link_entry": client()
        .post("/api/guest/enter", json={"token": g_revoked["token"]})
        .status_code,
    }
    check(
        "7a before reconciliation EVERY guest request fails closed (503)",
        set(gates.values()) == {503},
        **gates,
    )

    # ---- 7. reconciliation: first run is KILLED part-way (hard process exit) --------------------
    crash = (  # noqa: UP031
        "import os, sys; sys.path.insert(0, %r)\n"
        "from app import reconcile\n"
        "from app.db import SessionLocal\n"
        "from app.storage import get_storage\n"
        "real = reconcile._apply\n"
        "calls = {'n': 0}\n"
        "def killer(db, st, rec):\n"
        "    calls['n'] += 1\n"
        "    if calls['n'] == 3:\n"
        "        os._exit(9)  # the process dies in the middle of the run, no cleanup of any kind\n"
        "    return real(db, st, rec)\n"
        "reconcile._apply = killer\n"
        "with SessionLocal() as db:\n"
        "    reconcile.reconcile(db, get_storage())\n"
    ) % str(BACKEND)
    child = subprocess.run(
        [sys.executable, "-I", "-c", crash],
        env=os.environ.copy(),
        capture_output=True,
        text=True,
        check=False,
    )
    with SessionLocal() as db:
        applied_after_kill = len(register.applied_ids(db))
        state_after_kill = register.gate_state(db, fresh=True)
    check(
        "7b hard kill during reconciliation: partially applied, guests STILL locked out",
        child.returncode == 9
        and 0 < applied_after_kill < len(records_before)
        and not state_after_kill.open
        and guest_stays.get("/api/guest/assets").status_code == 503,
        applied=applied_after_kill,
        total=len(records_before),
        exit_code=child.returncode,
    )

    with SessionLocal() as db:
        out = reconcile.reconcile(db, storage)
        again = reconcile.reconcile(db, storage)
        gate = register.gate_state(db, fresh=True)
    check(
        "7c reconciliation resumes and completes; a second run changes nothing",
        out["failed"] == 0 and out["invalid"] == 0 and gate.open and again["applied"] == 0,
        first=out,
        second=again,
    )

    # ---- 8/9/10. verification ----------------------------------------------------------------------
    check(
        "8 deleted photographs: rows gone, every file gone",
        n("SELECT count(*) FROM media_asset WHERE id IN (:a, :b)", a=doomed1, b=doomed2) == 0
        and not any(storage.exists(k) for k in doomed_keys),
    )
    check(
        "8b deleted photographs are unreachable for guests and owner",
        guest_stays.get(f"/api/guest/assets/{doomed1}/thumb").status_code == 404
        and owner.get(f"/api/assets/{doomed2}").status_code in (401, 404),
    )
    check(
        "9a the revoked link stays revoked (entry refused, old guest session dead)",
        client().post("/api/guest/enter", json={"token": g_revoked["token"]}).status_code == 404
        and guest_revoked.get("/api/guest/assets").status_code == 401,
    )
    check(
        "9b withdrawn consent stays withdrawn; the other guest's consent is untouched",
        n("SELECT count(*) FROM consent_record WHERE withdrawn_at IS NULL") == 1,
    )
    check(
        "9c the old staff session revoked by the password change stays revoked",
        second_login.get("/api/auth/me").status_code == 401,
    )
    listed = {a["id"] for a in guest_stays.get("/api/guest/assets").json()["items"]}
    intact = all(
        hashlib.sha256(storage.read_bytes(k)).hexdigest() == original_hash[k] for k in keep_keys
    )
    check(
        "10 unaffected photographs and authorised guests work; their bytes are identical",
        listed == {keep1, keep2}
        and intact
        and guest_stays.get(f"/api/guest/assets/{keep1}/thumb").status_code == 200,
    )

    # ---- the register being unavailable must keep guests out too ----------------------------------
    moved = reg_dir.with_name("register-offline")
    reg_dir.rename(moved)
    register._invalidate()
    check(
        "11 register unavailable: guests fail closed (503)",
        guest_stays.get("/api/guest/assets").status_code == 503,
    )
    moved.rename(reg_dir)
    register._invalidate()
    check(
        "11b register back: guests are let in again",
        guest_stays.get("/api/guest/assets").status_code == 200,
    )

    # ---- cleanup --------------------------------------------------------------------------------
    engine.dispose()
    with admin.connect() as c:
        c.execute(text(f'DROP DATABASE IF EXISTS "{DB}" WITH (FORCE)'))
    sh("docker", "exec", CONTAINER, "rm", "-f", "/tmp/p7_d8.dump", "/tmp/p7_restore.dump")
    shutil.rmtree(work, ignore_errors=True)
    verdict = all(results.values())
    if args.out:
        args.out.write_text(
            json.dumps({"passed": verdict, "checks": ev_log}, indent=2, default=str)
        )
    print(
        "RESULT:",
        "ALL CHECKS PASSED"
        if verdict
        else "FAILURES: " + ", ".join(k for k, v in results.items() if not v),
    )
    return 0 if verdict else 1


if __name__ == "__main__":
    raise SystemExit(main())
