"""Phase 18: consent-based lead capture - the host's card, what the guest ticks, the double opt-in, the
withdrawal, retention, the file, and that a lead can never be traced to a visit or a face search.
Every address is @example.com; mail goes to a stand-in server."""

from __future__ import annotations

import re
from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace
from urllib.parse import parse_qs, urlparse

import pytest
from sqlalchemy import inspect, text

from app import leads
from app.models import Lead
from tests.conftest import new_event, register
from tests.guest_support import add_photo, create_grant, enter
from tests.test_phase8_workspace import H, team_of

CONSENT_NOTICE = "2026-12-v1"


@pytest.fixture
def world(client, owner, make_client, process):
    eid = new_event(client, "Product launch")["id"]
    add_photo(client, eid, [0])
    process()
    link = create_grant(client, eid, can_download=True)
    return SimpleNamespace(client=client, make_client=make_client, eid=eid, link=link)


def config(c, eid, expect=200, **over):
    body = {
        "enabled": True,
        "headline": "Stay in touch",
        "purpose": "news about next year's launch",
        "recipient_label": "Acme Events",
        "share_with_sponsor_id": None,
        "ask_name": True,
        "ask_company": True,
        **over,
    }
    r = c.put(f"/api/events/{eid}/leads/config", json=body)
    assert r.status_code == expect, r.text
    return r.json()


def card(g):
    out = g.get("/api/guest/corporate").json()["lead"]
    assert out is not None
    return out


def guest(w):
    g = w.make_client()
    assert enter(g, w.link).status_code == 200
    return g


def send(g, c, email="visitor@example.com", expect=201, **over):
    body = {
        "email": email,
        "name": "Visitor One",
        "company": "Example Ltd",
        "consent": True,
        "notice_version": c["notice_version"],
        **over,
    }
    r = g.post("/api/guest/lead", json=body)
    assert r.status_code == expect, r.text
    return r.json()


def leads_of(c, eid, **params):
    r = c.get(f"/api/events/{eid}/leads", params=params)
    assert r.status_code == 200, r.text
    return r.json()


def token_from(url: str) -> str:
    return parse_qs(urlparse(url).query)["t"][0]


# ---- the card the host builds ---------------------------------------------------------------------------------
def test_the_card_is_off_until_the_host_turns_it_on_and_shows_exactly_what_is_ticked(world):
    c, eid = world.client, world.eid
    cfg = c.get(f"/api/events/{eid}/leads/config").json()
    assert cfg["enabled"] is False and cfg["notice_version"] == 1 and cfg["totals"]["total"] == 0
    assert cfg["retention_days"] == 90 and cfg["mail_configured"] is False
    g = guest(world)
    assert g.get("/api/guest/corporate").json()["lead"] is None
    cfg = config(c, eid)
    assert "Acme Events may contact me" in cfg["notice"] and "news about next year's launch" in cfg["notice"]
    assert "90 days after the event" in cfg["notice"] and "not linked to the photos" in cfg["notice"]
    shown = card(g)
    assert shown["notice"] == cfg["notice"] and shown["recipient"] == "Acme Events"
    assert shown["verification"] == "none" and shown["preview"] is False
    assert (shown["ask_name"], shown["ask_company"]) == (True, True)


def test_the_wording_version_rises_only_when_what_guests_agree_to_changes(world):
    c, eid = world.client, world.eid
    v1 = config(c, eid)["notice_version"]
    assert config(c, eid, headline="Say hello")["notice_version"] == v1  # only the headline
    assert config(c, eid, enabled=False)["notice_version"] == v1
    assert config(c, eid, purpose="something else")["notice_version"] == v1 + 1
    assert config(c, eid, purpose="something else", recipient_label="Other host")["notice_version"] == v1 + 2
    assert config(c, eid, purpose="something else", recipient_label="Other host", ask_company=False)["notice_version"] == v1 + 3


def test_a_named_sponsor_is_part_of_the_wording(world):
    c, eid = world.client, world.eid
    sp = c.post(f"/api/events/{eid}/sponsors", json={"name": "Globex"}).json()
    cfg = config(c, eid, share_with_sponsor_id=sp["id"])
    assert "Acme Events and Globex may contact me" in cfg["notice"]
    assert card(guest(world))["shared_with"] == "Globex"
    other = new_event(c, "Other")["id"]
    foreign = c.post(f"/api/events/{other}/sponsors", json={"name": "Foreign"}).json()
    config(c, eid, expect=422, share_with_sponsor_id=foreign["id"])
    c.delete(f"/api/events/{eid}/sponsors/{sp['id']}")  # the sponsor goes, the wording follows
    assert "Globex" not in c.get(f"/api/events/{eid}/leads/config").json()["notice"]


def test_the_recipient_defaults_to_the_workspace_name(world):
    cfg = config(world.client, world.eid, recipient_label="")
    org = world.client.get("/api/auth/me").json()["memberships"][0]["org_id"]
    name = world.client.get(f"/api/workspaces/{org}").json()["name"]
    assert cfg["recipient"] == name and f"{name} may contact me" in cfg["notice"]


@pytest.mark.parametrize(
    "over",
    [
        {"headline": "   "},
        {"headline": ""},
        {"purpose": "x" * 401},
        {"recipient_label": "x" * 201},
        {"surprise": 1},
    ],
)
def test_bad_card_settings_are_refused(world, over):
    config(world.client, world.eid, expect=422, **over)


def test_the_card_text_is_one_line_of_plain_text(world):
    cfg = config(world.client, world.eid, headline="Hello\x00\n  there", purpose="Line one\nLine two\x07")
    assert cfg["headline"] == "Hello there" and cfg["purpose"] == "Line oneLine two"[:0] + "Line one Line two"


# ---- a guest ticks the box ------------------------------------------------------------------------------------------
def test_without_mail_the_details_are_kept_and_labelled_unverified(world):
    c, eid = world.client, world.eid
    cfg = config(c, eid)
    g = guest(world)
    assert send(g, cfg) == {"received": True, "verification": "none"}
    page = leads_of(c, eid)
    assert page["totals"] == {"confirmed": 0, "pending": 0, "unverified": 1, "total": 1}
    row = page["items"][0]
    assert (row["name"], row["email"], row["company"], row["state"]) == (
        "Visitor One", "visitor@example.com", "Example Ltd", "unverified"
    )
    assert row["notice_version"] == cfg["notice_version"]


def test_the_ticked_wording_is_stored_with_the_lead(world, db):
    cfg = config(world.client, world.eid)
    send(guest(world), cfg)
    stored = db.execute(text("SELECT notice_text FROM lead")).scalar()
    assert stored == cfg["notice"]


@pytest.mark.parametrize(
    "over,status",
    [
        ({"consent": False}, 422),  # an unticked box is not consent
        ({"email": "not-an-address"}, 422),
        ({"email": "a@example.com\nBcc: x@example.com"}, 422),
        ({"email": "a, b@example.com"}, 422),
        ({"notice_version": 99}, 409),  # the wording changed since the card was shown
        ({"surprise": 1}, 422),
    ],
)
def test_a_lead_needs_a_ticked_box_a_real_address_and_the_current_wording(world, over, status):
    cfg = config(world.client, world.eid)
    r = guest(world).post(
        "/api/guest/lead",
        json={"email": "v@example.com", "consent": True, "notice_version": cfg["notice_version"], **over},
    )
    assert r.status_code == status, r.text
    assert leads_of(world.client, world.eid)["total"] == 0


def test_fields_the_host_did_not_ask_for_are_not_kept(world):
    cfg = config(world.client, world.eid, ask_name=False, ask_company=False)
    send(guest(world), cfg)
    row = leads_of(world.client, world.eid)["items"][0]
    assert row["name"] is None and row["company"] is None


def test_the_card_off_or_a_preview_means_nothing_can_be_sent(world):
    c, eid = world.client, world.eid
    off = config(c, eid, enabled=False)
    assert guest(world).post("/api/guest/lead", json={"email": "v@example.com", "consent": True, "notice_version": 1}).status_code == 404
    on = config(c, eid)
    assert c.post(f"/api/events/{eid}/guest-preview", json={}).status_code == 201
    assert c.get("/api/guest/corporate").json()["lead"]["preview"] is True
    r = c.post("/api/guest/lead", json={"email": "p@example.com", "consent": True, "notice_version": on["notice_version"]})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "preview"
    assert off and leads_of(c, eid)["total"] == 0


def test_a_lead_needs_a_guest_session(world, make_client):
    cfg = config(world.client, world.eid)
    r = make_client().post("/api/guest/lead", json={"email": "v@example.com", "consent": True, "notice_version": cfg["notice_version"]})
    assert r.status_code == 401


def test_the_same_address_twice_is_one_lead_and_the_answer_does_not_tell(world):
    cfg = config(world.client, world.eid)
    first = send(guest(world), cfg, email="Same@Example.com")
    again = send(guest(world), cfg, email="same@example.com", name="Renamed")
    assert first == again
    page = leads_of(world.client, world.eid)
    assert page["total"] == 1 and page["items"][0]["name"] == "Renamed"
    assert page["items"][0]["email"] == "same@example.com"


def test_a_full_card_stops_taking_details(world, monkeypatch):
    cfg = config(world.client, world.eid)
    monkeypatch.setattr(leads, "MAX_LEADS_PER_EVENT", 2)
    g = guest(world)
    send(g, cfg, email="a@example.com")
    send(g, cfg, email="b@example.com")
    r = g.post("/api/guest/lead", json={"email": "c@example.com", "consent": True, "notice_version": cfg["notice_version"]})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "closed"
    send(g, cfg, email="a@example.com")  # an address already held can still be updated


def test_sign_ups_are_rate_limited_per_guest_and_per_address(world):
    cfg = config(world.client, world.eid)
    g = guest(world)
    for i in range(5):
        send(g, cfg, email=f"p{i}@example.com")
    r = g.post("/api/guest/lead", json={"email": "p9@example.com", "consent": True, "notice_version": cfg["notice_version"]})
    assert r.status_code == 429
    h = guest(world)
    for _ in range(3):
        send(h, cfg, email="one@example.com")
    assert h.post("/api/guest/lead", json={"email": "one@example.com", "consent": True, "notice_version": cfg["notice_version"]}).status_code == 429


# ---- the double opt-in ------------------------------------------------------------------------------------------------
def confirm_links(mailbox, address="visitor@example.com"):
    mailbox.deliver()
    msgs = mailbox.to(address)
    assert len(msgs) == 1
    body = mailbox.text(msgs[0])
    links = mailbox.links(msgs[0])
    return msgs[0], body, links


def test_with_mail_the_address_is_confirmed_by_a_button_and_withdrawn_by_a_link(world, mailbox, make_client):
    c, eid = world.client, world.eid
    cfg = config(c, eid)
    assert card(guest(world))["verification"] == "email"
    assert send(guest(world), cfg)["verification"] == "email"
    assert leads_of(c, eid)["totals"]["pending"] == 1
    msg, body, links = confirm_links(mailbox)
    assert "Acme Events" in body and cfg["notice"] in body
    assert msg["List-Unsubscribe"] and "one-click" in msg["List-Unsubscribe"]
    confirm = next(u for u in links if "/l/mail/confirm" in u)
    withdraw = next(u for u in links if "/l/mail/withdraw" in u)
    anon = make_client()
    # opening the link in a browser (or a mail scanner) does nothing: the page asks for a button press
    assert anon.get(f"/api/lead/mail/confirm?t={token_from(confirm)}").status_code == 405
    assert leads_of(c, eid)["totals"]["pending"] == 1
    r = anon.post("/api/lead/mail/confirm", json={"token": token_from(confirm)})
    assert r.status_code == 200 and r.json() == {"event_name": "Product launch", "recipient": "Acme Events"}
    assert leads_of(c, eid)["totals"] == {"confirmed": 1, "pending": 0, "unverified": 0, "total": 1}
    assert anon.post("/api/lead/mail/confirm", json={"token": token_from(confirm)}).status_code == 200  # pressing twice is fine
    assert anon.post("/api/lead/mail/withdraw", json={"token": token_from(withdraw)}).status_code == 204
    assert leads_of(c, eid)["total"] == 0  # everything about the person is gone
    assert anon.post("/api/lead/mail/confirm", json={"token": token_from(confirm)}).status_code == 404


def test_the_one_click_target_in_the_mail_header_withdraws(world, mailbox, make_client, db):
    cfg = config(world.client, world.eid)
    send(guest(world), cfg)
    msg, _, _ = confirm_links(mailbox)
    target = re.search(r"<(https?://[^>]+)>", msg["List-Unsubscribe"]).group(1)
    path = urlparse(target)
    assert make_client().post(f"{path.path}?{path.query}").status_code == 204
    assert db.execute(text("SELECT count(*) FROM lead")).scalar() == 0


def test_forged_or_foreign_tokens_change_nothing_and_say_nothing(world, mailbox, make_client):
    cfg = config(world.client, world.eid)
    send(guest(world), cfg, email="a@example.com")
    send(guest(world), cfg, email="b@example.com")
    anon = make_client()
    for bad in ("x" * 12, "AAAA.BBBB" * 3, "....................", "a" * 200):
        assert anon.post("/api/lead/mail/confirm", json={"token": bad}).status_code == 404
        assert anon.post("/api/lead/mail/withdraw", json={"token": bad}).status_code == 204
    assert anon.post("/api/lead/mail/withdraw", json={"token": "x" * 5}).status_code == 422
    assert leads_of(world.client, world.eid)["total"] == 2
    # a confirm token is not a withdraw token and the other way round
    mailbox.deliver()
    a = next(u for u in mailbox.links(mailbox.to("a@example.com")[0]) if "/l/mail/confirm" in u)
    assert anon.post("/api/lead/mail/withdraw", json={"token": token_from(a)}).status_code == 204
    assert leads_of(world.client, world.eid)["total"] == 2


def test_an_unconfirmed_address_cannot_be_confirmed_after_two_days(world, mailbox, make_client, db):
    cfg = config(world.client, world.eid)
    send(guest(world), cfg)
    _, _, links = confirm_links(mailbox)
    token = token_from(next(u for u in links if "/l/mail/confirm" in u))
    db.execute(text("UPDATE lead SET created_at = now() - interval '49 hours'"))
    db.commit()
    assert make_client().post("/api/lead/mail/confirm", json={"token": token}).status_code == 404
    assert db.execute(text("SELECT count(*) FROM lead")).scalar() == 0


def test_withdrawing_also_takes_back_a_mail_that_was_still_waiting(world, mailbox, make_client, db):
    cfg = config(world.client, world.eid)
    send(guest(world), cfg)
    lead_id = db.execute(text("SELECT id FROM lead")).scalar()
    from app import mailtokens

    token = mailtokens.sign("lead_unsub", lead_id)
    assert make_client().post("/api/lead/mail/withdraw", json={"token": token}).status_code == 204
    assert mailbox.deliver() == 0 and mailbox.messages == []


def test_a_confirmation_for_an_archived_event_is_no_good(world, mailbox, make_client):
    cfg = config(world.client, world.eid)
    send(guest(world), cfg)
    _, _, links = confirm_links(mailbox)
    token = token_from(next(u for u in links if "/l/mail/confirm" in u))
    assert world.client.patch(f"/api/events/{world.eid}", json={"state": "archived"}).status_code == 200
    assert make_client().post("/api/lead/mail/confirm", json={"token": token}).status_code == 404


# ---- who may see the leads ----------------------------------------------------------------------------------------------
def test_the_organizer_owns_the_leads_a_collaborator_never_sees_them(make_client, process):
    owner, org, m = team_of(
        make_client,
        ("admin", "photographer", "collaborator", "organizer"),
        permissions_by_role={
            "admin": ["leads.manage"],
            "photographer": ["leads.manage"],
            "organizer": ["leads.manage"],
        },
    )
    h = {H: org}
    eid = new_event(owner, "Roles")["id"]
    base = f"/api/events/{eid}"
    for role in ("admin", "photographer"):
        assert m[role][0].get(f"{base}/leads/config", headers=h).status_code == 200
    members = owner.get(f"/api/workspaces/{org}/members").json()
    for role in ("collaborator", "organizer"):
        _, info = m[role]
        uid = next(x.get("user_id", x.get("id")) for x in members if x["email"] == info["email"])
        assert owner.post(f"{base}/team", json={"user_id": uid}).status_code < 300
    org_c, _ = m["organizer"]
    assert org_c.get(f"{base}/leads/config", headers=h).status_code == 200
    assert org_c.get(f"{base}/leads", headers=h).status_code == 200
    assert org_c.get(f"{base}/leads/export.csv", headers=h).status_code == 200
    body = {"enabled": True, "headline": "Hi", "purpose": "", "recipient_label": "", "ask_name": True, "ask_company": False}
    assert org_c.put(f"{base}/leads/config", json=body, headers=h).status_code == 200
    col, _ = m["collaborator"]
    for call in (
        lambda: col.get(f"{base}/leads/config", headers=h),
        lambda: col.put(f"{base}/leads/config", json=body, headers=h),
        lambda: col.get(f"{base}/leads", headers=h),
        lambda: col.get(f"{base}/leads/export.csv", headers=h),
    ):
        assert call().status_code == 403
    stranger = make_client()
    register(stranger)
    assert stranger.get(f"{base}/leads").status_code == 404
    assert make_client().get(f"{base}/leads").status_code == 401


# ---- nothing links a lead to a visit or a face ---------------------------------------------------------------------------
def test_a_lead_cannot_be_traced_to_a_session_a_search_or_a_photo(world, db, mailbox):
    cfg = config(world.client, world.eid)
    g = guest(world)
    g.post("/api/guest/search", params={"consent": "true", "notice_version": CONSENT_NOTICE}, content=b"\xff\xd8", headers={"Content-Type": "image/jpeg"})
    send(g, cfg)
    cols = {c["name"] for c in inspect(db.get_bind()).get_columns("lead")}
    assert not any(w in n for n in cols for w in ("session", "asset", "photo", "face", "grant", "ip", "agent", "match"))
    assert {fk["referred_table"] for fk in inspect(db.get_bind()).get_foreign_keys("lead")} == {"event"}
    sessions = [str(x) for x in db.execute(text("SELECT id FROM guest_session")).scalars()]
    audit_rows = db.execute(text("SELECT object_id, object_type, meta::text FROM audit_event WHERE action = 'guest.lead'")).all()
    assert len(audit_rows) == 1
    object_id, object_type, meta = audit_rows[0]
    assert object_type == "event" and object_id == world.eid
    assert not any(s in meta or s == object_id for s in sessions)
    assert "visitor@example.com" not in meta and "Visitor" not in meta
    csv = world.client.get(f"/api/events/{world.eid}/leads/export.csv").content.decode("utf-8-sig")
    assert not any(s in csv for s in sessions)


# ---- retention ----------------------------------------------------------------------------------------------------------------
def _lead(db, event_id, org_id, email, state="confirmed", age=timedelta(0)):
    db.add(
        Lead(
            org_id=org_id, event_id=event_id, email=email, state=state, notice_version=1,
            notice_text="n", created_at=datetime.now(UTC) - age,
        )
    )  # fmt: skip


def _event_row(db, eid):
    return db.execute(text("SELECT org_id FROM event WHERE id = :e"), {"e": eid}).scalar()


def test_unconfirmed_addresses_go_after_two_days_confirmed_ones_stay(world, db):
    org = _event_row(db, world.eid)
    _lead(db, world.eid, org, "old-pending@example.com", "pending", timedelta(hours=49))
    _lead(db, world.eid, org, "new-pending@example.com", "pending", timedelta(hours=3))
    _lead(db, world.eid, org, "old-confirmed@example.com", "confirmed", timedelta(days=3))
    _lead(db, world.eid, org, "old-unverified@example.com", "unverified", timedelta(days=3))
    db.commit()
    out = leads.sweep(db)
    left = sorted(db.execute(text("SELECT email FROM lead")).scalars())
    assert out["stale"] == 1
    assert left == ["new-pending@example.com", "old-confirmed@example.com", "old-unverified@example.com"]


def test_everything_goes_ninety_days_after_the_event(world, db):
    org = _event_row(db, world.eid)
    _lead(db, world.eid, org, "a@example.com")
    db.commit()
    day = datetime.now(UTC).date()  # the sweep counts in UTC; the local date differs around midnight
    db.execute(text("UPDATE event SET event_date = :d"), {"d": day - timedelta(days=89)})
    db.commit()
    leads.sweep(db)
    assert db.execute(text("SELECT count(*) FROM lead")).scalar() == 1  # 89 days: still kept
    db.execute(text("UPDATE event SET event_date = :d, end_date = :d"), {"d": day - timedelta(days=91)})
    db.commit()
    leads.sweep(db)
    assert db.execute(text("SELECT count(*) FROM lead")).scalar() == 0


def test_a_multi_day_event_counts_from_its_last_day(world, db):
    org = _event_row(db, world.eid)
    _lead(db, world.eid, org, "a@example.com")
    day = date.today()
    db.execute(text("UPDATE event SET event_date = :s, end_date = :e"), {"s": day - timedelta(days=100), "e": day - timedelta(days=10)})
    db.commit()
    leads.sweep(db)
    assert db.execute(text("SELECT count(*) FROM lead")).scalar() == 1


def test_an_undated_event_keeps_each_lead_ninety_days_from_the_day_it_was_given(world, db):
    org = _event_row(db, world.eid)
    _lead(db, world.eid, org, "old@example.com", "confirmed", timedelta(days=91))
    _lead(db, world.eid, org, "new@example.com", "confirmed", timedelta(days=5))
    db.commit()
    leads.sweep(db)
    assert db.execute(text("SELECT email FROM lead")).scalars().all() == ["new@example.com"]


def test_archiving_an_event_deletes_its_leads_and_waiting_mail(world, db, mailbox):
    cfg = config(world.client, world.eid)
    send(guest(world), cfg)
    assert world.client.patch(f"/api/events/{world.eid}", json={"state": "archived"}).status_code == 200
    leads.sweep(db)
    assert db.execute(text("SELECT count(*) FROM lead")).scalar() == 0
    assert db.execute(text("SELECT count(*) FROM outbound_message WHERE kind = 'lead.confirm' AND state = 'queued'")).scalar() == 0


def test_deleting_the_event_deletes_its_leads(world, db):
    cfg = config(world.client, world.eid)
    send(guest(world), cfg)
    assert world.client.patch(f"/api/events/{world.eid}", json={"state": "archived"}).status_code == 200
    r = world.client.post(f"/api/events/{world.eid}/delete", json={"confirm_name": "Product launch"})
    assert r.status_code == 204, r.text
    assert db.execute(text("SELECT count(*) FROM lead")).scalar() == 0
    assert db.execute(text("SELECT count(*) FROM lead_capture")).scalar() == 0


# ---- the host's file ----------------------------------------------------------------------------------------------------------------
def test_the_csv_is_safe_flags_unverified_addresses_and_is_never_stored(world, db):
    cfg = config(world.client, world.eid)
    g = guest(world)
    send(g, cfg, email="a@example.com", name="=cmd|' /C calc'!A0", company="@SUM(1+1)")
    send(g, cfg, email="b@example.com", name="Bee")
    r = world.client.get(f"/api/events/{world.eid}/leads/export.csv")
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    assert "attachment" in r.headers["content-disposition"]
    body = r.content.decode("utf-8-sig")
    lines = body.splitlines()
    assert lines[0] == "name,email,company,verified,may_contact,given_for,given_at,wording_version"  # Phase 27
    assert "'=cmd" in body and "'@SUM" in body and ",=cmd" not in body
    assert all(",no," in ln for ln in lines[1:])  # nothing confirmed by mail yet
    audit = db.execute(text("SELECT meta::text FROM audit_event WHERE action = 'leads.export'")).scalar()
    assert audit == '{"rows": 2}'
    assert db.execute(text("SELECT count(*) FROM export_job")).scalar() == 0


def test_the_host_can_search_filter_and_delete_leads(world, db):
    cfg = config(world.client, world.eid)
    g = guest(world)
    send(g, cfg, email="anna@example.com", name="Anna", company="Initech")
    send(g, cfg, email="bob@example.com", name="Bob", company="Globex")
    c, eid = world.client, world.eid
    assert [x["name"] for x in leads_of(c, eid, q="initech")["items"]] == ["Anna"]
    assert [x["email"] for x in leads_of(c, eid, q="BOB@")["items"]] == ["bob@example.com"]
    assert leads_of(c, eid, state="confirmed")["total"] == 0 and leads_of(c, eid, state="unverified")["total"] == 2
    assert c.get(f"/api/events/{eid}/leads", params={"state": "bogus"}).status_code == 422
    lid = leads_of(c, eid, q="anna")["items"][0]["id"]
    assert c.delete(f"/api/events/{eid}/leads/{lid}").status_code == 204
    assert c.delete(f"/api/events/{eid}/leads/{lid}").status_code == 404
    assert leads_of(c, eid)["total"] == 1
    rows = db.execute(text("SELECT action, meta::text FROM audit_event WHERE action LIKE 'leads.%' ORDER BY id")).all()
    assert [r[0] for r in rows] == ["leads.config", "leads.delete"]
    assert all("anna" not in r[1].lower() for r in rows)


def test_a_lead_of_another_event_cannot_be_reached(world, db):
    cfg = config(world.client, world.eid)
    send(guest(world), cfg)
    lid = db.execute(text("SELECT id FROM lead")).scalar()
    other = new_event(world.client, "Other")["id"]
    assert world.client.delete(f"/api/events/{other}/leads/{lid}").status_code == 404
    assert db.execute(text("SELECT count(*) FROM lead")).scalar() == 1
