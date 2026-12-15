"""Phase 6.5 (P6-B19): legacy keys and managed keys live side by side.

* a classic upload onto an object-storage provider now gets the managed `v1/...` key, like a direct
  upload; the legacy local disk keeps its readable layout;
* an event holding BOTH kinds of key behaves identically: listing, streaming, trash/restore, ZIP
  export, cleanup (which must never touch a referenced object of either kind) and permanent delete.
"""

from __future__ import annotations

import hashlib
import io
import uuid
import zipfile
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import text

from app import storageops
from app.storage.base import V1_KEY_RE
from tests.conftest import upload
from tests.uploads.helpers import jpeg_bytes, new_event, run_cleanup, upload_single


@pytest.fixture
def ev(client, owner):
    return new_event(client)


def _keys(db, asset_id):
    return {
        r[0]: (r[1], r[2])
        for r in db.execute(
            text("SELECT kind, key, backend FROM storage_object WHERE asset_id = :a"),
            {"a": asset_id},
        )
    }


@pytest.fixture
def mixed_event(client, ev, registry, process, db):
    """One photo with legacy keys (classic upload on the disk) and two with managed keys (a classic
    and a direct upload on the object store), all processed."""
    registry.default = "local"
    legacy = upload(client, ev["id"], jpeg_bytes(71), "legacy.jpg").json()
    registry.default = "local_s3"
    classic = upload(client, ev["id"], jpeg_bytes(72), "classic.jpg").json()
    direct = upload_single(client, ev["id"], jpeg_bytes(73))["asset"]
    process()
    return {"legacy": legacy["id"], "classic": classic["id"], "direct": direct["id"]}


def test_a_classic_upload_to_object_storage_uses_the_managed_key_and_the_disk_keeps_its_layout(
    mixed_event, db
):
    legacy = _keys(db, mixed_event["legacy"])
    for kind in ("original", "thumb", "preview"):
        key, backend = legacy[kind]
        assert backend == "local" and not key.startswith("v1/")
        assert key.endswith(f"/{kind}.jpg")  # the readable <org>/<event>/<asset>/<kind>.jpg layout
    for name in ("classic", "direct"):
        managed = _keys(db, mixed_event[name])
        for kind in ("original", "thumb", "preview"):
            key, backend = managed[kind]
            assert backend == "local_s3" and V1_KEY_RE.match(key), (name, kind, key)
    # the classic and the direct original look the same to storage: v1/<org>/<event>/<asset>/original/<token>
    assert _keys(db, mixed_event["classic"])["original"][0].split("/")[-2] == "original"


def test_both_key_styles_are_served_trashed_restored_and_exported_the_same_way(
    client, ev, mixed_event, build_exports
):
    ids = list(mixed_event.values())
    for a in ids:
        assert client.get(f"/api/assets/{a}/original").status_code == 200
        assert client.get(f"/api/assets/{a}/thumb").status_code == 200
        assert client.get(f"/api/assets/{a}/preview").status_code == 200
    listed = client.get(f"/api/events/{ev['id']}/assets").json()
    assert {i["id"] for i in listed["items"]} == set(ids)

    for a in ids:
        assert client.post(f"/api/assets/{a}/trash").status_code == 200
    assert client.get(f"/api/events/{ev['id']}/assets").json()["total"] == 0
    assert (
        client.get(f"/api/events/{ev['id']}/assets", params={"trash": "true"}).json()["total"] == 3
    )
    for a in ids:
        assert client.post(f"/api/assets/{a}/restore").status_code == 200
    assert client.get(f"/api/events/{ev['id']}/assets").json()["total"] == 3

    # a ZIP export of the whole event can read all three originals (one per key style)
    made = client.post(f"/api/events/{ev['id']}/exports", json={"quality": "original"})
    assert made.status_code == 202, made.text
    assert build_exports() == 1
    zipped = client.get(f"/api/events/{ev['id']}/exports/{made.json()['id']}/download")
    assert zipped.status_code == 200
    with zipfile.ZipFile(io.BytesIO(zipped.content)) as zf:
        in_zip = {hashlib.sha256(zf.read(n)).hexdigest() for n in zf.namelist()}
    stored = {
        hashlib.sha256(client.get(f"/api/assets/{a}/original").content).hexdigest() for a in ids
    }
    assert len(in_zip) == 3 and in_zip == stored


def test_cleanup_never_touches_a_referenced_object_of_either_key_style(
    mixed_event, ev, registry, session_factory, db
):
    before = db.execute(text("SELECT count(*) FROM storage_object")).scalar()
    managed = run_cleanup(
        session_factory, registry, provider="local_s3", apply=True, org_id=uuid.UUID(ev["org_id"])
    )
    assert managed.deleted == 0
    with session_factory() as s:
        legacy = storageops.cleanup(
            s,
            registry,
            provider="local",
            grace=timedelta(seconds=0),
            apply=True,
            legacy_report=True,
            now=datetime.now(UTC) + timedelta(seconds=2),
        )
    assert legacy.deleted == 0 and legacy.legacy_unreferenced == 0
    assert db.execute(text("SELECT count(*) FROM storage_object")).scalar() == before


def test_permanent_delete_removes_objects_from_the_right_store_for_each_key_style(
    client, mixed_event, registry, db
):
    expected = {
        name: {k: v for k, v in _keys(db, aid).items()} for name, aid in mixed_event.items()
    }
    for aid in mixed_event.values():
        assert client.delete(f"/api/assets/{aid}").status_code == 204
    for name, objs in expected.items():
        for kind, (key, backend) in objs.items():
            assert not registry.for_backend(backend).exists(key), (name, kind)
    assert db.execute(text("SELECT count(*) FROM storage_object")).scalar() == 0
