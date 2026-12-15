"""Scenarios the Phase 06 prompt names (U01-U22) that the other files in this folder only touch
indirectly. Added after mapping every official scenario to a test and finding these holes:

* file names: duplicates of the same name with different content, and Unicode names (U02, U08);
* WebP through the direct path (U01 lists JPEG/PNG/WebP);
* a *guest* session against the upload routes (U10);
* the photo, its original and its processing job becoming visible together, so a crash between
  "committed" and "dispatched" cannot strand a photo (U15);
* a capture time without a time zone (U13).

Everything runs against the real local S3-compatible store, like the rest of this folder."""

from __future__ import annotations

import io
from datetime import datetime

import pytest
from PIL import Image
from sqlalchemy import text

from app import jobs
from tests.conftest import jpeg_bytes
from tests.guest_support import create_grant, enter
from tests.uploads.helpers import new_event, start, upload_single


@pytest.fixture
def ev(client, owner):
    return new_event(client)


def test_same_name_different_content_makes_two_photos_and_unicode_names_survive(client, ev, db):
    names = ["IMG_0001.jpg", "IMG_0001.jpg", "Café – 結婚式 📷.jpg"]
    ids = [
        upload_single(client, ev["id"], jpeg_bytes(300 + i), name=n)["asset"]["id"]
        for i, n in enumerate(names)
    ]
    assert len(set(ids)) == 3  # different bytes are different photos, whatever they are called
    items = client.get(f"/api/events/{ev['id']}/assets").json()["items"]
    assert sorted(i["original_filename"] for i in items) == sorted(names)  # preserved exactly
    keys = db.execute(text("SELECT key FROM storage_object")).scalars().all()
    assert keys and not any(
        frag in k for k in keys for frag in ("IMG_0001", "Café", "結婚式", "📷")
    )  # a name is display data, never part of where the bytes live


def test_webp_goes_through_the_direct_path_and_is_processed(client, ev, process):
    buf = io.BytesIO()
    Image.new("RGB", (64, 48), (30, 60, 90)).save(buf, "WEBP")
    data = buf.getvalue()
    asset = upload_single(client, ev["id"], data, name="a.webp", ctype="image/webp")["asset"]
    assert process() >= 1
    row = client.get(f"/api/assets/{asset['id']}").json()
    assert row["status"] == "ready" and row["image_format"] == "WEBP"
    assert client.get(f"/api/assets/{asset['id']}/original").content == data


def test_a_guest_session_cannot_start_inspect_or_finish_an_upload(client, ev, make_client):
    data = jpeg_bytes(310)
    sess = start(client, ev["id"], data).json()  # the photographer's own, genuine session
    guest = make_client()
    assert enter(guest, create_grant(client, ev["id"])).status_code == 200
    calls = [
        (
            "post",
            f"/api/events/{ev['id']}/uploads",
            {
                "json": {"filename": "x.jpg", "size": len(data), "content_type": "image/jpeg"},
                "headers": {"Idempotency-Key": "guest-attempt-1"},
            },
        ),
        ("get", f"/api/events/{ev['id']}/uploads", {}),
        ("get", f"/api/uploads/{sess['id']}", {}),
        ("post", f"/api/uploads/{sess['id']}/urls", {"json": {"parts": [1]}}),
        ("post", f"/api/uploads/{sess['id']}/complete", {}),
        ("post", f"/api/uploads/{sess['id']}/cancel", {}),
    ]
    for method, path, kw in calls:
        r = getattr(guest, method)(path, **kw)
        assert r.status_code == 401, (method, path, r.status_code)  # not a member, not signed in
    # and the real session was not disturbed by any of that
    still = client.get(f"/api/uploads/{sess['id']}")
    assert still.status_code == 200 and still.json()["state"] in ("created", "uploading")


def test_the_photo_its_original_and_its_job_become_visible_together(
    client, ev, db, process, monkeypatch
):
    from tests.uploads.helpers import put

    data = jpeg_bytes(311)
    sess = start(client, ev["id"], data).json()
    assert put(sess["uploads"][0], data).status_code == 200

    # (a) the job cannot be created -> nothing at all becomes visible (one transaction)
    def boom(*a, **k):
        raise RuntimeError("simulated crash while scheduling the processing job")

    real = jobs.enqueue
    monkeypatch.setattr(jobs, "enqueue", boom)
    with pytest.raises(RuntimeError):
        client.post(f"/api/uploads/{sess['id']}/complete")
    monkeypatch.setattr(jobs, "enqueue", real)
    for table in ("media_asset", "storage_object", "processing_job"):
        assert db.execute(text(f"SELECT count(*) FROM {table}")).scalar() == 0, table

    # (b) after a successful commit the job already exists: there is no later "dispatch" step
    # that a crash could skip. Nothing has run it yet, and it still completes when a worker starts.
    db.execute(
        text("UPDATE upload_session SET updated_at = now() - interval '10 minutes' WHERE id = :i"),
        {"i": sess["id"]},
    )
    db.commit()
    done = client.post(f"/api/uploads/{sess['id']}/complete")
    assert done.status_code == 200 and done.json()["state"] == "verified"
    job = db.execute(text("SELECT state, kind FROM processing_job")).one()
    assert job.state == "queued"
    assert process() >= 1
    asset_id = done.json()["asset"]["id"]
    assert client.get(f"/api/assets/{asset_id}").json()["status"] == "ready"


def test_a_capture_time_without_a_time_zone_is_kept_as_the_camera_wrote_it(client, ev):
    exif = Image.Exif()
    exif[0x8769] = {0x9003: "2024:06:01 14:30:05"}  # DateTimeOriginal, no OffsetTime tag
    asset = upload_single(client, ev["id"], jpeg_bytes(312, exif=exif))["asset"]
    got = client.get(f"/api/assets/{asset['id']}").json()
    assert got["captured_at"] is not None
    stamp = datetime.fromisoformat(got["captured_at"])
    assert stamp.replace(tzinfo=None) == datetime(2024, 6, 1, 14, 30, 5)  # no shift applied
    assert stamp.tzinfo is None  # an unknown offset is never invented
