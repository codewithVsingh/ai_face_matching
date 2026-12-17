"""Phase 22: the platform administrator.

The flag is set only from the server command line, opens `/api/admin/*` and nothing else, and every change
needs a reason, is audited and is shown to the workspace owner. All data is synthetic (@example.com)."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from sqlalchemy import select, text

from app import cli
from app.billing import catalog
from app.config import get_settings
from app.models import AuditEvent, Organization, Plan, Subscription, User
from tests.conftest import PASSWORD, new_event, register
from tests.crm_support import loose_limits
from tests.guest_support import add_photo, upload
from tests.test_phase8_workspace import org_of
from tests.test_phase21_portfolio import go_live
from tests.test_phase22_billing import base as billing_base
from tests.test_phase22_billing import buy_and_pay
from tests.uploads.helpers import jpeg_bytes

LIMITS = ("billing.edit", "billing.webhook", "billing.invoice", "admin.read", "admin.write",
          "portfolio.enquiry_address", "portfolio.edit")  # fmt: skip


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "new_workspace_plan", "pinhole")
    monkeypatch.setattr(s, "billing_provider", "fake")
    loose_limits(monkeypatch, *LIMITS)


@pytest.fixture
def world(client, owner, make_client, db):
    """A studio owner (client) and a platform administrator (boss) who is not a member of the studio."""
    boss = make_client()
    info = register(boss)
    db.execute(text("UPDATE app_user SET is_platform_admin = true WHERE email = :e"), {"e": info["email"]})
    db.commit()
    return SimpleNamespace(boss=boss, owner=client, org=org_of(client), boss_email=info["email"])


def A(path: str = "") -> str:
    return f"/api/admin{path}"


# ---- who is an administrator -----------------------------------------------------------------------
def test_everyone_but_an_administrator_gets_a_plain_404(world, make_client):
    stranger = make_client()
    register(stranger)
    for c in (world.owner, stranger):
        assert c.get(A("/overview")).status_code == 404
        assert c.get(A(f"/workspaces/{world.org}")).status_code == 404
        assert c.post(A(f"/workspaces/{world.org}/suspend"), json={"reason": "no way"}).status_code == 404
        assert c.put(A("/settings"), json={"reason": "no way"}).status_code == 404
    assert make_client().get(A("/overview")).status_code == 401
    assert world.boss.get(A("/overview")).status_code == 200
    assert world.owner.get("/api/auth/me").json()["is_platform_admin"] is False
    assert world.boss.get("/api/auth/me").json()["is_platform_admin"] is True


def test_the_flag_opens_the_admin_api_and_nothing_else(world, db):
    ev = new_event(world.owner, "Private wedding")
    add_photo(world.owner, ev["id"], [1])
    boss = world.boss
    # no workspace route lets an administrator in: they are not a member, so these do not exist for them
    assert boss.get(f"/api/events/{ev['id']}").status_code == 404
    assert boss.get(f"/api/events/{ev['id']}/assets").status_code == 404
    assert boss.get(f"/api/workspaces/{world.org}/billing").status_code == 404
    assert boss.get(f"/api/workspaces/{world.org}/crm/leads").status_code in (403, 404)
    assert boss.get(f"/api/workspaces/{world.org}/portfolio").status_code in (403, 404)
    assert boss.get(f"/api/workspaces/{world.org}/team").status_code in (403, 404)
    me = boss.get("/api/auth/me").json()
    assert all(m["org_id"] != world.org for m in me["memberships"])
    # and what the admin API itself returns about a workspace is counts and business facts only
    d = boss.get(A(f"/workspaces/{world.org}")).json()
    assert d["photo_count"] == 1 and d["event_count"] == 1
    blob = json.dumps(d)
    assert "Private wedding" not in blob and "thumb" not in blob and "guest" not in blob.lower()
    assert d["owners"][0]["email"].endswith("@example.com")


def test_the_command_line_is_the_only_way_to_grant_or_revoke(client, owner, db, session_factory, capsys, monkeypatch):
    class _S:
        def __enter__(self_):
            self_.s = session_factory()
            return self_.s

        def __exit__(self_, *a):
            self_.s.close()

    monkeypatch.setattr("app.db.SessionLocal", lambda: _S())
    email = client.get("/api/auth/me").json()["email"]
    assert cli.main(["admin", "list"]) == 0 and email not in capsys.readouterr().out
    assert cli.main(["admin", "grant", "--email", "nobody@example.com"]) == 1
    assert cli.main(["admin", "grant", "--email", email.upper()]) == 0
    assert client.get(A("/overview")).status_code == 200  # the same session, no new login needed
    assert email in capsys.readouterr().out and cli.main(["admin", "list"]) == 0
    assert email in capsys.readouterr().out
    assert cli.main(["admin", "revoke", "--email", email]) == 0
    assert client.get(A("/overview")).status_code == 404
    db.expire_all()
    actions = [a.action for a in db.scalars(select(AuditEvent).where(AuditEvent.action.like("admin.%ed")))]
    assert actions.count("admin.granted") == 1 and actions.count("admin.revoked") == 1
    # nothing in the API or the account endpoints can set it
    assert client.patch("/api/auth/me", json={"is_platform_admin": True}).status_code in (404, 405, 422)
    assert client.post("/api/auth/register", json={"email": "sneaky@example.com", "password": PASSWORD,
                                                    "display_name": "Sneaky", "is_platform_admin": True}).status_code in (201, 422)
    db.expire_all()
    sneaky = db.scalar(select(User).where(User.email == "sneaky@example.com"))
    assert sneaky is None or sneaky.is_platform_admin is False


# ---- changing a workspace ---------------------------------------------------------------------------
def test_every_change_needs_a_reason(world):
    for path, body in (
        ("/plan", {"plan": "lens", "period_months": 1}),
        ("/limits", {"frames": 10}),
        ("/extend", {"days": 3}),
        ("/passes", {"sku": "single"}),
        ("/suspend", {}),
        ("/unsuspend", {}),
    ):
        r = world.boss.post(A(f"/workspaces/{world.org}{path}"), json=body)
        assert r.status_code == 422, (path, r.text)
        r = world.boss.post(A(f"/workspaces/{world.org}{path}"), json={**body, "reason": "  "})
        assert r.status_code == 422, path


def test_a_complimentary_plan_is_given_noted_and_shown_to_the_owner(world, db):
    r = world.boss.post(A(f"/workspaces/{world.org}/plan"),
                        json={"plan": "prime", "cycle": "annual", "period_months": 3, "reason": "Pilot with a school"})
    assert r.status_code == 200 and r.json()["plan_key"] == "prime"
    mine = world.owner.get(billing_base(world.org)).json()
    assert mine["current"]["plan_key"] == "prime" and mine["current"]["complimentary"] is True
    assert mine["limits"]["frames"] == 50000
    assert world.owner.get(billing_base(world.org) + "/invoices").json() == []  # a gift has no invoice
    acts = world.owner.get("/api/activity", params={"category": "studio"}).json()["items"]
    row = next(a for a in acts if a["action"] == "admin.plan_changed")
    assert row["actor"] == "Platform support"
    titles = [n["title"] for n in world.owner.get("/api/notifications").json()["items"]]
    assert "Your plan was changed by platform support" in titles
    # a paid plan must say for how long; a free one needs no period; Founders removes the row
    assert world.boss.post(A(f"/workspaces/{world.org}/plan"),
                           json={"plan": "lens", "reason": "no months"}).status_code == 422
    assert world.boss.post(A(f"/workspaces/{world.org}/plan"),
                           json={"plan": "nope", "reason": "unknown plan"}).status_code == 404
    world.boss.post(A(f"/workspaces/{world.org}/plan"), json={"plan": "founders", "reason": "back to founding"})
    db.expire_all()
    assert db.get(Subscription, org_uuid(world.org)) is None


def org_uuid(s):
    import uuid

    return uuid.UUID(s)


def test_limits_overrides_extend_and_passes(world, db):
    boss, org = world.boss, world.org
    r = boss.post(A(f"/workspaces/{org}/limits"), json={"frames": 5, "events": 9, "seats": 3, "reason": "goodwill"})
    assert r.status_code == 200 and r.json()["frame_limit"] == 5
    mine = world.owner.get(billing_base(org)).json()["limits"]
    assert mine == {"frames": 5, "events": 9, "seats": 3}
    boss.post(A(f"/workspaces/{org}/limits"), json={"clear": ["frames"], "reason": "reset"})
    assert world.owner.get(billing_base(org)).json()["limits"]["frames"] == 2000  # back to the plan's own
    bytes_ = boss.post(A(f"/workspaces/{org}/limits"), json={"storage_bytes": 123456, "reason": "more room"})
    assert bytes_.status_code == 200
    db.expire_all()
    assert db.get(Organization, org_uuid(org)).storage_quota_bytes == 123456
    assert boss.post(A(f"/workspaces/{org}/extend"), json={"days": 5, "reason": "x y z"}).status_code == 409  # Pinhole has no period
    boss.post(A(f"/workspaces/{org}/plan"), json={"plan": "lens", "cycle": "monthly", "period_months": 1, "reason": "gift"})
    before = world.owner.get(billing_base(org)).json()["current"]["period_end"]
    assert boss.post(A(f"/workspaces/{org}/extend"), json={"days": 10, "reason": "late payer"}).status_code == 200
    after = world.owner.get(billing_base(org)).json()["current"]["period_end"]
    assert after > before
    assert boss.post(A(f"/workspaces/{org}/passes"), json={"sku": "pack5", "reason": "goodwill"}).status_code == 201
    assert boss.post(A(f"/workspaces/{org}/passes"), json={"sku": "nope", "reason": "goodwill"}).status_code == 404
    assert len(world.owner.get(billing_base(org)).json()["passes"]) == 5
    # an override is the whole limit: add-on Frames are then neither added nor reported as included
    sub = db.get(Subscription, org_uuid(org))
    sub.extra_frames = 2
    db.commit()
    plain = world.owner.get(billing_base(org)).json()
    assert plain["current"]["extra_frames"] == 20000 and plain["limits"]["frames"] == 20000 + 20000
    boss.post(A(f"/workspaces/{org}/limits"), json={"frames": 7, "reason": "tight"})
    squeezed = world.owner.get(billing_base(org)).json()
    assert squeezed["limits"]["frames"] == 7 and squeezed["current"]["extra_frames"] == 0


def test_a_founding_workspace_cannot_be_given_limits_it_never_had(world):
    world.boss.post(A(f"/workspaces/{world.org}/plan"), json={"plan": "founders", "reason": "founding"})
    r = world.boss.post(A(f"/workspaces/{world.org}/limits"), json={"frames": 1, "reason": "try it"})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "founders"


def test_suspending_stops_adding_and_takes_the_public_page_offline_but_nothing_is_deleted(world, db, process):
    c = world.owner
    ev = new_event(c, "Kept")
    a = add_photo(c, ev["id"], [1])
    process()
    slug = go_live(c, world.org, [a])
    anon = c.__class__(c.app)
    assert anon.get(f"/api/portfolio/{slug}").status_code == 200
    r = world.boss.post(A(f"/workspaces/{world.org}/suspend"), json={"reason": "Chargeback dispute"})
    assert r.status_code == 200 and r.json()["suspended"] is True
    assert anon.get(f"/api/portfolio/{slug}").status_code == 404
    assert upload(c, ev["id"], jpeg_bytes(500), "n.jpg").status_code == 423
    assert c.get(f"/api/events/{ev['id']}/assets").json()["items"][0]["id"] == a  # still theirs to see
    assert c.get(billing_base(world.org)).json()["current"]["suspended"] is True
    world.boss.post(A(f"/workspaces/{world.org}/unsuspend"), json={"reason": "Resolved"})
    assert anon.get(f"/api/portfolio/{slug}").status_code == 200
    assert upload(c, ev["id"], jpeg_bytes(501), "n.jpg").status_code == 201
    db.expire_all()
    audits = {x.action: x for x in db.scalars(select(AuditEvent).where(AuditEvent.action.like("admin.%")))}
    assert audits["admin.suspended"].meta["reason"] == "Chargeback dispute"
    assert audits["admin.suspended"].actor_user_id is not None


# ---- money -----------------------------------------------------------------------------------------
def test_an_offline_payment_is_recorded_numbered_and_applied(world):
    boss, org = world.boss, world.org
    r = boss.post(A(f"/workspaces/{org}/record-payment"),
                  json={"kind": "subscription", "plan": "lens", "cycle": "annual", "reference": "NEFT 123456",
                        "reason": "Paid by bank transfer"})
    assert r.status_code == 201 and r.json()["state"] == "paid" and r.json()["number"].endswith("/000001")
    assert r.json()["paid_method"] == "offline"
    mine = world.owner.get(billing_base(org)).json()
    assert mine["current"]["plan_key"] == "lens" and mine["current"]["complimentary"] is False
    assert [i["number"] for i in world.owner.get(billing_base(org) + "/invoices").json()] == [r.json()["number"]]
    bad = boss.post(A(f"/workspaces/{org}/record-payment"),
                    json={"kind": "subscription", "reference": "NEFT 1", "reason": "missing choice"})
    assert bad.status_code == 422


def test_marking_a_waiting_order_paid_and_crediting_a_paid_one(world, db):
    boss, org = world.boss, world.org
    order = world.owner.post(billing_base(org) + "/checkout",
                             json={"kind": "subscription", "plan": "prime", "cycle": "monthly"}).json()
    inv_id = order["invoice"]["id"]
    r = boss.post(A(f"/invoices/{inv_id}/mark-paid"), json={"reference": "UPI 98", "reason": "Customer sent a screenshot"})
    assert r.status_code == 200 and r.json()["state"] == "paid" and r.json()["number"]
    assert boss.post(A(f"/invoices/{inv_id}/mark-paid"),
                     json={"reference": "UPI 98", "reason": "twice"}).status_code == 409
    cn = boss.post(A(f"/invoices/{inv_id}/credit-note"), json={"reason": "Refunded by bank"})
    assert cn.status_code == 201 and cn.json()["series"] == "CN" and cn.json()["number"].startswith("EL/CN/")
    assert cn.json()["credit_note_of"] == inv_id
    assert boss.post(A(f"/invoices/{inv_id}/credit-note"), json={"reason": "again"}).status_code == 409
    listed = boss.get(A("/invoices")).json()
    assert {i["series"] for i in listed["items"]} == {"INV", "CN"}
    assert world.owner.get(billing_base(org) + "/invoices").status_code == 200
    # a draft order that never was paid cannot be credited
    open_ = world.owner.post(billing_base(org) + "/checkout",
                             json={"kind": "subscription", "plan": "lens", "cycle": "monthly"}).json()
    assert boss.post(A(f"/invoices/{open_['invoice']['id']}/credit-note"), json={"reason": "not paid"}).status_code == 409


# ---- catalogue, settings, overview -------------------------------------------------------------------
def test_editing_the_catalogue_changes_new_orders_only(world, db):
    boss, org = world.boss, world.org
    first = buy_and_pay(world.owner, org, plan="lens", cycle="monthly")
    plans = {p["key"]: p for p in boss.get(A("/plans")).json()}
    assert plans["lens"]["prices"]["monthly"] == 29900
    r = boss.put(A("/plans/lens"), json={"name": "Lens", "frame_limit": 20000, "event_limit": None, "seat_limit": 1,
                                         "prices": {"monthly": 39900}, "active": True, "reason": "price test"})
    assert r.status_code == 200
    second = buy_and_pay(world.owner, org, plan="lens", cycle="monthly")
    assert first["subtotal_paise"] == 29900 and second["subtotal_paise"] == 39900
    again = world.owner.get(billing_base(org) + f"/invoices/{first['id']}").json()
    assert again["subtotal_paise"] == 29900  # an issued invoice never changes
    assert boss.put(A("/plans/lens"), json={"name": "Lens", "prices": {}, "active": True, "reason": "no price"}).status_code == 422
    assert boss.put(A("/plans/lens"), json={"name": "Lens", "prices": {"weekly": 5}, "active": True, "reason": "bad cycle"}).status_code == 422
    assert boss.put(A("/plans/nope"), json={"name": "N", "prices": {}, "reason": "unknown"}).status_code == 404
    db.expire_all()
    assert db.get(Plan, "lens").updated_by is not None
    assert catalog.FOUNDERS == "founders"


def test_supplier_settings_are_checked_and_reach_the_invoice(world):
    boss = world.boss
    bad = boss.put(A("/settings"), json={"supplier_gstin": "27AAPFU0939F1ZX", "reason": "typo"})
    assert bad.status_code == 422
    ok = boss.put(A("/settings"), json={"supplier_name": "EventLens Pvt Ltd", "supplier_gstin": "27AAPFU0939F1ZV",
                                         "supplier_address": "Pune", "grace_days": 5, "reason": "set up"})
    assert ok.status_code == 200
    assert boss.get(A("/settings")).json()["supplier_gstin"] == "27AAPFU0939F1ZV"
    inv = buy_and_pay(world.owner, world.org, plan="lens", cycle="monthly")
    assert inv["supplier"]["name"] == "EventLens Pvt Ltd" and inv["supplier"]["gstin"] == "27AAPFU0939F1ZV"


def test_overview_lists_and_the_webhook_log_hold_ids_only(world):
    boss = world.boss
    buy_and_pay(world.owner, world.org, plan="lens", cycle="monthly")
    o = boss.get(A("/overview")).json()
    assert o["workspaces"] >= 2 and o["by_plan"]["lens"] == 1 and o["paid_this_month_paise"] > 0
    assert o["gateway"]["provider"] == "fake" and "not accounting" in o["note"]
    found = boss.get(A("/workspaces"), params={"q": "User"}).json()
    assert found["items"] and all("owners" in w for w in found["items"])
    log = boss.get(A("/webhooks")).json()
    assert log and set(log[0]) == {"id", "provider", "event_id", "kind", "state", "note", "amount_paise",
                                   "received_at", "org_id"}
    assert "secret" not in json.dumps(log).lower()
    assert boss.get(A(f"/workspaces/{org_uuid('0' * 8 + '-0000-0000-0000-' + '0' * 12)}")).status_code == 404
