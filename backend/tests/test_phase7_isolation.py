"""Phase 7.1 / 7.4: authorization sweeps that do not depend on someone remembering to test a route.

* Every staff route is walked with ANOTHER workspace's ids (IDOR / cross-tenant) and must answer
  404 (never 2xx/403/409/5xx: nothing may even confirm that the object exists).
* Every staff route without a cookie must answer 401, every guest route without a guest cookie too,
  and a cookie of one kind must not open routes of the other kind.
* Guests of one event cannot reach another event's photos, albums, downloads or exports.
New routes are picked up automatically: a route that forgets its authorization check fails here.
"""

from __future__ import annotations

import re
import uuid

import pytest

from app.main import app
from tests.conftest import jpeg_bytes, new_event, register, upload
from tests.guest_support import add_photo, create_grant, enter

PUBLIC_STAFF = {
    ("POST", "/api/auth/register"),
    ("POST", "/api/auth/login"),
    ("GET", "/api/invitations/{token}"),  # public on purpose: the secret token is the credential
    ("POST", "/api/auth/logout"),  # always succeeds: ends the presented session, if any
    ("GET", "/healthz"),
    # Phase 22: the signed payment webhook (the HMAC signature is the credential; an unsigned or forged call
    # is refused) and the three e-mail-link endpoints (a signed, expiring token in the body is the
    # credential; asking for a reset answers the same for every address).
    ("POST", "/api/billing/webhook/{provider}"),
    ("POST", "/api/auth/verify-email"),
    ("POST", "/api/auth/forgot-password"),
    ("POST", "/api/auth/reset-password"),
    # 22.2: the buttons behind the address-change and privacy-request mails (signed, expiring token)
    ("POST", "/api/auth/email/confirm"),
    ("POST", "/api/auth/email/cancel"),
    ("POST", "/api/auth/email/undo"),
    ("POST", "/api/privacy/confirm"),
    # 22.3: the "stop these messages" button (signed token) and Brevo's reports (bearer secret; 404
    # while no secret is set)
    ("POST", "/api/messaging/stop"),
    ("POST", "/api/messaging/webhook/brevo"),
    # Phase 17: an invitation page is public on purpose. The derived link token in the path is the
    # credential (unknown, forged, replaced and switched-off links all answer the same 404), a reply is
    # changed only with its own edit token, and the e-mail links each carry a signed token.
    ("POST", "/api/invite/mail/confirm"),
    ("POST", "/api/invite/mail/unsubscribe"),
    ("POST", "/api/invite/mail/one-click"),
    ("GET", "/api/invite/{token}"),
    ("POST", "/api/invite/{token}/unlock"),
    ("GET", "/api/invite/{token}/photo/{asset_id}"),
    ("GET", "/api/invite/{token}/calendar.ics"),
    ("POST", "/api/invite/{token}/rsvp"),
    ("GET", "/api/invite/{token}/reply"),
    ("PUT", "/api/invite/{token}/reply"),
    ("DELETE", "/api/invite/{token}/reply"),
    # Phase 18: the read-only engagement report and the buttons behind lead-consent e-mails. Public on
    # purpose: the derived report token / the signed mail token in the request is the credential, and a
    # forged, replaced or expired one changes nothing and says nothing.
    ("GET", "/api/report/{token}"),
    # 22.7: unlocking a report or a client document with its link password, the document as a PDF, and the
    # studio calendar feed. Each is gated by its private token (and the password where one is set); a wrong or
    # unknown token answers 404 and says nothing
    ("POST", "/api/report/{token}/unlock"),
    ("POST", "/api/doc/{token}/unlock"),
    ("GET", "/api/doc/{token}/pdf"),
    ("GET", "/api/studio-feed/{token}.ics"),
    ("POST", "/api/lead/mail/confirm"),
    ("POST", "/api/lead/mail/withdraw"),
    ("POST", "/api/lead/mail/one-click"),
    # Phase 19: a studio's enquiry form and a client's quotation / contract / invoice page. Public on
    # purpose: the derived link token in the path is the credential (unknown, forged, replaced, switched
    # off and void links all answer the same 404); the form stores nothing for a bot's hidden field and
    # a document answer can be given once.
    ("GET", "/api/enquire/{token}"),
    ("POST", "/api/enquire/{token}"),
    ("GET", "/api/enquire/{token}/logo"),
    ("GET", "/api/doc/{token}"),
    ("GET", "/api/doc/{token}/logo"),
    ("POST", "/api/doc/{token}/decision"),
    # 22.4: paying an invoice from that same private link (only while the studio's account can take it;
    # a result counts only with the gateway's signature), and the studio gateway's webhook, where the
    # HMAC signature made with that studio's secret is the credential. Staff routes for the account and
    # for refunds are swept above like every other workspace route.
    ("POST", "/api/doc/{token}/pay"),
    ("POST", "/api/doc/{token}/pay/confirm"),
    ("POST", "/api/doc/{token}/pay/simulate"),
    ("POST", "/api/billing/studio/{hook_id}"),
    # Phase 20: the desktop app. These are not cookie-session routes: the credential is the per-computer
    # key (`Authorization: Bearer`), which `device_context` re-checks on every call and which no other
    # route accepts. Their workspace and event isolation is tested in test_phase20_devices.py and
    # tests/uploads/test_phase20_device_upload.py (another workspace's ids answer 404).
    ("POST", "/api/device/pair"),
    ("GET", "/api/device/me"),
    ("GET", "/api/device/events"),
    ("POST", "/api/device/events/{event_id}/reconcile"),
    ("POST", "/api/device/events/{event_id}/uploads"),
    ("GET", "/api/device/events/{event_id}/uploads"),
    ("GET", "/api/device/uploads/{session_id}"),
    ("POST", "/api/device/uploads/{session_id}/urls"),
    ("POST", "/api/device/uploads/{session_id}/complete"),
    ("POST", "/api/device/uploads/{session_id}/cancel"),
    # Phase 21: a studio's public portfolio. Public on purpose: the address in the path is the page,
    # and only a published, live portfolio answers (unknown, draft and unpublished all give the same
    # 404); only the photos the studio chose and that may still be shown are served, as web-size copies.
    # Staff routes under /api/workspaces/{org_id}/portfolio need the cookie session and the permission.
    ("GET", "/api/portfolio/sitemap.xml"),
    ("GET", "/api/portfolio/{slug}"),
    ("GET", "/api/portfolio/{slug}/photo/{asset_id}"),
    ("GET", "/api/portfolio/{slug}/logo"),
    ("POST", "/api/portfolio/{slug}/enquiry"),
}
PUBLIC_GUEST = {
    ("POST", "/api/guest/enter"),
    ("POST", "/api/guest/otp/request"),  # before a session exists; needs a live link token
    ("GET", "/api/guest/consent-notice"),
    # Phase 14: reached from an e-mail by someone with no guest session; each one needs a signed token
    ("POST", "/api/guest/alerts/confirm"),
    ("POST", "/api/guest/alerts/unsubscribe"),
    ("POST", "/api/guest/alerts/one-click"),
    ("POST", "/api/guest/return"),
}


def _routes(guest: bool):
    """Every documented route, read from the OpenAPI schema (so a new route is covered at once)."""
    for path, ops in app.openapi()["paths"].items():
        is_guest = path.startswith("/api/guest")
        if not path.startswith("/api/") or is_guest != guest:
            continue
        for method in sorted(
            m.upper() for m in ops if m in ("get", "post", "put", "patch", "delete")
        ):
            yield method, path, set(re.findall(r"{(\w+)}", path))


@pytest.fixture
def world(client, make_client, process):
    """Workspace A (owner `client`) with one of everything, and workspace B (`intruder`)."""
    register(client)
    ev = new_event(client)
    album = client.post(f"/api/events/{ev['id']}/albums", json={"title": "Ceremony"}).json()
    folder = client.post(f"/api/albums/{album['id']}/folders", json={"name": "Rings"}).json()
    asset = add_photo(client, ev["id"], [0], album_id=album["id"])
    process()
    grant = create_grant(client, ev["id"], can_download=True)
    export = client.post(f"/api/events/{ev['id']}/exports", json={"quality": "web"})
    intruder = make_client()
    register(intruder)
    ids = {
        "event_id": ev["id"],
        "album_id": album["id"],
        "folder_id": folder.get("id", str(uuid.uuid4())),
        "asset_id": asset,
        "grant_id": grant["id"],
        "export_id": export.json().get("id", str(uuid.uuid4()))
        if export.status_code < 300
        else str(uuid.uuid4()),
        "session_id": str(uuid.uuid4()),
        "kind": "thumb",
        "org_id": register_org(client),
    }
    return client, intruder, ids, grant


def register_org(client) -> str:
    return client.get("/api/auth/me").json()["memberships"][0]["org_id"]


def _fill(path: str, ids: dict, params: set[str]) -> str:
    for p in params:
        path = path.replace("{" + p + "}", ids.get(p) or str(uuid.uuid4()))
    return path


def test_every_staff_route_answers_404_when_asked_with_another_workspaces_ids(world):
    owner, intruder, ids, _ = world
    walked, offenders = 0, []
    for method, path, params in _routes(guest=False):
        if (method, path) in PUBLIC_STAFF or not (params & set(ids)):
            continue
        url = _fill(path, ids, params)
        body = {"json": {}} if method in ("POST", "PUT", "PATCH") else {}
        r = intruder.request(method, url, **body)
        walked += 1
        if r.status_code not in (404, 422):
            offenders.append((method, path, r.status_code))
    assert walked > 30, "the sweep should cover dozens of routes, not silently skip them"
    assert not offenders, offenders
    # and the owner's data is exactly as it was
    assert owner.get(f"/api/events/{ids['event_id']}").status_code == 200
    assert owner.get(f"/api/assets/{ids['asset_id']}").status_code == 200
    assert owner.get(f"/api/events/{ids['event_id']}/grants").json()[0]["revoked_at"] is None


def test_creating_things_inside_someone_elses_workspace_is_refused(world):
    owner, intruder, ids, _ = world
    before = len(owner.get("/api/events").json())
    r = intruder.post("/api/events", json={"name": "Squatter", "org_id": ids["org_id"]})
    assert r.status_code in (403, 404)
    assert len(owner.get("/api/events").json()) == before
    assert (
        intruder.post(f"/api/events/{ids['event_id']}/albums", json={"title": "x"}).status_code
        == 404
    )
    assert upload(intruder, ids["event_id"], jpeg_bytes(77)).status_code == 404


def test_listing_routes_show_nothing_of_other_workspaces(world):
    _owner, intruder, ids, _ = world
    assert intruder.get("/api/events").json() == []
    assert intruder.get(f"/api/events/{ids['event_id']}/assets").status_code == 404
    usage = intruder.get("/api/account/usage").json()
    assert all(o["org_id"] != ids["org_id"] for o in usage["organizations"])


def test_staff_routes_need_a_session_and_guest_routes_need_a_guest_session(world, make_client):
    _, _, ids, _grant = world
    anon = make_client()
    open_staff, open_guest = [], []
    for method, path, params in _routes(guest=False):
        if (method, path) in PUBLIC_STAFF:
            continue
        r = anon.request(
            method,
            _fill(path, ids, params),
            **({"json": {}} if method in ("POST", "PUT", "PATCH") else {}),
        )
        if r.status_code != 401:
            open_staff.append((method, path, r.status_code))
    for method, path, params in _routes(guest=True):
        if (method, path) in PUBLIC_GUEST:
            continue
        r = anon.request(
            method,
            _fill(path, ids, params),
            **({"json": {}} if method in ("POST", "PUT", "PATCH") else {}),
        )
        if r.status_code != 401:
            open_guest.append((method, path, r.status_code))
    assert not open_staff, open_staff
    assert not open_guest, open_guest


def test_a_staff_cookie_does_not_open_guest_routes_and_a_guest_cookie_does_not_open_staff_routes(
    world, make_client
):
    owner, _, ids, grant = world
    assert (
        owner.get("/api/guest/assets").status_code == 401
    )  # a logged-in photographer is not a guest
    guest = make_client()
    assert enter(guest, grant).status_code == 200
    assert guest.get("/api/guest/assets").status_code == 200
    guest.cookies.set(
        "afm_session", guest.cookies.get("afm_guest"), path="/"
    )  # replay it as a staff cookie
    assert guest.get("/api/auth/me").status_code == 401
    assert guest.get(f"/api/events/{ids['event_id']}").status_code == 401


def test_a_guest_of_one_event_cannot_reach_another_event_or_album(world, make_client, process):
    owner, _, ids, grant = world
    other = new_event(owner, "Other event")
    other_album = owner.post(f"/api/events/{other['id']}/albums", json={"title": "Secret"}).json()
    foreign = add_photo(owner, other["id"], [1], album_id=other_album["id"])
    process()
    guest = make_client()
    assert enter(guest, grant).status_code == 200
    for kind in ("thumb", "preview"):
        assert guest.get(f"/api/guest/assets/{foreign}/{kind}").status_code == 404
    assert guest.put(f"/api/guest/favorites/{foreign}").status_code == 404
    listing = guest.get("/api/guest/assets").json()
    assert foreign not in {a["id"] for a in listing["items"]}
    # an album-scoped link sees that album only
    scoped = create_grant(owner, ids["event_id"], album_id=ids["album_id"])
    sibling = owner.post(f"/api/events/{ids['event_id']}/albums", json={"title": "Sibling"}).json()
    hidden = add_photo(owner, ids["event_id"], [2], album_id=sibling["id"])
    process()
    g2 = make_client()
    assert enter(g2, scoped).status_code == 200
    assert g2.get(f"/api/guest/assets/{hidden}/thumb").status_code == 404


def test_a_photographer_cannot_do_owner_only_things_and_cannot_cross_workspaces_by_invite_gaps(
    world,
):
    owner, intruder, ids, _ = world
    # permanent deletion and event deletion are owner-only: a non-member gets the same 404
    assert intruder.delete(f"/api/assets/{ids['asset_id']}").status_code == 404
    assert (
        intruder.post(
            f"/api/events/{ids['event_id']}/delete", json={"confirm_name": "Wedding"}
        ).status_code
        == 404
    )
    assert owner.get(f"/api/assets/{ids['asset_id']}").status_code == 200


def test_revoked_and_expired_links_stay_dead_on_every_guest_route(world, make_client):
    owner, _, _ids, grant = world
    guest = make_client()
    assert enter(guest, grant).status_code == 200
    assert owner.post(f"/api/grants/{grant['id']}/revoke", json={"confirm_text": "REVOKE"}).status_code == 204
    for path in (
        "/api/guest/session",
        "/api/guest/assets",
        "/api/guest/albums",
        "/api/guest/favorites",
        "/api/guest/matches",
    ):
        assert guest.get(path).status_code == 401, path
    assert enter(make_client(), grant).status_code == 404
