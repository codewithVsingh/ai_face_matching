"""Phase 6.5: what the portal's Trash screen relies on.

* trash and restore are open to owners AND photographers; permanent deletion is owners only;
* a trashed photo is gone for guests at once and comes back on restore;
* storage accounting: a trashed photo still occupies storage until it is purged;
* permanent deletion removes the stored files and leaves a deletion record.
"""

from __future__ import annotations

import pytest
from sqlalchemy import text

from app.models import Membership
from tests.conftest import new_event, register
from tests.guest_support import add_photo, create_grant, enter


@pytest.fixture
def world(client, owner, make_client, scripted_engine, process, db):
    ev = new_event(client, "Trash flow")

    class W:
        pass

    w = W()
    w.client, w.ev, w.make_client, w.process, w.db = client, ev, make_client, process, db

    def staff(role):
        c = make_client()
        data = register(c)
        org = db.execute(text("SELECT org_id FROM event")).scalar()
        db.add(Membership(org_id=org, user_id=data["id"], role=role))
        db.commit()
        return c

    def guest():
        g = make_client()
        assert enter(g, create_grant(client, ev["id"])).status_code == 200
        return g

    w.staff, w.guest = staff, guest
    return w


def _listed(client, event_id, trash=False):
    r = client.get(f"/api/events/{event_id}/assets", params={"trash": str(trash).lower()})
    assert r.status_code == 200
    return {a["id"] for a in r.json()["items"]}


def test_a_photographer_can_trash_and_restore_but_not_destroy(world):
    a = add_photo(world.client, world.ev["id"], [0])
    world.process()
    photographer = world.staff("photographer")

    assert photographer.post(f"/api/assets/{a}/trash").status_code == 403  # view-only until granted
    world.db.execute(
        text("""UPDATE membership SET permissions = '["assets.trash"]' WHERE role = 'photographer'""")
    )
    world.db.commit()
    assert photographer.post(f"/api/assets/{a}/trash").status_code == 200
    assert _listed(photographer, world.ev["id"], trash=True) == {a}
    assert photographer.post(f"/api/assets/{a}/restore").status_code == 200
    assert _listed(photographer, world.ev["id"]) == {a}

    # permanent deletion: refused (the same 404 a stranger gets), and nothing was removed
    assert photographer.delete(f"/api/assets/{a}").status_code == 404
    assert world.db.execute(text("SELECT count(*) FROM media_asset")).scalar() == 1
    assert world.db.execute(text("SELECT count(*) FROM storage_object")).scalar() >= 1
    assert world.db.execute(text("SELECT count(*) FROM deletion_tombstone")).scalar() == 0

    # the owner can
    assert world.client.delete(f"/api/assets/{a}").status_code == 204
    assert world.db.execute(text("SELECT count(*) FROM media_asset")).scalar() == 0


def test_a_stranger_and_an_anonymous_caller_can_neither_trash_restore_nor_delete(world):
    a = add_photo(world.client, world.ev["id"], [0])
    stranger = world.make_client()
    register(stranger)
    for verb, path in (
        ("post", f"/api/assets/{a}/trash"),
        ("post", f"/api/assets/{a}/restore"),
        ("delete", f"/api/assets/{a}"),
    ):
        assert getattr(stranger, verb)(path).status_code == 404
        assert getattr(world.make_client(), verb)(path).status_code == 401
    assert _listed(world.client, world.ev["id"]) == {a}


def test_a_trashed_photo_disappears_for_guests_and_returns_when_restored(world):
    a = add_photo(world.client, world.ev["id"], [0])
    b = add_photo(world.client, world.ev["id"], [1])
    world.process()
    g = world.guest()
    assert g.get("/api/guest/assets").json()["total"] == 2

    assert world.client.post(f"/api/assets/{a}/trash").status_code == 200
    page = g.get("/api/guest/assets").json()
    assert page["total"] == 1 and [i["id"] for i in page["items"]] == [b]
    for kind in ("thumb", "preview"):  # its files are not reachable through the guest routes either
        assert g.get(f"/api/guest/assets/{a}/{kind}").status_code == 404
    # the photographer's own lists: not in the normal list, in the trash list
    assert _listed(world.client, world.ev["id"]) == {b}
    assert _listed(world.client, world.ev["id"], trash=True) == {a}
    # the event's photo count (header and event list) leaves the trashed photo out and gets it back
    assert world.client.get(f"/api/events/{world.ev['id']}").json()["asset_count"] == 1
    assert [e["asset_count"] for e in world.client.get("/api/events").json()] == [1]

    assert world.client.post(f"/api/assets/{a}/restore").status_code == 200
    assert world.client.get(f"/api/events/{world.ev['id']}").json()["asset_count"] == 2
    assert g.get("/api/guest/assets").json()["total"] == 2
    assert _listed(world.client, world.ev["id"], trash=True) == set()


def test_trash_then_restore_is_idempotent_and_keeps_an_earlier_hide(world):
    a = add_photo(world.client, world.ev["id"], [0])
    world.process()
    assert world.client.patch(f"/api/assets/{a}", json={"hidden": True}).status_code == 200
    for _ in range(2):
        assert world.client.post(f"/api/assets/{a}/trash").status_code == 200
    for _ in range(2):
        assert world.client.post(f"/api/assets/{a}/restore").status_code == 200
    got = world.client.get(f"/api/assets/{a}").json()
    assert (
        got["hidden"] is True and got["deleted"] is False
    )  # hidden before the trash: still hidden


def test_a_trashed_photo_still_counts_as_storage_until_it_is_purged(world):
    a = add_photo(world.client, world.ev["id"], [0])
    world.process()
    before = world.client.get("/api/account/usage").json()["organizations"][0]
    assert before["original_bytes"] > 0 and before["trashed_photo_count"] == 0

    world.client.post(f"/api/assets/{a}/trash")
    trashed = world.client.get("/api/account/usage").json()["organizations"][0]
    assert trashed["trashed_photo_count"] == 1
    assert trashed["original_bytes"] == before["original_bytes"]  # nothing was freed yet
    assert trashed["total_bytes"] == before["total_bytes"]

    world.client.post(f"/api/assets/{a}/restore")
    restored = world.client.get("/api/account/usage").json()["organizations"][0]
    assert restored["trashed_photo_count"] == 0
    assert restored["original_bytes"] == before["original_bytes"]

    world.client.post(f"/api/assets/{a}/trash")
    assert world.client.delete(f"/api/assets/{a}").status_code == 204
    gone = world.client.get("/api/account/usage").json()["organizations"][0]
    assert (
        gone["original_bytes"] == 0
        and gone["photo_count"] == 0
        and gone["trashed_photo_count"] == 0
    )


def test_permanent_deletion_removes_the_stored_files_and_leaves_a_record(world, storage):
    a = add_photo(world.client, world.ev["id"], [0])
    world.process()
    keys = (
        world.db.execute(text("SELECT key FROM storage_object WHERE asset_id = :a"), {"a": a})
        .scalars()
        .all()
    )
    assert len(keys) == 3  # original, preview, thumbnail
    assert all(storage.exists(k) for k in keys)

    world.client.post(f"/api/assets/{a}/trash")
    assert world.client.delete(f"/api/assets/{a}").status_code == 204
    assert not any(storage.exists(k) for k in keys)
    assert world.client.get(f"/api/assets/{a}").status_code == 404
    record = world.client.get("/api/deletions").json()
    assert any(r["event_id"] == world.ev["id"] for r in record)
