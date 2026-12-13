"""The whole guest journey with the REAL YuNet + SFace models and real sample photos:
photographer uploads -> worker indexes -> guest opens a link -> consents -> sends a selfie ->
gets exactly their own photos. Skips if models, sample photos or PostgreSQL are unavailable."""

import pytest

from app.faces import service
from app.main import app
from app.worker import Pipeline, run_one
from tests.conftest import new_event, upload
from tests.faces.conftest import PERSON_A, PERSON_C
from tests.guest_support import create_grant, enter


@pytest.fixture
def real_engine_api(make_client, engine):
    app.dependency_overrides[service.engine_provider] = lambda: lambda: engine
    return engine


def _selfie(guest, data: bytes):
    return guest.post(
        "/api/guest/search?consent=true&notice_version=2026-12-v1",
        content=data,
        headers={"Content-Type": "image/jpeg"},
    )


def test_a_guest_finds_their_own_photos_with_the_real_models(
    client, owner, make_client, session_factory, storage, real_engine_api, samples
):
    engine = real_engine_api
    ev = new_event(client)
    client.patch(f"/api/events/{ev['id']}", json={"face_search_enabled": True})
    in_event = ["001_A.jpg", "003_A.jpg", PERSON_C, "007_B.jpg", "017_0.jpg"]  # A, A, C, B, nobody
    for name in in_event:
        assert upload(client, ev["id"], (samples / name).read_bytes(), name).status_code == 201
    pipeline = Pipeline(storage, engine_factory=lambda: engine)
    while run_one(session_factory, pipeline, "real-guest-test"):
        pass
    by_name = {
        a["original_filename"]: a["id"]
        for a in client.get(f"/api/events/{ev['id']}/assets").json()["items"]
    }

    guest = make_client()
    assert enter(guest, create_grant(client, ev["id"])).status_code == 200

    # a selfie of person A that is NOT one of the uploaded photos (004_A is held back)
    held_back = PERSON_A[2]
    assert held_back not in in_event
    r = _selfie(guest, (samples / held_back).read_bytes())
    assert r.status_code == 200, r.text
    found = {m["id"] for m in r.json()["matches"]}
    assert found == {by_name["001_A.jpg"], by_name["003_A.jpg"]}  # A's two photos, nobody else's

    # a group photo is not a selfie; neither is a picture without a face
    group = _selfie(guest, (samples / "012_4.jpg").read_bytes())
    assert group.status_code == 422 and group.json()["detail"]["reason"] == "multiple_faces"
    empty = _selfie(guest, (samples / "017_0.jpg").read_bytes())
    assert empty.status_code == 422 and empty.json()["detail"]["reason"] == "no_face"

    # withdrawal removes the stored list
    assert guest.post("/api/guest/consent/withdraw").status_code == 204
    assert guest.get("/api/guest/matches").json()["count"] == 0
