"""The local web server: who may talk to it, and the screens' API. Synthetic data only."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from eventlens_desktop import server as srv
from eventlens_desktop import store, tokenstore
from eventlens_desktop.culling import runner
from eventlens_desktop.engine import Engine
from tests.imgs import blurred, jpeg, write

PORT = 51234


@pytest.fixture
def rt(server, monkeypatch):
    monkeypatch.setattr(tokenstore, "_keyring", lambda: None)
    eng = Engine(client_factory=lambda: server.client() if store.get_setting("server") and tokenstore.load() else None, sleep=lambda s: None, scan_every=0, settle=0)
    monkeypatch.setattr(srv, "DeviceClient", lambda url, *a, **k: server.client(None))
    return srv.Runtime(eng, PORT)


@pytest.fixture
def web(rt):
    c = TestClient(srv.build_app(rt), base_url=f"http://127.0.0.1:{PORT}")
    r = c.get(f"/?k={rt.secret}", follow_redirects=False)
    assert r.status_code == 303
    return c


def post(c, path, body=None):
    return c.post(path, json=body, headers={"Origin": f"http://127.0.0.1:{PORT}"})


def test_only_this_page_on_this_computer_may_use_the_api(rt):
    c = TestClient(srv.build_app(rt), base_url=f"http://127.0.0.1:{PORT}")
    assert c.get("/api/state").status_code == 401  # no key
    assert c.get(f"/?k=wrong", follow_redirects=False).status_code == 404
    ok = c.get(f"/?k={rt.secret}", follow_redirects=False)
    assert "httponly" in ok.headers["set-cookie"].lower() and "samesite=strict" in ok.headers["set-cookie"].lower()
    assert c.get("/api/state").status_code == 200
    # another site's address in the Host header (DNS rebinding) is refused outright
    assert c.get("/api/state", headers={"Host": "evil.example.com"}).status_code == 404
    # a state-changing call needs this page's own origin: none / another site is refused
    assert c.post("/api/queue/pause", json={"paused": True}).status_code == 403
    assert c.post("/api/queue/pause", json={"paused": True}, headers={"Origin": "https://evil.example.com"}).status_code == 403
    assert post(c, "/api/queue/pause", {"paused": True}).status_code == 200
    r = c.get("/")
    assert "frame-ancestors 'none'" in r.headers["content-security-policy"] and r.headers["x-frame-options"] == "DENY"
    assert r.headers["cache-control"] == "no-store" and "access-control-allow-origin" not in r.headers


def test_linking_needs_https_unless_local_and_stores_the_key_outside_the_database(web, server, rt):
    assert post(web, "/api/connect", {"server": "http://studio.example.com", "code": "GOOD-CODE12"}).status_code == 422
    assert post(web, "/api/connect", {"server": "ftp://x", "code": "GOOD-CODE12"}).status_code == 422
    bad = post(web, "/api/connect", {"server": "https://studio.example.com", "code": "WRONG"})
    assert bad.status_code == 400 and "not valid" in bad.json()["detail"]
    ok = post(web, "/api/connect", {"server": "http://127.0.0.1:8000", "code": "GOOD-CODE12", "label": "Laptop"})
    assert ok.status_code == 200
    s = web.get("/api/state").json()
    assert s["linked"] and s["workspace"] == "Studio" and s["user"] == "Asha"
    assert "tok-test" not in str(store.rows("SELECT * FROM setting")) and "tok-test" not in str(s)
    assert tokenstore.load() == "tok-test"
    assert post(web, "/api/disconnect").status_code == 200 and not web.get("/api/state").json()["linked"]


def linked(web):
    post(web, "/api/connect", {"server": "http://127.0.0.1:8000", "code": "GOOD-CODE12"})


def test_folders_queue_pause_and_cancel_through_the_screens_api(web, server, photos):
    linked(web)
    write(photos / "a.jpg", jpeg(1, size=(300, 200)))
    assert post(web, "/api/folders", {"path": str(photos / "nope"), "event_id": "ev-1"}).status_code == 422
    fid = post(web, "/api/folders", {"path": str(photos), "event_id": "ev-1", "event_name": "Wedding"}).json()["id"]
    assert post(web, "/api/folders", {"path": str(photos), "event_id": "ev-1"}).status_code == 409
    assert post(web, f"/api/folders/{fid}/scan").json()["queued"] == 1
    q = web.get("/api/queue").json()
    assert q[0]["name"] == "a.jpg" and "path" not in q[0] and "idem_key" not in q[0]
    assert post(web, f"/api/jobs/{q[0]['id']}/cancel").status_code == 200
    assert web.get("/api/queue?state=cancelled").json()[0]["note"] == "Cancelled."
    assert post(web, f"/api/jobs/{q[0]['id']}/retry").status_code == 200
    assert web.get("/api/state").json()["counts"]["queued"] == 1
    assert post(web, "/api/settings", {"bandwidth_kbps": 500, "active_hours": {"enabled": True, "start": "22:00", "end": "06:00"}}).status_code == 200
    s = web.get("/api/state").json()
    assert s["bandwidth_kbps"] == 500 and s["active_hours"]["enabled"]
    assert post(web, "/api/settings", {"active_hours": {"enabled": True, "start": "late", "end": "06:00"}}).status_code == 422
    assert web.delete(f"/api/folders/{fid}", headers={"Origin": f"http://127.0.0.1:{PORT}"}).status_code == 204
    assert (photos / "a.jpg").exists()  # stopping the watch never touches a photo


def test_the_folder_browser_lists_folders_only(web, photos):
    (photos / "Sub").mkdir()
    write(photos / "x.jpg", jpeg(1, size=(64, 48)))
    d = web.get("/api/browse", params={"path": str(photos)}).json()
    assert d["dirs"] == ["Sub"]
    assert web.get("/api/browse", params={"path": str(photos / "missing")}).status_code == 404


def test_culling_screens_overrides_prefs_summary_and_selected_only_upload(web, server, photos, tmp_path):
    linked(web)
    for i in range(4):
        write(photos / f"sharp_{i}.jpg", jpeg(100 + i, size=(1300, 1300)))
    write(photos / "soft.jpg", blurred(7, size=(1300, 1300), radius=8))
    sid = runner.create_set(str(photos))
    runner.run(sid, workers=2, detector_factory=lambda: None)
    d = web.get(f"/api/cull/{sid}").json()
    assert d["summary"]["total"] == 5 and d["summary"]["selected"] == 4 and d["summary"]["rejected"] == 1
    soft = next(i for i in d["items"] if i["rel"] == "soft.jpg")
    assert soft["reasons"] == ["blur"] and web.get(f"/api/cull/{sid}/thumb/{soft['id']}").headers["content-type"] == "image/jpeg"
    assert web.get(f"/api/cull/{sid}/image/{soft['id']}?side=800").content[:2] == b"\xff\xd8"
    assert post(web, f"/api/cull/{sid}/override", {"ids": [soft["id"]], "choice": "keep"}).status_code == 200  # manual override wins
    assert post(web, f"/api/cull/{sid}/override", {"ids": [soft["id"]], "choice": "delete"}).status_code == 422
    assert web.get(f"/api/cull/{sid}").json()["summary"]["selected"] == 5
    post(web, f"/api/cull/{sid}/override", {"ids": [soft["id"]], "choice": None})
    assert post(web, f"/api/cull/{sid}/prefs", {"prefs": {"blur": {"threshold": 0}}}).status_code == 200
    assert web.get(f"/api/cull/{sid}").json()["summary"]["selected"] == 5  # a looser slider: nothing is blurry
    post(web, f"/api/cull/{sid}/prefs", {"prefs": {"blur": {"threshold": 40}}})
    # reject two sharp ones by hand, then upload ONLY the selection
    ids = [i["id"] for i in d["items"] if i["rel"].startswith("sharp_")][:2]
    post(web, f"/api/cull/{sid}/override", {"ids": ids, "choice": "reject"})
    r = post(web, f"/api/cull/{sid}/upload", {"event_id": "ev-1", "event_name": "Wedding", "album_id": None})
    assert r.json()["queued"] == 2
    names = sorted(x["name"] for x in web.get("/api/queue").json())
    assert len(names) == 2 and "soft.jpg" not in names
    dest = tmp_path / "picked"
    assert post(web, f"/api/cull/{sid}/export", {"destination": str(photos / "inside")}).status_code == 200
    import time

    for _ in range(50):
        j = web.get(f"/api/cull/{sid}/export").json()
        if j["state"] != "running":
            break
        time.sleep(0.1)
    assert j["state"] == "failed" and "not inside" in j["error"]
    assert post(web, f"/api/cull/{sid}/export", {"destination": str(dest)}).status_code == 200
    for _ in range(50):
        j = web.get(f"/api/cull/{sid}/export").json()
        if j["state"] != "running":
            break
        time.sleep(0.1)
    assert j["state"] == "done" and j["result"]["copied"] == 2 and len(list(dest.iterdir())) == 2
    assert len(list(photos.iterdir())) == 5  # every original still where it was


def test_the_page_itself_is_served_with_no_inline_script_or_style(web):
    html = web.get("/").text
    assert "<script src=\"/static/app.js\"></script>" in html and "<script>" not in html and "style=" not in html
    assert web.get("/static/app.js").status_code == 200 and web.get("/static/../paths.py").status_code == 404


def test_try_all_failed_again_requeues_only_failed_files(web, server, photos):
    from eventlens_desktop import store

    linked(web)
    for i in range(4):
        write(photos / f"{i}.jpg", jpeg(i, size=(300, 200)))
    fid = post(web, "/api/folders", {"path": str(photos), "event_id": "ev-1", "event_name": "Wedding"}).json()["id"]
    assert post(web, f"/api/folders/{fid}/scan").json()["queued"] == 4
    with store.db() as c:
        for jid, state in zip((r["id"] for r in store.rows("SELECT id FROM job ORDER BY id")), ("failed", "failed", "skipped", "done"), strict=True):
            c.execute("UPDATE job SET state=? WHERE id=?", (state, jid))
    r = post(web, "/api/jobs/retry-failed")
    assert r.status_code == 200 and r.json()["requeued"] == 2
    assert sorted(x["state"] for x in store.rows("SELECT state FROM job")) == ["done", "queued", "queued", "skipped"]


def test_culling_on_a_linked_computer_is_counted_and_refused_over_the_plan(web, server, photos, monkeypatch):
    monkeypatch.setattr(runner, "start", lambda folder: 7)
    write(photos / "a.jpg", jpeg(1, size=(300, 200)))
    write(photos / "b.jpg", jpeg(2, size=(300, 200)))
    # not linked: culling works and nothing is asked
    assert post(web, "/api/cull", {"path": str(photos)}).status_code == 201 and server.culled == []
    linked(web)
    assert post(web, "/api/cull", {"path": str(photos)}).status_code == 201 and server.culled == [2]
    server.cull_left = 1
    refused = post(web, "/api/cull", {"path": str(photos)})
    assert refused.status_code == 402 and "no more photos" in refused.json()["detail"]
    server.offline = True  # no internet at the venue: still works, not counted
    assert post(web, "/api/cull", {"path": str(photos)}).status_code == 201 and server.culled == [2]
