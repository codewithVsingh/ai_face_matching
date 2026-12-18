"""22.2: changing the address, deleting an account or a workspace (with undo), handing a workspace
over, one-time codes, administrator safety, guest privacy requests and retention. All addresses are
synthetic (@example.com)."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import func, select, text

from app import account, privacy, reconcile, retention, totp, workspace_lifecycle
from app.config import get_settings
from app.models import (
    BillingInvoice,
    Event,
    FaceEmbedding,
    FaceSuppression,
    GuestSubscription,
    MediaAsset,
    Membership,
    Organization,
    PrivacyRequest,
    User,
)
from tests.conftest import PASSWORD, new_event, register
from tests.crm_support import loose_limits
from tests.guest_support import add_photo, create_grant, enter, selfie
from tests.test_phase8_workspace import org_of

LIMITS = (
    "account.security", "auth.email_link", "privacy.request", "guest.mail_link", "admin.read",
    "admin.write", "guest.alert", "guest.alert_ip", "guest.alert_address",
)  # fmt: skip


@pytest.fixture(autouse=True)
def _limits(monkeypatch):
    loose_limits(monkeypatch, *LIMITS)


def token_in(mailbox, address: str, path: str) -> str:
    """The token of the newest link to `path` mailed to the address."""
    mailbox.deliver()
    for msg in reversed(mailbox.to(address)):
        for link in mailbox.links(msg):
            if path in link:
                return link.split("token=", 1)[1]
    raise AssertionError(f"no {path} link for {address}")


def _files(storage) -> list[str]:
    """Every file the local store holds."""
    return [str(p) for p in storage.root.rglob("*") if p.is_file()]


def me(client):
    return client.get("/api/auth/me")


def login(client, email: str, password: str = PASSWORD, **extra):
    return client.post("/api/auth/login", json={"email": email, "password": password, **extra})


# ---- changing the address -------------------------------------------------------------------------
def test_an_address_cannot_be_changed_without_a_mail_server(client, owner):
    r = client.post("/api/auth/email", json={"current_password": PASSWORD, "new_email": "new@example.com"})
    assert r.status_code == 503 and r.json()["detail"]["code"] == "mail_not_configured"


def test_address_change_needs_the_link_and_can_be_undone(client, owner, make_client, mailbox):
    old, new = owner["email"], "moved@example.com"
    bad = client.post("/api/auth/email", json={"current_password": "wrong password!", "new_email": new})
    assert bad.status_code == 400
    assert client.post("/api/auth/email", json={"current_password": PASSWORD, "new_email": new}).status_code == 202
    assert client.get("/api/auth/security").json()["pending_email"] == new
    assert me(client).json()["email"] == old  # nothing changes until the new inbox is used

    token = token_in(mailbox, new, "/confirm-email")
    anon = make_client()
    assert anon.post("/api/auth/email/confirm", json={"token": token}).status_code == 200
    assert anon.post("/api/auth/email/confirm", json={"token": token}).status_code == 400  # once
    assert me(client).status_code == 401  # signed out everywhere
    assert login(make_client(), old).status_code == 401
    assert login(make_client(), new).status_code == 200

    # the old address stays reserved while it can still undo the change
    taken = make_client().post(
        "/api/auth/register", json={"email": old, "password": PASSWORD, "display_name": "Someone"}
    )
    assert taken.status_code == 409

    undo = token_in(mailbox, old, "/undo-email-change")
    assert anon.post("/api/auth/email/undo", json={"token": undo}).status_code == 200
    # the address is back and the password the intruder knew no longer works
    assert login(make_client(), old).status_code == 401
    assert login(make_client(), new).status_code == 401
    assert make_client().post("/api/auth/forgot-password", json={"email": old}).status_code == 200


def test_the_current_address_can_stop_a_change(client, owner, make_client, mailbox):
    client.post("/api/auth/email", json={"current_password": PASSWORD, "new_email": "intruder@example.com"})
    stop = token_in(mailbox, owner["email"], "/cancel-email-change")
    confirm = token_in(mailbox, "intruder@example.com", "/confirm-email")
    anon = make_client()
    assert anon.post("/api/auth/email/cancel", json={"token": stop}).status_code == 200
    assert anon.post("/api/auth/email/confirm", json={"token": confirm}).status_code == 400
    assert me(client).status_code == 401
    assert login(make_client(), owner["email"]).status_code == 200


# ---- deleting an account --------------------------------------------------------------------------
def add_member(owner_client, make_client, db, role="photographer"):
    member = make_client()
    info = register(member)
    org = org_of(owner_client)
    db.add(Membership(org_id=org, user_id=info["id"], role=role))
    db.commit()
    return member, info


def test_the_only_owner_must_hand_over_first(client, owner, make_client, db):
    org = org_of(client)
    refused = client.post("/api/auth/delete-account", json={"current_password": PASSWORD})
    assert refused.status_code == 409 and refused.json()["detail"]["code"] == "owns_workspaces"

    heir, heir_info = add_member(client, make_client, db)
    url = f"/api/workspaces/{org}/transfer-ownership"
    assert heir.post(url, json={"current_password": PASSWORD, "user_id": owner["id"]}).status_code == 403
    assert client.post(url, json={"current_password": PASSWORD, "user_id": heir_info["id"]}).status_code == 204
    roles = dict(db.execute(select(Membership.user_id, Membership.role).where(Membership.org_id == org)).all())
    assert sorted(roles.values()) == ["admin", "owner"]
    assert client.post("/api/auth/delete-account", json={"current_password": PASSWORD}).status_code == 200


def test_account_deletion_can_be_undone_and_then_removes_the_person(client, make_client, db, mailbox):
    boss = make_client()
    register(boss)
    member, info = add_member(boss, make_client, db)
    # the member has their own (empty) studio too: delete it first
    own = next(m for m in me(member).json()["memberships"] if m["role"] == "owner")
    assert member.post(
        f"/api/workspaces/{own['org_id']}/delete",
        json={"current_password": PASSWORD, "confirm_name": own["org_name"]},
    ).status_code == 200

    asked = member.post("/api/auth/delete-account", json={"current_password": PASSWORD})
    assert asked.status_code == 200 and me(member).json()["deletion_due_at"]
    assert member.post("/api/auth/delete-account/cancel").status_code == 204
    assert me(member).json()["deletion_due_at"] is None

    member.post("/api/auth/delete-account", json={"current_password": PASSWORD})
    assert account.sweep(db) == {"deleted": 0, "held": 0}  # not due yet
    assert account.sweep(db, now=datetime.now(UTC) + timedelta(days=15)) == {"deleted": 1, "held": 0}
    gone = db.get(User, info["id"])
    db.refresh(gone)
    assert gone.email.endswith("@deleted.invalid") and gone.display_name == "Deleted account"
    assert not gone.is_active and gone.deleted_at is not None
    assert db.scalar(select(func.count()).where(Membership.user_id == gone.id)) == 0
    assert me(member).status_code == 401 and login(make_client(), info["email"]).status_code == 401
    register(make_client(), info["email"])  # the address is free again


# ---- deleting a workspace -------------------------------------------------------------------------
def test_workspace_deletion_closes_the_gallery_then_removes_it_and_keeps_invoices(
    client, owner, make_client, db, storage, process
):
    org = org_of(client)
    event = new_event(client, "Closing Gala")
    add_photo(client, event["id"], [1])
    process()
    grant = create_grant(client, event["id"])
    db.add(BillingInvoice(org_id=org, series="INV", state="open", kind="manual", lines=[], subtotal_paise=100,
                          total_paise=100, supplier={}, customer={}, purchase={}))
    db.commit()
    guest = make_client()
    assert enter(guest, grant).status_code == 200

    name = client.get(f"/api/workspaces/{org}").json()["name"]
    url = f"/api/workspaces/{org}/delete"
    assert client.post(url, json={"current_password": PASSWORD, "confirm_name": "nope"}).status_code == 422
    assert client.post(url, json={"current_password": PASSWORD, "confirm_name": name}).status_code == 200
    assert enter(make_client(), grant).status_code == 404  # closed at once
    assert guest.get("/api/guest/session").status_code == 401
    refused = client.post("/api/events", json={"name": "Too late"})
    assert refused.status_code == 402 and refused.json()["detail"]["code"] == "workspace_closing"

    assert client.post(url + "/cancel").status_code == 204
    assert enter(make_client(), grant).status_code == 200

    client.post(url, json={"current_password": PASSWORD, "confirm_name": name})
    keys = _files(storage)
    assert keys
    due = datetime.now(UTC) + timedelta(days=15)
    assert workspace_lifecycle.sweep(db, storage, now=due) == {"deleted": 1}
    db.expire_all()
    row = db.get(Organization, org)
    assert row.deleted_at is not None and row.name == "Deleted workspace"
    assert db.scalar(select(func.count()).select_from(Event).where(Event.org_id == org)) == 0
    assert db.scalar(select(func.count()).select_from(MediaAsset).where(MediaAsset.org_id == org)) == 0
    assert db.scalar(select(func.count()).select_from(BillingInvoice).where(BillingInvoice.org_id == org)) == 1
    assert not _files(storage)
    assert me(client).json()["memberships"] == []


# ---- one-time codes -------------------------------------------------------------------------------
def test_totp_matches_the_published_test_vector_and_refuses_a_replay():
    secret = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"  # RFC 6238 appendix B
    assert totp.code_at(secret, 59 // 30) == "287082"
    step = totp.verify(secret, "287082", now=59)
    assert step == 1
    assert totp.verify(secret, "287082", last_step=step, now=59) is None


def test_sign_in_needs_the_code_and_a_recovery_code_works_once(client, owner, make_client):
    setup = client.post("/api/auth/totp/setup", json={"current_password": PASSWORD}).json()
    assert setup["otpauth_uri"].startswith("otpauth://totp/EventLens:")
    now_code = lambda: totp.code_at(setup["secret"], totp.current_step())
    codes = client.post("/api/auth/totp/enable", json={"code": now_code()}).json()["recovery_codes"]
    assert len(codes) == totp.RECOVERY_CODES
    assert me(client).json()["totp_enabled"] is True

    asked = login(make_client(), owner["email"])
    assert asked.status_code == 401 and asked.json()["detail"]["code"] == "totp_required"
    assert login(make_client(), owner["email"], code="123456").json()["detail"]["code"] == "totp_invalid"
    assert login(make_client(), owner["email"], code=now_code()).status_code == 401  # used to switch it on
    assert login(make_client(), owner["email"], code=codes[0]).status_code == 200
    assert login(make_client(), owner["email"], code=codes[0]).status_code == 401
    assert client.get("/api/auth/security").json()["recovery_codes_left"] == totp.RECOVERY_CODES - 1
    off = client.post("/api/auth/totp/disable", json={"current_password": PASSWORD, "code": codes[1]})
    assert off.status_code == 204 and login(make_client(), owner["email"]).status_code == 200


# ---- administrator safety -------------------------------------------------------------------------
@pytest.fixture
def boss(make_client, db):
    c = make_client()
    info = register(c)
    db.execute(text("UPDATE app_user SET is_platform_admin = true WHERE email = :e"), {"e": info["email"]})
    db.commit()
    return c


def test_risky_admin_actions_ask_for_the_password_again(client, owner, boss, db, mailbox):
    url = f"/api/admin/users/{owner['id']}/account-type"
    body = {"account_type": "studio", "reason": "asked by phone"}
    db.execute(text("UPDATE user_session SET reauth_at = now() - interval '20 minutes'"))
    db.commit()
    stale = boss.post(url, json=body)
    assert stale.status_code == 403 and stale.json()["detail"]["code"] == "reauth_required"
    assert boss.get("/api/admin/overview").status_code == 200  # looking is still fine
    assert boss.post("/api/auth/reauth", json={"password": "not it at all"}).status_code == 400
    assert boss.post("/api/auth/reauth", json={"password": PASSWORD}).status_code == 204
    assert boss.post(url, json=body).status_code == 200
    mailbox.deliver()
    told = mailbox.to(owner["email"])
    assert any("account type to studio" in mailbox.text(m) for m in told)  # D20


def test_outside_development_an_admin_needs_one_time_codes(client, owner, boss, monkeypatch):
    monkeypatch.setattr(get_settings(), "env", "production")
    monkeypatch.setattr(get_settings(), "encryption_key", "k" * 40)
    r = boss.get("/api/admin/overview")
    assert r.status_code == 403 and r.json()["detail"]["code"] == "totp_setup_required"
    assert client.get("/api/admin/overview").status_code == 404  # still invisible to everyone else


# ---- guest privacy requests -----------------------------------------------------------------------
def test_remove_my_face_is_confirmed_by_mail_and_carried_out(
    client, owner, make_client, db, process, mailbox
):
    event = new_event(client, "Face Gala")
    assert client.patch(f"/api/events/{event['id']}", json={"face_search_enabled": True}).status_code == 200
    mine = [add_photo(client, event["id"], [1]), add_photo(client, event["id"], [1, 2])]
    other = add_photo(client, event["id"], [3])
    process()
    grant = create_grant(client, event["id"])
    guest = make_client()
    enter(guest, grant)
    assert selfie(guest, [1]).status_code == 200
    before = db.scalar(select(func.count()).select_from(FaceEmbedding))
    ask = {"kind": "remove_face", "email": "guest@example.com", "message": "Please remove me"}
    assert guest.post("/api/guest/privacy", json=ask).status_code == 202
    url = f"/api/events/{event['id']}/privacy-requests"
    assert client.get(url).json()["items"] == []  # nothing until the address is confirmed

    token = token_in(mailbox, "guest@example.com", "/privacy-request")
    assert make_client().post("/api/privacy/confirm", json={"token": token}).status_code == 200
    item = client.get(url).json()["items"][0]
    assert item["photos"] == 2 and item["kind"] == "remove_face"
    done = client.post(f"{url}/{item['id']}/resolve", json={"action": "done", "remove_faces": True, "note": "Done"})
    assert done.status_code == 200 and done.json()["open"] == 0
    db.expire_all()
    assert db.scalar(select(func.count()).select_from(FaceEmbedding)) == before - 2  # only this person's
    assert db.scalar(select(func.count()).select_from(FaceSuppression)) == 2
    assert set(db.scalars(select(FaceSuppression.asset_id).distinct()).all()) == {uuid.UUID(a) for a in mine}
    assert db.get(MediaAsset, other).faces_indexed == 1
    mailbox.deliver()
    assert any("carried out your request" in mailbox.text(m) for m in mailbox.to("guest@example.com"))
    assert privacy.sweep(db, now=datetime.now(UTC) + timedelta(days=31))["addresses"] == 1
    assert db.scalar(select(PrivacyRequest.email)) is None


def test_privacy_requests_without_a_mail_server_say_so(client, owner, make_client, db):
    event = new_event(client)
    grant = create_grant(client, event["id"])
    guest = make_client()
    enter(guest, grant)
    assert guest.get("/api/guest/privacy").json()["available"] is False
    r = guest.post("/api/guest/privacy", json={"kind": "copy", "email": "g@example.com"})
    assert r.status_code == 409 and db.scalar(select(func.count()).select_from(PrivacyRequest)) == 0


def test_an_unsubscribed_address_stays_gone_after_a_restore(client, owner, make_client, db, storage, mailbox):
    from app import mailtokens

    event = new_event(client)
    grant = create_grant(client, event["id"])
    guest = make_client()
    enter(guest, grant)
    assert guest.post("/api/guest/alerts", json={"email": "leaving@example.com"}).status_code == 202
    sub = db.scalar(select(GuestSubscription))
    saved = {c.name: getattr(sub, c.name) for c in GuestSubscription.__table__.columns}
    make_client().post("/api/guest/alerts/unsubscribe", json={"token": mailtokens.sign("unsub", sub.id)})
    db.expire_all()
    assert db.scalar(select(GuestSubscription)) is None
    # an older backup is restored: the row and no "already applied" mark
    db.add(GuestSubscription(**saved))
    db.execute(text("DELETE FROM register_applied"))
    db.commit()
    reconcile.reconcile(db, storage)
    db.expire_all()
    assert db.scalar(select(GuestSubscription)) is None


# ---- retention ------------------------------------------------------------------------------------
def test_old_events_are_archived_only_when_the_studio_chose_it(client, owner, db):
    org = org_of(client)
    event = new_event(client, "Long Ago")
    db.execute(text("UPDATE event SET event_date = :d"), {"d": date.today() - timedelta(days=400)})
    db.commit()
    assert retention.studio_sweep(db)["events_archived"] == 0  # keeping everything is the default
    url = f"/api/workspaces/{org}/retention"
    assert client.put(url, json={"archive_events_days": 5}).status_code == 422
    assert client.put(url, json={"archive_events_days": 365}).status_code == 200
    assert client.get(url).json()["archive_events_days"] == 365
    assert retention.studio_sweep(db)["events_archived"] == 1
    db.expire_all()
    assert db.get(Event, event["id"]).state == "archived"
