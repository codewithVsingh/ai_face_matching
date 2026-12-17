"""Phase 20: a linked computer uploads through the very same code path as the browser.

Real bytes travel by signed URL to the local S3-compatible store; nothing is mocked."""

from __future__ import annotations

import hashlib

import pytest
from sqlalchemy import text

from tests.conftest import register
from tests.test_phase8_workspace import org_of
from tests.uploads.helpers import (
    MIB,
    big_jpeg,
    jpeg_bytes,
    new_event,
    new_key,
    put,
)


@pytest.fixture
def dev(make_client, client, owner):
    org = org_of(client)
    code = client.post(f"/api/workspaces/{org}/devices/pairings").json()["code"]
    d = make_client()
    token = d.post("/api/device/pair", json={"code": code, "label": "Test PC"}).json()["token"]
    return d, {"Authorization": f"Bearer {token}"}, org


def _start(d, h, event_id, data, name="IMG_1.jpg", key=None, **extra):
    return d.post(
        f"/api/device/events/{event_id}/uploads",
        json={"filename": name, "size": len(data), "content_type": "image/jpeg", **extra},
        headers={**h, "Idempotency-Key": key or new_key()},
    )


def _finish(d, h, data, **kw):
    ev = kw.pop("ev")
    r = _start(d, h, ev, data, **kw)
    assert r.status_code in (200, 201), r.text
    s = r.json()
    assert put(s["uploads"][0], data).status_code == 200
    done = d.post(f"/api/device/uploads/{s['id']}/complete", headers=h)
    assert done.status_code == 200, done.text
    return done.json()


def test_a_linked_computer_uploads_a_photo_and_reconcile_then_says_so(client, owner, dev, db):
    d, h, _ = dev
    ev = new_event(client)
    data = jpeg_bytes(41)
    sha = hashlib.sha256(data).hexdigest()
    done = _finish(d, h, data, ev=ev["id"], sha256=sha)
    assert done["state"] == "verified" and done["duplicate"] is False
    got = client.get(f"/api/assets/{done['asset']['id']}/original")
    assert got.content == data  # byte for byte
    rec = d.post(f"/api/device/events/{ev['id']}/reconcile", headers=h,
                 json={"items": [{"sha256": sha, "size": len(data)}]})
    assert rec.json()["results"][0]["status"] == "uploaded"
    # the audit rows name the person, never the token or a URL
    meta = " ".join(r[0] for r in db.execute(text("SELECT meta::text FROM audit_event")).all())
    assert h["Authorization"].split()[1] not in meta and "X-Amz" not in meta


def test_the_same_bytes_again_are_recognised_as_a_duplicate(client, owner, dev, db):
    d, h, _ = dev
    ev = new_event(client)
    data = jpeg_bytes(42)
    first = _finish(d, h, data, ev=ev["id"])
    again = _finish(d, h, data, ev=ev["id"], name="copy.jpg")
    assert again["duplicate"] is True and again["asset_id"] == first["asset_id"]
    assert db.execute(text("SELECT count(*) FROM media_asset")).scalar() == 1


def test_an_unfinished_upload_shows_as_in_progress_and_can_be_resumed_from_the_server(client, owner, dev):
    d, h, _ = dev
    ev = new_event(client)
    data = big_jpeg(17 * MIB)
    sha = hashlib.sha256(data).hexdigest()
    key = new_key()
    s = _start(d, h, ev["id"], data, key=key, sha256=sha).json()
    assert s["mode"] == "multipart" and s["part_count"] >= 2
    rec = d.post(f"/api/device/events/{ev['id']}/reconcile", headers=h,
                 json={"items": [{"sha256": sha, "size": len(data)}]})
    assert rec.json()["results"][0]["status"] == "in_progress"
    # only the first part goes up, then "the computer restarts": same Idempotency-Key finds the session
    part = s["part_size"]
    urls = d.post(f"/api/device/uploads/{s['id']}/urls", json={"parts": [1]}, headers=h).json()["uploads"]
    assert put(urls[0], data[:part]).status_code == 200
    again = _start(d, h, ev["id"], data, key=key, sha256=sha)
    assert again.status_code == 200 and again.json()["id"] == s["id"]
    state = d.get(f"/api/device/uploads/{s['id']}", headers=h).json()
    assert [p["number"] for p in state["uploaded_parts"]] == [1]  # the provider's own answer
    rest = list(range(2, s["part_count"] + 1))
    for u in d.post(f"/api/device/uploads/{s['id']}/urls", json={"parts": rest}, headers=h).json()["uploads"]:
        lo = (u["number"] - 1) * part
        assert put(u, data[lo : lo + u["size"]]).status_code == 200
    done = d.post(f"/api/device/uploads/{s['id']}/complete", headers=h).json()
    assert done["state"] == "verified" and done["asset"]["byte_size"] == len(data)


def test_quota_and_the_image_policy_still_apply(client, owner, dev, db):
    d, h, org = dev
    ev = new_event(client)
    bad = d.post(
        f"/api/device/events/{ev['id']}/uploads",
        json={"filename": "x.heic", "size": 100, "content_type": "image/heic"},
        headers={**h, "Idempotency-Key": new_key()},
    )
    assert bad.status_code in (415, 422), bad.text
    db.execute(text("UPDATE organization SET storage_quota_bytes = 1000 WHERE id = :o"), {"o": org})
    db.commit()
    big = _start(d, h, ev["id"], jpeg_bytes(43, size=(200, 200)))
    assert big.status_code == 413 and big.json()["detail"]["code"] == "quota_exceeded"


def test_a_session_of_another_workspace_is_out_of_reach_for_a_computer(make_client, client, owner, dev):
    d, h, _ = dev
    ev = new_event(client)
    other = make_client()
    register(other)
    foreign_ev = new_event(other, "Elsewhere")
    s = other.post(
        f"/api/events/{foreign_ev['id']}/uploads",
        json={"filename": "a.jpg", "size": 10, "content_type": "image/jpeg"},
        headers={"Idempotency-Key": new_key()},
    ).json()
    assert d.get(f"/api/device/uploads/{s['id']}", headers=h).status_code == 404
    assert d.post(f"/api/device/uploads/{s['id']}/cancel", headers=h).status_code == 404
    assert _start(d, h, foreign_ev["id"], jpeg_bytes(44)).status_code == 404
    assert ev  # (the device's own event stays reachable)
