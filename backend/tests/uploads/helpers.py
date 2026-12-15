"""What a browser does, in test form: ask for a session, PUT bytes to the signed URL(s), complete."""

from __future__ import annotations

import io
import random
import secrets

import httpx
from PIL import Image

from tests.conftest import jpeg_bytes, new_event  # noqa: F401  (re-exported for the tests)

MIB = 1 << 20


def new_key() -> str:
    return "test-" + secrets.token_hex(8)


def start(
    client, event_id, data: bytes, name="IMG_0001.jpg", ctype="image/jpeg", key=None, **extra
):
    """POST /uploads. `extra` goes into the JSON body (album_id, relative_path, sha256 ...)."""
    return client.post(
        f"/api/events/{event_id}/uploads",
        json={"filename": name, "size": len(data), "content_type": ctype, **extra},
        headers={"Idempotency-Key": key or new_key()},
    )


def put(url_info: dict, data: bytes) -> httpx.Response:
    """PUT to a signed URL exactly as told (method, headers). No cookies: storage is a different
    origin and never sees the user's login."""
    return httpx.put(url_info["url"], content=data, headers=url_info["headers"], timeout=30)


def upload_single(client, event_id, data: bytes, **kw) -> dict:
    """The whole happy path for a small file; returns the completed session JSON."""
    r = start(client, event_id, data, **kw)
    assert r.status_code in (200, 201), r.text
    sess = r.json()
    assert sess["mode"] == "single", sess
    assert put(sess["uploads"][0], data).status_code == 200
    done = client.post(f"/api/uploads/{sess['id']}/complete")
    assert done.status_code == 200, done.text
    return done.json()


def upload_parts(client, sess: dict, data: bytes, numbers: list[int] | None = None) -> None:
    """PUT the given part numbers (default: all) of a multipart session."""
    part = sess["part_size"]
    wanted = numbers or list(range(1, sess["part_count"] + 1))
    for chunk in (
        wanted[i : i + sess["max_part_urls"]] for i in range(0, len(wanted), sess["max_part_urls"])
    ):
        r = client.post(f"/api/uploads/{sess['id']}/urls", json={"parts": chunk})
        assert r.status_code == 200, r.text
        for u in r.json()["uploads"]:
            lo = (u["number"] - 1) * part
            resp = put(u, data[lo : lo + u["size"]])
            assert resp.status_code == 200, resp.text


def big_jpeg(min_bytes: int = 6 * MIB, seed: int = 7) -> bytes:
    """A valid photo larger than `min_bytes` (random noise barely compresses)."""
    import numpy as np

    side = 1800
    while True:
        arr = np.random.default_rng(seed).integers(0, 256, (side, side, 3), dtype="uint8")
        buf = io.BytesIO()
        Image.fromarray(arr).save(buf, "JPEG", quality=92)
        if buf.tell() >= min_bytes:
            return buf.getvalue()
        side = int(side * 1.25)


def png_bytes(size=(40, 30), color=(10, 120, 200)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, "PNG")
    return buf.getvalue()


def random_bytes(n: int, seed: int = 1) -> bytes:
    return random.Random(seed).randbytes(n)


def stored_keys(store, event: dict) -> list[str]:
    """Every object of THIS test's workspace in the (session-wide) test bucket: canonical and staging."""
    org = event["org_id"]
    found: list[str] = []
    for prefix in (f"v1/{org}/", f"v1/staging/{org}/"):
        token = None
        while True:
            page = store.list_objects(prefix, limit=500, token=token)
            found += [m.key for m in page.keys]
            token = page.next_token
            if token is None:
                break
    return found


def open_multiparts(store, event: dict) -> list:
    return store.list_multipart_uploads(f"v1/staging/{event['org_id']}/")


def run_cleanup(
    session_factory, registry, *, provider="local_s3", apply=False, grace_seconds=0, org_id=None
):
    """The operator's orphan cleanup (dry run unless apply=True)."""
    from datetime import UTC, datetime, timedelta

    from app import storageops

    # file-system and object-store clocks differ from Python's by milliseconds: judge "age" from a
    # moment slightly in the future so that a zero grace period really means "everything".
    now = datetime.now(UTC) + timedelta(seconds=2)
    with session_factory() as s:
        return storageops.cleanup(
            s,
            registry,
            provider=provider,
            grace=timedelta(seconds=grace_seconds),
            apply=apply,
            now=now,
            org_id=org_id,
        )
