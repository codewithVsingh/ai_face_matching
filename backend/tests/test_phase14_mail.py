"""Phase 14: the e-mail subsystem (mailer, outbox, delivery), invitation and notification mails, the
workspace e-mail status card, and the small backlog fixes (P9-3, P7-4). A fake SMTP server and a
recording mailbox stand in for a provider - nothing here reaches a real mail server."""

from __future__ import annotations

import socketserver
import threading
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import text

from app import mailer, outbox
from app.config import get_settings
from app.models import OutboundMessage
from tests.conftest import new_event, register
from tests.test_phase8_workspace import me, org_of, team_of


# ---- the mailer ---------------------------------------------------------------------------------
def test_mail_is_not_configured_until_a_host_and_a_sender_exist(monkeypatch):
    s = get_settings()
    assert mailer.configured() is False and "AFM_SMTP_HOST" in mailer.problem()
    monkeypatch.setattr(s, "smtp_host", "mail.example.com")
    assert "AFM_MAIL_FROM_ADDRESS" in mailer.problem()
    monkeypatch.setattr(s, "mail_from_address", "noreply@example.com")
    assert mailer.configured() is True
    monkeypatch.setattr(s, "smtp_security", "none")  # unencrypted only for a server nearby
    assert mailer.configured() is False and "Unencrypted" in mailer.problem()
    monkeypatch.setattr(s, "smtp_host", "127.0.0.1")
    assert mailer.configured() is True


@pytest.mark.parametrize(
    "bad",
    [
        "a@example.com\r\nBcc: x@example.com",
        "a@example.com, b@example.com",
        "Name <a@example.com>",
        "no-at-sign",
        "",
        None,
        "a@" + "b" * 300 + ".com",
    ],
)
def test_addresses_that_could_inject_headers_or_recipients_are_refused(bad):
    assert mailer.valid_address(bad) is None


def test_message_headers_are_one_line_and_the_html_is_plain_and_escaped(mailbox):
    msg = mailer.build_message(
        to="Guest@Example.com",
        subject="Hello\r\nBcc: evil@example.com",
        body="Line <b>one</b>\n\nhttps://example.com/x?a=1&b=2",
        unsubscribe_url="https://example.com/api/guest/alerts/unsubscribe?t=abc",
    )
    assert msg["To"] == "guest@example.com"
    assert "\n" not in msg["Subject"] and msg["Bcc"] is None
    assert msg["List-Unsubscribe"] == "<https://example.com/api/guest/alerts/unsubscribe?t=abc>"
    assert msg["List-Unsubscribe-Post"] == "List-Unsubscribe=One-Click"
    html = msg.get_body(("html",)).get_content()
    assert "&lt;b&gt;" in html and "<b>" not in html  # a person's text can never become markup
    assert "<img" not in html and "<script" not in html  # no pixels, no remote content
    assert 'href="https://example.com/x?a=1&amp;b=2"' in html


def test_a_support_address_becomes_the_reply_to(mailbox, monkeypatch):
    monkeypatch.setattr(get_settings(), "support_email", "help@example.com")
    assert mailer.build_message(to="a@example.com", subject="s", body="b")["Reply-To"] == (
        "help@example.com"
    )


class _FakeSmtp(socketserver.StreamRequestHandler):
    """Just enough SMTP for one message. `server.mode` scripts a refusal."""

    def handle(self):
        w = lambda line: self.wfile.write(line.encode() + b"\r\n")
        w("220 fake ESMTP")
        data_mode, buf = False, []
        for raw in self.rfile:
            line = raw.decode(errors="replace").rstrip("\r\n")
            if data_mode:
                if line == ".":
                    data_mode = False
                    self.server.received.append("\n".join(buf))
                    w("250 queued")
                else:
                    buf.append(line)
                continue
            verb = line.split(" ", 1)[0].upper()
            if verb in ("EHLO", "HELO"):
                w("250 fake")
            elif verb == "MAIL":
                w("451 try later" if self.server.mode == "temp" else "250 ok")
            elif verb == "RCPT":
                w("550 no such user" if self.server.mode == "reject" else "250 ok")
            elif verb == "DATA":
                w("354 go")
                data_mode, buf = True, []
            elif verb == "QUIT":
                w("221 bye")
                return
            else:
                w("250 ok")


@pytest.fixture
def smtp_server(monkeypatch):
    srv = socketserver.ThreadingTCPServer(("127.0.0.1", 0), _FakeSmtp)
    srv.received, srv.mode = [], "ok"
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    s = get_settings()
    monkeypatch.setattr(s, "smtp_host", "127.0.0.1")
    monkeypatch.setattr(s, "smtp_port", srv.server_address[1])
    monkeypatch.setattr(s, "smtp_security", "none")
    monkeypatch.setattr(s, "smtp_timeout_seconds", 5)
    monkeypatch.setattr(s, "mail_from_address", "noreply@example.com")
    monkeypatch.setattr(s, "smtp_password", "super-secret-password")
    yield srv
    srv.shutdown()
    srv.server_close()


def test_the_real_smtp_path_delivers_and_reports_failures_as_codes_only(smtp_server, monkeypatch):
    send = mailer.deliver_smtp  # the genuine function (the suite's guard replaced `send`)
    msg = mailer.build_message(to="guest@example.com", subject="Hi", body="Hello there")
    send(msg)
    assert len(smtp_server.received) == 1 and "Hello there" in smtp_server.received[0]
    smtp_server.mode = "reject"
    with pytest.raises(mailer.MailError) as e:
        send(msg)
    assert e.value.code == "recipient_refused" and e.value.permanent is True
    smtp_server.mode = "temp"
    with pytest.raises(mailer.MailError) as e:
        send(msg)
    assert e.value.code in ("smtp_temporary", "sender_refused") and not e.value.permanent
    monkeypatch.setattr(get_settings(), "smtp_port", 1)  # nothing listens there
    with pytest.raises(mailer.MailError) as e:
        send(msg)
    assert e.value.code in ("smtp_connect", "smtp_timeout")
    assert "super-secret-password" not in repr(e.value)


# ---- the outbox ---------------------------------------------------------------------------------
def _rows(db):
    db.expire_all()
    return list(db.query(OutboundMessage).order_by(OutboundMessage.created_at))


def test_nothing_is_queued_while_mail_is_not_configured(db):
    assert (
        outbox.enqueue(db, kind="x", to_email="a@example.com", subject="s", body="b")
        == "not_configured"
    )
    assert _rows(db) == []


def test_enqueue_refuses_bad_addresses_duplicates_and_bursts(db, mailbox):
    def q(**kw):
        r = outbox.enqueue(
            db, kind="k", to_email=kw.pop("to", "a@example.com"), subject="s", body="b", **kw
        )
        db.commit()
        return r

    assert q(to="nope") == "invalid_address"
    assert q(dedupe_key="same") == "queued" and q(dedupe_key="same") == "duplicate"
    assert q(to="b@example.com", min_gap_seconds=60) == "queued"
    assert q(to="b@example.com", min_gap_seconds=60) == "too_soon"
    assert len(_rows(db)) == 2


def test_delivery_sends_then_wipes_the_body_and_never_sends_twice(db, mailbox):
    outbox.enqueue(
        db, kind="k", to_email="a@example.com", subject="Hi", body="one-time link https://x/y"
    )
    db.commit()
    assert mailbox.deliver() == 1 and mailbox.deliver() == 0
    row = _rows(db)[0]
    assert (row.state, row.attempts, row.body, row.unsubscribe_url) == ("sent", 1, None, None)
    assert row.sent_at is not None and row.failure_code is None
    assert len(mailbox.to("a@example.com")) == 1


def test_a_failing_server_backs_off_then_gives_up_and_keeps_only_a_code(db, mailbox):
    outbox.enqueue(db, kind="k", to_email="a@example.com", subject="s", body="secret link")
    db.commit()
    mailbox.fail_with = mailer.MailError("smtp_temporary")
    t0 = datetime.now(UTC)
    waits = []
    for attempt in range(1, outbox.MAX_ATTEMPTS + 1):
        now = t0 + timedelta(days=attempt)  # always "later than the backoff"
        assert mailbox.deliver(now=now) == 0
        row = _rows(db)[0]
        assert row.attempts == attempt
        if attempt < outbox.MAX_ATTEMPTS:
            assert row.state == "queued" and row.body == "secret link"
            waits.append((row.next_attempt_at - now).total_seconds())
    assert waits == list(outbox.BACKOFF_SECONDS)
    row = _rows(db)[0]
    assert (row.state, row.failure_code, row.body) == ("failed", "smtp_temporary", None)


def test_a_permanent_refusal_fails_at_once(db, mailbox):
    outbox.enqueue(db, kind="k", to_email="a@example.com", subject="s", body="b")
    db.commit()
    mailbox.fail_with = mailer.MailError("recipient_refused", permanent=True)
    mailbox.deliver()
    row = _rows(db)[0]
    assert (row.state, row.attempts, row.failure_code) == ("failed", 1, "recipient_refused")


def test_an_unreachable_server_pauses_delivery_and_does_not_burn_attempts(db, mailbox):
    for i in range(3):
        outbox.enqueue(db, kind="k", to_email=f"p{i}@example.com", subject="s", body="b")
    db.commit()
    mailbox.fail_with = mailer.MailError("smtp_connect")
    mailbox.deliver()
    rows = _rows(db)
    assert sorted(r.attempts for r in rows) == [0, 0, 1]  # only the one that was tried counts
    assert all(r.state == "queued" for r in rows)
    mailbox.fail_with = None
    assert mailbox.deliver(now=datetime.now(UTC) + timedelta(hours=1)) == 0  # paused for a minute
    outbox.reset_pause()
    assert mailbox.deliver(now=datetime.now(UTC) + timedelta(hours=1)) == 3


def test_a_message_stuck_in_sending_is_picked_up_again(db, mailbox):
    outbox.enqueue(db, kind="k", to_email="a@example.com", subject="s", body="b")
    db.commit()
    db.execute(
        text("UPDATE outbound_message SET state='sending', leased_at = now() - interval '1 hour'")
    )
    db.commit()
    assert mailbox.deliver() == 1


def test_two_workers_never_take_the_same_message(db, mailbox, session_factory):
    outbox.enqueue(db, kind="k", to_email="a@example.com", subject="s", body="b")
    db.commit()
    with session_factory() as holder:  # another worker is in the middle of claiming it
        holder.execute(
            text("SELECT id FROM outbound_message WHERE state='queued' FOR UPDATE SKIP LOCKED")
        )
        assert mailbox.deliver() == 0
    assert mailbox.deliver() == 1


def test_housekeeping_expires_old_waiting_mail_and_forgets_old_finished_mail(db, mailbox):
    outbox.enqueue(db, kind="k", to_email="a@example.com", subject="s", body="b")
    outbox.enqueue(db, kind="k", to_email="b@example.com", subject="s", body="b")
    db.commit()
    mailbox.deliver()
    db.execute(
        text(
            "UPDATE outbound_message SET created_at = now() - interval '4 days', "
            "state = CASE WHEN to_email = 'a@example.com' THEN 'queued' ELSE state END, "
            "finished_at = CASE WHEN to_email = 'b@example.com' THEN now() - interval '20 days' END"
        )
    )
    db.commit()
    assert outbox.sweep(db) == {"expired": 1, "deleted": 1}
    rows = _rows(db)
    assert [(r.to_email, r.state, r.failure_code, r.body) for r in rows] == [
        ("a@example.com", "failed", "expired", None)
    ]


# ---- invitations --------------------------------------------------------------------------------
def test_an_invitation_is_also_e_mailed_and_the_link_leaves_the_outbox_once_sent(
    client, owner, mailbox, db
):
    org = org_of(client)
    r = client.post(
        f"/api/workspaces/{org}/invitations", json={"email": "cara@example.com", "role": "admin"}
    )
    assert r.status_code == 201 and r.json()["email_delivery"] == "queued"
    token = r.json()["token"]
    assert r.json()["delivery"] == "link"  # still shown on screen too
    assert mailbox.deliver() == 1
    (msg,) = mailbox.to("cara@example.com")
    assert any(link.endswith(f"/invite/{token}") for link in mailbox.links(msg))
    assert "Studio admin" in mailbox.text(msg)
    assert _rows(db)[0].body is None  # the one-time link no longer sits in the database


def test_without_a_mail_server_the_invitation_says_so_and_queues_nothing(client, owner, db):
    org = org_of(client)
    r = client.post(
        f"/api/workspaces/{org}/invitations", json={"email": "cara@example.com", "role": "admin"}
    )
    assert r.status_code == 201 and r.json()["email_delivery"] == "not_configured"
    assert _rows(db) == []


def test_invitation_mail_is_capped_per_workspace_per_day(client, owner, mailbox, monkeypatch):
    monkeypatch.setattr(get_settings(), "mail_invitations_per_org_per_day", 2)
    org = org_of(client)
    seen = []
    for i in range(3):
        r = client.post(
            f"/api/workspaces/{org}/invitations",
            json={"email": f"p{i}@example.com", "role": "photographer"},
        )
        assert r.status_code == 201
        seen.append(r.json()["email_delivery"])
    assert seen == ["queued", "queued", "limit_reached"]


# ---- notification copies ------------------------------------------------------------------------
def _prefs(c, **body):
    r = c.patch("/api/account/preferences", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def test_preferences_expose_the_e_mail_choices_and_their_defaults(client, owner, mailbox):
    p = client.get("/api/account/preferences").json()
    assert p["email_configured"] is True
    assert p["email"] == {
        "team": True,
        "uploads": False,
        "system": True,
        "guests": True,
        "proofing": True,  # Phase 16: a client submitted their selection
        "rsvp": False,  # Phase 17: a popular invitation would fill the inbox
        "crm": True,  # Phase 19: studio staff want to hear about new enquiries and late invoices
        "billing": True,  # Phase 22: receipts, failed payments, a suspended workspace (confirmed addresses only)
    }
    # the portal lists the keys and shows the labels: an object (code -> label), never a list
    assert isinstance(p["categories"], dict)
    assert set(p["categories"]) == {"team", "uploads", "system", "guests", "proofing", "rsvp", "crm", "billing"}
    assert all(isinstance(label, str) and label for label in p["categories"].values())
    assert _prefs(client, email={"uploads": True})["email"]["uploads"] is True
    assert (
        client.patch("/api/account/preferences", json={"email": {"nope": True}}).status_code == 422
    )


def test_a_team_notification_is_copied_by_e_mail_unless_switched_off(make_client, mailbox):
    owner, org, members = team_of(make_client, roles=("admin",))
    admin, info = members["admin"]
    # the admin is told when somebody joins; the default is "also e-mail me"
    other = make_client()
    other_info = register(other)
    inv = owner.post(
        f"/api/workspaces/{org}/invitations",
        json={"email": other_info["email"], "role": "photographer"},
    ).json()
    other.post(f"/api/invitations/{inv['token']}/accept")  # -> "team.joined" to owner + admin
    while mailbox.deliver():  # since Phase 22 each registration queues a confirmation mail too: send them all
        pass
    assert any("joined" in m["Subject"] for m in mailbox.to(info["email"]))
    before = len(mailbox.to(info["email"]))
    _prefs(admin, email={"team": False})
    third = make_client()
    third_info = register(third)
    inv = owner.post(
        f"/api/workspaces/{org}/invitations",
        json={"email": third_info["email"], "role": "photographer"},
    ).json()
    third.post(f"/api/invitations/{inv['token']}/accept")
    while mailbox.deliver(now=datetime.now(UTC) + timedelta(minutes=5)):
        pass
    assert len(mailbox.to(info["email"])) == before  # opted out of the copy ...
    n = admin.get("/api/notifications").json()
    assert any(i["kind"] == "team.joined" for i in n["items"])  # ... but the in-app one remains


def test_turning_a_category_off_in_app_also_stops_its_e_mail(make_client, mailbox):
    owner, org, members = team_of(make_client, roles=("admin",))
    admin, info = members["admin"]
    _prefs(admin, notifications={"team": False})
    c = make_client()
    ci = register(c)
    inv = owner.post(
        f"/api/workspaces/{org}/invitations", json={"email": ci["email"], "role": "photographer"}
    ).json()
    c.post(f"/api/invitations/{inv['token']}/accept")
    mailbox.deliver()
    assert not [m for m in mailbox.to(info["email"]) if "joined" in m["Subject"]]


def test_no_e_mail_copies_are_queued_when_mail_is_not_configured(make_client, db):
    owner, org, _members = team_of(make_client, roles=("admin",))
    c = make_client()
    ci = register(c)
    inv = owner.post(
        f"/api/workspaces/{org}/invitations", json={"email": ci["email"], "role": "photographer"}
    ).json()
    c.post(f"/api/invitations/{inv['token']}/accept")
    assert _rows(db) == []


# ---- the e-mail status card -----------------------------------------------------------------------
def test_the_status_card_is_honest_and_admin_only(make_client, mailbox, monkeypatch):
    owner, org, members = team_of(make_client, roles=("photographer",))
    s = owner.get(f"/api/workspaces/{org}/email").json()
    assert s["configured"] is True and s["from_address"] == "noreply@example.com"
    assert "mail.example.com" not in str(s)  # the server's name is not shown
    assert members["photographer"][0].get(f"/api/workspaces/{org}/email").status_code == 403
    assert make_client().get(f"/api/workspaces/{org}/email").status_code in (401, 404)
    monkeypatch.setattr(get_settings(), "smtp_host", "")
    s = owner.get(f"/api/workspaces/{org}/email").json()
    assert s["configured"] is False and "AFM_SMTP_HOST" in s["problem"]
    r = owner.post(f"/api/workspaces/{org}/email/test")
    assert r.status_code == 202 and r.json()["result"] == "not_configured"


def test_the_test_e_mail_goes_to_the_caller_and_the_card_shows_the_real_outcome(
    client, owner, mailbox, db
):
    org = org_of(client)
    r = client.post(f"/api/workspaces/{org}/email/test")
    assert r.status_code == 202 and r.json()["result"] == "queued"
    assert client.get(f"/api/workspaces/{org}/email").json()["last_test"]["state"] == "queued"
    mailbox.deliver()
    last = client.get(f"/api/workspaces/{org}/email").json()
    assert last["last_test"]["state"] == "sent" and last["sent_24h"] == 1
    assert [m["To"] for m in mailbox.messages] == [me(client)["email"]]
    # a failing server shows up as a code, not as the provider's text
    db.execute(text("UPDATE outbound_message SET created_at = now() - interval '1 minute'"))
    db.commit()
    mailbox.fail_with = mailer.MailError("smtp_auth")
    assert client.post(f"/api/workspaces/{org}/email/test").json()["result"] == "queued"
    mailbox.deliver()
    last = client.get(f"/api/workspaces/{org}/email").json()["last_test"]
    assert (last["state"], last["failure_code"]) == ("queued", "smtp_auth")  # will be retried


def test_test_e_mails_are_rate_limited(client, owner, mailbox, db):
    org = org_of(client)
    codes = []
    for _ in range(7):
        codes.append(client.post(f"/api/workspaces/{org}/email/test").status_code)
        db.execute(text("UPDATE outbound_message SET created_at = now() - interval '1 hour'"))
        db.commit()
    assert codes[:5] == [202] * 5 and 429 in codes[5:]


# ---- backlog fixes --------------------------------------------------------------------------------
def test_assignment_changes_show_under_the_team_filter_of_the_activity_log(make_client):
    owner, _org, members = team_of(make_client, roles=("collaborator",))
    ev = new_event(owner)
    member_id = me(members["collaborator"][0])["id"]
    r = owner.post(f"/api/events/{ev['id']}/team", json={"user_id": member_id})
    assert r.status_code == 201, r.text
    team = owner.get("/api/activity?category=team").json()["items"]
    assert any(i["action"] == "event.assign" for i in team)


def test_a_blocked_upload_is_written_to_the_activity_log(client, owner, session_factory):
    from app import worker
    from app.models import MediaAsset
    from tests.guest_support import add_photo

    ev = new_event(client)
    aid = add_photo(client, ev["id"], [0])
    with session_factory() as s:
        a = s.get(MediaAsset, aid)
        a.status, a.failure_code = "quarantined", "malware_detected"
        s.commit()
        worker._notify_asset_problem(s, a.id)
    rows = client.get(f"/api/activity?event_id={ev['id']}&category=photos").json()["items"]
    hit = [i for i in rows if i["action"] == "asset.quarantined"]
    assert hit and hit[0]["decision"] == "deny"
