"""Deletion tombstones: the deleting request leaves proof, and stored files go even through outages."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import select, text

from app import tombstones
from app.main import app
from app.models import DeletionTombstone
from app.storage import get_storage
from app.storage.local import LocalDiskStorage
from tests.conftest import jpeg_bytes, new_event, upload


class FlakyStorage(LocalDiskStorage):
    """Local storage whose deletes can be switched off, like an object store having an outage."""

    def __init__(self, root) -> None:
        super().__init__(root)
        self.down = False
        self.delete_calls = 0

    def delete(self, key: str) -> None:
        self.delete_calls += 1
        if self.down:
            raise OSError("storage is down")
        super().delete(key)


def _tombstones(db) -> list[DeletionTombstone]:
    db.expire_all()
    return list(db.scalars(select(DeletionTombstone).order_by(DeletionTombstone.created_at)))


def test_deleting_a_photo_leaves_a_tombstone_with_no_content(client, owner, storage, db):
    ev = new_event(client)
    asset = upload(client, ev["id"], jpeg_bytes(1)).json()
    keys = db.execute(text("SELECT key FROM storage_object")).scalars().all()
    assert keys and all(storage.exists(k) for k in keys)

    assert client.delete(f"/api/assets/{asset['id']}").status_code == 204

    [t] = _tombstones(db)
    assert t.kind == "asset" and str(t.subject_id) == asset["id"]
    assert str(t.event_id) == ev["id"] and t.asset_count == 1
    assert t.completed_at is not None and t.storage_keys == []  # files gone, key list emptied
    assert t.deleted_by is not None
    assert not any(storage.exists(k) for k in keys)


def test_a_storage_outage_does_not_lose_the_files(client, owner, tmp_path, db):
    flaky = FlakyStorage(tmp_path / "flaky")
    app.dependency_overrides[get_storage] = lambda: flaky
    ev = new_event(client)
    asset = upload(client, ev["id"], jpeg_bytes(2)).json()
    keys = db.execute(text("SELECT key FROM storage_object")).scalars().all()

    flaky.down = True
    # the user's delete still succeeds; the rows are gone at once
    assert client.delete(f"/api/assets/{asset['id']}").status_code == 204
    assert db.execute(text("SELECT count(*) FROM media_asset")).scalar() == 0

    [t] = _tombstones(db)
    assert t.completed_at is None
    assert sorted(t.storage_keys) == sorted(keys)  # remembered, not forgotten
    assert t.attempts == 1 and t.last_error and "storage is down" not in t.last_error  # no detail
    assert t.next_attempt_at > datetime.now(UTC)  # backed off
    assert all(flaky.exists(k) for k in keys)

    # the worker's sweep does nothing until the backoff passes ...
    assert tombstones.sweep(db, flaky) == {"tombstones_completed": 0, "tombstones_retry": 0}

    # ... then retries; with the outage over, the files go and the tombstone closes
    flaky.down = False
    db.execute(text("UPDATE deletion_tombstone SET next_attempt_at = now() - interval '1 second'"))
    db.commit()
    assert tombstones.sweep(db, flaky) == {"tombstones_completed": 1, "tombstones_retry": 0}
    [t] = _tombstones(db)
    assert t.completed_at is not None and t.storage_keys == [] and t.last_error is None
    assert not any(flaky.exists(k) for k in keys)


def test_a_failing_sweep_backs_off_more_each_time(client, owner, tmp_path, db):
    flaky = FlakyStorage(tmp_path / "flaky")
    app.dependency_overrides[get_storage] = lambda: flaky
    ev = new_event(client)
    asset = upload(client, ev["id"], jpeg_bytes(3)).json()
    flaky.down = True
    client.delete(f"/api/assets/{asset['id']}")

    gaps = []
    for _ in range(3):
        db.execute(text("UPDATE deletion_tombstone SET next_attempt_at = now()"))
        db.commit()
        before = datetime.now(UTC)
        assert tombstones.sweep(db, flaky)["tombstones_retry"] == 1
        [t] = _tombstones(db)
        gaps.append(t.next_attempt_at - before)
    assert gaps[0] < gaps[1] < gaps[2]
    assert gaps[2] < timedelta(hours=6, seconds=5)  # capped


def test_one_stubborn_file_does_not_block_the_others(db, tmp_path, owner, client):
    flaky = FlakyStorage(tmp_path / "flaky")
    ev = new_event(client)
    org = db.execute(text("SELECT org_id FROM event")).scalar()
    good = f"{org}/{ev['id']}/{'a' * 8}-0000-0000-0000-{'0' * 12}/original.jpg"
    stuck = f"{org}/{ev['id']}/{'b' * 8}-0000-0000-0000-{'0' * 12}/original.jpg"
    flaky.put_bytes(good, b"x")
    flaky.put_bytes(stuck, b"y")

    real_delete = LocalDiskStorage.delete

    def picky(key: str) -> None:
        if key == stuck:
            raise OSError("locked")
        real_delete(flaky, key)

    flaky.delete = picky  # type: ignore[method-assign]
    t = tombstones.record(
        db,
        org_id=org,
        event_id=ev["id"],
        kind="event",
        subject_id=ev["id"],
        keys=[good, stuck],
    )
    assert tombstones.run(db, flaky, t) is False
    assert not flaky.exists(good) and flaky.exists(stuck)
    assert t.storage_keys == [stuck]  # only the failed one is kept


def test_a_tombstone_for_nothing_stored_is_closed_at_once(db, owner, client):
    ev = new_event(client)
    org = db.execute(text("SELECT org_id FROM event")).scalar()
    t = tombstones.record(
        db, org_id=org, event_id=ev["id"], kind="export", subject_id=ev["id"], keys=[]
    )
    assert t.completed_at is not None


def test_running_a_closed_tombstone_does_nothing(db, tmp_path, owner, client):
    flaky = FlakyStorage(tmp_path / "flaky")
    ev = new_event(client)
    org = db.execute(text("SELECT org_id FROM event")).scalar()
    t = tombstones.record(
        db, org_id=org, event_id=ev["id"], kind="export", subject_id=ev["id"], keys=[]
    )
    assert tombstones.run(db, flaky, t) is True
    assert flaky.delete_calls == 0


def test_sweep_never_picks_up_a_tombstone_that_is_not_yet_due(client, owner, tmp_path, db):
    flaky = FlakyStorage(tmp_path / "flaky")
    app.dependency_overrides[get_storage] = lambda: flaky
    ev = new_event(client)
    asset = upload(client, ev["id"], jpeg_bytes(4)).json()
    flaky.down = True
    client.delete(f"/api/assets/{asset['id']}")
    flaky.down = False
    calls = flaky.delete_calls
    tombstones.sweep(db, flaky)
    assert flaky.delete_calls == calls  # backoff respected
