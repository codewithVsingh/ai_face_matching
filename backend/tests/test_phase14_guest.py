"""Phase 14: guests asking for a photo to be removed, optional event-local e-mail alerts (double
opt-in, unsubscribe, return link, digest rules) and the "anything new?" poll. Server rules only."""

# ruff: noqa: RUF059 - the gallery helpers return a fixed tuple; each test uses the parts it needs
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlparse

import pytest
from sqlalchemy import text

from app import alerts, mailtokens, removals
from app.config import get_settings
from app.models import PhotoRemovalRequest
from tests.conftest import new_event
from tests.guest_support import add_photo, create_grant, enter
from tests.test_phase8_workspace import me, team_of


def _gallery(client, make_client, process, photos=2, **grant):
    ev = new_event(client, "Mehta wedding")
    ids = [add_photo(client, ev["id"], [i]) for i in range(photos)]
    process()
    g = create_grant(client, ev["id"], **grant)
    guest = make_client()
    assert enter(guest, g).status_code == 200
    return ev, ids, g, guest


def _ask(guest, asset_id, **body):
    return guest.post(f"/api/guest/assets/{asset_id}/removal-request", json=body)


def _count(db, table):
    db.expire_all()
    return db.execute(text(f"SELECT count(*) FROM {table}")).scalar()


# ---- removal requests -----------------------------------------------------------------------------
def test_a_guest_can_ask_and_the_photographer_is_told_once_per_photo(
    client, owner, make_client, process, mailbox
):
    ev, ids, g, guest = _gallery(client, make_client, process)
    r = _ask(guest, ids[0], reason="I would rather not be in this one")
    assert r.status_code == 201 and r.json() == {"received": True, "already": False}
    again = _ask(guest, ids[0], reason="again")
    assert again.status_code == 200 and again.json()["already"] is True  # idempotent per guest
    other = make_client()
    assert enter(other, g).status_code == 200
    assert _ask(other, ids[0], reason="please remove").status_code == 201
    notes = [
        n
        for n in client.get("/api/notifications").json()["items"]
        if n["kind"].startswith("guests.")
    ]
    assert len(notes) == 1 and notes[0]["link"] == f"/app/events/{ev['id']}/requests"
    mailbox.deliver()
    assert any("remove a photo" in m["Subject"] for m in mailbox.to(me(client)["email"]))
    inbox = client.get(f"/api/events/{ev['id']}/removal-requests").json()
    assert inbox["open"] == 1 and len(inbox["items"]) == 1
    item = inbox["items"][0]
    assert item["asset_id"] == ids[0] and item["requests"] == 2 and item["photo"] == "visible"
    assert set(item["reasons"]) == {"I would rather not be in this one", "please remove"}
    assert "guest" not in str(item).lower().replace("guests", "")  # nothing identifies a guest


def test_only_photos_this_guest_can_see_accept_a_request(client, owner, make_client, process, db):
    ev, ids, g, guest = _gallery(client, make_client, process)
    other_event = new_event(client, "Another event")
    foreign = add_photo(client, other_event["id"], [5])
    process()
    assert _ask(guest, foreign).status_code == 404  # another event
    client.patch(f"/api/assets/{ids[1]}", json={"hidden": True})
    assert _ask(guest, ids[1]).status_code == 404  # hidden
    album = client.post(f"/api/events/{ev['id']}/albums", json={"title": "Haldi"}).json()["id"]
    client.patch(f"/api/assets/{ids[0]}", json={"album_id": album})
    ag = create_grant(client, ev["id"], album_id=album)
    assert _ask(guest, ids[0]).status_code == 201  # whole-event link: fine
    only_album = make_client()
    assert enter(only_album, ag).status_code == 200
    client.patch(f"/api/assets/{ids[1]}", json={"hidden": False})
    assert _ask(only_album, ids[1]).status_code == 404  # outside the album
    assert (
        make_client().post(f"/api/guest/assets/{ids[0]}/removal-request", json={}).status_code
        == 401
    )
    assert _count(db, "photo_removal_request") == 1


def test_a_photographer_preview_cannot_send_requests(client, owner, process):
    ev = new_event(client)
    a = add_photo(client, ev["id"], [0])
    process()
    assert client.post(f"/api/events/{ev['id']}/guest-preview", json={}).status_code == 201
    assert _ask(client, a).status_code == 403
    assert client.get("/api/guest/session").json()["removal_available"] is False


def test_reasons_are_short_single_line_and_nothing_else_is_accepted(
    client, owner, make_client, process, db
):
    ev, ids, g, guest = _gallery(client, make_client, process)
    assert _ask(guest, ids[0], reason="x" * 301).status_code == 422
    assert (
        guest.post(
            f"/api/guest/assets/{ids[0]}/removal-request",
            json={"reason": "ok", "email": "a@example.com"},
        ).status_code
        == 422
    )  # no contact details are collected
    assert _ask(guest, ids[0], reason="line one\r\nline two").status_code == 201
    row = db.query(PhotoRemovalRequest).one()
    assert row.reason == "line one  line two" and "\n" not in row.reason
    assert _ask(make_client(), ids[0], reason=None).status_code == 401


def test_requests_are_rate_limited_per_guest(client, owner, make_client, process, monkeypatch):
    monkeypatch.setattr(get_settings(), "rate_limit_overrides", {"guest.removal": "2/3600"})
    ev, ids, g, guest = _gallery(client, make_client, process, photos=3)
    codes = [_ask(guest, a).status_code for a in ids]
    assert codes == [201, 201, 429]


def test_the_photographer_decides_hide_trash_or_dismiss(client, owner, make_client, process):
    ev, ids, g, guest = _gallery(client, make_client, process, photos=3)
    for a in ids:
        assert _ask(guest, a, reason="please").status_code == 201
    base = f"/api/events/{ev['id']}/removal-requests"
    assert client.post(f"{base}/{ids[0]}/resolve", json={"action": "hide"}).status_code == 200
    assert client.post(f"{base}/{ids[1]}/resolve", json={"action": "trash"}).status_code == 200
    r = client.post(f"{base}/{ids[2]}/resolve", json={"action": "dismiss"})
    assert r.status_code == 200 and r.json()["open"] == 0
    shown = {i["id"] for i in guest.get("/api/guest/assets").json()["items"]}
    assert shown == {ids[2]}  # hidden and trashed are gone for guests; the dismissed one stays
    done = {
        i["asset_id"]: (i["state"], i["photo"])
        for i in client.get(f"{base}?state=resolved").json()["items"]
    }
    assert done == {
        ids[0]: ("hidden", "hidden"),
        ids[1]: ("trashed", "trashed"),
        ids[2]: ("dismissed", "visible"),
    }
    assert client.post(f"{base}/{ids[0]}/resolve", json={"action": "hide"}).status_code == 404
    assert client.post(f"{base}/{ids[0]}/resolve", json={"action": "delete"}).status_code == 422
    actions = [i["action"] for i in client.get("/api/activity?category=guests").json()["items"]]
    assert actions.count("guest.removal_resolved") == 3 and "guest.removal_request" in actions


def test_the_inbox_is_for_workspace_writers_only(client, owner, make_client, process):
    owner_c, org, members = team_of(make_client, roles=("photographer", "collaborator"))
    ev = new_event(owner_c)
    a = add_photo(owner_c, ev["id"], [0])
    process()
    g = create_grant(owner_c, ev["id"])
    guest = make_client()
    assert enter(guest, g).status_code == 200
    assert _ask(guest, a).status_code == 201
    base = f"/api/events/{ev['id']}/removal-requests"
    assert members["photographer"][0].get(base).status_code == 200
    collab = members["collaborator"][0]
    collab.post(f"/api/events/{ev['id']}/team", json={"user_id": me(collab)["id"]})
    assert (
        collab.get(base).status_code == 404
        and collab.post(f"{base}/{a}/resolve", json={"action": "hide"}).status_code == 404
    )
    stranger = make_client()
    assert stranger.get(base).status_code == 401
    from tests.conftest import register

    register(stranger)
    assert stranger.get(base).status_code == 404  # another workspace: not found
    assert guest.get(base).status_code in (401, 404)  # a guest session is not a staff login


def test_old_resolved_requests_are_forgotten_and_open_ones_are_not(
    client, owner, make_client, process, db
):
    ev, ids, g, guest = _gallery(client, make_client, process)
    _ask(guest, ids[0])
    _ask(guest, ids[1])
    base = f"/api/events/{ev['id']}/removal-requests"
    client.post(f"{base}/{ids[1]}/resolve", json={"action": "dismiss"})
    db.execute(text("UPDATE photo_removal_request SET resolved_at = now() - interval '31 days'"))
    db.commit()
    assert removals.purge_resolved(db) == 1
    assert _count(db, "photo_removal_request") == 1


def test_a_request_outlives_its_guest_session_without_the_link_to_it(
    client, owner, make_client, process, db
):
    ev, ids, g, guest = _gallery(client, make_client, process)
    _ask(guest, ids[0])
    db.execute(text("DELETE FROM guest_session"))
    db.commit()
    assert db.execute(text("SELECT guest_session_id FROM photo_removal_request")).scalar() is None


# ---- e-mail alerts: sign-up, confirmation, unsubscribe ------------------------------------------------
def _token(msg, marker):
    link = next(link for link in Mailbox_links(msg) if marker in link)
    return parse_qs(urlparse(link).query)["t"][0]


def Mailbox_links(msg):
    from tests.conftest import Mailbox

    return Mailbox.links(msg)


def _subscribe(guest, email="fan@example.com"):
    return guest.post("/api/guest/alerts", json={"email": email})


def _confirmed(client, make_client, process, mailbox, db, email="fan@example.com", **kw):
    ev, ids, g, guest = _gallery(client, make_client, process, **kw)
    assert _subscribe(guest, email).status_code == 202
    mailbox.deliver()
    token = _token(mailbox.to(email)[-1], "/g/alerts/confirm")
    r = guest.post("/api/guest/alerts/confirm", json={"token": token})
    assert r.status_code == 200 and r.json()["event_name"] == "Mehta wedding"
    sub = db.execute(text("SELECT id, state FROM guest_subscription")).one()
    assert sub.state == "active"
    return ev, ids, g, guest, sub.id


def test_alerts_are_offered_only_where_mail_can_really_be_sent(
    client, owner, make_client, process, monkeypatch
):
    ev, ids, g, guest = _gallery(client, make_client, process)
    assert guest.get("/api/guest/session").json()["alerts_available"] is False
    assert _subscribe(guest).status_code == 409
    monkeypatch.setattr(get_settings(), "smtp_host", "mail.example.com")
    monkeypatch.setattr(get_settings(), "mail_from_address", "noreply@example.com")
    assert guest.get("/api/guest/session").json()["alerts_available"] is True
    assert client.post(f"/api/events/{ev['id']}/guest-preview", json={}).status_code == 201
    assert client.get("/api/guest/session").json()["alerts_available"] is False
    assert _subscribe(client).status_code == 403  # a preview cannot sign anybody up


def test_signing_up_needs_a_confirmation_and_never_reveals_whether_an_address_is_known(
    client, owner, make_client, process, mailbox, db
):
    ev, ids, g, guest = _gallery(client, make_client, process)
    first = _subscribe(guest, "Fan@Example.com")
    assert first.status_code == 202 and first.json() == {"status": "check_your_inbox"}
    assert db.execute(text("SELECT state, email FROM guest_subscription")).one() == (
        "pending",
        "fan@example.com",
    )
    mailbox.deliver()
    (msg,) = mailbox.to("fan@example.com")
    body = mailbox.text(msg)
    assert "Mehta wedding" in body and "ignore this e-mail" in body
    assert msg["List-Unsubscribe"] is None  # a confirmation is not a newsletter
    # nothing is sent until confirmed
    t = _token(msg, "/g/alerts/confirm")
    assert guest.post("/api/guest/alerts/confirm", json={"token": t}).status_code == 200
    again = _subscribe(guest, "fan@example.com")  # already active: same answer, no second row
    assert again.status_code == 202 and again.json() == first.json()
    assert _count(db, "guest_subscription") == 1
    assert (
        guest.post("/api/guest/alerts/confirm", json={"token": t}).status_code == 200
    )  # idempotent
    assert guest.post("/api/guest/alerts", json={"email": "not an address"}).status_code == 422


def test_forged_expired_or_wrong_purpose_links_do_nothing(
    client, owner, make_client, process, mailbox, db
):
    ev, ids, g, guest = _gallery(client, make_client, process)
    _subscribe(guest)
    sub_id = db.execute(text("SELECT id FROM guest_subscription")).scalar()
    confirm = mailtokens.sign("confirm", sub_id)
    unsub = mailtokens.sign("unsub", sub_id)
    forged = confirm[:-3] + ("aaa" if not confirm.endswith("aaa") else "bbb")
    for t in (forged, "garbage-token-value", unsub, mailtokens.sign("return", sub_id)):
        assert guest.post("/api/guest/alerts/confirm", json={"token": t}).status_code == 404
    assert db.execute(text("SELECT state FROM guest_subscription")).scalar() == "pending"
    # an unsubscribe link only unsubscribes: a confirm link cannot delete, and vice versa
    assert guest.post("/api/guest/alerts/unsubscribe", json={"token": confirm}).status_code == 204
    assert _count(db, "guest_subscription") == 1
    # a sign-up nobody confirmed within two days is no good any more
    db.execute(text("UPDATE guest_subscription SET created_at = now() - interval '3 days'"))
    db.commit()
    assert guest.post("/api/guest/alerts/confirm", json={"token": confirm}).status_code == 404
    assert _count(db, "guest_subscription") == 0


def test_unsubscribing_deletes_the_address_by_page_or_by_one_click(
    client, owner, make_client, process, mailbox, db
):
    ev, ids, g, guest, sub_id = _confirmed(client, make_client, process, mailbox, db)
    page = guest.post(
        "/api/guest/alerts/unsubscribe", json={"token": mailtokens.sign("unsub", sub_id)}
    )
    assert page.status_code == 204 and _count(db, "guest_subscription") == 0
    again = guest.post(
        "/api/guest/alerts/unsubscribe", json={"token": mailtokens.sign("unsub", sub_id)}
    )
    assert again.status_code == 204  # same answer: nothing can be learned from it
    # the RFC 8058 one-click form: a bare POST to the link in the List-Unsubscribe header
    ev2, ids2, g2, guest2, sub2 = _confirmed(
        client, make_client, process, mailbox, db, email="two@example.com"
    )
    url = f"/api/guest/alerts/one-click?t={mailtokens.sign('unsub', sub2)}"
    r = make_client().post(
        url,
        content=b"List-Unsubscribe=One-Click",
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    assert r.status_code == 204 and _count(db, "guest_subscription") == 0


def test_sign_ups_are_limited_per_event_per_address_and_per_guest(
    client, owner, make_client, process, mailbox, db, monkeypatch
):
    ev, ids, g, guest = _gallery(client, make_client, process)
    monkeypatch.setattr(get_settings(), "guest_alert_max_per_event", 1)
    assert _subscribe(guest, "a@example.com").status_code == 202
    assert _subscribe(guest, "b@example.com").status_code == 202  # same answer ...
    assert _count(db, "guest_subscription") == 1  # ... but the event is full
    monkeypatch.setattr(get_settings(), "rate_limit_overrides", {"guest.alert_address": "2/86400"})
    codes = [_subscribe(guest, "c@example.com").status_code for _ in range(3)]
    assert codes == [202, 202, 429]  # nobody can be mailed in bulk by repeating their address


# ---- the digest -----------------------------------------------------------------------------------------
def test_new_photos_trigger_one_digest_after_things_settle_and_not_more_than_every_six_hours(
    client, owner, make_client, process, mailbox, db
):
    ev, ids, g, guest, sub_id = _confirmed(client, make_client, process, mailbox, db)
    mailbox.messages.clear()
    t0 = datetime.now(UTC)
    assert alerts.sweep(db, now=t0)["queued"] == 0  # nothing new yet
    add_photo(client, ev["id"], [3])
    add_photo(client, ev["id"], [4])
    process()
    assert alerts.sweep(db, now=t0 + timedelta(minutes=1))["queued"] == 0  # still settling
    assert (
        alerts.sweep(db, now=t0 + timedelta(minutes=6))["queued"] == 0
    )  # not quiet for long enough
    assert alerts.sweep(db, now=t0 + timedelta(minutes=12))["queued"] == 1
    assert alerts.sweep(db, now=t0 + timedelta(minutes=17))["queued"] == 0  # same count: no repeat
    assert mailbox.deliver(now=t0 + timedelta(minutes=18)) == 1
    (msg,) = mailbox.to("fan@example.com")
    assert msg["Subject"] == "2 new photos in Mehta wedding"
    body = mailbox.text(msg)
    links = mailbox.links(msg)
    assert any("/g/r/" in link for link in links) and any(
        "/g/alerts/unsubscribe?t=" in link for link in links
    )
    assert "selfie" in body and "never stored" in body
    assert (
        msg["List-Unsubscribe"].startswith("<")
        and "/api/guest/alerts/one-click?t=" in msg["List-Unsubscribe"]
    )
    assert msg["List-Unsubscribe-Post"] == "List-Unsubscribe=One-Click"
    add_photo(client, ev["id"], [5])
    process()
    assert alerts.sweep(db, now=t0 + timedelta(minutes=30))["queued"] == 0
    assert alerts.sweep(db, now=t0 + timedelta(minutes=45))["queued"] == 0  # quiet, but < 6 h
    assert alerts.sweep(db, now=t0 + timedelta(hours=7))["queued"] == 1
    mailbox.deliver(now=t0 + timedelta(hours=8))
    assert mailbox.messages[-1]["Subject"] == "1 new photo in Mehta wedding"


def test_an_album_link_is_only_told_about_its_own_album(
    client, owner, make_client, process, mailbox, db
):
    ev = new_event(client, "Mehta wedding")
    album = client.post(f"/api/events/{ev['id']}/albums", json={"title": "Haldi"}).json()["id"]
    add_photo(client, ev["id"], [0])
    process()
    g = create_grant(client, ev["id"], album_id=album)
    guest = make_client()
    enter(guest, g)
    _subscribe(guest)
    mailbox.deliver()
    guest.post(
        "/api/guest/alerts/confirm",
        json={"token": _token(mailbox.to("fan@example.com")[0], "/g/alerts/confirm")},
    )
    t0 = datetime.now(UTC)
    add_photo(client, ev["id"], [1])  # another collection of the event
    process()
    alerts.sweep(db, now=t0 + timedelta(minutes=1))
    assert alerts.sweep(db, now=t0 + timedelta(hours=1))["queued"] == 0
    add_photo(client, ev["id"], [2], album_id=album)
    process()
    alerts.sweep(db, now=t0 + timedelta(hours=2))
    assert alerts.sweep(db, now=t0 + timedelta(hours=3))["queued"] == 1


def test_hiding_photos_lowers_the_watermark_so_only_genuinely_new_ones_count(
    client, owner, make_client, process, mailbox, db
):
    ev, ids, g, guest, sub_id = _confirmed(client, make_client, process, mailbox, db)
    t0 = datetime.now(UTC)
    client.patch(f"/api/assets/{ids[0]}", json={"hidden": True})
    alerts.sweep(db, now=t0 + timedelta(minutes=1))
    assert alerts.sweep(db, now=t0 + timedelta(hours=1))["queued"] == 0
    assert db.execute(text("SELECT notified_count FROM guest_subscription")).scalar() == 1
    add_photo(client, ev["id"], [7])
    process()
    alerts.sweep(db, now=t0 + timedelta(hours=2))
    assert alerts.sweep(db, now=t0 + timedelta(hours=3))["queued"] == 1


def test_sweep_drops_stale_pending_sign_ups_and_dead_links_and_respects_the_cap(
    client, owner, make_client, process, mailbox, db
):
    ev, ids, g, guest, sub_id = _confirmed(client, make_client, process, mailbox, db)
    t0 = datetime.now(UTC)
    db.execute(text("UPDATE guest_subscription SET alerts_sent = 10"))
    db.commit()
    add_photo(client, ev["id"], [8])
    process()
    alerts.sweep(db, now=t0 + timedelta(minutes=1))
    assert alerts.sweep(db, now=t0 + timedelta(days=1))["queued"] == 0  # ten is the most
    # an expired link is a dead link: its sign-ups go
    db.execute(text("UPDATE access_grant SET expires_at = now() - interval '1 minute'"))
    db.commit()
    assert alerts.sweep(db, now=t0 + timedelta(days=2))["dropped"] == 1
    assert _count(db, "guest_subscription") == 0


def test_nothing_is_queued_or_counted_when_mail_stops_being_configured(
    client, owner, make_client, process, mailbox, db, monkeypatch
):
    ev, ids, g, guest, sub_id = _confirmed(client, make_client, process, mailbox, db)
    t0 = datetime.now(UTC)
    add_photo(client, ev["id"], [9])
    process()
    alerts.sweep(db, now=t0 + timedelta(minutes=1))
    monkeypatch.setattr(get_settings(), "smtp_host", "")
    assert alerts.sweep(db, now=t0 + timedelta(hours=1))["queued"] == 0
    monkeypatch.setattr(get_settings(), "smtp_host", "mail.example.com")
    assert alerts.sweep(db, now=t0 + timedelta(hours=2))["queued"] == 1  # nothing was lost


# ---- when the address must go ------------------------------------------------------------------------------
def test_revoking_or_replacing_the_link_deletes_the_sign_ups(
    client, owner, make_client, process, mailbox, db
):
    ev, ids, g, guest, sub_id = _confirmed(client, make_client, process, mailbox, db)
    assert client.post(f"/api/grants/{g['id']}/revoke", json={"confirm_text": "REVOKE"}).status_code == 204
    assert _count(db, "guest_subscription") == 0
    g2 = create_grant(client, ev["id"])
    gg = make_client()
    enter(gg, g2)
    _subscribe(gg, "other@example.com")
    assert _count(db, "guest_subscription") == 1
    assert (
        client.post(f"/api/grants/{g2['id']}/replace", json={"confirm_text": "REPLACE"}).status_code
        == 201
    )
    assert _count(db, "guest_subscription") == 0


def test_archiving_the_event_and_deleting_it_delete_the_sign_ups(
    client, owner, make_client, process, mailbox, db
):
    ev, ids, g, guest, sub_id = _confirmed(client, make_client, process, mailbox, db)
    assert client.patch(f"/api/events/{ev['id']}", json={"state": "archived"}).status_code == 200
    assert _count(db, "guest_subscription") == 0  # archiving: nobody is told about a closed event
    # deleting the event takes whatever is left with it (belt and braces: the rows are cascaded)
    db.execute(
        text(
            "INSERT INTO guest_subscription (org_id, event_id, grant_id, email, state) "
            "SELECT org_id, event_id, id, 'late@example.com', 'active' FROM access_grant"
        )
    )
    db.commit()
    assert _count(db, "guest_subscription") == 1 and _count(db, "outbound_message") >= 1
    r = client.post(f"/api/events/{ev['id']}/delete", json={"confirm_name": "Mehta wedding"})
    assert r.status_code == 204, r.text
    assert _count(db, "guest_subscription") == 0 and _count(db, "outbound_message") == 0


# ---- the return link -------------------------------------------------------------------------------------------
def _return(client_, sub_id, **body):
    return client_.post(
        "/api/guest/return", json={"token": mailtokens.sign("return", sub_id), **body}
    )


def test_the_return_link_opens_the_same_gallery_under_the_same_rules(
    client, owner, make_client, process, mailbox, db
):
    ev, ids, g, guest, sub_id = _confirmed(client, make_client, process, mailbox, db)
    fresh = make_client()
    r = _return(fresh, sub_id)
    assert r.status_code == 200 and r.json()["event"]["name"] == "Mehta wedding"
    assert len(fresh.get("/api/guest/assets").json()["items"]) == 2
    # forged, wrong-purpose and unknown links all say the same thing
    assert make_client().post("/api/guest/return", json={"token": "x" * 40}).status_code == 404
    unsub = {"token": mailtokens.sign("unsub", sub_id)}
    assert make_client().post("/api/guest/return", json=unsub).status_code == 404
    # revoked / expired / archived links do not open
    db.execute(text("UPDATE access_grant SET expires_at = now() - interval '1 minute'"))
    db.commit()
    assert _return(make_client(), sub_id).status_code == 404


def test_a_return_link_into_a_password_gallery_still_asks_for_the_password(
    client, owner, make_client, process, mailbox, db
):
    ev = new_event(client, "Mehta wedding")
    add_photo(client, ev["id"], [0])
    process()
    g = create_grant(client, ev["id"], kind="password", password="velvet rope 42")
    guest = make_client()
    assert enter(guest, g, "velvet rope 42").status_code == 200
    _subscribe(guest)
    mailbox.deliver()
    guest.post(
        "/api/guest/alerts/confirm",
        json={"token": _token(mailbox.to("fan@example.com")[0], "/g/alerts/confirm")},
    )
    sub_id = db.execute(text("SELECT id FROM guest_subscription")).scalar()
    r = _return(make_client(), sub_id)
    assert r.status_code == 401 and r.json()["detail"]["code"] == "password_required"
    assert _return(make_client(), sub_id, password="wrong password!").status_code == 401
    ok = make_client()
    assert _return(ok, sub_id, password="velvet rope 42").status_code == 200
    assert ok.get("/api/guest/session").status_code == 200


def test_a_pending_or_unsubscribed_address_has_no_return_link(
    client, owner, make_client, process, mailbox, db
):
    ev, ids, g, guest = _gallery(client, make_client, process)
    _subscribe(guest)
    sub_id = db.execute(text("SELECT id FROM guest_subscription")).scalar()
    assert _return(make_client(), sub_id).status_code == 404  # not confirmed yet
    guest.post("/api/guest/alerts/unsubscribe", json={"token": mailtokens.sign("unsub", sub_id)})
    assert _return(make_client(), sub_id).status_code == 404


def test_a_revoked_link_stops_the_return_link_too(client, owner, make_client, process, mailbox, db):
    ev, ids, g, guest, sub_id = _confirmed(client, make_client, process, mailbox, db)
    client.post(f"/api/grants/{g['id']}/revoke", json={"confirm_text": "REVOKE"})
    assert _return(make_client(), sub_id).status_code == 404


# ---- "anything new?" ---------------------------------------------------------------------------------------------
def test_the_poll_counts_only_what_this_link_shows(client, owner, make_client, process):
    ev, ids, g, guest = _gallery(client, make_client, process, photos=3)
    assert guest.get("/api/guest/pulse").json() == {"photos": 3, "photos_pending": 0}
    client.patch(f"/api/assets/{ids[0]}", json={"hidden": True})
    assert guest.get("/api/guest/pulse").json()["photos"] == 2
    add_photo(client, ev["id"], [9])  # uploaded, not processed yet
    assert guest.get("/api/guest/pulse").json()["photos"] == 2
    process()
    assert guest.get("/api/guest/pulse").json()["photos"] == 3
    assert make_client().get("/api/guest/pulse").status_code == 401


@pytest.mark.parametrize("path", ["/api/guest/alerts/confirm", "/api/guest/alerts/unsubscribe"])
def test_the_mail_link_pages_are_rate_limited_per_address_of_the_caller(
    client, make_client, path, monkeypatch
):
    monkeypatch.setattr(get_settings(), "rate_limit_overrides", {"guest.mail_link": "3/3600"})
    c = make_client()
    codes = [c.post(path, json={"token": "x" * 40}).status_code for _ in range(5)]
    assert codes[-1] == 429


def test_a_return_link_does_not_ask_for_a_code_again(client, owner, make_client, process, mailbox, db):
    ev, ids, g, guest, sub_id = _confirmed(client, make_client, process, mailbox, db)
    assert client.patch(f"/api/grants/{g['id']}", json={"require_otp": True}).status_code == 200
    assert enter(make_client(), g).status_code == 401  # the ordinary link now asks
    assert _return(make_client(), sub_id).status_code == 200  # the address was proven by this mail
