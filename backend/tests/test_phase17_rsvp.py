"""Phase 17: RSVP - a guest replies to an invitation, changes or withdraws the reply with its own edit
token, the capacity holds under concurrent replies, the optional e-mail goes through a double opt-in,
and the studio sees, exports and reminds. Server rules only; every address is @example.com."""

from __future__ import annotations

import threading
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlparse

import pytest
from sqlalchemy import select, text

from app import invitations as rules
from app import mailtokens
from app.config import get_settings
from app.models import Notification, RsvpResponse
from tests.conftest import new_event
from tests.guest_support import add_photo
from tests.test_phase8_workspace import H, team_of
from tests.test_phase17_invitations import (
    build_world,
    code_of,
    go_live,
    page,
    publish,
    settings,
    studio,
    token_of,
)

ADDR = "guest@example.com"


@pytest.fixture
def world(client, owner, make_client, process):
    return build_world(client, make_client, process)


# ---- helpers ------------------------------------------------------------------------------------------
def reply(anon, token, expect=201, **over):
    body = {"name": "Asha Mehta", "attending": "yes", "guests": 2, **over}
    r = anon.post(f"/api/invite/{token}/rsvp", json=body)
    assert r.status_code == expect, r.text
    return r.json()


def mine(anon, token, edit, expect=200):
    r = anon.get(f"/api/invite/{token}/reply", headers={"X-Rsvp-Edit": edit})
    assert r.status_code == expect, r.text
    return r.json()


def change(anon, token, edit, expect=200, **over):
    body = {"name": "Asha Mehta", "attending": "yes", "guests": 2, **over}
    r = anon.put(f"/api/invite/{token}/reply", json=body, headers={"X-Rsvp-Edit": edit})
    assert r.status_code == expect, r.text
    return r.json()


def withdraw(anon, token, edit, expect=204):
    r = anon.delete(f"/api/invite/{token}/reply", headers={"X-Rsvp-Edit": edit})
    assert r.status_code == expect, r.text


def replies(c, eid, **q):
    r = c.get(f"/api/events/{eid}/invitation/replies", params=q)
    assert r.status_code == 200, r.text
    return r.json()


def rows(db) -> list[RsvpResponse]:
    db.expire_all()
    return list(db.scalars(select(RsvpResponse).order_by(RsvpResponse.created_at)))


def count(db, table: str) -> int:
    db.expire_all()
    return db.execute(text(f"SELECT count(*) FROM {table}")).scalar()


def mail_token(message, purpose_path: str) -> str:
    """The `t=` token in the link of a mail that points at `purpose_path`."""
    from tests.conftest import Mailbox

    for link in Mailbox.links(message):
        u = urlparse(link)
        if u.path == purpose_path:
            return parse_qs(u.query)["t"][0]
    raise AssertionError(f"no link to {purpose_path} in the mail")


def edit_token_in(message) -> str:
    from tests.conftest import Mailbox

    for link in Mailbox.links(message):
        q = parse_qs(urlparse(link).query)
        if "e" in q:
            return q["e"][0]
    raise AssertionError("no edit link in the mail")


# ---- sending, changing and withdrawing a reply -------------------------------------------------------------
def test_a_guest_replies_sees_it_changes_it_and_withdraws_it(world, db):
    anon = world.make_client()
    token = go_live(world.client, world.eid)
    out = reply(anon, token, note="Vegetarian, please")
    assert out["email"] == "none" and out["edit_token"]
    assert out["reply"] == {
        "name": "Asha Mehta", "attending": "yes", "guests": 2, "note": "Vegetarian, please",
        "email_hint": None, "email_state": "none", "companions": [],
    }
    edit = out["edit_token"]
    assert mine(anon, token, edit)["guests"] == 2
    changed = change(anon, token, edit, attending="maybe", guests=3, name="Asha M", note=None)
    assert changed["reply"]["attending"] == "maybe" and changed["reply"]["guests"] == 3
    assert changed["edit_token"] == edit  # the same reply keeps the same token
    assert len(rows(db)) == 1 and rows(db)[0].name == "Asha M"
    withdraw(anon, token, edit)
    assert rows(db) == []
    mine(anon, token, edit, expect=404)
    withdraw(anon, token, edit, expect=404)


def test_saying_no_means_zero_guests(world):
    anon = world.make_client()
    token = go_live(world.client, world.eid)
    out = reply(anon, token, attending="no", guests=5)
    assert out["reply"]["guests"] == 0


@pytest.mark.parametrize(
    "bad",
    [
        {"name": ""},
        {"name": "   "},
        {"name": "\x00\u200b"},  # nothing left once control characters are dropped
        {"guests": 0},  # a yes needs at least one person
        {"guests": -1},
        {"guests": 11},
        {"attending": "perhaps"},
        {"email": ADDR},  # an address needs the tick that says what it is for
        {"surprise": 1},
    ],
)
def test_a_reply_with_anything_odd_is_refused(world, bad):
    anon = world.make_client()
    token = go_live(world.client, world.eid)
    r = anon.post(f"/api/invite/{token}/rsvp", json={"name": "Asha", "attending": "yes", "guests": 1, **bad})
    assert r.status_code == 422, r.text


def test_names_and_notes_are_cleaned_and_cut_to_length(world, db):
    anon = world.make_client()
    token = go_live(world.client, world.eid)
    reply(anon, token, name="  Asha\u202e \x07 Mehta  " + "x" * 200, note="line one\nline two\t" + "y" * 400)
    r = rows(db)[0]
    assert "\u202e" not in r.name and "\x07" not in r.name and len(r.name) == 100
    assert r.name.startswith("Asha Mehta x") and "\n" not in r.note and len(r.note) == 300


def test_more_guests_than_the_limit_is_refused_with_a_code(world):
    anon = world.make_client()
    token = go_live(world.client, world.eid)
    settings(world.client, world.eid, max_guests_per_reply=2)
    r = anon.post(f"/api/invite/{token}/rsvp", json={"name": "A", "attending": "yes", "guests": 3})
    assert r.status_code == 422 and code_of(r) == "too_many_guests" and r.json()["detail"]["max"] == 2
    reply(anon, token, guests=2)


def test_two_people_may_share_a_name(world, db):
    anon = world.make_client()
    token = go_live(world.client, world.eid)
    a, b = reply(anon, token, name="Amit Shah"), reply(world.make_client(), token, name="Amit Shah")
    assert a["edit_token"] != b["edit_token"] and len(rows(db)) == 2


# ---- who can touch a reply ------------------------------------------------------------------------------------------
def test_an_edit_token_belongs_to_exactly_one_reply_on_exactly_one_invitation(world, db):
    anon = world.make_client()
    token = go_live(world.client, world.eid)
    first, second = reply(anon, token, name="First"), reply(anon, token, name="Second")
    other_event = new_event(world.client, "Second wedding")["id"]
    other = go_live(world.client, other_event)
    # a token from invitation A does not open anything on invitation B
    mine(anon, other, first["edit_token"], expect=404)
    change(anon, other, first["edit_token"], expect=404)
    withdraw(anon, other, first["edit_token"], expect=404)
    # forged or empty tokens
    ident = first["edit_token"].split(".")[0]
    for bad in (f"{ident}.AAAA", ident, "", "x.y", second["edit_token"][:-3] + "AAA"):
        mine(anon, token, bad, expect=404)
        change(anon, token, bad, expect=404)
        withdraw(anon, token, bad, expect=404)
    # one reply's token never changes another reply
    change(anon, token, first["edit_token"], name="First again")
    assert {r.name for r in rows(db)} == {"First again", "Second"}
    # a token is not a link token and a link token is not an edit token
    assert anon.get(f"/api/invite/{token}/reply", headers={"X-Rsvp-Edit": token}).status_code == 404
    assert mailtokens.verify("rsvp", first["edit_token"], str(world.eid)) is not None
    assert mailtokens.verify("invite", first["edit_token"], "1") is None


def test_an_edit_token_survives_a_replaced_link(world):
    anon = world.make_client()
    old = go_live(world.client, world.eid)
    edit = reply(anon, old)["edit_token"]
    new = token_of(world.client.post(f"/api/events/{world.eid}/invitation/replace-link").json())
    assert mine(anon, new, edit)["name"] == "Asha Mehta"
    mine(anon, old, edit, expect=404)  # the old link is gone


def test_a_withdrawn_or_deleted_reply_cannot_be_edited_again(world):
    anon = world.make_client()
    token = go_live(world.client, world.eid)
    edit = reply(anon, token)["edit_token"]
    rid = replies(world.client, world.eid)["items"][0]["id"]
    assert world.client.delete(f"/api/events/{world.eid}/invitation/replies/{rid}").status_code == 204
    mine(anon, token, edit, expect=404)
    change(anon, token, edit, expect=404)


# ---- when replies are closed --------------------------------------------------------------------------------------------
def test_a_past_deadline_closes_replies_but_a_guest_may_still_withdraw(world):
    anon = world.make_client()
    token = go_live(world.client, world.eid)
    edit = reply(anon, token)["edit_token"]
    settings(world.client, world.eid, rsvp_deadline_at=(datetime.now(UTC) - timedelta(minutes=1)).isoformat())
    shown = page(anon, token)["rsvp"]
    assert shown["open"] is False and shown["reason"] == "deadline_passed"
    r = anon.post(f"/api/invite/{token}/rsvp", json={"name": "Late", "attending": "yes", "guests": 1})
    assert r.status_code == 409 and code_of(r) == "deadline_passed"
    r = anon.put(
        f"/api/invite/{token}/reply", headers={"X-Rsvp-Edit": edit},
        json={"name": "Asha", "attending": "no"},
    )
    assert r.status_code == 409 and code_of(r) == "deadline_passed"
    withdraw(anon, token, edit)  # taking one's own data back is always possible
    # extending the deadline reopens it at once
    settings(world.client, world.eid, rsvp_deadline_at=(datetime.now(UTC) + timedelta(days=1)).isoformat())
    reply(anon, token)


def test_switching_replies_off_closes_them_and_back_on_reopens(world):
    anon = world.make_client()
    token = go_live(world.client, world.eid)
    settings(world.client, world.eid, rsvp_enabled=False)
    r = anon.post(f"/api/invite/{token}/rsvp", json={"name": "A", "attending": "no"})
    assert r.status_code == 409 and code_of(r) == "rsvp_closed"
    assert page(anon, token)["rsvp"]["reason"] == "disabled"
    settings(world.client, world.eid, rsvp_enabled=True)
    reply(anon, token, attending="no")


def test_replies_close_by_themselves_when_the_event_is_over(world):
    anon = world.make_client()
    token = go_live(world.client, world.eid, starts_at="2020-01-01T10:00", ends_at="2020-01-01T12:00")
    assert page(anon, token)["rsvp"]["reason"] == "event_over"
    r = anon.post(f"/api/invite/{token}/rsvp", json={"name": "A", "attending": "yes", "guests": 1})
    assert r.status_code == 409 and code_of(r) == "rsvp_closed"


def test_the_capacity_counts_yes_guests_only_and_a_change_frees_places(world):
    anon = world.make_client()
    token = go_live(world.client, world.eid)
    settings(world.client, world.eid, capacity_total=5)
    a = reply(anon, token, name="A", guests=3)
    reply(anon, token, name="Maybe", attending="maybe", guests=4)  # not counted
    reply(anon, token, name="No", attending="no")
    assert page(anon, token)["rsvp"]["spots_left"] == 2
    r = anon.post(f"/api/invite/{token}/rsvp", json={"name": "Big", "attending": "yes", "guests": 3})
    assert r.status_code == 409 and code_of(r) == "full" and r.json()["detail"]["left"] == 2
    b = reply(anon, token, name="B", guests=2)
    shown = page(anon, token)["rsvp"]
    assert shown["open"] is False and shown["reason"] == "full" and shown["spots_left"] == 0
    r = anon.post(f"/api/invite/{token}/rsvp", json={"name": "C", "attending": "yes", "guests": 1})
    assert r.status_code == 409 and code_of(r) == "full"
    # a "no" is always welcome, a maybe too; and a yes becoming a maybe frees its places
    reply(anon, token, name="D", attending="no")
    change(anon, token, a["edit_token"], name="A", attending="maybe", guests=3)
    assert page(anon, token)["rsvp"]["spots_left"] == 3
    reply(anon, token, name="C", guests=3)
    # a reply may be changed within its own places, not beyond them
    change(anon, token, b["edit_token"], name="B", guests=2)
    r = anon.put(
        f"/api/invite/{token}/reply", headers={"X-Rsvp-Edit": b["edit_token"]},
        json={"name": "B", "attending": "yes", "guests": 3},
    )
    assert r.status_code == 409 and code_of(r) == "full"
    assert studio(world.client, world.eid)["totals"]["capacity_left"] == 0


def test_two_guests_cannot_both_take_the_last_places(world):
    token = go_live(world.client, world.eid)
    settings(world.client, world.eid, capacity_total=3)
    guests = [world.make_client() for _ in range(6)]
    barrier = threading.Barrier(len(guests))
    results: list[int] = []

    def go(g, n):
        barrier.wait()
        results.append(
            g.post(f"/api/invite/{token}/rsvp", json={"name": f"G{n}", "attending": "yes", "guests": 2}).status_code
        )

    threads = [threading.Thread(target=go, args=(g, n)) for n, g in enumerate(guests)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(results) == [201, 409, 409, 409, 409, 409]  # 2 of 3 places taken; the next 2 do not fit
    assert studio(world.client, world.eid)["totals"]["yes_guests"] == 2


def test_an_invitation_takes_a_limited_number_of_replies(world, monkeypatch):
    monkeypatch.setattr(rules, "MAX_RSVPS_PER_INVITATION", 2)
    anon = world.make_client()
    token = go_live(world.client, world.eid)
    reply(anon, token, name="1")
    reply(anon, token, name="2")
    r = anon.post(f"/api/invite/{token}/rsvp", json={"name": "3", "attending": "no"})
    assert r.status_code == 409 and code_of(r) == "rsvp_closed"


def test_replies_are_rate_limited_per_ip_and_per_link(world, monkeypatch):
    monkeypatch.setattr(get_settings(), "rate_limit_overrides", {"invite.rsvp": "3/3600"})
    anon = world.make_client()
    token = go_live(world.client, world.eid)
    codes = [
        anon.post(f"/api/invite/{token}/rsvp", json={"name": f"G{i}", "attending": "no"}).status_code
        for i in range(5)
    ]
    assert codes == [201, 201, 201, 429, 429]
    other = world.make_client()  # the test client shares one IP; the limit is per IP
    assert other.post(f"/api/invite/{token}/rsvp", json={"name": "x", "attending": "no"}).status_code == 429


def test_the_page_is_rate_limited(world, monkeypatch):
    monkeypatch.setattr(get_settings(), "rate_limit_overrides", {"invite.view": "3/60"})
    anon = world.make_client()
    token = go_live(world.client, world.eid)
    assert [anon.get(f"/api/invite/{token}").status_code for _ in range(5)] == [200, 200, 200, 429, 429]


# ---- telling the studio -----------------------------------------------------------------------------------------------------
def test_the_studio_gets_one_generic_notice_per_hour_with_no_guest_name(world, db):
    anon = world.make_client()
    token = go_live(world.client, world.eid)
    for n in range(3):
        reply(anon, token, name=f"Secret Guest {n}")
    db.expire_all()
    notes = list(db.scalars(select(Notification).where(Notification.kind == "rsvp.new")))
    assert len(notes) == 1
    n = notes[0]
    assert n.title == "New RSVP replies" and n.body == "Mehta wedding"
    assert n.link == f"/app/events/{world.eid}/invitation/replies"
    assert "Secret Guest" not in f"{n.title}{n.body}"
    # once the studio has read it, the next reply raises a new one; an old unread one does not block
    db.execute(text("UPDATE notification SET read_at = now() WHERE kind = 'rsvp.new'"))
    db.commit()
    reply(anon, token, name="Another")
    db.expire_all()
    assert len(list(db.scalars(select(Notification).where(Notification.kind == "rsvp.new")))) == 2


def test_the_rsvp_notice_has_its_own_category_and_no_e_mail_copy_by_default(world, mailbox):
    anon = world.make_client()
    token = go_live(world.client, world.eid)
    reply(anon, token)
    mailbox.deliver()
    assert not [m for m in mailbox.messages if "RSVP" in m["Subject"]]
    prefs = world.client.get("/api/account/preferences").json()
    assert prefs["notifications"]["rsvp"] is True and prefs["email"]["rsvp"] is False


# ---- e-mail: honest when it is not set up ------------------------------------------------------------------------------------------
def test_without_a_mail_server_an_address_is_not_kept_and_the_guest_is_told(world, db):
    anon = world.make_client()
    token = go_live(world.client, world.eid)
    assert page(anon, token)["mail_available"] is False
    out = reply(anon, token, email=ADDR, email_consent=True)
    assert out["email"] == "not_available" and out["reply"]["email_state"] == "none"
    assert rows(db)[0].email is None and count(db, "outbound_message") == 0


# ---- e-mail: double opt-in, reminders, deleting -------------------------------------------------------------------------------------------
def test_an_address_is_used_only_after_the_guest_confirms_it(world, mailbox, db):
    anon = world.make_client()
    token = go_live(world.client, world.eid)
    assert page(anon, token)["mail_available"] is True
    out = reply(anon, token, email=ADDR, email_consent=True)
    assert out["email"] == "check_your_inbox" and out["reply"]["email_hint"] == "g***@example.com"
    assert out["reply"]["email_state"] == "pending"
    assert ADDR not in str(out)  # the full address never comes back to the browser
    assert mailbox.deliver() == 1
    msg = mailbox.to(ADDR)[0]
    assert msg["Subject"] == "Confirm your reply: Asha and Rohan"
    body = mailbox.text(msg)
    assert "Asha and Rohan" in body and "Yes, I will come" in body and "for 2 people" in body
    assert msg["List-Unsubscribe"] and "/api/invite/mail/one-click" in msg["List-Unsubscribe"]
    confirm = mail_token(msg, "/i/mail/confirm")
    # nothing happens until the button is pressed: the portal page calls POST, a GET does nothing
    assert anon.get("/api/invite/mail/confirm", params={"t": confirm}).status_code == 405
    assert rows(db)[0].email_state == "pending"
    assert anon.post("/api/invite/mail/confirm", json={"token": "x" * 20}).status_code == 404
    assert anon.post("/api/invite/mail/confirm", json={"token": mail_token(msg, "/i/mail/unsubscribe")}).status_code == 404
    done = anon.post("/api/invite/mail/confirm", json={"token": confirm})
    assert done.status_code == 200 and done.json() == {"title": "Asha and Rohan"}
    assert rows(db)[0].email_state == "active" and rows(db)[0].confirmed_at is not None
    assert anon.post("/api/invite/mail/confirm", json={"token": confirm}).status_code == 200  # idempotent


def test_the_studio_sees_addresses_only_if_it_may_manage(make_client, process, mailbox):
    owner, org, m = team_of(
        make_client, ("collaborator",), permissions_by_role={"collaborator": ["invitation.view"]}
    )
    h = {H: org}
    eid = new_event(owner, "Roles")["id"]
    add_photo(owner, eid, [0])
    process()
    token = go_live(owner, eid)
    reply(make_client(), token, email=ADDR, email_consent=True)
    members = owner.get(f"/api/workspaces/{org}/members").json()
    collab, info = m["collaborator"]
    uid = next(x.get("user_id", x.get("id")) for x in members if x["email"] == info["email"])
    assert owner.post(f"/api/events/{eid}/team", json={"user_id": uid}).status_code < 300
    seen = replies(owner, eid)["items"][0]
    assert seen["email"] == ADDR and seen["email_state"] == "pending"
    r = collab.get(f"/api/events/{eid}/invitation/replies", headers=h).json()["items"][0]
    assert r["email"] is None and r["email_state"] == "pending"  # the state, never the address


def test_the_answer_is_the_same_whatever_the_address_is(world, mailbox):
    anon = world.make_client()
    token = go_live(world.client, world.eid)
    a = reply(anon, token, name="A", email="first@example.com", email_consent=True)
    b = reply(anon, token, name="B", email="first@example.com", email_consent=True)  # the same address again
    c = reply(anon, token, name="C", email="other@example.com", email_consent=True)
    assert a["email"] == b["email"] == c["email"] == "check_your_inbox"
    mailbox.deliver()
    # the second request for the same address within the quiet gap sent no second mail
    assert len(mailbox.to("first@example.com")) == 1 and len(mailbox.to("other@example.com")) == 1


def test_one_address_cannot_be_used_to_mail_someone_in_bulk(world, mailbox, monkeypatch):
    monkeypatch.setattr(get_settings(), "rate_limit_overrides", {"invite.rsvp_address": "2/86400"})
    anon = world.make_client()
    token = go_live(world.client, world.eid)
    codes = [
        anon.post(
            f"/api/invite/{token}/rsvp",
            json={"name": f"G{i}", "attending": "no", "email": ADDR, "email_consent": True},
        ).status_code
        for i in range(4)
    ]
    assert codes == [201, 201, 429, 429]


def test_changing_the_address_asks_again_and_removing_it_deletes_it(world, mailbox, db):
    anon = world.make_client()
    token = go_live(world.client, world.eid)
    out = reply(anon, token, email=ADDR, email_consent=True)
    edit = out["edit_token"]
    change(anon, token, edit, email="new@example.com", email_consent=True)
    r = rows(db)[0]
    assert r.email == "new@example.com" and r.email_state == "pending"
    kept = change(anon, token, edit, guests=1)  # nothing said about the address: it stays
    assert kept["reply"]["email_state"] == "pending" and rows(db)[0].email == "new@example.com"
    gone = change(anon, token, edit, remove_email=True)
    assert gone["reply"]["email_state"] == "none" and rows(db)[0].email is None


def test_withdrawing_deletes_the_reply_and_its_address(world, mailbox, db):
    anon = world.make_client()
    token = go_live(world.client, world.eid)
    edit = reply(anon, token, email=ADDR, email_consent=True)["edit_token"]
    withdraw(anon, token, edit)
    assert count(db, "rsvp_response") == 0
    assert mailbox.deliver() == 0  # the confirmation that was still waiting is taken back
    assert mailbox.to(ADDR) == []


def test_unsubscribing_deletes_the_address_but_keeps_the_reply(world, mailbox, db):
    anon = world.make_client()
    token = go_live(world.client, world.eid)
    reply(anon, token, email=ADDR, email_consent=True)
    mailbox.deliver()
    msg = mailbox.to(ADDR)[0]
    anon.post("/api/invite/mail/confirm", json={"token": mail_token(msg, "/i/mail/confirm")})
    unsub = mail_token(msg, "/i/mail/unsubscribe")
    assert anon.post("/api/invite/mail/unsubscribe", json={"token": unsub}).status_code == 204
    r = rows(db)[0]
    assert r.email is None and r.email_state == "none" and r.name == "Asha Mehta"
    # always 204 for a well-formed call, so nothing can be learned from the answer
    assert anon.post("/api/invite/mail/unsubscribe", json={"token": unsub}).status_code == 204
    assert anon.post("/api/invite/mail/unsubscribe", json={"token": "x" * 20}).status_code == 204
    assert anon.post("/api/invite/mail/unsubscribe", json={"token": mail_token(msg, "/i/mail/confirm")}).status_code == 204
    assert rows(db)[0].name == "Asha Mehta"


def test_the_one_click_link_in_the_mail_header_unsubscribes(world, mailbox, db):
    anon = world.make_client()
    token = go_live(world.client, world.eid)
    reply(anon, token, email=ADDR, email_consent=True)
    mailbox.deliver()
    header = mailbox.to(ADDR)[0]["List-Unsubscribe"].strip("<>")
    path = urlparse(header)
    assert anon.post(f"{path.path}?{path.query}", content="List-Unsubscribe=One-Click", headers={"Content-Type": "application/x-www-form-urlencoded"}).status_code == 204
    assert rows(db)[0].email is None


def test_a_confirmation_link_dies_with_the_event_the_invitation_or_after_two_days(world, mailbox, db):
    anon = world.make_client()
    token = go_live(world.client, world.eid)
    reply(anon, token, name="A", email="a@example.com", email_consent=True)
    reply(anon, token, name="B", email="b@example.com", email_consent=True)
    mailbox.deliver()
    a = mail_token(mailbox.to("a@example.com")[0], "/i/mail/confirm")
    b = mail_token(mailbox.to("b@example.com")[0], "/i/mail/confirm")
    db.execute(text("UPDATE rsvp_response SET email_requested_at = now() - interval '3 days' WHERE email = 'a@example.com'"))
    db.commit()
    assert anon.post("/api/invite/mail/confirm", json={"token": a}).status_code == 404  # too old
    assert [r.email for r in rows(db) if r.name == "A"] == [None]
    world.client.post(f"/api/events/{world.eid}/invitation/unpublish")
    assert anon.post("/api/invite/mail/confirm", json={"token": b}).status_code == 404  # not live


def test_reminders_go_only_to_confirmed_guests_who_said_yes_or_maybe(world, mailbox, db):
    anon = world.make_client()
    token = go_live(world.client, world.eid)
    for name, answer, addr in (
        ("Yes", "yes", "yes@example.com"),
        ("Maybe", "maybe", "maybe@example.com"),
        ("No", "no", "no@example.com"),
        ("Pending", "yes", "pending@example.com"),
    ):
        reply(anon, token, name=name, attending=answer, guests=1, email=addr, email_consent=True)
    mailbox.deliver()
    for addr in ("yes@example.com", "maybe@example.com", "no@example.com"):  # three confirm, one does not
        anon.post("/api/invite/mail/confirm", json={"token": mail_token(mailbox.to(addr)[0], "/i/mail/confirm")})
    state = studio(world.client, world.eid)["remind"]
    assert state == {"ok": True, "reason": None, "recipients": 2, "next_at": None}
    out = world.client.post(f"/api/events/{world.eid}/invitation/remind")
    assert out.status_code == 200 and out.json() == {"queued": 2}
    mailbox.messages.clear()
    mailbox.deliver()
    assert sorted(m["To"] for m in mailbox.messages) == ["maybe@example.com", "yes@example.com"]
    msg = mailbox.to("yes@example.com")[0]
    body = mailbox.text(msg)
    assert msg["Subject"] == "Reminder: Asha and Rohan"
    assert "Saturday" not in body and "Thursday 14 February 2030, 18:30 (Asia/Kolkata)" in body
    assert "Grand Hall, 1 Main Road, Pune" in body and "/i/mail/unsubscribe" in body
    # once is enough for a while
    again = world.client.post(f"/api/events/{world.eid}/invitation/remind")
    assert again.status_code == 409 and code_of(again) == "too_soon"
    state = studio(world.client, world.eid)["remind"]
    assert state["ok"] is False and state["reason"] == "too_soon" and state["next_at"]


def test_the_reminder_buttons_say_why_they_cannot_work(world, mailbox):
    base = f"/api/events/{world.eid}/invitation"
    assert studio(world.client, world.eid)["remind"]["reason"] == "not_live"
    r = world.client.post(f"{base}/remind")
    assert r.status_code == 409 and code_of(r) == "not_live"
    go_live(world.client, world.eid)
    assert studio(world.client, world.eid)["remind"]["reason"] == "nobody"
    assert code_of(world.client.post(f"{base}/remind")) == "nobody"
    go_live(world.client, world.eid, starts_at="2020-01-01T10:00", ends_at="2020-01-01T12:00")
    assert studio(world.client, world.eid)["remind"]["reason"] == "event_over"


def test_the_reminder_says_so_when_there_is_no_mail_server(world):
    go_live(world.client, world.eid)  # no `mailbox` fixture: e-mail is not set up
    state = studio(world.client, world.eid)["remind"]
    assert state["ok"] is False and state["reason"] == "email_not_configured"
    r = world.client.post(f"/api/events/{world.eid}/invitation/remind")
    assert r.status_code == 409 and code_of(r) == "email_not_configured"
    assert studio(world.client, world.eid)["mail_configured"] is False


# ---- the worker: automatic reminders and tidying addresses -------------------------------------------------------------------------
def _confirmed(world, mailbox, anon, token, name, addr, answer="yes"):
    reply(anon, token, name=name, attending=answer, guests=1, email=addr, email_consent=True)
    mailbox.deliver()
    anon.post("/api/invite/mail/confirm", json={"token": mail_token(mailbox.to(addr)[0], "/i/mail/confirm")})


def test_the_sweep_sends_one_automatic_reminder_inside_the_window(world, mailbox, db):
    anon = world.make_client()
    start = datetime.now(UTC) + timedelta(days=10)
    token = go_live(
        world.client, world.eid, timezone="UTC",
        starts_at=start.strftime("%Y-%m-%dT%H:%M"), ends_at=(start + timedelta(hours=3)).strftime("%Y-%m-%dT%H:%M"),
    )
    _confirmed(world, mailbox, anon, token, "Early", "early@example.com")
    assert rules.sweep(db) == {"queued": 0, "purged": 0}  # ten days out: nothing is due
    assert rules.sweep(db, now=start - timedelta(days=3)) == {"queued": 0, "purged": 0}
    out = rules.sweep(db, now=start - timedelta(days=1, hours=23))  # inside the two-day window
    assert out == {"queued": 1, "purged": 0}
    mailbox.messages.clear()
    mailbox.deliver(now=start)
    assert [m["Subject"] for m in mailbox.messages] == ["Reminder: Asha and Rohan"]
    assert rows(db)[0].reminded_at is not None
    # never twice, even from a later sweep; a guest who confirms later still gets theirs
    assert rules.sweep(db, now=start - timedelta(days=1))["queued"] == 0
    _confirmed(world, mailbox, anon, token, "Late", "late@example.com")
    assert rules.sweep(db, now=start - timedelta(hours=20))["queued"] == 1
    assert rules.sweep(db, now=start + timedelta(minutes=1))["queued"] == 0  # the event has begun


def test_reminders_can_be_switched_off_and_stop_when_the_invitation_is_not_live(world, mailbox, db):
    anon = world.make_client()
    start = datetime.now(UTC) + timedelta(days=1)
    token = go_live(world.client, world.eid, timezone="UTC", starts_at=start.strftime("%Y-%m-%dT%H:%M"), ends_at=None)
    _confirmed(world, mailbox, anon, token, "Asha", ADDR)
    settings(world.client, world.eid, remind_days_before=None)
    assert rules.sweep(db)["queued"] == 0
    settings(world.client, world.eid, remind_days_before=2)
    world.client.post(f"/api/events/{world.eid}/invitation/unpublish")
    assert rules.sweep(db)["queued"] == 0
    publish(world.client, world.eid)
    assert rules.sweep(db)["queued"] == 1


def test_the_sweep_sends_nothing_without_a_mail_server_but_still_tidies(world, mailbox, monkeypatch, db):
    anon = world.make_client()
    start = datetime.now(UTC) + timedelta(days=1)
    token = go_live(world.client, world.eid, timezone="UTC", starts_at=start.strftime("%Y-%m-%dT%H:%M"), ends_at=None)
    _confirmed(world, mailbox, anon, token, "Asha", ADDR)
    reply(anon, token, name="Pending", email="p@example.com", email_consent=True)
    monkeypatch.setattr(get_settings(), "smtp_host", "")  # the mail server is gone
    out = rules.sweep(db, now=datetime.now(UTC) + timedelta(days=3))  # pending is 3 days old
    assert out["queued"] == 0 and out["purged"] >= 1
    assert [r.name for r in rows(db) if r.email] == ["Asha"]  # the confirmed one is kept for now


def test_addresses_are_deleted_fourteen_days_after_the_event_and_replies_stay(world, mailbox, db):
    anon = world.make_client()
    start = datetime.now(UTC) + timedelta(days=5)
    token = go_live(
        world.client, world.eid, timezone="UTC",
        starts_at=start.strftime("%Y-%m-%dT%H:%M"), ends_at=(start + timedelta(hours=4)).strftime("%Y-%m-%dT%H:%M"),
    )
    _confirmed(world, mailbox, anon, token, "Asha", ADDR)
    end = start + timedelta(hours=4)
    assert rules.sweep(db, now=end + timedelta(days=13))["purged"] == 0
    assert rows(db)[0].email == ADDR
    assert rules.sweep(db, now=end + timedelta(days=14, minutes=1))["purged"] == 1
    r = rows(db)[0]
    assert r.email is None and r.email_state == "none" and r.name == "Asha" and r.attending == "yes"


def test_an_archived_event_loses_its_addresses(world, mailbox, db):
    anon = world.make_client()
    token = go_live(world.client, world.eid)
    _confirmed(world, mailbox, anon, token, "Asha", ADDR)
    world.client.patch(f"/api/events/{world.eid}", json={"state": "archived"})
    assert rules.sweep(db)["purged"] == 1
    assert rows(db)[0].email is None


def test_the_worker_runs_the_sweep():
    """The worker's loop calls `invitations.sweep` next to the guest alerts (read from its source,
    because the loop itself never returns)."""
    import inspect

    from app import worker

    assert "invitations.sweep" in inspect.getsource(worker.main)


# ---- the studio's list, export and clean-up ------------------------------------------------------------------------------------------------
def test_the_studio_lists_filters_and_counts_replies(world):
    anon = world.make_client()
    token = go_live(world.client, world.eid)
    settings(world.client, world.eid, capacity_total=10)
    reply(anon, token, name="Asha Mehta", guests=3, note="Window seat")
    reply(anon, token, name="Bimal", attending="maybe", guests=2)
    reply(anon, token, name="Chitra", attending="no")
    reply(anon, token, name="50% off_", attending="no", note="100%")
    all_ = replies(world.client, world.eid)
    assert all_["total"] == 4
    assert all_["totals"] == {
        "replies": 4, "yes": 1, "yes_guests": 3, "maybe": 1, "maybe_guests": 2, "no": 2,
        "capacity": 10, "capacity_left": 7,
    }
    assert [i["name"] for i in replies(world.client, world.eid, attending="no")["items"]] == ["50% off_", "Chitra"]
    assert [i["name"] for i in replies(world.client, world.eid, q="window")["items"]] == ["Asha Mehta"]
    assert [i["name"] for i in replies(world.client, world.eid, q="50%")["items"]] == ["50% off_"]  # % is not a wildcard
    assert replies(world.client, world.eid, q="%")["total"] == 1
    assert len(replies(world.client, world.eid, limit=2)["items"]) == 2
    assert world.client.get(f"/api/events/{world.eid}/invitation/replies?attending=perhaps").status_code == 422


def test_the_csv_export_is_safe_in_a_spreadsheet_and_is_never_stored(world, db):
    anon = world.make_client()
    token = go_live(world.client, world.eid)
    reply(anon, token, name='=HYPERLINK("http://evil.example","x")', note="+1 hello", guests=1)
    reply(anon, token, name="Bimal, Jr.", attending="no", note="@home")
    reply(anon, token, name="Tab", attending="maybe", guests=1)
    r = world.client.get(f"/api/events/{world.eid}/invitation/replies/export.csv")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    assert r.headers["cache-control"] == "no-store" and "attachment" in r.headers["content-disposition"]
    assert "mehta-wedding-rsvp.csv" in r.headers["content-disposition"]
    raw = r.content
    assert raw.startswith(b"\xef\xbb\xbf") and b"\r\n" in raw
    text_ = raw.decode("utf-8-sig")
    lines = text_.split("\r\n")
    assert lines[0] == "name,answer,guests,note,email,email_status,replied_at,changed_at,plus_one_names"
    assert "'=HYPERLINK" in text_ and "'+1 hello" in text_ and "'@home" in text_
    assert "\"Bimal, Jr.\"" in text_
    import csv as csv_module

    cells = [c for row in csv_module.reader(text_.split("\r\n")) for c in row]
    assert not [c for c in cells if c[:1] in ("=", "+", "-", "@", "\t", "\r")]  # none would run as a formula
    assert count(db, "export_job") == 0  # built on download, nothing kept
    from tests.test_phase17_invitations import audits

    assert audits(db, "invitation.export")[0].meta == {"rows": 3}


def test_the_csv_carries_confirmed_addresses_for_people_who_may_manage(world, mailbox):
    anon = world.make_client()
    token = go_live(world.client, world.eid)
    _confirmed(world, mailbox, anon, token, "Asha", ADDR)
    reply(anon, token, name="Pending", email="p@example.com", email_consent=True)
    text_ = world.client.get(f"/api/events/{world.eid}/invitation/replies/export.csv").content.decode("utf-8-sig")
    assert f"{ADDR},confirmed," in text_ and "p@example.com,not confirmed," in text_


def test_the_studio_can_delete_one_reply_or_the_whole_list(world, db):
    anon = world.make_client()
    token = go_live(world.client, world.eid)
    for n in range(3):
        reply(anon, token, name=f"G{n}")
    first = replies(world.client, world.eid)["items"][0]["id"]
    assert world.client.delete(f"/api/events/{world.eid}/invitation/replies/{first}").status_code == 204
    assert world.client.delete(f"/api/events/{world.eid}/invitation/replies/{first}").status_code == 404
    assert count(db, "rsvp_response") == 2
    assert world.client.delete(f"/api/events/{world.eid}/invitation/replies").status_code == 204
    assert count(db, "rsvp_response") == 0
    from tests.test_phase17_invitations import audits

    wiped = next(r for r in audits(db, "invitation.reply_delete") if r.meta.get("all"))
    assert wiped.meta == {"replies": 2, "all": True}


def test_a_reply_from_another_event_cannot_be_deleted_through_this_one(world):
    anon = world.make_client()
    other = new_event(world.client, "Second wedding")["id"]
    token = go_live(world.client, other)
    reply(anon, token)
    rid = replies(world.client, other)["items"][0]["id"]
    go_live(world.client, world.eid)
    assert world.client.delete(f"/api/events/{world.eid}/invitation/replies/{rid}").status_code == 404
    assert replies(world.client, other)["total"] == 1


def test_audit_rows_for_replies_hold_the_answer_and_nothing_personal(world, db):
    from tests.test_phase17_invitations import audits

    anon = world.make_client()
    token = go_live(world.client, world.eid)
    reply(anon, token, name="Secret Name", note="Secret note", attending="maybe", guests=1)
    row = audits(db, "invitation.reply")[0]
    assert row.meta == {"answer": "maybe"} and row.actor_user_id is None
    everything = " ".join(str(r.meta) for r in audits(db, "invitation.reply"))
    assert "Secret" not in everything
