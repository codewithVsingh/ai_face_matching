"""D8: deleted photos, revoked links, withdrawn consent and ended sessions must not come back when an
OLDER database or object backup is restored. These tests restore OLDER STATE in-process (the same
rows and files an older backup would bring back) and prove the guest gate, the reconciliation and
its failure behaviour. The full pg_dump / pg_restore + object-copy workflow, with process
interruption, is `scripts/phase07_d8_recovery.py` (disposable database and storage)."""

from __future__ import annotations

import json
import uuid

import pytest
from sqlalchemy import text

from app import reconcile, register
from app.config import get_settings
from app.models import MediaAsset, StorageObject
from tests.conftest import PASSWORD, new_event
from tests.conftest import register as register_user
from tests.guest_support import add_photo, create_grant, enter, selfie


def _reconcile(session_factory, storage, **kw):
    with session_factory() as s:
        return reconcile.reconcile(s, storage, **kw)


def _gate_open(session_factory) -> bool:
    with session_factory() as s:
        return register.gate_state(s, fresh=True).open


def _forget_applied(db):
    """What a restored older database looks like to the register: it never applied the newer ids."""
    db.execute(text("DELETE FROM register_applied"))
    db.commit()
    register._invalidate()


@pytest.fixture
def studio(client, make_client, scripted_engine, process):
    register_user(client)
    ev = new_event(client)
    assert (
        client.patch(f"/api/events/{ev['id']}", json={"face_search_enabled": True}).status_code
        == 200
    )
    keep = add_photo(client, ev["id"], [0])
    doomed = add_photo(client, ev["id"], [1])
    process()
    grant = create_grant(client, ev["id"], can_download=True)
    guest = make_client()
    assert enter(guest, grant).status_code == 200
    return client, ev, keep, doomed, grant, guest


# ---- the register itself ------------------------------------------------------------------------
def test_records_are_idempotent_minimal_and_authenticated(db):
    assert (
        register.append("asset_deleted", "a1", org_id="o", event_id="e", data={"keys": ["k"]})
        is True
    )
    assert (
        register.append("asset_deleted", "a1", org_id="o", event_id="e", data={"keys": ["k"]})
        is False
    )
    (path,) = [p for p in get_settings().register_dir.iterdir() if p.suffix == ".json"]
    doc = json.loads(path.read_text())
    assert set(doc["record"]) == {"v", "id", "kind", "subject", "org_id", "event_id", "data", "at"}
    assert doc["mac"] and len(doc["mac"]) == 64
    valid, invalid = register.load()
    assert [r.id for r in valid] == ["asset_deleted__a1"] and not invalid


def test_a_tampered_or_forged_record_closes_the_gate(db, session_factory):
    register.append("grant_revoked", str(uuid.uuid4()), org_id="o", event_id="e")
    _reconcile(session_factory, None)
    assert _gate_open(session_factory)
    (path,) = [p for p in get_settings().register_dir.iterdir() if p.suffix == ".json"]
    doc = json.loads(path.read_text())
    doc["record"]["subject"] = str(uuid.uuid4())  # edited without the key
    path.write_text(json.dumps(doc))
    assert not _gate_open(session_factory)
    (get_settings().register_dir / "grant_revoked__forged.json").write_text(
        '{"record":{},"mac":"00"}'
    )
    with session_factory() as s:
        st = register.gate_state(s, fresh=True)
    assert not st.open and len(st.invalid) == 2


def test_an_unreadable_register_or_a_lost_record_fails_closed(
    db, session_factory, monkeypatch, tmp_path
):
    gid = str(uuid.uuid4())
    register.append("grant_revoked", gid, org_id="o", event_id="e")
    _reconcile(session_factory, None)
    assert _gate_open(session_factory)
    # a record the database already applied disappears from the register (truncation / wrong volume)
    next(p for p in get_settings().register_dir.iterdir() if p.suffix == ".json").unlink()
    with session_factory() as s:
        st = register.gate_state(s, fresh=True)
    assert not st.open and st.missing  # closed until an operator acknowledges it explicitly
    with session_factory() as s:
        assert reconcile.acknowledge_missing(s) == st.missing
    assert _gate_open(session_factory)
    # the register directory becomes unreadable altogether
    blocker = tmp_path / "a-file"
    blocker.write_text("x")
    monkeypatch.setattr(get_settings(), "register_dir", blocker / "register")
    register._invalidate()
    with session_factory() as s:
        assert not register.gate_state(s, fresh=True).open


# ---- deletion ------------------------------------------------------------------------------------
def test_deleting_a_photo_is_recorded_before_it_happens_and_fails_closed(
    studio, db, monkeypatch, tmp_path
):
    owner, _ev, _keep, doomed, _grant, _guest = studio
    blocker = tmp_path / "blocker"
    blocker.write_text("x")
    monkeypatch.setattr(
        get_settings(), "register_dir", blocker / "register"
    )  # register cannot be written
    refused = owner.post(f"/api/assets/{doomed}/trash")
    assert refused.status_code == 200  # trashing is reversible: not a permanent deletion
    r = owner.delete(f"/api/assets/{doomed}")
    assert r.status_code == 503 and r.json()["code"] == "register_unavailable"
    assert db.get(MediaAsset, uuid.UUID(doomed)) is not None  # nothing was deleted
    monkeypatch.undo()
    assert owner.delete(f"/api/assets/{doomed}").status_code == 204
    rec = [x for x in register.load()[0] if x.kind == "asset_deleted"]
    assert len(rec) == 1 and rec[0].subject == doomed and rec[0].data["keys"]


def test_the_database_that_made_the_deletion_is_not_locked_out_by_its_own_record(
    studio, session_factory
):
    owner, _ev, _keep, doomed, _grant, guest = studio
    assert owner.post(f"/api/assets/{doomed}/trash").status_code == 200
    assert owner.delete(f"/api/assets/{doomed}").status_code == 204
    assert _gate_open(session_factory)
    assert guest.get("/api/guest/assets").status_code == 200


def test_restoring_an_older_database_and_older_files_cannot_bring_a_deleted_photo_back(
    studio, db, session_factory, storage
):
    owner, _ev, keep, doomed, _grant, guest = studio
    # --- the "backup": rows and files as they are now
    rows = {
        t: [
            r[0]
            for r in db.execute(
                text(f"SELECT row_to_json(x) FROM {t} x WHERE {col} = :a"), {"a": doomed}
            )
        ]
        for t, col in (("media_asset", "id"), ("storage_object", "asset_id"))
    }
    files = {
        o.key: storage.read_bytes(o.key)
        for o in db.query(StorageObject).filter_by(asset_id=uuid.UUID(doomed))
    }
    assert files
    # --- later: the photo is deleted for good
    owner.post(f"/api/assets/{doomed}/trash")
    assert owner.delete(f"/api/assets/{doomed}").status_code == 204
    assert not any(storage.exists(k) for k in files)
    # --- the older database and the older object backup are restored
    for table in ("media_asset", "storage_object"):
        for doc in rows[table]:
            db.execute(
                text(
                    f"INSERT INTO {table} SELECT * FROM json_populate_record(NULL::{table}, CAST(:d AS json))"
                ),
                {"d": json.dumps(doc)},
            )
    db.commit()
    for key, data in files.items():
        storage.put_bytes(key, data, overwrite=True)
    _forget_applied(db)
    assert db.get(MediaAsset, uuid.UUID(doomed)) is not None and all(
        storage.exists(k) for k in files
    )
    # --- guests are locked out until reconciliation has run (the deleted photo is NOT visible)
    assert not _gate_open(session_factory)
    blocked = guest.get(f"/api/guest/assets/{doomed}/thumb")
    assert (
        blocked.status_code == 503 and blocked.json()["detail"]["code"] == "reconciliation_pending"
    )
    assert guest.get("/api/guest/assets").status_code == 503
    # --- reconcile
    out = _reconcile(session_factory, storage)
    assert out["failed"] == 0 and out["applied"] >= 1
    db.expire_all()
    assert db.get(MediaAsset, uuid.UUID(doomed)) is None
    assert not any(storage.exists(k) for k in files)
    assert _gate_open(session_factory)
    # --- the deleted photo is gone, the unaffected photo and the authorised guest still work
    assert guest.get(f"/api/guest/assets/{doomed}/thumb").status_code == 404
    listed = {a["id"] for a in guest.get("/api/guest/assets").json()["items"]}
    assert keep in listed and doomed not in listed
    assert guest.get(f"/api/guest/assets/{keep}/thumb").status_code == 200
    again = _reconcile(session_factory, storage)  # idempotent
    assert again["applied"] == 0 and again["failed"] == 0


def test_a_restored_event_and_its_files_are_removed_too(studio, db, session_factory, storage):
    owner, ev, _keep, _doomed, _grant, _guest = studio
    keys = (
        [o.key for o in db.query(StorageObject).filter_by(event_id=uuid.UUID(ev["id"]))]
        if hasattr(StorageObject, "event_id")
        else []
    )
    owner.patch(f"/api/events/{ev['id']}", json={"state": "archived"})
    assert (
        owner.post(f"/api/events/{ev['id']}/delete", json={"confirm_name": ev["name"]}).status_code
        == 204
    )
    org = register.load()[0][-1].org_id
    storage.put_bytes(
        f"v1/{org}/{ev['id']}/{uuid.uuid4()}/original/{'a' * 32}", b"resurrected", overwrite=True
    )
    _forget_applied(db)
    assert not _gate_open(session_factory)
    _reconcile(session_factory, storage)
    assert _gate_open(session_factory)
    assert not [k for k in storage.list_objects(f"v1/{org}/{ev['id']}/").keys]
    assert keys is not None


# ---- revocation, consent, sessions --------------------------------------------------------------
def test_a_revoked_link_stays_revoked_after_a_restore(studio, db, session_factory, make_client):
    owner, _ev, _keep, _doomed, grant, guest = studio
    assert owner.post(f"/api/grants/{grant['id']}/revoke", json={"confirm_text": "REVOKE"}).status_code == 204
    db.execute(text("UPDATE access_grant SET revoked_at = NULL"))  # the older database
    db.execute(text("UPDATE guest_session SET revoked_at = NULL"))
    _forget_applied(db)
    assert guest.get("/api/guest/assets").status_code == 503  # fail closed, not "valid again"
    newcomer = make_client()
    assert enter(newcomer, grant).status_code == 503
    out = _reconcile(session_factory, None)
    assert out["failed"] == 0
    assert guest.get("/api/guest/assets").status_code == 401
    assert enter(make_client(), grant).status_code == 404


def test_withdrawn_consent_does_not_silently_become_active_again(
    studio, db, session_factory, process
):
    _owner, _ev, _keep, _doomed, _grant, guest = studio
    assert selfie(guest, faces=[0]).status_code == 200
    assert (
        db.execute(
            text("SELECT count(*) FROM consent_record WHERE withdrawn_at IS NULL")
        ).scalar_one()
        == 1
    )
    assert guest.post("/api/guest/consent/withdraw").status_code == 204
    db.execute(text("UPDATE consent_record SET withdrawn_at = NULL"))  # the older database
    _forget_applied(db)
    assert not _gate_open(session_factory)
    _reconcile(session_factory, None)
    assert (
        db.execute(
            text("SELECT count(*) FROM consent_record WHERE withdrawn_at IS NULL")
        ).scalar_one()
        == 0
    )
    assert db.execute(text("SELECT count(*) FROM guest_match")).scalar_one() == 0
    assert _gate_open(session_factory)


def test_an_ended_guest_session_and_old_staff_sessions_do_not_revive(
    studio, db, session_factory, make_client
):
    owner, _ev, _keep, _doomed, _grant, guest = studio
    assert guest.post("/api/guest/exit").status_code == 204
    other_browser = make_client()
    assert (
        other_browser.post(
            "/api/auth/login",
            json={"email": owner.get("/api/auth/me").json()["email"], "password": PASSWORD},
        ).status_code
        == 200
    )
    assert (
        owner.post(
            "/api/auth/password",
            json={"current_password": PASSWORD, "new_password": "another long password"},
        ).status_code
        == 204
    )
    assert other_browser.get("/api/auth/me").status_code == 401
    db.execute(text("UPDATE guest_session SET revoked_at = NULL"))
    db.execute(text("UPDATE user_session SET revoked_at = NULL"))
    _forget_applied(db)
    # BEFORE reconciliation: the restored database says the old session is valid, the register says
    # it ended. The session stays dead; the session that changed the password keeps working, and
    # a brand-new sign-in works too (staff are not locked out while guests are).
    assert other_browser.get("/api/auth/me").status_code == 401
    assert owner.get("/api/auth/me").status_code == 200
    assert not _gate_open(session_factory)
    fresh = make_client()
    assert (
        fresh.post(
            "/api/auth/login",
            json={
                "email": owner.get("/api/auth/me").json()["email"],
                "password": "another long password",
            },
        ).status_code
        == 200
    )
    assert fresh.get("/api/auth/me").status_code == 200
    _reconcile(session_factory, None)
    assert (
        db.execute(text("SELECT count(*) FROM guest_session WHERE revoked_at IS NULL")).scalar_one()
        == 0
    )
    assert other_browser.get("/api/auth/me").status_code == 401
    assert owner.get("/api/auth/me").status_code == 200  # reconcile no longer revokes the changer


# ---- failure and interruption --------------------------------------------------------------------
def test_an_interrupted_reconciliation_never_reopens_guest_access(
    studio, db, session_factory, storage, monkeypatch
):
    owner, _ev, _keep, doomed, grant, guest = studio
    owner.post(f"/api/assets/{doomed}/trash")
    assert owner.delete(f"/api/assets/{doomed}").status_code == 204
    assert owner.post(f"/api/grants/{grant['id']}/revoke", json={"confirm_text": "REVOKE"}).status_code == 204
    _forget_applied(db)
    calls = {"n": 0}
    real = reconcile._apply

    def flaky(db_, storage_, rec):
        calls["n"] += 1
        if rec.kind == "asset_deleted":
            raise OSError("storage went away halfway")
        return real(db_, storage_, rec)

    monkeypatch.setattr(reconcile, "_apply", flaky)
    out = _reconcile(session_factory, storage)
    assert (
        out["failed"] == 1 and out["applied"] >= 1
    )  # the revocation was applied, the deletion was not
    assert not _gate_open(session_factory)  # ... so guests are STILL locked out
    assert guest.get("/api/guest/assets").status_code == 503
    monkeypatch.undo()
    assert _reconcile(session_factory, storage)["failed"] == 0  # resumes where it stopped
    assert _gate_open(session_factory)


def test_a_crash_between_register_write_and_commit_is_healed_by_reconciliation(
    studio, db, session_factory, storage
):
    _owner, _ev, _keep, doomed, _grant, _guest = studio
    asset = db.get(MediaAsset, uuid.UUID(doomed))
    register.append(
        "asset_deleted", doomed, org_id=asset.org_id, event_id=asset.event_id, data={"keys": []}
    )
    # the process died before the database delete committed: the register knows, the database does not
    assert db.get(MediaAsset, uuid.UUID(doomed)) is not None
    assert not _gate_open(session_factory)
    _reconcile(session_factory, storage)
    db.expire_all()
    assert db.get(MediaAsset, uuid.UUID(doomed)) is None and _gate_open(session_factory)


def test_an_unknown_but_authentic_record_kind_is_refused_not_guessed(
    db, session_factory, monkeypatch
):
    monkeypatch.setattr(register, "KINDS", register.KINDS + ("teleport",))
    register.append("teleport", "x")
    out = _reconcile(session_factory, None)
    assert out["failed"] == 1 and not _gate_open(session_factory)


def test_orphan_adoption_will_not_rescue_a_file_the_register_says_was_deleted(studio, db, storage):
    from datetime import UTC, datetime, timedelta

    from app import storageops
    from app.storage.registry import StorageRegistry

    owner, _ev, _keep, doomed, _grant, _guest = studio
    asset = db.get(MediaAsset, uuid.UUID(doomed))
    org = str(asset.org_id)
    owner.post(f"/api/assets/{doomed}/trash")
    owner.delete(f"/api/assets/{doomed}")
    key = f"v1/{org}/{asset.event_id}/{doomed}/original/{'b' * 32}"
    storage.put_bytes(
        key, b"\xff\xd8\xff" + b"0" * 100, overwrite=True
    )  # came back with an old backup
    reg = StorageRegistry({storage.name: storage}, default=storage.name)
    report = storageops.adopt_orphans(
        db,
        reg,
        provider=storage.name,
        grace=timedelta(0),
        apply=True,
        now=datetime.now(UTC) + timedelta(days=1),
    )
    assert report.pending_deletion >= 1 and not getattr(report, "adopted", 0)
    db.expire_all()
    assert db.get(MediaAsset, uuid.UUID(doomed)) is None


def test_register_cli_status_and_verify_report_truthfully(db, session_factory, capsys, monkeypatch):
    from app import cli

    register.append("grant_revoked", str(uuid.uuid4()), org_id="o", event_id="e")

    class _S:  # the CLI opens SessionLocal (the dev database); point it at the test database
        def __enter__(self_):
            self_.s = session_factory()
            return self_.s

        def __exit__(self_, *a):
            self_.s.close()

    monkeypatch.setattr("app.db.SessionLocal", lambda: _S())
    assert cli.main(["register", "status"]) == 3  # one record this database has not applied
    assert cli.main(["register", "verify"]) == 0
    assert cli.main(["register", "ack-missing"]) == 2  # refuses without --yes


def test_backfill_protects_deletions_made_before_the_register_existed(studio, db, session_factory):
    owner, _ev, _keep, doomed, _grant, _guest = studio
    assert owner.post(f"/api/assets/{doomed}/trash").status_code == 200
    assert owner.delete(f"/api/assets/{doomed}").status_code == 204
    for p in get_settings().register_dir.glob("asset_deleted__*.json"):  # "before Phase 7"
        p.unlink()
    db.execute(text("DELETE FROM register_applied"))
    db.commit()
    register._invalidate()
    with session_factory() as s:
        assert reconcile.backfill(s) >= 1
    assert [r.subject for r in register.load()[0] if r.kind == "asset_deleted"] == [doomed]
    assert _gate_open(session_factory)


def test_a_revocation_made_during_a_register_outage_survives_a_later_restore(
    studio, db, session_factory, make_client, monkeypatch, tmp_path
):
    """The window the owner asked about: the register is down when a link is revoked, and an older
    database is restored afterwards. The fact is kept in the independent spool, still counts as a
    record (so the restored database is pending), is applied by reconciliation, and is moved into
    the register once it is back."""
    owner, _ev, _keep, _doomed, grant, guest = studio
    s = get_settings()
    monkeypatch.setattr(s, "register_key", "k" * 40)  # the key does not live in the broken dir
    blocker = tmp_path / "blocker"
    blocker.write_text("x")
    real_dir = s.register_dir
    monkeypatch.setattr(s, "register_dir", blocker / "register")  # register cannot be written
    assert (
        owner.post(f"/api/grants/{grant['id']}/revoke", json={"confirm_text": "REVOKE"}).status_code == 204
    )  # privacy action not blocked
    assert any(s.register_spool_dir.glob("grant_revoked__*.json"))
    monkeypatch.setattr(s, "register_dir", real_dir)  # register is back
    register._invalidate()
    assert _gate_open(session_factory)  # nothing pending: this database made the change itself
    # now an OLDER database is restored: the revocation is gone from it
    db.execute(text("UPDATE access_grant SET revoked_at = NULL"))
    db.execute(text("UPDATE guest_session SET revoked_at = NULL"))
    _forget_applied(db)
    assert guest.get("/api/guest/assets").status_code == 503  # closed, not "valid again"
    assert _reconcile(session_factory, None)["failed"] == 0
    assert guest.get("/api/guest/assets").status_code == 401
    assert enter(make_client(), grant).status_code == 404
    assert register.flush_spool() == 1  # moved into the register now that it is available
    assert not any(s.register_spool_dir.glob("*.json"))
    assert [r.kind for r in register.load()[0] if r.kind == "grant_revoked"] == ["grant_revoked"]
    assert _gate_open(session_factory)
