"""Fixes from the review of the post-Phase-18 changes."""

from __future__ import annotations

import time

import httpx
import pytest

from app import guest_otp, logo_fetch
from tests.conftest import new_event
from tests.guest_support import create_grant, enter


def test_a_phone_number_is_refused_where_no_code_can_reach_it(client, owner, make_client, mailbox, monkeypatch):
    """22.3: numbers are accepted again (SMS / WhatsApp), but only with a channel that can carry the code."""
    grant = create_grant(client, new_event(client)["id"], require_otp=True)
    monkeypatch.setattr(guest_otp, "shows_on_screen", lambda: False)
    guest = make_client()
    assert enter(guest, grant).json()["detail"]["by_phone"] is False
    r = guest.post("/api/guest/otp/request", json={"token": grant["token"], "contact": "+91 9876543210"})
    assert r.status_code == 422 and "test_otp" not in r.text


def test_without_test_mode_codes_cannot_be_switched_on_or_requested(client, owner, make_client, monkeypatch):
    ev = new_event(client)
    locked = create_grant(client, ev["id"], require_otp=True)
    plain = create_grant(client, ev["id"])
    monkeypatch.setattr(guest_otp, "available", lambda: False)

    body = {"kind": "invite", "require_otp": True}
    assert client.post(f"/api/events/{ev['id']}/grants", json=body).status_code == 409
    assert client.patch(f"/api/grants/{plain['id']}", json={"require_otp": True}).status_code == 409
    assert client.post(f"/api/grants/{plain['id']}/action-otp", json={"action": "revoke"}).status_code == 409
    r = make_client().post("/api/guest/otp/request", json={"token": locked["token"], "contact": "a@example.com"})
    assert r.status_code == 503 and "test_otp" not in r.text
    r = enter(make_client(), locked)
    assert r.status_code == 401, r.text  # an existing link stays closed
    assert client.patch(f"/api/grants/{locked['id']}", json={"require_otp": False}).status_code == 200


def test_an_explicit_null_in_a_link_change_is_ignored(client, owner):
    grant = create_grant(client, new_event(client)["id"])
    r = client.patch(f"/api/grants/{grant['id']}", json={"can_download": None, "require_otp": None})
    assert r.status_code == 200, r.text


def test_a_link_can_only_be_revoked_with_a_confirmation(client, owner):
    grant = create_grant(client, new_event(client)["id"])
    assert client.delete(f"/api/grants/{grant['id']}").status_code in (404, 405)
    assert client.post(f"/api/grants/{grant['id']}/revoke", json={}).status_code == 422


def test_audit_rows_hold_no_names_addresses_labels_or_typed_reasons(client, owner, db):
    from sqlalchemy import text

    ev = new_event(client)
    grant = create_grant(client, ev["id"], label="Zebra table")
    assert client.get(f"/api/grants/{grant['id']}/share").status_code == 200
    r = client.post(f"/api/grants/{grant['id']}/revoke", json={"confirm_text": "REVOKE", "reason": "Quokka reason"})
    assert r.status_code == 204, r.text
    stored = " ".join(str(m) for m in db.scalars(text("SELECT meta FROM audit_event WHERE action LIKE 'grant.%'")))
    for secret in ("Zebra", "Quokka", "@example.com", "actor_name", "actor_email"):
        assert secret not in stored

    # the history still shows them, read from the link
    items = client.get(f"/api/activity?event_id={ev['id']}").json()["items"]
    revoked = next(i for i in items if i["action"] == "grant.revoke")
    assert (revoked["details"]["label"], revoked["details"]["reason"]) == ("Zebra table", "Quokka reason")


def test_the_logo_fetch_connects_to_the_address_it_checked(monkeypatch):
    seen = []

    def resolve(host, *_a, **_k):
        return [(2, 1, 6, "", ("93.184.216.34", 0))]

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append((req.url.host, req.headers["host"], req.extensions.get("sni_hostname")))
        return httpx.Response(200, content=b"x" * 10)

    monkeypatch.setattr(logo_fetch.socket, "getaddrinfo", resolve)
    with httpx.Client(transport=httpx.MockTransport(handler)) as c:
        got = logo_fetch._safe_get(c, "https://acme.example.com/a.png", max_bytes=100, deadline=time.monotonic() + 5)
        assert got == ("https://acme.example.com/a.png", b"x" * 10, "")
        assert seen == [("93.184.216.34", "acme.example.com", "acme.example.com")]
        too_big = logo_fetch._safe_get(c, "https://acme.example.com/a.png", max_bytes=9, deadline=time.monotonic() + 5)
        assert too_big is None


@pytest.mark.parametrize("address", ["100.64.0.1", "::ffff:127.0.0.1", "169.254.169.254", "10.0.0.8"])
def test_the_logo_fetch_refuses_internal_addresses(monkeypatch, address):
    monkeypatch.setattr(logo_fetch.socket, "getaddrinfo", lambda *_a, **_k: [(2, 1, 6, "", (address, 0))])
    assert logo_fetch._is_public_url("https://acme.example.com/") is False
    assert logo_fetch._is_public_url("https://acme.example.com:8443/") is False


def test_a_role_change_takes_the_granted_permissions_away(make_client):
    from tests.test_phase8_workspace import team_of

    owner, org, m = team_of(
        make_client, roles=("admin",), permissions_by_role={"admin": ["team.manage", "workspace.manage"]}
    )
    _member, info = m["admin"]
    r = owner.patch(f"/api/workspaces/{org}/members/{info['id']}", json={"role": "collaborator"})
    assert r.status_code == 200, r.text
    assert r.json()["permissions"] == []
    assert "workspace.manage" not in r.json()["effective_permissions"]
