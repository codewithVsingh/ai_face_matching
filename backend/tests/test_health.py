from fastapi.testclient import TestClient

from app.main import app


def test_healthz_reports_db_and_pgvector():
    r = TestClient(app).get("/healthz")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert body["pgvector"] is True
