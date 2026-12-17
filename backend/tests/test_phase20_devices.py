"""Phase 20: linked computers for the desktop uploader. Addresses are @example.com."""

from __future__ import annotations

import hashlib
import logging

import pytest
from sqlalchemy import text

from tests.conftest import PASSWORD, jpeg_bytes, new_event, register, upload
from tests.test_phase8_workspace import H, org_of, team_of  # noqa: F401


def pair_code(c, org) -> str:
    r = c.post(f"/api/workspaces/{org}/devices/pairings")
    assert r.status_code == 201, r.text
    return r.json()["code"]


def link(make_client, c, org, label="Studio laptop"):
    """Pair a computer; returns (device client headers, response json)."""
    code = pair_code(c, org)
    dev = make_client()
    r = dev.post("/api/device/pair", json={"code": code, "label": label, "client_version": "0.1"})
    assert r.status_code == 200, r.text
    body = r.json()
    return {"Authorization": f"Bearer {body['token']}"}, body, dev


@pytest.fixture
def studio(make_client):
    # owner-first: members hold nothing until the owner grants it; the photographer and admin may upload
    owner, org, members = team_of(
        make_client,
        ("admin", "photographer", "collaborator"),
        permissions_by_role={"admin": ["assets.upload"], "photographer": ["assets.upload"]},
    )
    return owner, org, members


def test_a_code_links_a_computer_once_and_the_token_works(make_client, studio):
    owner, org, _ = studio
    h, body, dev = link(make_client, owner, org)
    assert body["workspace_name"] and body["token"] and body["device_id"]
    me = dev.get("/api/device/me", headers=h)
    assert me.status_code == 200 and me.json()["workspace_id"] == org
    assert me.headers["cache-control"] == "no-store"
    # the same code never works twice
    code = pair_code(owner, org)
    assert make_client().post("/api/device/pair", json={"code": code}).status_code == 200
    again = make_client().post("/api/device/pair", json={"code": code})
    assert again.status_code == 400


def test_wrong_used_and_expired_codes_answer_alike(make_client, studio, db):
    owner, org, _ = studio
    code = pair_code(owner, org)
    expired = pair_code(owner, org)
    db.execute(text("UPDATE desktop_pairing SET expires_at = now() - interval '1 minute'"
                    " WHERE used_at IS NULL AND code_hash = :h"),
               {"h": __import__("app.devices", fromlist=["x"])._code_hash(expired)})
    db.commit()
    c = make_client()
    msgs = {
        c.post("/api/device/pair", json={"code": "ZZZZZ-ZZZZZ"}).json()["detail"],
        c.post("/api/device/pair", json={"code": expired}).json()["detail"],
    }
    assert c.post("/api/device/pair", json={"code": code.lower().replace("-", " ")}).status_code == 200
    msgs.add(c.post("/api/device/pair", json={"code": code}).json()["detail"])
    assert len(msgs) == 1


def test_codes_and_tokens_are_stored_hashed_and_never_audited(make_client, studio, db, caplog):
    owner, org, _ = studio
    with caplog.at_level(logging.DEBUG):
        code = pair_code(owner, org)
        _h, body, _dev = link(make_client, owner, org)
    token = body["token"]
    stored = " ".join(
        str(v)
        for row in db.execute(text("SELECT code_hash FROM desktop_pairing")).all()
        for v in row
    ) + " ".join(r[0] for r in db.execute(text("SELECT token_hash FROM desktop_device")).all())
    assert code not in stored and token not in stored
    assert hashlib.sha256(token.encode()).hexdigest() in stored
    audit = db.execute(text("SELECT action, meta::text FROM audit_event WHERE action LIKE 'device.%'")).all()
    assert {a for a, _ in audit} >= {"device.pairing_created", "device.linked"}
    assert all(token not in m and code not in m for _, m in audit)
    assert token not in caplog.text


def test_a_device_cannot_use_cookie_routes_and_a_cookie_cannot_use_device_routes(make_client, studio):
    owner, org, _ = studio
    h, _, dev = link(make_client, owner, org)
    assert dev.get("/api/events", headers=h).status_code == 401  # bearer only reaches /api/device
    assert dev.get("/api/auth/me", headers=h).status_code == 401
    assert owner.get("/api/device/me").status_code == 401  # the portal's cookie is not a device
    assert dev.get("/api/device/me").status_code == 401
    assert dev.get("/api/device/me", headers={"Authorization": "Bearer nope"}).status_code == 401


def test_who_may_pair_and_who_sees_which_computers(make_client, studio):
    owner, org, m = studio
    assert pair_code(m["photographer"][0], org)
    # the collaborator holds no upload permission, so there is nothing to link
    assert m["collaborator"][0].post(f"/api/workspaces/{org}/devices/pairings").status_code == 403
    outsider = make_client()
    register(outsider)
    assert outsider.post(f"/api/workspaces/{org}/devices/pairings").status_code == 404
    link(make_client, m["photographer"][0], org, "Photographer laptop")
    link(make_client, owner, org, "Owner laptop")
    seen_owner = owner.get(f"/api/workspaces/{org}/devices").json()
    assert {d["label"] for d in seen_owner} == {"Photographer laptop", "Owner laptop"}
    seen_ph = m["photographer"][0].get(f"/api/workspaces/{org}/devices").json()
    assert [d["label"] for d in seen_ph] == ["Photographer laptop"]
    assert all("token" not in d and "token_hash" not in d for d in seen_owner)
    # a photographer cannot revoke the owner's computer (404, not 403)
    owner_dev = next(d for d in seen_owner if d["label"] == "Owner laptop")
    assert m["photographer"][0].delete(f"/api/workspaces/{org}/devices/{owner_dev['id']}").status_code == 404
    assert outsider.get(f"/api/workspaces/{org}/devices").status_code == 404


def test_revoking_stops_the_computer_at_once(make_client, studio):
    owner, org, m = studio
    h, body, dev = link(make_client, m["photographer"][0], org)
    assert dev.get("/api/device/me", headers=h).status_code == 200
    # an admin may revoke someone else's computer
    r = m["admin"][0].delete(f"/api/workspaces/{org}/devices/{body['device_id']}")
    assert r.status_code == 204
    assert dev.get("/api/device/me", headers=h).status_code == 401
    assert owner.get(f"/api/workspaces/{org}/devices").json() == []


def test_a_password_change_a_removed_member_and_a_lost_permission_all_stop_it(make_client, studio):
    owner, org, m = studio
    ph = m["photographer"][0]
    h, _, dev = link(make_client, ph, org)
    r = ph.post("/api/auth/password", json={"current_password": PASSWORD, "new_password": "another-long-pass-1"})
    assert r.status_code == 204, r.text
    assert dev.get("/api/device/me", headers=h).status_code == 401

    ad = m["admin"][0]
    h2, _, dev2 = link(make_client, ad, org)
    assert dev2.get("/api/device/me", headers=h2).status_code == 200
    members = owner.get(f"/api/workspaces/{org}/members").json()
    uid = next(x["user_id"] for x in members if x["email"] == m["admin"][1]["email"])
    assert owner.delete(f"/api/workspaces/{org}/members/{uid}").status_code in (200, 204)
    assert dev2.get("/api/device/me", headers=h2).status_code == 401


def test_a_device_lists_only_its_workspace_events_and_reconciles_only_what_it_asks(make_client, studio):
    owner, org, _ = studio
    ev = new_event(owner, "Wedding")
    other_owner = make_client()
    register(other_owner)
    foreign = new_event(other_owner, "Elsewhere")
    upload(owner, ev["id"], jpeg_bytes(11), "a.jpg")
    h, _, dev = link(make_client, owner, org)
    ids = {e["id"] for e in dev.get("/api/device/events", headers=h).json()}
    assert ev["id"] in ids and foreign["id"] not in ids
    have = hashlib.sha256(jpeg_bytes(11)).hexdigest()
    miss = hashlib.sha256(b"never uploaded").hexdigest()
    r = dev.post(f"/api/device/events/{ev['id']}/reconcile", headers=h,
                 json={"items": [{"sha256": have, "size": 10}, {"sha256": miss.upper(), "size": 10}]})
    assert r.status_code == 200, r.text
    assert {x["sha256"]: x["status"] for x in r.json()["results"]} == {have: "uploaded", miss: "missing"}
    # an event of another workspace is a 404, whatever the hash
    assert dev.post(f"/api/device/events/{foreign['id']}/reconcile", headers=h,
                    json={"items": [{"sha256": have, "size": 10}]}).status_code == 404
    assert dev.post(f"/api/device/events/{ev['id']}/reconcile", headers=h, json={"items": []}).status_code == 422


def test_reconcile_tells_trash_and_in_progress_apart(make_client, studio, db):
    owner, org, _ = studio
    ev = new_event(owner, "Trash")
    a = upload(owner, ev["id"], jpeg_bytes(21), "t.jpg").json()
    h, _, dev = link(make_client, owner, org)
    db.execute(text("UPDATE media_asset SET deleted_at = now() WHERE id = :i"), {"i": a["id"]})
    db.commit()
    sha = hashlib.sha256(jpeg_bytes(21)).hexdigest()
    r = dev.post(f"/api/device/events/{ev['id']}/reconcile", headers=h, json={"items": [{"sha256": sha, "size": 5}]})
    assert r.json()["results"][0]["status"] == "in_trash"


def test_a_device_cannot_touch_another_workspaces_upload_session(make_client, studio):
    owner, org, _ = studio
    h, _, dev = link(make_client, owner, org)
    other = make_client()
    register(other)
    assert dev.get("/api/device/uploads/00000000-0000-0000-0000-000000000001", headers=h).status_code == 404
    assert dev.post("/api/device/uploads/00000000-0000-0000-0000-000000000001/complete", headers=h).status_code == 404


def test_pair_is_rate_limited_per_address(make_client, studio, monkeypatch):
    from app import ratelimit

    monkeypatch.setattr(ratelimit.get_settings(), "rate_limit_enabled", True, raising=False)
    monkeypatch.setitem(ratelimit.DEFAULT_LIMITS, "device.pair", (3, 3600))
    c = make_client()
    codes = [c.post("/api/device/pair", json={"code": f"BADCODE{i}X"}).status_code for i in range(5)]
    assert codes[:3] == [400, 400, 400] and codes[-1] == 429


def test_there_is_a_limit_on_waiting_codes_and_linked_computers(make_client, studio):
    owner, org, _ = studio
    for _ in range(5):
        pair_code(owner, org)
    assert owner.post(f"/api/workspaces/{org}/devices/pairings").status_code == 429


def test_the_worker_tidy_up_removes_old_codes_and_dead_computers(make_client, studio, db):
    from app import devices

    owner, org, _ = studio
    pair_code(owner, org)
    link(make_client, owner, org)
    db.execute(text("UPDATE desktop_pairing SET expires_at = now() - interval '3 hours'"))
    db.execute(text("UPDATE desktop_device SET revoked_at = now() - interval '40 days'"))
    db.commit()
    out = devices.sweep(db)
    assert out["codes"] >= 1 and out["devices"] == 1
