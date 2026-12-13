"""Upload -> worker -> face_embedding -> pgvector query, with the REAL models and sample photos.
Skips (with a hint) if models, sample photos or PostgreSQL are unavailable."""

import pytest
from sqlalchemy import text

from app.faces.embedder import SFACE_ZOO_COSINE_THRESHOLD as THRESH
from app.worker import Pipeline, run_one
from tests.conftest import new_event, upload

NEAREST = text(
    """
    SELECT a.original_filename AS name, (e.embedding <=> CAST(:q AS vector)) AS dist
      FROM face_embedding e JOIN media_asset a ON a.id = e.asset_id
     WHERE e.event_id = :event AND e.embedder_key = :embedder
     ORDER BY dist LIMIT 10
    """
)


def vec(v) -> str:
    return "[" + ",".join(f"{x:.8f}" for x in v) + "]"


def test_real_photos_flow_through_the_whole_pipeline_into_pgvector(
    client, owner, session_factory, storage, engine, samples, db
):
    ev = new_event(client)
    client.patch(f"/api/events/{ev['id']}", json={"face_search_enabled": True})
    names = [
        "001_A.jpg",
        "003_A.jpg",
        "004_A.jpg",
        "009_C.jpg",
        "017_0.jpg",
    ]  # 3x person A, person C, no face
    for n in names:
        assert upload(client, ev["id"], (samples / n).read_bytes(), n).status_code == 201

    pipeline = Pipeline(storage, engine_factory=lambda: engine)
    while run_one(session_factory, pipeline, "real-test"):
        pass

    status = {
        r.original_filename: (r.status, r.faces_detected, r.faces_indexed)
        for r in db.execute(
            text("SELECT original_filename, status, faces_detected, faces_indexed FROM media_asset")
        )
    }
    assert all(s[0] == "ready" for s in status.values()), status
    assert status["017_0.jpg"][1:] == (0, 0)  # a photo without faces is fine, just not searchable
    assert status["001_A.jpg"][2] == 1 and status["009_C.jpg"][2] == 1

    row = db.execute(
        text(
            "SELECT detector_key, embedder_key, vector_dims(embedding) FROM face_embedding LIMIT 1"
        )
    ).one()
    assert tuple(row) == ("yunet-2026may", "sface-2021dec", 128)

    # Query as if with a selfie of person A (reuse photo 004's stored vector) - event-scoped cosine search
    q = db.execute(
        text(
            "SELECT embedding::text FROM face_embedding e JOIN media_asset a ON a.id=e.asset_id WHERE a.original_filename='004_A.jpg'"
        )
    ).scalar()
    rows = db.execute(NEAREST, {"q": q, "event": ev["id"], "embedder": "sface-2021dec"}).all()
    cos = {r.name: 1 - r.dist for r in rows}
    assert cos["004_A.jpg"] == pytest.approx(1.0, abs=1e-4)
    assert cos["001_A.jpg"] > THRESH and cos["003_A.jpg"] > THRESH  # same person: above threshold
    assert cos["009_C.jpg"] < THRESH  # different person: below it
    assert [r.name for r in rows][:3].count(
        "009_C.jpg"
    ) == 0  # and ranked after all of person A's photos
