"""The photographer's People tools: grouping, face crops, honouring a removal request."""

from __future__ import annotations

import io

import numpy as np
import pytest
from PIL import Image
from sqlalchemy import text

from app import jobs
from app.faces.registry import DEFAULT_EMBEDDER
from app.models import MediaAsset
from app.people import cluster_faces, face_crop
from tests.conftest import new_event, register
from tests.guest_support import add_photo, create_grant, enter, selfie


# ---- the grouping maths ---------------------------------------------------------------------
def _people(rng, n_people=3, per=10, noise=0.12, dim=128):
    centres = rng.normal(size=(n_people, dim))
    centres /= np.linalg.norm(centres, axis=1, keepdims=True)
    vecs, truth = [], []
    for p in range(n_people):
        for _ in range(per):
            vecs.append(centres[p] + rng.normal(scale=noise / np.sqrt(dim), size=dim))
            truth.append(p)
    return np.asarray(vecs, np.float32), np.asarray(truth)


def test_faces_of_the_same_person_are_grouped_and_others_are_not():
    rng = np.random.default_rng(1)
    vecs, truth = _people(rng)
    labels = cluster_faces(vecs, 0.45)
    assert len(set(labels)) == 3
    for p in range(3):
        assert len(set(labels[truth == p])) == 1  # each person in exactly one group


def test_groups_are_numbered_biggest_first_and_the_result_is_repeatable():
    rng = np.random.default_rng(2)
    a, _ = _people(rng, 1, 12)
    b, _ = _people(rng, 1, 5)
    c, _ = _people(rng, 1, 8)
    vecs = np.vstack([b, a, c])
    labels = cluster_faces(vecs, 0.45)
    assert np.bincount(labels).tolist() == [12, 8, 5]
    assert np.array_equal(labels, cluster_faces(vecs, 0.45))


def test_a_face_unlike_all_others_is_its_own_group():
    rng = np.random.default_rng(3)
    vecs, _ = _people(rng, 2, 6)
    odd = rng.normal(size=(1, 128)).astype(np.float32)
    labels = cluster_faces(np.vstack([vecs, odd]), 0.45)
    assert np.bincount(labels).tolist() == [6, 6, 1]


def test_the_threshold_controls_how_eagerly_faces_are_merged():
    rng = np.random.default_rng(4)
    vecs, _ = _people(rng, 3, 8, noise=0.5)
    strict = len(set(cluster_faces(vecs, 0.95)))
    loose = len(set(cluster_faces(vecs, 0.05)))
    assert loose < 3 < strict  # loosely, people merge; strictly, even one person's faces split


def test_empty_and_single_inputs():
    assert cluster_faces(np.zeros((0, 128), np.float32), 0.45).tolist() == []
    assert cluster_faces(np.ones((1, 128), np.float32), 0.45).tolist() == [0]


def test_a_late_face_does_not_leave_an_early_one_in_the_wrong_group():
    # two groups whose first members sit between them: the refinement pass fixes the assignment
    rng = np.random.default_rng(5)
    vecs, truth = _people(rng, 2, 15, noise=0.35)
    order = rng.permutation(len(vecs))
    labels = cluster_faces(vecs[order], 0.3)
    t = truth[order]
    purity = sum(np.bincount(t[labels == g]).max() for g in set(labels)) / len(t)
    assert purity >= 0.9


def test_a_face_crop_is_a_small_clean_square_jpeg():
    src = io.BytesIO()
    Image.new("RGB", (960, 640), (200, 30, 30)).save(
        src, "JPEG"
    )  # a "preview" of a 1920x1280 photo
    out = face_crop(src.getvalue(), 1920, (400, 300, 200, 240), 96)
    im = Image.open(io.BytesIO(out))
    assert im.size == (96, 96) and im.format == "JPEG" and len(im.getexif()) == 0
    # a face at the very edge still produces a square (padded), not an error
    assert Image.open(io.BytesIO(face_crop(src.getvalue(), 1920, (0, 0, 100, 100), 64))).size == (
        64,
        64,
    )


# ---- the API ----------------------------------------------------------------------------------
def _count(db, table, where="true"):
    db.expire_all()
    return db.execute(text(f"SELECT count(*) FROM {table} WHERE {where}")).scalar()


@pytest.fixture
def world(client, owner, make_client, scripted_engine, process, db, session_factory):
    ev = new_event(client, "Reception")
    client.patch(f"/api/events/{ev['id']}", json={"face_search_enabled": True})

    class W:
        pass

    w = W()
    w.client, w.ev, w.make_client, w.process, w.db = client, ev, make_client, process, db
    w.session_factory = session_factory
    w.p0a, w.p0b = add_photo(client, ev["id"], [0]), add_photo(client, ev["id"], [0])
    w.g01 = add_photo(client, ev["id"], [0, 1])
    w.p1 = add_photo(client, ev["id"], [1])
    w.p2 = add_photo(client, ev["id"], [2])
    process()
    w.url = f"/api/events/{ev['id']}"

    def guest():
        g = make_client()
        assert enter(g, create_grant(client, ev["id"])).status_code == 200
        return g

    w.guest = guest
    return w


def _person_with(world, asset_id):
    for p in world.client.get(f"{world.url}/people", params={"min_faces": 1}).json()["items"]:
        if any(f["asset_id"] == asset_id for f in p["faces"]):
            return p
    raise AssertionError("not found")


def test_people_are_listed_biggest_first_with_their_faces(world):
    r = world.client.get(f"{world.url}/people")
    assert r.status_code == 200
    body = r.json()
    assert (body["faces"], body["people"], body["seen_once"], body["threshold"]) == (6, 3, 1, 0.45)
    assert [(p["face_count"], p["photo_count"]) for p in body["items"]] == [(3, 3), (2, 2)]
    ids = {f["asset_id"] for f in body["items"][0]["faces"]}
    assert ids == {world.p0a, world.p0b, world.g01}
    # min_faces=1 also shows the person who appears once; paging works
    assert (
        len(world.client.get(f"{world.url}/people", params={"min_faces": 1}).json()["items"]) == 3
    )
    page = world.client.get(
        f"{world.url}/people", params={"min_faces": 1, "limit": 1, "offset": 1}
    ).json()
    assert [p["face_count"] for p in page["items"]] == [2]


def test_nothing_is_stored_by_grouping(world):
    before = world.db.execute(
        text("SELECT count(*) FROM pg_tables WHERE schemaname='public'")
    ).scalar()
    world.client.get(f"{world.url}/people")
    assert (
        before
        == world.db.execute(
            text("SELECT count(*) FROM pg_tables WHERE schemaname='public'")
        ).scalar()
    )
    # nothing in the database refers to a group: no table has a cluster/person/identity column
    cols = (
        world.db.execute(
            text("SELECT column_name FROM information_schema.columns WHERE table_schema='public'")
        )
        .scalars()
        .all()
    )
    assert not [
        c for c in cols if any(w in c for w in ("cluster", "person", "identity", "name_of"))
    ]


def test_an_event_without_face_data_has_no_people(client, owner):
    ev = new_event(client)
    r = client.get(f"/api/events/{ev['id']}/people")
    assert r.status_code == 200 and r.json()["items"] == [] and r.json()["faces"] == 0


def test_only_the_organizations_staff_can_see_people_and_crops(world, make_client):
    face = world.client.get(f"{world.url}/people").json()["items"][0]["faces"][0]["id"]
    stranger = make_client()
    register(stranger)
    guest = world.guest()
    for who, expected in ((stranger, 404), (guest, 401), (make_client(), 401)):
        assert who.get(f"{world.url}/people").status_code == expected
        assert who.get(f"{world.url}/faces/{face}/crop").status_code == expected
        assert (
            who.post(f"{world.url}/people/remove", json={"face_ids": [face]}).status_code
            == expected
        )
        assert (
            who.post(f"{world.url}/people/hide", json={"face_ids": [face]}).status_code == expected
        )
    assert _count(world.db, "face_embedding") == 6  # nothing was touched


def test_a_face_crop_is_served_privately(world):
    face = world.client.get(f"{world.url}/people").json()["items"][0]["faces"][0]["id"]
    r = world.client.get(f"{world.url}/faces/{face}/crop", params={"size": 64})
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg"
    assert (
        "no-store" in r.headers["cache-control"]
        and r.headers["x-content-type-options"] == "nosniff"
    )
    assert Image.open(io.BytesIO(r.content)).size == (64, 64)
    assert world.client.get(f"{world.url}/faces/999999/crop").status_code == 404
    assert (
        world.client.get(f"{world.url}/faces/{face}/crop", params={"size": 5000}).status_code == 422
    )


def test_a_face_of_another_event_cannot_be_cropped_or_removed_through_this_one(world):
    other = new_event(world.client, "Other")
    face = world.client.get(f"{world.url}/people").json()["items"][0]["faces"][0]["id"]
    assert world.client.get(f"/api/events/{other['id']}/faces/{face}/crop").status_code == 404
    r = world.client.post(f"/api/events/{other['id']}/people/remove", json={"face_ids": [face]})
    assert r.json() == {"faces_removed": 0, "photos_affected": 0}
    assert _count(world.db, "face_embedding") == 6


def test_removing_a_person_deletes_their_face_data_and_keeps_the_photos(world):
    person = _person_with(world, world.p0a)
    g = world.guest()
    assert selfie(g, [0]).json()["count"] == 3
    r = world.client.post(
        f"{world.url}/people/remove", json={"face_ids": [f["id"] for f in person["faces"]]}
    )
    assert r.json() == {"faces_removed": 3, "photos_affected": 3}

    assert _count(world.db, "face_embedding") == 3  # only person 1 and person 2 remain
    assert _count(world.db, "face_suppression") == 3
    # per-photo counts follow: the group photo now holds one indexed face
    assert (
        world.db.execute(
            text(f"SELECT faces_indexed FROM media_asset WHERE id = '{world.g01}'")
        ).scalar()
        == 1
    )
    assert (
        world.db.execute(
            text(f"SELECT faces_indexed FROM media_asset WHERE id = '{world.p0a}'")
        ).scalar()
        == 0
    )
    # what that guest was matched to was derived from the deleted vectors
    assert _count(world.db, "guest_match") == 0
    # the photos are still in the gallery and a search for that person now finds nothing
    for a in (world.p0a, world.p0b, world.g01):
        assert g.get(f"/api/guest/assets/{a}/thumb").status_code == 200
    assert selfie(g, [0]).json()["count"] == 0
    assert selfie(g, [1]).json()["count"] == 2  # others are unaffected
    # a suppression is just a rectangle on a photo
    cols = (
        world.db.execute(
            text(
                "SELECT column_name FROM information_schema.columns WHERE table_name='face_suppression'"
            )
        )
        .scalars()
        .all()
    )
    assert not [c for c in cols if "embed" in c or "vector" in c]


def test_a_removed_person_does_not_come_back_when_photos_are_reindexed(world):
    person = _person_with(world, world.p0a)
    world.client.post(
        f"{world.url}/people/remove", json={"face_ids": [f["id"] for f in person["faces"]]}
    )
    # every way of re-indexing: face search off/on, archive/reopen, a stale job
    world.client.patch(world.url, json={"face_search_enabled": False})
    world.client.patch(world.url, json={"face_search_enabled": True})
    world.process()
    world.client.patch(world.url, json={"state": "archived"})
    world.client.patch(world.url, json={"state": "active"})
    world.process()
    with world.session_factory() as s:
        asset = s.get(MediaAsset, world.p0a)
        jobs.enqueue(
            s, jobs.INDEX_FACES, asset, jobs.index_faces_key(asset.id, DEFAULT_EMBEDDER.key, 5)
        )
        s.commit()
    world.process()
    assert _count(world.db, "face_embedding", f"asset_id IN ('{world.p0a}', '{world.p0b}')") == 0
    assert (
        _count(world.db, "face_embedding", f"asset_id = '{world.g01}'") == 1
    )  # only person 1 there
    assert _count(world.db, "face_embedding") == 3
    # detected-but-not-kept is visible to the photographer as "faces found vs. faces kept"
    assert (
        world.db.execute(
            text(f"SELECT faces_detected FROM media_asset WHERE id = '{world.g01}'")
        ).scalar()
        == 2
    )


def test_removing_twice_or_with_unknown_ids_is_harmless(world):
    person = _person_with(world, world.p2)
    ids = [f["id"] for f in person["faces"]]
    first = world.client.post(f"{world.url}/people/remove", json={"face_ids": ids + [123456]})
    again = world.client.post(f"{world.url}/people/remove", json={"face_ids": ids})
    assert first.json()["faces_removed"] == 1 and again.json() == {
        "faces_removed": 0,
        "photos_affected": 0,
    }
    assert _count(world.db, "face_suppression") == 1


def test_removal_requests_are_validated(world):
    for bad in ([], list(range(2001)), ["a"], None):
        assert (
            world.client.post(f"{world.url}/people/remove", json={"face_ids": bad}).status_code
            == 422
        )


def test_removals_are_audited_with_counts_only(world):
    person = _person_with(world, world.p0a)
    world.client.post(
        f"{world.url}/people/remove", json={"face_ids": [f["id"] for f in person["faces"]]}
    )
    row = world.db.execute(
        text("SELECT meta, actor_user_id IS NOT NULL FROM audit_event WHERE action='people.remove'")
    ).one()
    assert row[0] == {"faces": 3, "photos": 3} and row[1] is True


def test_hiding_a_persons_photos_hides_them_from_guests_but_not_the_photographer(world):
    person = _person_with(world, world.p1)
    g = world.guest()
    assert selfie(g, [1]).json()["count"] == 2
    r = world.client.post(
        f"{world.url}/people/hide", json={"face_ids": [f["id"] for f in person["faces"]]}
    )
    assert r.json() == {"photos_hidden": 2}
    for a in (world.g01, world.p1):
        assert g.get(f"/api/guest/assets/{a}/thumb").status_code == 404
        assert world.client.get(f"/api/assets/{a}/thumb").status_code == 200
    assert g.get("/api/guest/assets").json()["total"] == 3
    assert _count(world.db, "guest_match") == 0
    assert _count(world.db, "face_embedding") == 6  # hiding is not erasing
    assert world.client.post(
        f"{world.url}/people/hide", json={"face_ids": [f["id"] for f in person["faces"]]}
    ).json() == {"photos_hidden": 0}
