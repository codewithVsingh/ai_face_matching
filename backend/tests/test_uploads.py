import io

import pytest
from PIL import Image
from sqlalchemy import text

from app.config import get_settings
from app.storage.base import AlreadyExists, StorageError
from tests.conftest import jpeg_bytes, new_event, register, upload


def png_bytes() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (10, 10), (1, 2, 3)).save(buf, "PNG")
    return buf.getvalue()


def test_upload_stores_original_and_queues_processing(client, owner, storage, db):
    ev = new_event(client)
    data = jpeg_bytes(1)
    r = upload(client, ev["id"], data, "IMG_0001.JPG")
    assert r.status_code == 201, r.text
    a = r.json()
    assert (a["status"], a["byte_size"], a["original_filename"], a["duplicate"]) == (
        "uploaded",
        len(data),
        "IMG_0001.JPG",
        False,
    )
    key = db.execute(text("SELECT key FROM storage_object WHERE kind='original'")).scalar()
    assert storage.read_bytes(key) == data  # byte-for-byte
    job = db.execute(text("SELECT kind, state FROM processing_job")).one()
    assert tuple(job) == ("process_asset", "queued")


def test_storage_key_is_built_from_uuids_never_from_the_filename(client, owner, db):
    ev = new_event(client)
    r = upload(client, ev["id"], jpeg_bytes(2), "../../etc/passwd.jpg")
    assert r.json()["original_filename"] == "passwd.jpg"  # path parts stripped
    key = db.execute(text("SELECT key FROM storage_object")).scalar()
    assert "passwd" not in key and ".." not in key


def test_control_characters_in_filenames_are_neutralised(client, owner):
    ev = new_event(client)
    r = upload(client, ev["id"], jpeg_bytes(3), "bad\r\nname\x00.jpg")
    assert "\n" not in r.json()["original_filename"] and "\x00" not in r.json()["original_filename"]


def test_identical_bytes_in_the_same_event_are_deduplicated(client, owner, db):
    ev = new_event(client)
    first = upload(client, ev["id"], jpeg_bytes(4))
    again = upload(client, ev["id"], jpeg_bytes(4), "renamed.jpg")
    assert first.status_code == 201 and again.status_code == 200
    assert again.json()["id"] == first.json()["id"] and again.json()["duplicate"] is True
    assert db.execute(text("SELECT count(*) FROM media_asset")).scalar() == 1
    assert db.execute(text("SELECT count(*) FROM processing_job")).scalar() == 1


def test_same_bytes_in_different_events_are_separate_assets(client, owner, db):
    a, b = new_event(client, "A"), new_event(client, "B")
    ra, rb = upload(client, a["id"], jpeg_bytes(5)), upload(client, b["id"], jpeg_bytes(5))
    assert ra.status_code == rb.status_code == 201 and ra.json()["id"] != rb.json()["id"]


@pytest.mark.parametrize(
    "data,name",
    [
        (b"hello, I am a text file", "notes.jpg"),  # right extension, wrong content
        (b"<?php system($_GET['c']); ?>", "shell.jpg"),
        (b"\x89PNG\r\n", "short.png"),  # truncated signature (6 of 8 bytes)
    ],
)
def test_content_that_is_not_an_image_is_refused_whatever_the_extension(client, owner, data, name):
    assert upload(client, new_event(client)["id"], data, name).status_code == 415


def test_valid_signature_with_garbage_body_is_accepted_for_the_worker_to_quarantine(client, owner):
    """The API only sniffs magic bytes (cheap); full decoding happens in the isolated worker."""
    garbage = b"\x89PNG\r\n\x1a\n" + b"this is not really png data" * 10
    r = upload(client, new_event(client)["id"], garbage, "fake.png")
    assert r.status_code == 201 and r.json()["status"] == "uploaded"


def test_html_and_svg_are_not_accepted(client, owner):
    ev = new_event(client)
    assert (
        upload(
            client,
            ev["id"],
            b"<svg xmlns='http://www.w3.org/2000/svg'><script>1</script></svg>",
            "x.svg",
        ).status_code
        == 415
    )


def test_empty_file_is_rejected(client, owner):
    assert upload(client, new_event(client)["id"], b"", "empty.jpg").status_code in (400, 415)


def test_size_cap_is_enforced_while_streaming(client, owner, monkeypatch, db, storage):
    monkeypatch.setattr(get_settings(), "max_upload_bytes", 1000)
    ev = new_event(client)
    big = jpeg_bytes(6, size=(200, 200))
    assert len(big) > 1000
    assert upload(client, ev["id"], big).status_code == 413
    assert db.execute(text("SELECT count(*) FROM media_asset")).scalar() == 0
    assert not list((storage.root).rglob("original.*"))  # nothing left behind


def test_png_and_webp_are_accepted(client, owner):
    ev = new_event(client)
    assert upload(client, ev["id"], png_bytes(), "x.png").status_code == 201
    buf = io.BytesIO()
    Image.new("RGB", (8, 8), (9, 9, 9)).save(buf, "WEBP")
    assert upload(client, ev["id"], buf.getvalue(), "x.webp").status_code == 201


def test_album_and_folder_placement(client, owner):
    ev = new_event(client)
    al = client.post(f"/api/events/{ev['id']}/albums", json={"title": "Ceremony"}).json()
    fo = client.post(f"/api/albums/{al['id']}/folders", json={"name": "Rings"}).json()
    r = upload(client, ev["id"], jpeg_bytes(7), album_id=al["id"], folder_id=fo["id"])
    assert (r.json()["album_id"], r.json()["folder_id"]) == (al["id"], fo["id"])
    assert (
        upload(client, ev["id"], jpeg_bytes(8), folder_id=fo["id"]).status_code == 422
    )  # folder needs album


def test_cannot_file_into_another_events_album(client, owner):
    e1, e2 = new_event(client, "one"), new_event(client, "two")
    al2 = client.post(f"/api/events/{e2['id']}/albums", json={"title": "elsewhere"}).json()
    assert upload(client, e1["id"], jpeg_bytes(9), album_id=al2["id"]).status_code == 404


def test_archived_event_rejects_uploads(client, owner):
    ev = new_event(client)
    client.patch(f"/api/events/{ev['id']}", json={"state": "archived"})
    assert upload(client, ev["id"], jpeg_bytes(10)).status_code == 409


def test_list_filter_and_paginate(client, owner):
    ev = new_event(client)
    al = client.post(f"/api/events/{ev['id']}/albums", json={"title": "A"}).json()
    for i in range(5):
        upload(client, ev["id"], jpeg_bytes(100 + i), album_id=al["id"] if i < 3 else None)
    page = client.get(f"/api/events/{ev['id']}/assets", params={"limit": 2, "offset": 0}).json()
    assert page["total"] == 5 and len(page["items"]) == 2
    assert (
        client.get(f"/api/events/{ev['id']}/assets", params={"limit": 2, "offset": 4})
        .json()["items"]
        .__len__()
        == 1
    )
    assert (
        client.get(f"/api/events/{ev['id']}/assets", params={"album_id": al["id"]}).json()["total"]
        == 3
    )
    assert client.get(f"/api/events/{ev['id']}/assets", params={"limit": 500}).status_code == 422
    assert (
        client.get(f"/api/events/{ev['id']}/assets", params={"status": "ready"}).json()["total"]
        == 0
    )


# ---- isolation --------------------------------------------------------------------------------
def test_other_organizations_cannot_upload_read_or_delete(client, make_client, owner):
    ev = new_event(client)
    asset = upload(client, ev["id"], jpeg_bytes(11)).json()
    outsider = make_client()
    register(outsider)
    assert upload(outsider, ev["id"], jpeg_bytes(12)).status_code == 404
    assert outsider.get(f"/api/events/{ev['id']}/assets").status_code == 404
    assert outsider.get(f"/api/assets/{asset['id']}").status_code == 404
    for kind in ("thumb", "preview", "original"):
        assert outsider.get(f"/api/assets/{asset['id']}/{kind}").status_code == 404
    assert outsider.delete(f"/api/assets/{asset['id']}").status_code == 404
    assert client.get(f"/api/assets/{asset['id']}").status_code == 200  # still intact for the owner


def test_anonymous_cannot_fetch_files(client, make_client, owner):
    ev = new_event(client)
    asset = upload(client, ev["id"], jpeg_bytes(13)).json()
    assert make_client().get(f"/api/assets/{asset['id']}/original").status_code == 401


def test_original_download_returns_exact_bytes_as_attachment(client, owner):
    ev = new_event(client)
    data = jpeg_bytes(14)
    asset = upload(client, ev["id"], data, "wedding kiss.jpg").json()
    r = client.get(f"/api/assets/{asset['id']}/original")
    assert r.status_code == 200 and r.content == data
    assert r.headers["content-type"] == "image/jpeg"
    assert r.headers["content-disposition"].startswith("attachment")
    assert r.headers["x-content-type-options"] == "nosniff"
    assert "no-store" in r.headers["cache-control"]


def test_thumb_is_404_until_processed(client, owner):
    ev = new_event(client)
    asset = upload(client, ev["id"], jpeg_bytes(15)).json()
    assert client.get(f"/api/assets/{asset['id']}/thumb").status_code == 404


def test_delete_removes_rows_files_and_jobs(client, owner, storage, db):
    ev = new_event(client)
    asset = upload(client, ev["id"], jpeg_bytes(16)).json()
    key = db.execute(text("SELECT key FROM storage_object")).scalar()
    assert storage.exists(key)
    assert client.delete(f"/api/assets/{asset['id']}").status_code == 204
    assert not storage.exists(key)
    for table in ("media_asset", "storage_object", "processing_job"):
        assert db.execute(text(f"SELECT count(*) FROM {table}")).scalar() == 0, table


def test_deleting_an_album_keeps_its_photos(client, owner):
    ev = new_event(client)
    al = client.post(f"/api/events/{ev['id']}/albums", json={"title": "A"}).json()
    fo = client.post(f"/api/albums/{al['id']}/folders", json={"name": "F"}).json()
    asset = upload(client, ev["id"], jpeg_bytes(17), album_id=al["id"], folder_id=fo["id"]).json()
    assert client.delete(f"/api/albums/{al['id']}").status_code == 204
    kept = client.get(f"/api/assets/{asset['id']}").json()
    assert kept["album_id"] is None and kept["folder_id"] is None


def test_deleting_a_folder_keeps_its_photos_in_the_album(client, owner):
    ev = new_event(client)
    al = client.post(f"/api/events/{ev['id']}/albums", json={"title": "A"}).json()
    fo = client.post(f"/api/albums/{al['id']}/folders", json={"name": "F"}).json()
    asset = upload(client, ev["id"], jpeg_bytes(18), album_id=al["id"], folder_id=fo["id"]).json()
    assert client.delete(f"/api/folders/{fo['id']}").status_code == 204
    kept = client.get(f"/api/assets/{asset['id']}").json()
    assert kept["album_id"] == al["id"] and kept["folder_id"] is None


# ---- storage adapter --------------------------------------------------------------------------
@pytest.mark.parametrize(
    "key",
    ["../etc/passwd", "/abs/path", "a/b/c/original.jpg", "x" * 36 + "/y/z/original.jpg", ""],
)
def test_storage_refuses_keys_that_are_not_uuid_paths(storage, key):
    with pytest.raises(StorageError):
        storage.read_bytes(key)
    with pytest.raises(StorageError):
        storage.put_bytes(key, b"x")


def test_originals_are_immutable_but_derivatives_can_be_regenerated(storage):
    k = "11111111-1111-1111-1111-111111111111/22222222-2222-2222-2222-222222222222/33333333-3333-3333-3333-333333333333/original.jpg"
    storage.put_bytes(k, b"one")
    with pytest.raises(AlreadyExists):
        storage.put_bytes(k, b"two")
    assert storage.read_bytes(k) == b"one"
    storage.put_bytes(k, b"three", overwrite=True)  # explicit opt-in used only for derivatives
    assert storage.read_bytes(k) == b"three"


# ---- moving photos between albums / folders (website "move to" action) --------------------------
def test_photos_can_be_moved_between_albums_and_folders_and_unfiled(client, owner):
    ev = new_event(client)
    a1 = client.post(f"/api/events/{ev['id']}/albums", json={"title": "Ceremony"}).json()["id"]
    a2 = client.post(f"/api/events/{ev['id']}/albums", json={"title": "Party"}).json()["id"]
    f1 = client.post(f"/api/albums/{a1}/folders", json={"name": "Rings"}).json()["id"]
    asset = upload(client, ev["id"], jpeg_bytes(501)).json()["id"]

    r = client.patch(f"/api/assets/{asset}", json={"album_id": a1, "folder_id": f1})
    assert (r.status_code, r.json()["album_id"], r.json()["folder_id"]) == (200, a1, f1)
    # moving to another album without naming a folder drops the old folder
    r = client.patch(f"/api/assets/{asset}", json={"album_id": a2})
    assert (r.json()["album_id"], r.json()["folder_id"]) == (a2, None)
    # null unfiles
    r = client.patch(f"/api/assets/{asset}", json={"album_id": None})
    assert (r.json()["album_id"], r.json()["folder_id"]) == (None, None)


def test_moving_a_photo_rejects_foreign_albums_and_mismatched_folders(client, owner, make_client):
    ev, other_ev = new_event(client, "A"), new_event(client, "B")
    mine = client.post(f"/api/events/{ev['id']}/albums", json={"title": "Mine"}).json()["id"]
    foreign = client.post(f"/api/events/{other_ev['id']}/albums", json={"title": "X"}).json()["id"]
    folder_in_foreign = client.post(f"/api/albums/{foreign}/folders", json={"name": "F"}).json()[
        "id"
    ]
    asset = upload(client, ev["id"], jpeg_bytes(502)).json()["id"]
    url = f"/api/assets/{asset}"

    assert client.patch(url, json={"album_id": foreign}).status_code == 404  # another event's album
    assert (
        client.patch(url, json={"album_id": mine, "folder_id": folder_in_foreign}).status_code
        == 404
    )
    assert client.patch(url, json={"folder_id": folder_in_foreign}).status_code == 422  # no album
    assert client.patch(url, json={}).status_code == 422  # nothing to change
    assert client.patch(url, json={"hidden": None}).status_code == 422
    assert client.get(url).json()["album_id"] is None  # nothing stuck

    stranger = make_client()
    register(stranger)
    assert stranger.patch(url, json={"album_id": mine}).status_code == 404
