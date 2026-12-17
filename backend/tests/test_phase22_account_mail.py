"""Phase 22 (P14-2): confirming an e-mail address and resetting a forgotten password.

The mail server is the test `mailbox`; nothing is ever sent. All addresses are @example.com."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from app import mailtokens
from app.config import get_settings
from app.models import AuditEvent, User, UserSession
from tests.conftest import PASSWORD, Mailbox, register
from tests.crm_support import loose_limits
from tests.test_phase22_billing import buy_and_pay, org_of

NEW_PASSWORD = "A-brand-new-passphrase-42"


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "billing_provider", "fake")
    loose_limits(monkeypatch, "auth.forgot", "auth.forgot_address", "auth.reset", "auth.verify",
                 "auth.verify_send", "billing.edit", "billing.webhook", "billing.invoice")  # fmt: skip


def token_in(msg) -> str:
    link = next(x for x in Mailbox.links(msg) if "#token=" in x)
    return link.split("#token=", 1)[1]


def user_of(db, email) -> User:
    db.expire_all()
    return db.scalar(select(User).where(User.email == email))


# ---- confirming the address -------------------------------------------------------------------------
def test_registering_sends_a_confirmation_that_confirms_once(client, mailbox, db):
    info = register(client, "new.person@example.com")
    assert client.get("/api/auth/me").json()["email_verified"] is False
    assert mailbox.deliver() >= 1
    [msg] = mailbox.to("new.person@example.com")
    assert "confirm" in msg["Subject"].lower() and "/verify-email#token=" in Mailbox.text(msg)
    tok = token_in(msg)
    anon = client.__class__(client.app)
    assert anon.post("/api/auth/verify-email", json={"token": tok}).json() == {"status": "verified"}
    assert user_of(db, info["email"]).email_verified_at is not None
    assert client.get("/api/auth/me").json()["email_verified"] is True
    assert anon.post("/api/auth/verify-email", json={"token": tok}).status_code == 200  # harmless to repeat
    assert client.post("/api/auth/verify-email/send").json() == {"status": "already_verified"}


def test_a_confirmation_link_must_be_genuine_current_and_for_this_address(client, db):
    info = register(client, "a.person@example.com")
    u = user_of(db, info["email"])
    anon = client.__class__(client.app)
    good = mailtokens.sign_timed("verify", u.id, 3600, extra=u.email)
    old = mailtokens.sign_timed("verify", u.id, 3600, extra=u.email, now=datetime.now(UTC) - timedelta(hours=3))
    elsewhere = mailtokens.sign_timed("verify", u.id, 3600, extra="other@example.com")
    as_reset = mailtokens.sign_timed("reset", u.id, 3600, extra=u.email)
    for bad in (old, elsewhere, as_reset, good[:-3] + "AAA", "not-a-token-at-all", "x" * 40):
        assert anon.post("/api/auth/verify-email", json={"token": bad}).status_code == 400, bad
    assert user_of(db, info["email"]).email_verified_at is None
    assert anon.post("/api/auth/verify-email", json={"token": good}).status_code == 200


def test_resending_the_confirmation_is_rate_limited_per_address_not_spammy(client, mailbox):
    register(client, "resend@example.com")
    assert client.post("/api/auth/verify-email/send").json()["status"] in ("queued", "throttled", "duplicate", "skipped")
    assert mailbox.deliver() >= 1
    count = len(mailbox.to("resend@example.com"))
    client.post("/api/auth/verify-email/send")
    client.post("/api/auth/verify-email/send")
    mailbox.deliver()
    assert len(mailbox.to("resend@example.com")) == count  # a minute's gap between two sends to one address


def test_without_a_mail_server_the_portal_is_told_so(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "smtp_host", "")
    register(client)
    r = client.post("/api/auth/verify-email/send")
    assert r.status_code == 200 and r.json()["mail_configured"] is False


# ---- forgotten password -----------------------------------------------------------------------------
def test_asking_for_a_reset_gives_the_same_answer_for_every_address(client, mailbox, monkeypatch):
    register(client, "known@example.com")
    anon = client.__class__(client.app)
    a = anon.post("/api/auth/forgot-password", json={"email": "known@example.com"})
    b = anon.post("/api/auth/forgot-password", json={"email": "nobody@example.com"})
    assert a.status_code == b.status_code == 200 and a.json() == b.json() == {"status": "ok", "mail_configured": True}
    mailbox.deliver()
    assert any("reset" in m["Subject"].lower() for m in mailbox.to("known@example.com"))
    assert mailbox.to("nobody@example.com") == []
    assert anon.post("/api/auth/forgot-password", json={"email": "not an address"}).status_code == 422
    monkeypatch.setattr(get_settings(), "smtp_host", "")
    off = anon.post("/api/auth/forgot-password", json={"email": "known@example.com"}).json()
    assert off == {"status": "ok", "mail_configured": False}  # honest about not sending, same for everyone


def test_a_reset_changes_the_password_once_and_signs_everything_out(client, make_client, mailbox, db):
    info = register(client, "forgetful@example.com")
    other_browser = make_client()
    assert other_browser.post("/api/auth/login", json={"email": info["email"], "password": PASSWORD}).status_code == 200
    anon = make_client()
    anon.post("/api/auth/forgot-password", json={"email": info["email"]})
    mailbox.deliver()
    msg = next(m for m in mailbox.to(info["email"]) if "reset" in m["Subject"].lower())
    tok = token_in(msg)
    short = anon.post("/api/auth/reset-password", json={"token": tok, "new_password": "short"})
    assert short.status_code == 422  # a bad password does not burn the link
    assert anon.post("/api/auth/reset-password", json={"token": tok, "new_password": NEW_PASSWORD}).status_code == 204
    assert anon.post("/api/auth/reset-password", json={"token": tok, "new_password": NEW_PASSWORD + "x"}).status_code == 400
    assert client.get("/api/auth/me").status_code == 401 and other_browser.get("/api/auth/me").status_code == 401
    u = user_of(db, info["email"])
    assert u.email_verified_at is not None  # the link reached the inbox
    live = db.scalars(select(UserSession).where(UserSession.user_id == u.id, UserSession.revoked_at.is_(None))).all()
    assert live == []
    fresh = make_client()
    assert fresh.post("/api/auth/login", json={"email": info["email"], "password": PASSWORD}).status_code == 401
    assert fresh.post("/api/auth/login", json={"email": info["email"], "password": NEW_PASSWORD}).status_code == 200
    actions = [a.action for a in db.scalars(select(AuditEvent).where(AuditEvent.action.like("user.%")))]
    assert "user.password_reset" in actions and "user.reset_requested" in actions
    blob = " ".join(str(a.meta) for a in db.scalars(select(AuditEvent)))
    assert tok not in blob and NEW_PASSWORD not in blob


def test_a_reset_link_expires_and_is_not_a_confirmation_link(client, db):
    info = register(client, "late@example.com")
    u = user_of(db, info["email"])
    anon = client.__class__(client.app)
    fp = __import__("hashlib").sha256(u.password_hash.encode()).hexdigest()[:16]
    stale = mailtokens.sign_timed("reset", u.id, 3600, extra=fp, now=datetime.now(UTC) - timedelta(hours=2))
    wrong_kind = mailtokens.sign_timed("verify", u.id, 3600, extra=fp)
    for bad in (stale, wrong_kind):
        assert anon.post("/api/auth/reset-password", json={"token": bad, "new_password": NEW_PASSWORD}).status_code == 400
    assert user_of(db, info["email"]).password_hash == u.password_hash


def test_a_deactivated_account_cannot_reset(client, db):
    info = register(client, "gone@example.com")
    u = user_of(db, info["email"])
    fp = __import__("hashlib").sha256(u.password_hash.encode()).hexdigest()[:16]
    tok = mailtokens.sign_timed("reset", u.id, 3600, extra=fp)
    u.is_active = False
    db.commit()
    anon = client.__class__(client.app)
    assert anon.post("/api/auth/reset-password", json={"token": tok, "new_password": NEW_PASSWORD}).status_code == 400


# ---- billing mail goes only to a confirmed address ---------------------------------------------------
def test_billing_mail_waits_for_a_confirmed_address(client, mailbox, db, monkeypatch):
    monkeypatch.setattr(get_settings(), "new_workspace_plan", "pinhole")
    info = register(client, "payer@example.com")
    mailbox.deliver()
    mailbox.messages.clear()
    buy_and_pay(client, org_of(client), plan="lens", cycle="monthly")
    mailbox.deliver()
    assert [m for m in mailbox.to(info["email"]) if "payment" in m["Subject"].lower()] == []  # not confirmed yet
    assert any(n["title"] for n in client.get("/api/notifications").json()["items"])  # the bell still tells them
    u = user_of(db, info["email"])
    u.email_verified_at = datetime.now(UTC)
    db.commit()
    buy_and_pay(client, org_of(client), plan="lens", cycle="monthly")
    buy_and_pay(client, org_of(client), plan="lens", cycle="monthly")  # straight after: its receipt is not held back
    mailbox.deliver()
    receipts = [m for m in mailbox.to(info["email"]) if "payment" in m["Subject"].lower()]
    assert len(receipts) == 2
