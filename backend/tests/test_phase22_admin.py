"""Phase 22: the platform administrator.

The flag is set only from the server command line, opens `/api/admin/*` and nothing else, and every change
needs a reason, is audited and is shown to the workspace owner. All data is synthetic (@example.com)."""

from __future__ import annotations

import io
import json
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from sqlalchemy import select, text

from app import cli, storage_capacity
from app.billing import catalog
from app.config import get_settings
from app.models import AuditEvent, Organization, OutboundMessage, Plan, Subscription, User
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
    assert o["workspaces"] >= 2 and o["by_plan"]["lens"] == 1
    assert o["paid_this_month_paise"] == 0  # a simulated payment is not money
    assert o["gateway"]["provider"] == "fake" and "not accounting" in o["note"]
    found = boss.get(A("/workspaces"), params={"q": "User"}).json()
    assert found["items"] and all("owners" in w for w in found["items"])
    log = boss.get(A("/webhooks")).json()
    assert log and set(log[0]) == {"id", "provider", "event_id", "kind", "state", "note", "amount_paise",
                                   "received_at", "org_id"}
    assert "secret" not in json.dumps(log).lower()
    assert boss.get(A(f"/workspaces/{org_uuid('0' * 8 + '-0000-0000-0000-' + '0' * 12)}")).status_code == 404


# ---- extended admin: users, access, utilisation, operations & audit ------------------------------------
def test_users_and_access_directory_and_actions(world, make_client, db):
    boss = world.boss
    owner_me = world.owner.get("/api/auth/me").json()
    owner_id = owner_me["id"]

    # Non-admins still get 404 on every new admin route
    for path in ("/users", f"/users/{owner_id}", "/operations", "/audit"):
        assert world.owner.get(A(path)).status_code == 404

    # Overview includes user & storage metrics
    ov = boss.get(A("/overview")).json()
    assert ov["users_total"] >= 2 and ov["users_active"] >= 2
    assert "storage_original_bytes" in ov and "workers_online" in ov

    # List & filter users
    listing = boss.get(A("/users"), params={"q": owner_me["email"], "role": "owner"}).json()
    assert listing["total"] == 1
    row = listing["items"][0]
    assert row["id"] == owner_id and "owner" in row["roles"]

    # Detail shows memberships and resolved effective permissions
    detail = boss.get(A(f"/users/{owner_id}")).json()
    assert len(detail["memberships"]) == 1
    mem = detail["memberships"][0]
    assert mem["role"] == "owner" and "events.create" in mem["effective_permissions"]

    # Change account type with mandatory reason
    assert boss.post(A(f"/users/{owner_id}/account-type"), json={"account_type": "studio", "reason": "a"}).status_code == 422
    changed = boss.post(A(f"/users/{owner_id}/account-type"), json={"account_type": "studio", "reason": "Upgraded to studio"})
    assert changed.status_code == 200 and changed.json()["can_create_workspace"] is True

    # Self-deactivation is refused; deactivating another user revokes active sessions immediately
    boss_id = boss.get("/api/auth/me").json()["id"]
    assert boss.post(A(f"/users/{boss_id}/status"), json={"is_active": False, "reason": "self test"}).status_code == 409

    assert boss.post(A(f"/users/{owner_id}/status"), json={"is_active": False, "reason": "Abuse check"}).status_code == 200
    assert world.owner.get("/api/auth/me").status_code == 401
    assert boss.post(A(f"/users/{owner_id}/status"), json={"is_active": True, "reason": "Cleared"}).status_code == 200

    # User admin actions + global audit feed record the changes
    u_detail = boss.get(A(f"/users/{owner_id}")).json()
    assert {a["action"] for a in u_detail["admin_actions"]} >= {
        "admin.user_account_type_changed", "admin.user_deactivated", "admin.user_reactivated",
    }
    audit_feed = boss.get(A("/audit"), params={"q": "Cleared"}).json()
    assert audit_feed["total"] >= 1 and audit_feed["items"][0]["reason"] == "Cleared"


def test_workspace_utilisation_filters_and_operations_privacy(world):
    boss = world.boss
    ev = new_event(world.owner, "Confidential Gala")
    add_photo(world.owner, ev["id"], [1])

    # Workspaces list supports filters, sorting, and storage totals
    res = boss.get(A("/workspaces"), params={"plan": "pinhole", "suspended": "false", "sort": "storage_desc"}).json()
    assert res["total"] >= 1
    assert any(w["id"] == world.org and w["storage_original_bytes"] >= 0 for w in res["items"])

    # Workspace detail returns storage, processing, AI and member rows without leaking event titles
    d = boss.get(A(f"/workspaces/{world.org}")).json()
    assert d["storage"]["total_bytes"] >= 0 and d["events_breakdown"]["active"] >= 1
    assert d["processing"]["faces_indexed"] >= 0 and d["ai_30d"]["calls"] == 0
    assert len(d["members"]) == 1 and d["members"][0]["role"] == "owner"
    assert "Confidential Gala" not in json.dumps(d)

    # Operations endpoint returns aggregate health only
    ops = boss.get(A("/operations")).json()
    assert set(ops) == {"workers", "queue", "mail", "storage", "desktop_devices"}
    assert "Confidential Gala" not in json.dumps(ops)


def test_cli_admin_create_creates_verified_admin_without_workspace(client, session_factory, capsys, monkeypatch, db):
    class _S:
        def __enter__(self_):
            self_.s = session_factory()
            return self_.s

        def __exit__(self_, *a):
            self_.s.close()

    monkeypatch.setattr("app.db.SessionLocal", lambda: _S())
    monkeypatch.setattr("sys.stdin", io.StringIO(PASSWORD + "\n"))
    assert cli.main(["admin", "create", "--email", "boss2@example.com", "--name", "Boss Two", "--password-stdin"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["email"] == "boss2@example.com" and out["is_platform_admin"] is True
    created = db.scalar(select(User).where(User.email == "boss2@example.com"))
    assert created is not None and created.email_verified_at is not None and created.is_platform_admin is True


def test_storage_overview_caps_and_per_user_usage(world, db):
    boss = world.boss
    ev = new_event(world.owner, "Storage Gala")
    add_photo(world.owner, ev["id"], [1])
    add_photo(world.owner, ev["id"], [2])
    owner_id = world.owner.get("/api/auth/me").json()["id"]

    # Non-admins get 404
    assert world.owner.get(A("/storage")).status_code == 404
    assert world.owner.get(A("/storage/users")).status_code == 404
    assert world.owner.put(A("/storage/caps"), json={"caps": {"local": 1024}, "reason": "nope"}).status_code == 404

    st = boss.get(A("/storage")).json()
    assert st["summary"]["total_used_bytes"] > 0 and st["summary"]["total_objects"] >= 2
    assert st["summary"]["host_disk_free_bytes"] is not None
    assert len(st["series"]["daily_30d"]) == 30 and len(st["series"]["monthly_12m"]) == 12
    assert "Storage Gala" not in json.dumps(st)

    # Save a cap with mandatory reason
    assert boss.put(A("/storage/caps"), json={"caps": {"local": 10 * 1024**3}, "reason": "ab"}).status_code == 422
    saved = boss.put(A("/storage/caps"), json={"caps": {"local": 10 * 1024**3}, "reason": "10 GiB local cap"})
    assert saved.status_code == 200 and saved.json()["storage_caps"]["local"] == 10 * 1024**3
    st2 = boss.get(A("/storage")).json()
    local_p = next(p for p in st2["providers"] if p["id"] == "local")
    assert local_p["cap_bytes"] == 10 * 1024**3 and local_p["free_bytes"] is not None

    # Per-user disk breakdown matches uploaded assets and appears on user detail
    by_user = boss.get(A("/storage/users"), params={"sort": "total_desc"}).json()
    assert by_user["platform_total_bytes"] > 0
    owner_row = next(r for r in by_user["items"] if r["user_id"] == owner_id)
    assert owner_row["files_count"] == 2 and owner_row["original_bytes"] > 0 and owner_row["share_pct"] > 0
    u_detail = boss.get(A(f"/users/{owner_id}")).json()
    assert u_detail["storage"]["files_count"] == 2 and u_detail["storage"]["total_bytes"] == owner_row["total_bytes"]


def test_offline_payment_collection_channels_manual_invoices_and_pagination(world):
    boss, org = world.boss, world.org

    # Non-admins cannot record offline payments, create manual invoices, inspect admin invoices, or void orders
    assert world.owner.post(
        A(f"/workspaces/{org}/record-payment"),
        json={"kind": "subscription", "plan": "lens", "cycle": "monthly", "channel": "upi", "reference": "UTR1", "reason": "nope"},
    ).status_code == 404

    # 1. Collect UPI payment for a subscription plan (only platform admin)
    upi_inv = boss.post(
        A(f"/workspaces/{org}/record-payment"),
        json={
            "kind": "subscription",
            "plan": "lens",
            "cycle": "annual",
            "channel": "upi",
            "reference": "435198204112",
            "received_on": "2026-12-17",
            "payer_name": "Studio Owner",
            "payer_contact": "+919999999999",
            "upi_id": "studio@okaxis",
            "upi_app": "GPay",
            "notes": "Verified in HDFC statement",
            "reason": "Annual Lens plan paid via UPI",
        },
    )
    assert upi_inv.status_code == 201
    uj = upi_inv.json()
    assert uj["state"] == "paid" and uj["paid_method"] == "offline" and uj["payment_channel"] == "upi"
    assert uj["payment_ref"] == "435198204112"
    assert uj["payment_details"]["upi_id"] == "studio@okaxis"
    assert uj["payment_details"]["notes"] == "Verified in HDFC statement"

    # Admin invoice detail exposes full metadata; customer invoice strips internal admin notes & contact
    admin_detail = boss.get(A(f"/invoices/{uj['id']}")).json()
    assert admin_detail["payment_details"]["notes"] == "Verified in HDFC statement"
    assert admin_detail["collected_by_email"] == world.boss_email
    assert world.owner.get(A(f"/invoices/{uj['id']}")).status_code == 404

    cust_detail = world.owner.get(billing_base(org) + f"/invoices/{uj['id']}").json()
    assert cust_detail["payment_channel"] == "upi" and cust_detail["payment_ref"] == "435198204112"
    assert cust_detail["payment_details"]["upi_id"] == "studio@okaxis"
    assert "notes" not in cust_detail["payment_details"]
    assert "payer_contact" not in cust_detail["payment_details"]

    # 2. Custom/manual charge paid via Bank Transfer (NEFT)
    bank_inv = boss.post(
        A(f"/workspaces/{org}/record-payment"),
        json={
            "kind": "manual",
            "lines": [{"description": "Custom Darkroom onboarding fee", "quantity": 1, "unit_paise": 500000}],
            "channel": "bank",
            "reference": "NEFT99887766",
            "bank_name": "HDFC Bank",
            "transfer_mode": "NEFT",
            "account_last4": "4321",
            "payer_name": "Rao Studio Pvt Ltd",
            "reason": "Bank transfer received for onboarding",
        },
    )
    assert bank_inv.status_code == 201
    bj = bank_inv.json()
    assert bj["kind"] == "manual" and bj["payment_channel"] == "bank"
    assert bj["payment_details"]["transfer_mode"] == "NEFT" and bj["payment_details"]["account_last4"] == "4321"

    # 3. Raise an open order (collect_now=False), mark another open order void
    open1 = boss.post(
        A(f"/workspaces/{org}/record-payment"),
        json={"kind": "pass", "sku": "single", "collect_now": False, "reason": "Awaiting NEFT"},
    )
    assert open1.status_code == 201 and open1.json()["state"] == "open" and open1.json()["number"] is None
    open1_id = open1.json()["id"]
    assert world.owner.post(A(f"/invoices/{open1_id}/void"), json={"reason": "nope"}).status_code == 404
    voided = boss.post(A(f"/invoices/{open1_id}/void"), json={"reason": "Customer cancelled order"})
    assert voided.status_code == 200 and voided.json()["state"] == "void"

    # 4. Filter admin invoices by channel, kind, search query, and check paginated workspace & webhook endpoints
    by_upi = boss.get(A("/invoices"), params={"channel": "upi", "q": "studio@okaxis"}).json()
    assert by_upi["total"] == 1 and by_upi["items"][0]["id"] == uj["id"]
    assert by_upi["summary"]["offline_count"] >= 2 and by_upi["summary"]["offline_collected_paise"] > 0

    by_manual = boss.get(A("/invoices"), params={"kind": "manual", "channel": "bank"}).json()
    assert by_manual["total"] == 1 and by_manual["items"][0]["id"] == bj["id"]

    ws_paged = world.owner.get(billing_base(org) + "/invoices", params={"paginated": "true", "offset": 0, "limit": 1}).json()
    assert ws_paged["total"] == 3 and len(ws_paged["items"]) == 1

    wh_paged = boss.get(A("/webhooks"), params={"paginated": "true", "offset": 0, "limit": 5}).json()
    assert set(wh_paged) == {"total", "items"}


# ---- 22.1: money figures, capacity, paging, the storage warning -------------------------------------
def test_offline_money_counts_and_simulated_money_does_not(world):
    boss, org = world.boss, world.org
    paid = boss.post(
        A(f"/workspaces/{org}/record-payment"),
        json={"kind": "subscription", "plan": "lens", "cycle": "monthly", "channel": "cash",
              "reference": "RCPT-1", "payer_name": "Studio Owner", "reason": "cash at the desk"},
    )
    assert paid.status_code == 201, paid.text
    total = paid.json()["total_paise"]
    buy_and_pay(world.owner, org, plan="wide", cycle="monthly")  # simulated gateway
    assert boss.get(A("/overview")).json()["paid_this_month_paise"] == total
    summary = boss.get(A("/invoices")).json()["summary"]
    assert summary["total_collected_paise"] == total == summary["paid_this_month_paise"]


def test_free_space_is_never_more_than_the_disk_has_left():
    disk = {"total_bytes": 1000, "used_bytes": 920, "free_bytes": 80}
    s = storage_capacity.capacity(100, 500, disk)
    assert s["free_bytes"] == 80 and s["used_pct"] == 20.0 and s["disk_used_pct"] == 92.0
    assert s["alert_level"] == "critical"  # the disk is the closer limit
    assert storage_capacity.capacity(400, 500, None) == {
        "free_bytes": 100, "used_pct": 80.0, "disk_used_pct": None, "alert_level": "warn"}
    assert storage_capacity.capacity(5, None, None)["free_bytes"] is None


def test_per_user_storage_pages_without_gaps_or_repeats(world, make_client):
    ev = new_event(world.owner, "Paging Gala")
    add_photo(world.owner, ev["id"], [1])
    for _ in range(3):
        register(make_client())
    boss = world.boss
    everyone = boss.get(A("/storage/users"), params={"limit": 100}).json()
    assert everyone["total"] == len(everyone["items"]) == 5
    assert everyone["items"][0]["files_count"] == 1  # whoever holds most comes first
    seen = []
    for offset in (0, 2, 4):
        page = boss.get(A("/storage/users"), params={"offset": offset, "limit": 2}).json()
        assert page["total"] == 5
        seen += [r["user_id"] for r in page["items"]]
    assert seen == [r["user_id"] for r in everyone["items"]]
    one = boss.get(A("/storage/users"), params={"q": world.boss_email}).json()
    assert one["total"] == 1 and one["items"][0]["email"] == world.boss_email
    assert boss.get(A("/storage/users"), params={"q": "%"}).json()["total"] == 0


def test_administrators_are_mailed_once_a_day_when_storage_is_nearly_full(world, db, mailbox):
    add_photo(world.owner, new_event(world.owner, "Full Gala")["id"], [1])
    boss = world.boss
    boss.put(A("/storage/caps"), json={"caps": {"local": 10 * 1024**4}, "reason": "room to spare"})
    # the test machine's own disk must not decide the outcome
    roomy = {"total_bytes": 10**12, "used_bytes": 10**11, "free_bytes": 9 * 10**11}
    with patch.object(storage_capacity, "disk_usage", return_value=roomy):
        assert storage_capacity.sweep(db) == {"queued": 0}
        boss.put(A("/storage/caps"), json={"caps": {"local": 1}, "reason": "nearly full"})
        db.expire_all()
        assert storage_capacity.sweep(db) == {"queued": 1}
        assert storage_capacity.sweep(db) == {"queued": 0}
    row = db.scalar(select(OutboundMessage).where(OutboundMessage.kind == "admin.storage_critical"))
    assert row.to_email == world.boss_email and "Full Gala" not in row.body


def test_no_storage_warning_is_queued_without_a_mail_server(world, db):
    world.boss.put(A("/storage/caps"), json={"caps": {"local": 1}, "reason": "nearly full"})
    add_photo(world.owner, new_event(world.owner, "Quiet Gala")["id"], [1])
    assert storage_capacity.sweep(db) == {"queued": 0}
