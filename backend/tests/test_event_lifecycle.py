"""Archive, un-archive, delete for good, per-photo face opt-out, watermark setting (Phase 5)."""

from __future__ import annotations

import pytest
from sqlalchemy import text

from app.main import app
from app.storage import get_storage
from tests.conftest import jpeg_bytes, new_event, register, upload
from tests.guest_support import add_photo, create_grant, enter, selfie
from tests.test_tombstones import FlakyStorage


def _count(db, table: str, where: str = "true") -> int:
    db.expire_all()
    return db.execute(text(f"SELECT count(*) FROM {table} WHERE {where}")).scalar()


@pytest.fixture
def world(client, owner, make_client, scripted_engine, process, db):
    ev = new_event(client, "Wedding 2026")
    assert (
        client.patch(f"/api/events/{ev['id']}", json={"face_search_enabled": True}).status_code
        == 200
    )

    class W:
        pass

    w = W()
    w.client, w.ev, w.make_client, w.process, w.db = client, ev, make_client, process, db
    w.a = add_photo(client, ev["id"], [0])
    w.b = add_photo(client, ev["id"], [0, 1])
    w.c = add_photo(client, ev["id"], [2])
    process()
    assert _count(db, "face_embedding") == 4

    def guest(**kw):
        g = make_client()
        assert enter(g, create_grant(client, ev["id"], **kw)).status_code == 200
        return g

    w.guest = guest
    return w


# ---- watermark setting ------------------------------------------------------------------------
def test_watermark_text_can_be_set_changed_and_cleared(client, owner):
    ev = new_event(client)
    url = f"/api/events/{ev['id']}"
    r = client.patch(url, json={"watermark_text": "  © Studio   Rao  "})
    assert r.status_code == 200 and r.json()["watermark_text"] == "© Studio Rao"  # tidied
    assert client.get(url).json()["watermark_text"] == "© Studio Rao"
    assert client.patch(url, json={"watermark_text": ""}).json()["watermark_text"] is None
    client.patch(url, json={"watermark_text": "Again"})
    assert client.patch(url, json={"watermark_text": None}).json()["watermark_text"] is None


@pytest.mark.parametrize("bad", ["x" * 61, "party \U0001f600"])
def test_unusable_watermark_text_is_refused_with_a_reason(client, owner, bad):
    ev = new_event(client)
    r = client.patch(f"/api/events/{ev['id']}", json={"watermark_text": bad})
    assert r.status_code == 422 and r.json()["detail"]
    assert client.get(f"/api/events/{ev['id']}").json()["watermark_text"] is None


def test_devanagari_watermark_text_is_accepted(client, owner):
    """22.7 (D12): Devanagari is drawn with a bundled font and shaped, so it is no longer refused."""
    ev = new_event(client)
    r = client.patch(f"/api/events/{ev['id']}", json={"watermark_text": "नमस्ते"})
    assert r.status_code == 200 and r.json()["watermark_text"] == "नमस्ते"


def test_watermark_changes_are_audited(client, owner, db):
    ev = new_event(client)
    client.patch(f"/api/events/{ev['id']}", json={"watermark_text": "Studio"})
    client.patch(f"/api/events/{ev['id']}", json={"watermark_text": "Studio"})  # no change
    client.patch(f"/api/events/{ev['id']}", json={"watermark_text": None})
    actions = (
        db.execute(
            text("SELECT action FROM audit_event WHERE action LIKE 'event.watermark%' ORDER BY id")
        )
        .scalars()
        .all()
    )
    assert actions == ["event.watermark_set", "event.watermark_cleared"]


# ---- archive / un-archive ---------------------------------------------------------------------
def test_archiving_deletes_every_face_vector_and_what_was_matched_from_them(world):
    g = world.guest()
    assert selfie(g, [0]).json()["count"] == 2
    assert _count(world.db, "guest_match") == 2

    r = world.client.patch(f"/api/events/{world.ev['id']}", json={"state": "archived"})
    assert r.status_code == 200 and r.json()["state"] == "archived"
    assert _count(world.db, "face_embedding") == 0
    assert _count(world.db, "guest_match") == 0
    row = world.db.execute(
        text(
            "SELECT bool_and(faces_indexed IS NULL AND face_index_models IS NULL) FROM media_asset"
        )
    ).scalar()
    assert row is True
    # the photos themselves are untouched
    assert _count(world.db, "media_asset", "status = 'ready'") == 3
    # guests are locked out of an archived event
    assert g.get("/api/guest/session").status_code == 401


def test_archiving_cancels_queued_indexing(world):
    world.client.patch(f"/api/events/{world.ev['id']}", json={"face_search_enabled": False})
    world.client.patch(f"/api/events/{world.ev['id']}", json={"face_search_enabled": True})
    assert _count(world.db, "processing_job", "kind='index_faces' AND state='queued'") == 3
    world.client.patch(f"/api/events/{world.ev['id']}", json={"state": "archived"})
    assert _count(world.db, "processing_job", "kind='index_faces' AND state='queued'") == 0


def test_an_archived_event_does_not_index_even_if_a_job_slips_through(world, session_factory):
    from app import jobs
    from app.faces.registry import DEFAULT_EMBEDDER
    from app.models import MediaAsset

    world.client.patch(f"/api/events/{world.ev['id']}", json={"state": "archived"})
    with session_factory() as s:  # a job that was already past the cancellation
        asset = s.get(MediaAsset, world.a)
        jobs.enqueue(
            s, jobs.INDEX_FACES, asset, jobs.index_faces_key(asset.id, DEFAULT_EMBEDDER.key, 99)
        )
        s.commit()
    world.process()
    assert _count(world.db, "face_embedding") == 0


def test_reopening_reindexes_everything(world):
    url = f"/api/events/{world.ev['id']}"
    world.client.patch(url, json={"state": "archived"})
    assert world.client.patch(url, json={"state": "active"}).json()["state"] == "active"
    world.process()
    assert _count(world.db, "face_embedding") == 4
    g2 = world.guest()
    assert selfie(g2, [0]).json()["count"] == 2


def test_reopening_with_face_search_off_indexes_nothing(world):
    url = f"/api/events/{world.ev['id']}"
    world.client.patch(url, json={"face_search_enabled": False})
    world.client.patch(url, json={"state": "archived"})
    world.client.patch(url, json={"state": "active"})
    world.process()
    assert _count(world.db, "face_embedding") == 0


def test_turning_face_search_on_while_archived_waits_for_reopening(world):
    url = f"/api/events/{world.ev['id']}"
    world.client.patch(url, json={"face_search_enabled": False})
    world.client.patch(url, json={"state": "archived"})
    world.client.patch(url, json={"face_search_enabled": True})
    world.process()
    assert _count(world.db, "face_embedding") == 0
    world.client.patch(url, json={"state": "active"})
    world.process()
    assert _count(world.db, "face_embedding") == 4


def test_archive_and_reopen_are_audited(world):
    url = f"/api/events/{world.ev['id']}"
    world.client.patch(url, json={"state": "archived"})
    world.client.patch(url, json={"state": "archived"})  # again: nothing new
    world.client.patch(url, json={"state": "active"})
    actions = (
        world.db.execute(
            text(
                "SELECT action FROM audit_event WHERE action IN ('event.archive','event.unarchive') ORDER BY id"
            )
        )
        .scalars()
        .all()
    )
    assert actions == ["event.archive", "event.unarchive"]


# ---- per-photo opt-out ------------------------------------------------------------------------
def test_a_photo_can_opt_out_of_face_matching_and_stays_visible(world):
    assert (
        world.client.patch(f"/api/assets/{world.b}", json={"faces_excluded": True}).json()[
            "faces_excluded"
        ]
        is True
    )
    assert _count(world.db, "face_embedding", f"asset_id = '{world.b}'") == 0
    g = world.guest()
    r = selfie(
        g,
        [
            0,
        ],
    )
    assert {m["id"] for m in r.json()["matches"]} == {world.a}  # b no longer matches person 0
    assert (
        g.get(f"/api/guest/assets/{world.b}/thumb").status_code == 200
    )  # but still in the gallery
    assert _count(world.db, "media_asset", f"id = '{world.b}' AND faces_indexed = 0") == 1


def test_an_opted_out_photo_is_not_reindexed_by_toggling_or_reopening(world):
    url = f"/api/events/{world.ev['id']}"
    world.client.patch(f"/api/assets/{world.b}", json={"faces_excluded": True})
    world.client.patch(url, json={"face_search_enabled": False})
    world.client.patch(url, json={"face_search_enabled": True})
    world.process()
    world.client.patch(url, json={"state": "archived"})
    world.client.patch(url, json={"state": "active"})
    world.process()
    assert _count(world.db, "face_embedding", f"asset_id = '{world.b}'") == 0
    assert _count(world.db, "face_embedding") == 2  # a and c only


def test_opting_back_in_reindexes_that_photo(world):
    world.client.patch(f"/api/assets/{world.b}", json={"faces_excluded": True})
    r = world.client.patch(f"/api/assets/{world.b}", json={"faces_excluded": False})
    assert r.json()["faces_excluded"] is False
    world.process()
    assert _count(world.db, "face_embedding", f"asset_id = '{world.b}'") == 2


def test_an_indexing_job_in_flight_cannot_undo_the_opt_out(world, session_factory):
    from app import jobs
    from app.faces.registry import DEFAULT_EMBEDDER
    from app.models import MediaAsset

    world.client.patch(f"/api/assets/{world.b}", json={"faces_excluded": True})
    with session_factory() as s:  # a stale job that was queued before the opt-out
        asset = s.get(MediaAsset, world.b)
        jobs.enqueue(
            s, jobs.INDEX_FACES, asset, jobs.index_faces_key(asset.id, DEFAULT_EMBEDDER.key, 7)
        )
        s.commit()
    world.process()
    assert _count(world.db, "face_embedding", f"asset_id = '{world.b}'") == 0


def test_opting_out_is_audited_and_validated(world):
    assert (
        world.client.patch(f"/api/assets/{world.b}", json={"faces_excluded": None}).status_code
        == 422
    )
    world.client.patch(f"/api/assets/{world.b}", json={"faces_excluded": True})
    world.client.patch(f"/api/assets/{world.b}", json={"faces_excluded": True})  # no change
    n = world.db.execute(
        text("SELECT count(*) FROM audit_event WHERE action='asset.faces_excluded'")
    ).scalar()
    assert n == 1


def test_other_organizations_cannot_opt_a_photo_out(world, make_client):
    other = make_client()
    register(other)
    assert other.patch(f"/api/assets/{world.b}", json={"faces_excluded": True}).status_code == 404


# ---- delete for good --------------------------------------------------------------------------
def _archive(world):
    world.client.patch(f"/api/events/{world.ev['id']}", json={"state": "archived"})


def _delete(client, ev, name=None, **kw):
    return client.post(
        f"/api/events/{ev['id']}/delete",
        json={"confirm_name": ev["name"] if name is None else name},
        **kw,
    )


def test_delete_needs_the_event_to_be_archived_first(world):
    r = _delete(world.client, world.ev)
    assert r.status_code == 409 and "Archive" in r.json()["detail"]
    assert world.client.get(f"/api/events/{world.ev['id']}").status_code == 200


def test_delete_needs_the_exact_name(world):
    _archive(world)
    for wrong in ("wedding 2026", "Wedding", "", "Wedding 202"):
        assert _delete(world.client, world.ev, wrong).status_code == 422, wrong
    assert world.client.get(f"/api/events/{world.ev['id']}").status_code == 200
    # surrounding spaces from the text box do not matter
    assert _delete(world.client, world.ev, "  Wedding 2026  ").status_code == 204


def test_deleting_an_event_removes_everything_and_leaves_a_tombstone(world, storage):
    world.guest(can_download=True)
    keys = world.db.execute(text("SELECT key FROM storage_object")).scalars().all()
    assert len(keys) == 9 and all(storage.exists(k) for k in keys)
    _archive(world)

    assert _delete(world.client, world.ev).status_code == 204

    for table in (
        "event",
        "media_asset",
        "storage_object",
        "face_embedding",
        "access_grant",
        "guest_session",
        "guest_match",
        "processing_job",
        "consent_record",
        "face_suppression",
    ):
        assert _count(world.db, table) == 0, table
    assert not any(storage.exists(k) for k in keys)
    world.db.expire_all()
    [t] = world.db.execute(
        text(
            "SELECT kind, asset_count, completed_at IS NOT NULL, jsonb_array_length(storage_keys) FROM deletion_tombstone"
        )
    ).all()
    assert tuple(t) == ("event", 3, True, 0)
    # who/when is in the audit log, which outlives the event
    row = world.db.execute(
        text(
            "SELECT actor_user_id IS NOT NULL, meta->>'assets' FROM audit_event WHERE action='event.delete'"
        )
    ).one()
    assert tuple(row) == (True, "3")
    assert world.client.get(f"/api/events/{world.ev['id']}").status_code == 404


def test_deleting_an_event_removes_its_download_zips_too(world, storage, build_exports):
    g = world.guest(can_download=True)
    assert g.post("/api/guest/exports", json={"scope": "all"}).status_code == 202
    build_exports()
    zip_key = world.db.execute(text("SELECT storage_key FROM export_job")).scalar()
    assert zip_key and storage.exists(zip_key)
    _archive(world)  # archiving already removes the ZIP
    world.db.expire_all()
    assert not storage.exists(zip_key)
    assert _delete(world.client, world.ev).status_code == 204
    assert _count(world.db, "export_job") == 0


def test_a_zip_still_being_built_is_removed_with_the_event(world, storage, session_factory):
    from app.storage.base import export_key

    g = world.guest(can_download=True)
    g.post("/api/guest/exports", json={"scope": "all"})  # queued, never built
    org, ev, eid = world.db.execute(text("SELECT org_id, event_id, id FROM export_job")).one()
    storage.put_bytes(export_key(org, ev, eid), b"half-written zip")  # a worker was mid-write
    _archive(world)
    assert not storage.exists(export_key(org, ev, eid))


def test_storage_trouble_during_event_delete_is_retried_not_forgotten(world, tmp_path):
    from app import tombstones

    flaky = FlakyStorage(tmp_path / "flaky")
    # put the event's files into the flaky store
    keys = world.db.execute(text("SELECT key FROM storage_object")).scalars().all()
    for k in keys:
        flaky.put_bytes(k, b"x")
    app.dependency_overrides[get_storage] = lambda: flaky
    _archive(world)
    flaky.down = True
    assert _delete(world.client, world.ev).status_code == 204  # the user's delete still works
    assert _count(world.db, "event") == 0
    [t] = world.db.execute(
        text("SELECT completed_at, jsonb_array_length(storage_keys) FROM deletion_tombstone")
    ).all()
    assert t[0] is None and t[1] == len(keys)
    flaky.down = False
    world.db.execute(
        text("UPDATE deletion_tombstone SET next_attempt_at = now() - interval '1 second'")
    )
    world.db.commit()
    tombstones.sweep(world.db, flaky)
    assert not any(flaky.exists(k) for k in keys)


def test_only_the_owner_can_delete_an_event(world, make_client):
    # a photographer in the same organisation
    from app.models import Membership

    ph = make_client()
    data = register(ph)
    org = world.db.execute(text("SELECT org_id FROM event")).scalar()
    world.db.add(Membership(org_id=org, user_id=data["id"], role="photographer"))
    world.db.commit()
    _archive(world)
    assert _delete(ph, world.ev).status_code == 404  # same answer as for a stranger
    assert _count(world.db, "event") == 1


def test_another_organization_cannot_delete_or_probe_an_event(world, make_client):
    stranger = make_client()
    register(stranger)
    _archive(world)
    assert _delete(stranger, world.ev).status_code == 404
    assert _count(world.db, "event") == 1


def test_delete_requires_login(world, make_client):
    assert _delete(make_client(), world.ev).status_code == 401


def test_deleting_a_photo_records_a_tombstone_and_audit(client, owner, db, storage):
    ev = new_event(client)
    a = upload(client, ev["id"], jpeg_bytes(77)).json()
    assert client.delete(f"/api/assets/{a['id']}").status_code == 204
    assert _count(db, "deletion_tombstone", "kind = 'asset'") == 1
    assert _count(db, "audit_event", "action = 'asset.delete'") == 1
