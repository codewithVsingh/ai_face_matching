"""22.3: codes by e-mail and SMS, phone numbers, web push, Brevo's calls and reports, sending clients
their links, monthly allowances and the do-not-send list. Nothing here reaches a real service: the
`fake` provider and a stand-in mailbox take every message. All addresses and numbers are made up."""

from __future__ import annotations

import io
import json
import re
import urllib.error
import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from sqlalchemy import select

from app import alerts, mailer, notifications, outbox, proofing_messages
from app.billing import catalog
from app.config import get_settings
from app.messaging import addresses, providers, push, suppression
from app.models import (
    GuestSubscription,
    Membership,
    Notification,
    OutboundMessage,
    Proofing,
    PushSubscription,
    Subscription,
    User,
)
from tests.conftest import new_event
from tests.crm_support import base, contact, issued, loose_limits
from tests.guest_support import add_photo, create_grant
from tests.test_phase8_workspace import org_of

LIMITS = (
    "account.security", "message.code", "message.code_ip", "message.send", "guest.mail_link",
    "guest.enter", "guest.alert", "guest.alert_ip", "messaging.webhook",
)  # fmt: skip
PHONE = "+919800000001"
REAL_SEND = mailer.send  # (every test replaces the real one so nothing is ever delivered)


@pytest.fixture(autouse=True)
def _setup(monkeypatch):
    loose_limits(monkeypatch, *LIMITS)
    s = get_settings()
    monkeypatch.setattr(s, "quiet_hours_start", 0)  # tests run at any hour
    monkeypatch.setattr(s, "quiet_hours_end", 0)
    providers.FAKE_SENT.clear()


@pytest.fixture
def texts(monkeypatch):
    """SMS and WhatsApp switched on, kept in memory."""
    s = get_settings()
    monkeypatch.setattr(s, "sms_provider", "fake")
    monkeypatch.setattr(s, "whatsapp_provider", "fake")
    return providers.FAKE_SENT


@pytest.fixture
def pushes(monkeypatch):
    sent: list[tuple[str, bytes, dict]] = []
    monkeypatch.setattr(push, "_post", lambda url, body, headers: sent.append((url, body, headers)))
    return sent


def deliver(session_factory, now=None) -> int:
    with session_factory() as s:
        return outbox.deliver_due(s, now=now)


def browser_keys() -> dict:
    key = ec.generate_private_key(ec.SECP256R1()).public_key()
    raw = key.public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    return {
        "endpoint": f"https://fcm.googleapis.com/fcm/send/{uuid.uuid4().hex}",
        "p256dh": push.b64(raw),
        "auth": push.b64(b"0123456789abcdef"),
    }


# ---- building blocks ------------------------------------------------------------------------------
def test_push_encryption_matches_the_published_example():
    """RFC 8291 section 5."""
    sender = ec.derive_private_key(
        int.from_bytes(push.unb64("yfWPiYE-n46HLnH0KqZOF1fJJU3MYrct3AELtAQ-oRw"), "big"), ec.SECP256R1()
    )
    body = push.encrypt(
        b"When I grow up, I want to be a watermelon",
        "BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4",
        "BTBZMqHH6r4Tts7J_aSIgg",
        salt=push.unb64("DGv6ra1nlYgDCS1FRnbzlw"),
        sender=sender,
    )
    assert push.b64(body) == (
        "DGv6ra1nlYgDCS1FRnbzlwAAEABBBP4z9KsN6nGRTbVYI_c7VJSPQTBtkgcy27mlmlMoZIIgDll6e3vCYLocInmYWAmS6Tlz"
        "AC8wEqKK6PBru3jl7A_yl95bQpu6cVPTpK4Mqgkf1CXztLVBSt2Ks3oZwbuwXPXLWyouBWLVWGNWQexSgSxsj_Qulcy4a-fN"
    )


def test_push_only_goes_to_known_push_services():
    assert push.allowed_endpoint("https://fcm.googleapis.com/fcm/send/abc")
    assert push.allowed_endpoint("https://web.push.apple.com/abc")
    assert push.allowed_endpoint("https://x.notify.windows.com/w/?token=a")
    for bad in (
        "http://fcm.googleapis.com/x", "https://127.0.0.1/x", "https://fcm.googleapis.com.evil.example/x",
        "https://user:pw@fcm.googleapis.com/x", "https://fcm.googleapis.com:8443/x", "",
    ):
        assert not push.allowed_endpoint(bad), bad


def test_phone_numbers_are_put_in_one_form():
    assert addresses.normalize_phone("98000 00001") == PHONE
    assert addresses.normalize_phone("098000-00001") == PHONE
    assert addresses.normalize_phone("+91 (98000) 00001") == PHONE
    assert addresses.normalize_phone("00919800000001") == PHONE
    assert addresses.normalize_phone("12345") is None and addresses.normalize_phone("call me") is None
    assert addresses.mask("sms", PHONE) == "+91******001"


def test_quiet_hours_hold_a_message_until_morning(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "quiet_hours_start", 21)
    monkeypatch.setattr(s, "quiet_hours_end", 9)
    monkeypatch.setattr(s, "messaging_utc_offset_minutes", 330)
    noon = datetime(2026, 12, 18, 6, 30, tzinfo=UTC)  # 12:00 in India
    late = datetime(2026, 12, 18, 17, 0, tzinfo=UTC)  # 22:30
    early = datetime(2026, 12, 18, 1, 0, tzinfo=UTC)  # 06:30
    assert outbox.after_quiet_hours(noon) == noon
    assert outbox.after_quiet_hours(late) == datetime(2026, 12, 19, 3, 30, tzinfo=UTC)
    assert outbox.after_quiet_hours(early) == datetime(2026, 12, 18, 3, 30, tzinfo=UTC)


def test_sms_says_not_set_up_until_it_is(owner, db):
    assert providers.problem("sms")
    assert outbox.enqueue(db, kind="x.y", channel="sms", to_phone=PHONE, body="hi") == "not_configured"


def test_brevo_calls_have_the_documented_shape_and_errors_become_codes(monkeypatch):
    s = get_settings()
    for name, value in (
        ("sms_provider", "brevo"), ("whatsapp_provider", "brevo"), ("brevo_api_key", "test-key"),
        ("sms_sender", "EVLENS"), ("whatsapp_sender", "919800000000"), ("whatsapp_templates", {"otp": 7}),
        ("mail_provider", "brevo"), ("mail_from_address", "noreply@example.com"),
    ):
        monkeypatch.setattr(s, name, value)
    calls = []

    class Reply(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def fake_open(request, timeout):
        calls.append((request.full_url, request.headers, json.loads(request.data)))
        return Reply(b'{"messageId": "m-1"}')

    monkeypatch.setattr(providers.urllib.request, "urlopen", fake_open)
    assert providers.send_sms(PHONE, "Hello") == "m-1"
    assert providers.send_whatsapp(PHONE, "otp", {"code": "123456"}) == "m-1"
    message = mailer.build_message(to="a@example.com", subject="Hi", body="Text", unsubscribe_url="https://x.example/u")
    assert REAL_SEND(message) == "m-1"
    (sms_url, headers, sms), (wa_url, _, wa), (mail_url, _, mail) = calls
    assert sms_url.endswith("/v3/transactionalSMS/send") and headers["Api-key"] == "test-key"
    assert sms == {"sender": "EVLENS", "recipient": "919800000001", "content": "Hello",
                   "type": "transactional", "unicodeEnabled": False}
    assert wa_url.endswith("/v3/whatsapp/sendMessage") and wa["templateId"] == 7
    assert wa["contactNumbers"] == ["919800000001"]
    assert mail_url.endswith("/v3/smtp/email") and mail["to"] == [{"email": "a@example.com"}]
    assert mail["headers"]["List-Unsubscribe"] == "<https://x.example/u>"
    assert providers.problem("whatsapp", "billing")  # no approved template for that kind

    def refused(request, timeout):
        raise urllib.error.HTTPError(request.full_url, 400, "no", {}, io.BytesIO(b'{"code":"not_enough_credits"}'))

    monkeypatch.setattr(providers.urllib.request, "urlopen", refused)
    with pytest.raises(mailer.MailError) as e:
        providers.send_sms(PHONE, "Hello")
    assert e.value.code == "no_credits" and not e.value.permanent


# ---- one-time codes -------------------------------------------------------------------------------
def _otp_link(client, make_client):
    ev = new_event(client)
    grant = create_grant(client, ev["id"], require_otp=True)
    return ev, grant, make_client()


def _ask(guest, grant, contact_):
    r = guest.post("/api/guest/otp/request", json={"token": grant["token"], "contact": contact_})
    assert r.status_code == 200, r.text
    return r.json()


def _enter(guest, grant, contact_, code, challenge):
    return guest.post(
        "/api/guest/enter",
        json={"token": grant["token"], "contact": contact_, "otp_code": code, "challenge_token": challenge},
    )


def test_a_guest_code_arrives_by_mail_and_works_once(client, owner, make_client, mailbox):
    _, grant, guest = _otp_link(client, make_client)
    asked = _ask(guest, grant, "guest@example.com")
    assert asked["channel"] == "email" and asked["test_otp"] is None
    mailbox.deliver()
    code = re.search(r"\b(\d{6})\b", mailbox.text(mailbox.to("guest@example.com")[-1])).group(1)
    assert _enter(guest, grant, "guest@example.com", code, asked["challenge_token"]).status_code == 200
    again = _enter(make_client(), grant, "guest@example.com", code, asked["challenge_token"])
    assert again.status_code in (401, 403) and again.json()["detail"]["code"] == "wrong_otp"


def test_a_guest_code_arrives_by_sms_and_guessing_is_limited(client, owner, make_client, texts, session_factory):
    _, grant, guest = _otp_link(client, make_client)
    asked = _ask(guest, grant, "98000 00001")
    assert asked["channel"] == "sms" and asked["contact"] == PHONE and asked["test_otp"] is None
    assert deliver(session_factory) == 1
    code = texts[-1]["text"].split()[0]
    wrong = "000000" if code != "000000" else "111111"
    for _ in range(5):
        assert _enter(guest, grant, PHONE, wrong, asked["challenge_token"]).status_code != 200
    assert _enter(guest, grant, PHONE, code, asked["challenge_token"]).status_code != 200  # tries used up


def test_without_any_channel_a_developer_machine_shows_the_code(client, owner, make_client):
    _, grant, guest = _otp_link(client, make_client)
    asked = _ask(guest, grant, "guest@example.com")
    assert asked["channel"] == "screen" and len(asked["test_otp"]) == 6


# ---- a person's own number and browsers -----------------------------------------------------------
def _confirm_phone(client, texts, session_factory, number=PHONE):
    r = client.post("/api/account/phone", json={"phone": number})
    assert r.status_code == 200, r.text
    assert r.json()["test_code"] is None
    deliver(session_factory)
    code = texts[-1]["text"].split()[0]
    return client.post(
        "/api/account/phone/confirm",
        json={"phone": number, "code": code, "challenge_token": r.json()["challenge_token"]},
    )


def test_a_number_is_proved_before_plan_notices_go_to_it(client, owner, texts, session_factory, db):
    assert client.patch("/api/account/channels", json={"sms": True}).status_code == 409
    assert _confirm_phone(client, texts, session_factory).json()["phone_verified"] is True
    assert client.patch("/api/account/channels", json={"sms": True}).json()["channels"]["sms"] is True
    user = db.scalar(select(User).where(User.email == owner["email"]))
    org = db.scalar(select(Membership.org_id).where(Membership.user_id == user.id))
    texts.clear()
    notifications.notify(db, org, [user.id], "billing.renewal", "Your plan renews soon", link="/app/subscription")
    notifications.notify(db, org, [user.id], "team.joined", "Somebody joined", link="/app/team")
    db.commit()
    deliver(session_factory)
    assert [m["channel"] for m in texts] == ["sms"] and "renews soon" in texts[0]["text"]


def test_browser_notifications_are_encrypted_and_dead_browsers_are_dropped(
    client, owner, pushes, session_factory, db, monkeypatch
):
    assert client.post("/api/account/push", json={**browser_keys(), "endpoint": "https://evil.example/push/abcdefgh"}).status_code == 422
    assert client.post("/api/account/push", json=browser_keys()).json()["browsers"] == 1
    user = db.scalar(select(User).where(User.email == owner["email"]))
    org = db.scalar(select(Membership.org_id).where(Membership.user_id == user.id))
    notifications.notify(db, org, [user.id], "team.joined", "Somebody joined", link="/app/team")
    db.commit()
    assert deliver(session_factory) == 1
    _url, body, headers = pushes[0]
    assert headers["Content-Encoding"] == "aes128gcm" and headers["Authorization"].startswith("vapid t=")
    assert b"Somebody joined" not in body

    def gone(*a):
        raise mailer.MailError("gone", permanent=True)

    monkeypatch.setattr(push, "_post", gone)
    notifications.notify(db, org, [user.id], "team.joined", "Another", link="/app/team")
    db.commit()
    deliver(session_factory)
    db.expire_all()
    assert db.scalar(select(PushSubscription)) is None
    assert db.scalar(select(Notification.id).limit(1))  # the in-app notice stays


def test_a_guest_can_be_told_of_new_photos_on_their_device(
    client, owner, make_client, process, pushes, session_factory, db
):
    ev = new_event(client)
    add_photo(client, ev["id"], [1])
    process()
    grant = create_grant(client, ev["id"])
    guest = make_client()
    entered = guest.post("/api/guest/enter", json={"token": grant["token"]})
    assert entered.json()["push_key"] == push.public_key()
    keys = browser_keys()
    assert guest.post("/api/guest/alerts/push", json=keys).status_code == 204
    add_photo(client, ev["id"], [2])
    process()
    later = datetime.now(UTC)
    for minutes in (1, 30):
        alerts.sweep(db, now=later + timedelta(minutes=minutes))
    assert deliver(session_factory, later + timedelta(minutes=31)) == 1 and pushes
    assert guest.post("/api/guest/alerts/push/stop", json={"endpoint": keys["endpoint"]}).status_code == 204
    assert db.scalar(select(GuestSubscription)) is None


# ---- sending clients their links ------------------------------------------------------------------
@pytest.fixture
def proofing(client, owner, process):
    ev = new_event(client)
    add_photo(client, ev["id"], [1])
    process()
    deadline = (datetime.now(UTC) + timedelta(days=10)).isoformat()
    p = client.post(
        f"/api/events/{ev['id']}/proofings",
        json={"title": "Album picks", "deadline_at": deadline, "auto_remind": True},
    ).json()
    c = client.post(
        f"/api/proofings/{p['id']}/clients",
        json={"name": "Asha", "email": "asha@example.com", "phone": "98000 00001"},
    ).json()
    return SimpleNamespace(event=ev, pid=p["id"], cid=c["id"], link=c["url"])


def _send(client, w, channel, kind="invite"):
    return client.post(f"/api/proofings/{w.pid}/clients/{w.cid}/send", json={"channel": channel, "kind": kind})


def test_a_client_gets_their_own_link_and_can_say_stop(client, proofing, mailbox, make_client):
    assert _send(client, proofing, "email").json()["result"] == "queued"
    assert _send(client, proofing, "email").json()["result"] == "too_soon"
    assert _send(client, proofing, "sms").json()["result"] == "not_configured"
    mailbox.deliver()
    message = mailbox.to("asha@example.com")[-1]
    links = mailbox.links(message)
    assert proofing.link in links
    stop = next(x for x in links if "stop-messages" in x).split("token=", 1)[1]
    assert make_client().post("/api/messaging/stop", json={"token": stop}).status_code == 204
    assert _send(client, proofing, "email", "reminder").json()["result"] == "suppressed"


def test_a_client_with_only_a_number_can_still_say_stop(client, proofing, texts, session_factory, make_client):
    client.patch(f"/api/proofings/{proofing.pid}/clients/{proofing.cid}", json={"email": None})
    texts.clear()
    assert _send(client, proofing, "sms").json()["result"] == "queued"
    deliver(session_factory)
    stop = texts[-1]["text"].split("Stop: ")[1].split("token=", 1)[1]
    assert make_client().post("/api/messaging/stop", json={"token": stop}).status_code == 204
    assert _send(client, proofing, "whatsapp").json()["result"] == "suppressed"


def test_the_plan_limits_text_messages_each_month(client, owner, proofing, texts, db):
    org = uuid.UUID(org_of(client))
    catalog.ensure_seeded(db)
    db.add(Subscription(org_id=org, plan_key="prime", state="active", overrides={"messages": 1}))  # proofing is a Prime feature since 22.5
    db.commit()
    assert _send(client, proofing, "sms").json()["result"] == "queued"
    assert _send(client, proofing, "whatsapp").json()["result"] == "over_allowance"
    seen = client.get(f"/api/workspaces/{org}/messages", params={"problems": "false"}).json()
    assert seen["allowance"] == 1 and seen["used"] == {"sms": 1, "whatsapp": 0}
    assert seen["items"][0]["to"] == "+91******001"


def test_reminders_go_once_and_the_studio_hears_when_the_deadline_passes(client, proofing, mailbox, db):
    soon = db.get(Proofing, uuid.UUID(proofing.pid)).deadline_at - timedelta(hours=24)
    assert proofing_messages.sweep(db, now=soon)["reminded"] == 1
    assert proofing_messages.sweep(db, now=soon + timedelta(hours=1))["reminded"] == 0
    after = db.get(Proofing, uuid.UUID(proofing.pid)).deadline_at + timedelta(minutes=1)
    assert proofing_messages.sweep(db, now=after)["noticed"] == 1
    assert proofing_messages.sweep(db, now=after + timedelta(hours=1))["noticed"] == 0
    assert db.scalar(select(Notification).where(Notification.kind == "proofing.deadline_passed"))


def test_a_document_is_sent_to_the_client(client, owner, mailbox):
    org = org_of(client)
    c = contact(client, org, phone=None)
    d = issued(client, org, c["id"], "quote")
    url = f"{base(org)}/docs/{d['id']}/send"
    assert client.post(url, json={"channel": "sms"}).status_code == 409  # no number
    r = client.post(url, json={"channel": "email"})
    assert r.json()["result"] == "queued", r.text
    mailbox.deliver()
    assert any("/d/" in x for x in mailbox.links(mailbox.to("asha@example.com")[-1]))
    assert client.get(f"{base(org)}/docs/{d['id']}").json()["sent_at"]


# ---- Brevo's reports ------------------------------------------------------------------------------
def test_reports_need_the_token_and_bounces_are_never_written_to_again(
    client, proofing, mailbox, make_client, monkeypatch, db
):
    hook = "/api/messaging/webhook/brevo"
    anon = make_client()
    assert anon.post(hook, json={}).status_code == 404  # no token set up: no such address
    monkeypatch.setattr(get_settings(), "brevo_webhook_token", "hook-token-123")
    assert anon.post(hook, json={}, headers={"Authorization": "Bearer nope"}).status_code == 401
    assert _send(client, proofing, "email").json()["result"] == "queued"
    mailbox.deliver()
    row = db.scalar(select(OutboundMessage).where(OutboundMessage.kind == "proofing.invite"))
    assert row.provider_message_id and row.body is None
    headers = {"Authorization": "Bearer hook-token-123"}
    report = {"event": "delivered", "email": "asha@example.com", "message-id": row.provider_message_id}
    assert anon.post(hook, json=report, headers=headers).status_code == 204
    db.expire_all()
    assert db.get(OutboundMessage, row.id).delivery == "delivered"
    bounce = {"event": "hard_bounce", "email": "asha@example.com", "message-id": row.provider_message_id}
    assert anon.post(hook, json=[bounce], headers=headers).status_code == 204
    db.expire_all()
    assert suppression.reason_for(db, "email", "asha@example.com") == "bounced"
    assert db.get(OutboundMessage, row.id).delivery == "bounced"
    assert suppression.blocks(db, "email", "asha@example.com", "account.reset")


def test_stop_by_sms_does_not_cut_off_account_messages(db):
    suppression.add(db, "sms", PHONE, "stopped")
    assert suppression.blocks(db, "sms", PHONE, "proofing.invite")
    assert not suppression.blocks(db, "sms", PHONE, "account.code")
