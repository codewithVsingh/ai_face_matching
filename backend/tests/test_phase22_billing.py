"""Phase 22: plans, limits, Event Passes, checkout, invoices and the worker's billing pass.

The payment gateway is the SIMULATED one (or a hand-signed webhook); nothing here ever reaches Razorpay.
Every photo is a synthetic JPEG and every address is @example.com."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from sqlalchemy import select, text

from app.billing import catalog, entitlements, gateway, invoices, lifecycle, service
from app.config import get_settings
from app.models import (
    AuditEvent,
    BillingInvoice,
    Event,
    EventPass,
    MediaAsset,
    Organization,
    PaymentEvent,
    Plan,
    Subscription,
)
from tests.conftest import new_event, register
from tests.crm_support import loose_limits
from tests.guest_support import add_photo, upload
from tests.test_phase8_workspace import org_of, team_of
from tests.uploads.helpers import jpeg_bytes

LIMITS = ("billing.edit", "billing.webhook", "billing.invoice", "admin.read", "admin.write")


@pytest.fixture(autouse=True)
def _billing(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "new_workspace_plan", "pinhole")
    monkeypatch.setattr(s, "billing_provider", "fake")
    loose_limits(monkeypatch, *LIMITS)


def base(org: str) -> str:
    return f"/api/workspaces/{org}/billing"


def set_limits(db, key="pinhole", frames=None, events=None, seats=None):
    p = db.get(Plan, key) or catalog.get_plan(db, key)
    p.frame_limit, p.live_event_limit, p.seat_limit = frames, events, seats
    db.commit()


def buy(c, org, plan="lens", cycle="monthly", expect=201, **extra):
    r = c.post(f"{base(org)}/checkout", json={"kind": "subscription", "plan": plan, "cycle": cycle, **extra})
    assert r.status_code == expect, r.text
    return r.json() if expect == 201 else r


def pay(c, org, invoice_id, outcome="paid"):
    r = c.post(f"{base(org)}/simulate/{invoice_id}", json={"outcome": outcome})
    assert r.status_code == 200, r.text
    return r.json()


def buy_and_pay(c, org, **kw):
    order = buy(c, org, **kw)
    return pay(c, org, order["invoice"]["id"])["invoice"]


@pytest.fixture
def studio(client, owner):
    return SimpleNamespace(c=client, org=org_of(client))


# ---- the starting plan and the limits ----------------------------------------------------------------
def test_a_new_workspace_starts_on_pinhole_and_a_founding_one_has_no_limits(client, owner, db, monkeypatch):
    org = org_of(client)
    o = client.get(base(org)).json()
    assert o["current"]["plan_key"] == "pinhole" and o["current"]["state"] == "active"
    assert o["limits"] == {"frames": 2000, "events": 2, "seats": 1}
    assert [p["key"] for p in o["plans"]] == ["pinhole", "lens", "prime", "zoom", "wide", "panorama"]
    monkeypatch.setattr(get_settings(), "new_workspace_plan", "founders")
    other = client.__class__(client.app)
    register(other)
    f = other.get(base(org_of(other))).json()
    assert f["current"]["plan_key"] == "founders" and f["current"]["state"] == "founders"
    assert f["limits"] == {"frames": None, "events": None, "seats": None}
    assert db.get(Subscription, org_of(other)) is None  # no row = no limits


def test_the_live_event_limit_counts_active_events_and_archiving_gives_one_back(studio, db):
    c = studio.c
    a, b = new_event(c, "A"), new_event(c, "B")
    r = c.post("/api/events", json={"name": "C"})
    assert r.status_code == 402 and r.json()["detail"]["code"] == "plan_limit"
    assert r.json()["detail"]["what"] == "events" and "Pinhole" in r.json()["detail"]["message"]
    assert c.patch(f"/api/events/{a['id']}", json={"state": "archived"}).status_code == 200
    assert c.post("/api/events", json={"name": "C"}).status_code == 201
    r = c.patch(f"/api/events/{a['id']}", json={"state": "active"})  # a third live one: refused
    assert r.status_code == 402 and r.json()["detail"]["code"] == "plan_limit"
    assert db.get(Event, uuid_of(a["id"])).state == "archived"
    assert b["id"]


def uuid_of(s):
    import uuid

    return uuid.UUID(s)


def test_the_frame_limit_stops_uploads_and_archiving_returns_frames(studio, db):
    c = studio.c
    set_limits(db, frames=2, events=5, seats=1)
    ev = new_event(c)
    add_photo(c, ev["id"], [1])
    add_photo(c, ev["id"], [2])
    r = upload(c, ev["id"], jpeg_bytes(77), "third.jpg")
    assert r.status_code == 402 and r.json()["detail"]["code"] == "plan_limit"
    assert r.json()["detail"]["what"] == "frames" and r.json()["detail"]["limit"] == 2
    c.patch(f"/api/events/{ev['id']}", json={"state": "archived"})  # frames return to the bank
    ev2 = new_event(c, "Second")
    assert upload(c, ev2["id"], jpeg_bytes(79), "fits.jpg").status_code == 201
    assert entitlements.frames_used(db, studio_org(db)) == 1


def studio_org(db):
    return db.scalar(select(Organization.id))


def test_trashed_photos_do_not_count_as_frames(studio, db):
    c = studio.c
    set_limits(db, frames=1, events=5, seats=1)
    ev = new_event(c)
    a = add_photo(c, ev["id"], [1])
    assert upload(c, ev["id"], jpeg_bytes(80), "x.jpg").status_code == 402
    assert c.post(f"/api/assets/{a}/trash").status_code == 200
    assert upload(c, ev["id"], jpeg_bytes(81), "y.jpg").status_code == 201


def test_the_seat_limit_counts_members_and_open_invitations(studio):
    c = studio.c
    r = c.post(f"/api/workspaces/{studio.org}/invitations", json={"email": "a@example.com", "role": "photographer"})
    assert r.status_code == 402 and r.json()["detail"]["what"] == "seats"


def test_a_founding_workspace_is_never_limited(client, owner, monkeypatch, db):
    monkeypatch.setattr(get_settings(), "new_workspace_plan", "founders")
    c = client.__class__(client.app)
    register(c)
    for i in range(4):
        new_event(c, f"E{i}")
    ev = new_event(c, "Many")
    for i in range(3):
        assert upload(c, ev["id"], jpeg_bytes(200 + i), f"{i}.jpg").status_code == 201


# ---- Event Passes ----------------------------------------------------------------------------------
def give_pass(db, org_id, frames=3, days=90, activated=None, expires=None, event_id=None):
    now = datetime.now(UTC)
    p = EventPass(
        org_id=org_id, kind="single", frames=frames, valid_days=days, bought_at=now,
        activate_by=now + timedelta(days=365), event_id=event_id, activated_at=activated, expires_at=expires,
    )
    db.add(p)
    db.commit()
    return p


def test_a_pass_gives_one_event_its_own_allowance_that_the_plan_does_not_pay_for(studio, db):
    c, org = studio.c, studio.org
    set_limits(db, frames=1, events=5, seats=1)
    plain, special = new_event(c, "Plain"), new_event(c, "Special")
    add_photo(c, plain["id"], [1])  # the plan's one Frame is now used
    p = give_pass(db, studio_org(db), frames=2)
    r = c.post(f"{base(org)}/passes/{p.id}/activate", json={"event_id": special["id"]})
    assert r.status_code == 200 and r.json()["state"] == "active" and r.json()["event_name"] == "Special"
    assert upload(c, plain["id"], jpeg_bytes(90), "no.jpg").status_code == 402  # the plan is full
    assert upload(c, special["id"], jpeg_bytes(91), "a.jpg").status_code == 201  # the pass is not
    assert upload(c, special["id"], jpeg_bytes(92), "b.jpg").status_code == 201
    full = upload(c, special["id"], jpeg_bytes(93), "c.jpg")
    assert full.status_code == 402 and "pass" in full.json()["detail"]["message"]
    again = c.post(f"{base(org)}/passes/{p.id}/activate", json={"event_id": plain["id"]})
    assert again.status_code == 409 and again.json()["detail"]["code"] == "already_used"


def test_a_pass_that_ended_no_longer_shields_its_event(studio, db):
    c, org = studio.c, studio.org
    set_limits(db, frames=1, events=5, seats=1)
    ev = new_event(c)
    now = datetime.now(UTC)
    give_pass(db, studio_org(db), frames=5, activated=now - timedelta(days=100),
              expires=now - timedelta(days=10), event_id=uuid_of(ev["id"]))
    add_photo(c, ev["id"], [1])
    assert upload(c, ev["id"], jpeg_bytes(95), "late.jpg").status_code == 402  # counts against the plan again
    o = c.get(base(org)).json()
    assert o["passes"][0]["state"] == "ended"


def test_a_pass_cannot_be_used_late_or_on_someone_elses_event(studio, make_client, db):
    c, org = studio.c, studio.org
    ev = new_event(c)
    now = datetime.now(UTC)
    old = EventPass(org_id=studio_org(db), kind="single", frames=3, valid_days=90,
                    bought_at=now - timedelta(days=400), activate_by=now - timedelta(days=35))
    db.add(old)
    db.commit()
    assert c.post(f"{base(org)}/passes/{old.id}/activate", json={"event_id": ev["id"]}).status_code == 409
    other = make_client()
    register(other)
    foreign = new_event(other, "Theirs")
    fresh = give_pass(db, studio_org(db))
    assert c.post(f"{base(org)}/passes/{fresh.id}/activate", json={"event_id": foreign["id"]}).status_code == 404


# ---- suspension never takes data away --------------------------------------------------------------
def test_a_suspended_workspace_can_read_but_not_add(studio, db):
    c = studio.c
    ev = new_event(c)
    a = add_photo(c, ev["id"], [1])
    db.execute(text("UPDATE organization SET suspended_at = now(), suspended_reason = 'test'"))
    db.commit()
    for r in (
        upload(c, ev["id"], jpeg_bytes(300), "n.jpg"),
        c.post("/api/events", json={"name": "New"}),
        c.post(f"/api/events/{ev['id']}/grants", json={"kind": "invite"}),
    ):
        assert r.status_code == 423 and r.json()["detail"]["code"] == "workspace_suspended"
    assert c.get(f"/api/assets/{a}/thumb").status_code in (200, 404)  # still readable (404 only until processed)
    assert c.get(f"/api/events/{ev['id']}").status_code == 200
    assert c.get(f"/api/events/{ev['id']}/assets").json()["items"][0]["id"] == a


# ---- permissions -----------------------------------------------------------------------------------
def test_billing_is_owner_first_and_event_scoped_roles_never_hold_it(make_client, monkeypatch):
    monkeypatch.setattr(get_settings(), "new_workspace_plan", "founders")  # the team needs more than one seat
    owner, org, team = team_of(
        make_client, ("admin", "photographer", "collaborator", "organizer"),
        permissions_by_role={"admin": ["billing.view"], "collaborator": ["billing.view", "billing.manage"],
                             "organizer": ["billing.manage"]},
    )  # fmt: skip
    assert owner.get(base(org)).status_code == 200
    assert team["admin"][0].get(base(org)).status_code == 200  # granted view
    assert owner.get(base(org)).json()["can_manage"] is True
    assert team["admin"][0].get(base(org)).json()["can_manage"] is False  # may look, may not change
    assert team["admin"][0].post(f"{base(org)}/checkout", json={"kind": "pass", "sku": "single"}).status_code == 403
    assert team["photographer"][0].get(base(org)).status_code == 403  # nothing granted
    for role in ("collaborator", "organizer"):  # a stored grant is ignored for event-scoped roles
        assert team[role][0].get(base(org)).status_code == 403
        assert team[role][0].put(f"{base(org)}/profile", json={"legal_name": "X"}).status_code == 403
    assert make_client().get(base(org)).status_code == 401
    stranger = make_client()
    register(stranger)
    assert stranger.get(base(org)).status_code == 404


# ---- checkout, webhooks, invoices --------------------------------------------------------------------
def test_checkout_says_so_when_online_payment_is_off(studio, monkeypatch):
    monkeypatch.setattr(get_settings(), "billing_provider", "none")
    r = buy(studio.c, studio.org, expect=503)
    assert r.json()["detail"]["code"] == "payments_not_configured"
    assert studio.c.get(base(studio.org)).json()["gateway"] == {"provider": "none", "available": False, "mode": "off"}


def test_the_simulated_gateway_is_refused_in_production(studio, monkeypatch):
    monkeypatch.setattr(get_settings(), "env", "production")
    assert gateway.get_gateway() is None
    assert buy(studio.c, studio.org, expect=503).json()["detail"]["code"] == "payments_not_configured"
    assert studio.c.post(f"{base(studio.org)}/simulate/{'0' * 8}-0000-0000-0000-{'0' * 12}", json={}).status_code == 404


def test_razorpay_counts_as_off_until_every_key_is_set_and_is_never_called_in_tests(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "billing_provider", "razorpay")
    assert gateway.get_gateway() is None
    for k in ("razorpay_key_id", "razorpay_key_secret", "razorpay_webhook_secret"):
        monkeypatch.setattr(s, k, "test-value")
    gw = gateway.get_gateway()
    assert gw is not None and gw.name == "razorpay"
    body = json.dumps({"event": "payment.captured", "payload": {"payment": {"entity": {
        "id": "pay_1", "order_id": "order_1", "amount": 29900}}}}).encode()
    good = gateway._sign("test-value", body)
    assert gw.verify_webhook(body, good) and not gw.verify_webhook(body, "0" * 64)
    assert not gw.verify_webhook(body, None)
    ev = gw.parse_webhook(body, {"x-razorpay-event-id": "evt_1"})
    assert (ev.kind, ev.order_ref, ev.payment_ref, ev.amount_paise) == ("payment.captured", "order_1", "pay_1", 29900)
    assert gw.parse_webhook(body, {}) is None  # no event id: nothing to de-duplicate on


def test_paying_activates_the_plan_numbers_the_invoice_and_adds_gst(studio, db):
    c, org = studio.c, studio.org
    inv = buy_and_pay(c, org, plan="lens", cycle="quarterly")
    assert inv["simulated"] is True  # the practice gateway: no money moved, and the invoice says so
    assert inv["state"] == "paid" and inv["number"].startswith("EL/INV/") and inv["number"].endswith("/000001")
    assert inv["subtotal_paise"] == 80700 and inv["igst_paise"] == 14526 and inv["total_paise"] == 95226
    assert inv["cgst_paise"] == inv["sgst_paise"] == 0  # no state on file: IGST
    o = c.get(base(org)).json()
    assert o["current"]["plan_key"] == "lens" and o["current"]["cycle"] == "quarterly"
    assert o["limits"]["frames"] == 20000 and o["limits"]["events"] is None
    start_, end = datetime.fromisoformat(o["current"]["period_end"]), datetime.now(UTC)
    assert 85 <= (start_ - end).days <= 93
    second = buy_and_pay(c, org, plan="lens", cycle="monthly")
    assert second["number"].endswith("/000002")  # no gaps, next number
    rows = c.get(f"{base(org)}/invoices").json()
    assert [i["number"] for i in rows] == [second["number"], inv["number"]]
    # a list row is light (no line items, no addresses) but says in one line what was bought
    assert all("lines" not in r and "customer" not in r and r["description"] for r in rows)


def test_intra_state_invoices_split_the_tax_in_two_and_the_numbers_follow_the_financial_year(studio, db):
    c, org = studio.c, studio.org
    assert c.put(f"{base(org)}/profile", json={"legal_name": "Rao Studio", "state_code": "27"}).status_code == 200
    ps = invoices.platform_settings(db)
    ps.supplier_state_code = "27"
    db.commit()
    inv = buy_and_pay(c, org, plan="prime", cycle="monthly")
    assert inv["cgst_paise"] == inv["sgst_paise"] == 4941 and inv["igst_paise"] == 0
    assert inv["customer"]["name"] == "Rao Studio"
    assert invoices.fy_of(datetime(2027, 3, 31, 12, tzinfo=UTC)) == "2026-27"
    assert invoices.fy_of(datetime(2027, 4, 1, 12, tzinfo=UTC)) == "2027-28"
    assert invoices.fy_of(datetime(2027, 3, 31, 20, tzinfo=UTC)) == "2027-28"  # already 1 April in India


def test_gst_split_cases():
    assert invoices.gst_split(100000, 18, "27", "27") == (9000, 9000, 0)
    assert invoices.gst_split(100000, 18, "27", "29") == (0, 0, 18000)
    assert invoices.gst_split(100000, 18, None, "27") == (0, 0, 18000)  # unknown side: IGST
    assert invoices.gst_split(101, 18, "27", "27") == (9, 9, 0)  # 18.18 -> 18 paise, split 9 + 9
    assert invoices.gst_split(105, 18, "27", "27") == (9, 10, 0)  # 18.9 -> 19 paise: the odd paisa goes to SGST


def test_gstin_checks():
    assert invoices.valid_gstin("27AAPFU0939F1ZV")
    assert invoices.valid_gstin("27aapfu0939f1zv")
    assert not invoices.valid_gstin("27AAPFU0939F1ZX")  # wrong check character
    assert not invoices.valid_gstin("00AAPFU0939F1ZV")  # no such state
    assert not invoices.valid_gstin("27AAPFU0939F1Z")  # too short
    assert invoices.gstin_state("27AAPFU0939F1ZV") == "27"


def test_the_billing_profile_validates_the_gstin_and_derives_the_state(studio):
    c, org = studio.c, studio.org
    bad = c.put(f"{base(org)}/profile", json={"gstin": "27AAPFU0939F1ZX"})
    assert bad.status_code == 422 and bad.json()["detail"]["code"] == "gstin_invalid"
    ok = c.put(f"{base(org)}/profile", json={"legal_name": "  Rao Studio  ", "gstin": "27aapfu0939f1zv",
                                              "billing_email": "Billing@Example.com"})
    assert ok.status_code == 200
    assert ok.json() == {"legal_name": "Rao Studio", "gstin": "27AAPFU0939F1ZV", "address": None,
                         "state_code": "27", "billing_email": "billing@example.com"}
    assert c.get(f"{base(org)}/profile").json()["state_code"] == "27"


def test_a_replayed_webhook_changes_nothing_and_a_forged_one_is_refused(studio, db, client):
    c, org = studio.c, studio.org
    order = buy(c, org, plan="lens", cycle="monthly")
    inv_id = order["invoice"]["id"]
    ref = order["checkout"]["order_ref"]
    gw = gateway.get_gateway()
    raw, sig = gw.simulate_body("payment.captured", ref, order["invoice"]["total_paise"])
    anon = client.__class__(client.app)
    assert anon.post("/api/billing/webhook/fake", content=raw, headers={"x-signature": "bad"}).status_code == 400
    assert anon.post("/api/billing/webhook/fake", content=raw).status_code == 400  # no signature at all
    assert anon.post("/api/billing/webhook/razorpay", content=raw, headers={"x-signature": sig}).status_code == 404
    first = anon.post("/api/billing/webhook/fake", content=raw, headers={"x-signature": sig})
    again = anon.post("/api/billing/webhook/fake", content=raw, headers={"x-signature": sig})
    assert first.json() == {"status": "applied"} and again.json() == {"status": "duplicate"}
    db.expire_all()
    assert db.get(BillingInvoice, uuid_of(inv_id)).number.endswith("/000001")
    assert db.scalar(select(text("count(*)")).select_from(PaymentEvent)) == 1


def test_a_payment_of_the_wrong_amount_is_not_applied(studio, db):
    c, org = studio.c, studio.org
    order = buy(c, org, plan="prime", cycle="monthly")
    gw = gateway.get_gateway()
    raw, sig = gw.simulate_body("payment.captured", order["checkout"]["order_ref"], 100)
    assert service.process_webhook(db, gw, raw, {}, sig) == "amount_mismatch"
    db.expire_all()
    inv = db.get(BillingInvoice, uuid_of(order["invoice"]["id"]))
    assert inv.state == "open" and inv.number is None
    assert c.get(base(org)).json()["current"]["plan_key"] == "pinhole"


def test_a_failed_payment_leaves_the_plan_alone_and_tells_the_owner(studio, db):
    c, org = studio.c, studio.org
    order = buy(c, org, plan="prime", cycle="monthly")
    assert pay(c, org, order["invoice"]["id"], "failed")["result"] == "failed_payment"
    assert c.get(base(org)).json()["current"]["plan_key"] == "pinhole"
    titles = [n["title"] for n in c.get("/api/notifications").json()["items"]]
    assert "A payment did not go through" in titles


def test_renewing_early_extends_from_the_end_of_the_period(studio):
    c, org = studio.c, studio.org
    buy_and_pay(c, org, plan="lens", cycle="monthly")
    first_end = datetime.fromisoformat(c.get(base(org)).json()["current"]["period_end"])
    buy_and_pay(c, org, plan="lens", cycle="monthly")
    second_end = datetime.fromisoformat(c.get(base(org)).json()["current"]["period_end"])
    assert 27 <= (second_end - first_end).days <= 31


def test_addons_are_prorated_and_raise_the_limits(studio, db):
    c, org = studio.c, studio.org
    buy_and_pay(c, org, plan="lens", cycle="monthly", extra_seats=1)
    assert c.get(base(org)).json()["limits"]["seats"] == 2  # Lens 1 + one bought seat
    r = c.post(f"{base(org)}/checkout", json={"kind": "addon", "addon": "frames", "qty": 2})
    assert r.status_code == 201
    amount = r.json()["invoice"]["subtotal_paise"]
    assert 0 < amount <= 2 * catalog.ADDON_UNIT_PAISE["frames"]
    pay(c, org, r.json()["invoice"]["id"])
    assert c.get(base(org)).json()["limits"]["frames"] == 20000 + 2 * catalog.FRAMES_PER_UNIT
    free = new_event(c)  # an add-on needs a paid plan
    assert free["id"]


def test_an_addon_needs_a_paid_plan(studio):
    r = studio.c.post(f"{base(studio.org)}/checkout", json={"kind": "addon", "addon": "frames", "qty": 1})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "no_paid_plan"


def test_a_pass_purchase_creates_the_passes(studio):
    c, org = studio.c, studio.org
    r = c.post(f"{base(org)}/checkout", json={"kind": "pass", "sku": "pack5"})
    assert r.status_code == 201 and r.json()["invoice"]["subtotal_paise"] == 124900
    pay(c, org, r.json()["invoice"]["id"])
    passes = c.get(base(org)).json()["passes"]
    assert len(passes) == 5 and {p["state"] for p in passes} == {"unused"} and {p["frames"] for p in passes} == {3000}


def test_unknown_choices_are_refused(studio):
    c, org = studio.c, studio.org
    assert buy(c, org, plan="pinhole", expect=422).json()["detail"]["code"] == "plan_not_for_sale"
    assert buy(c, org, plan="darkroom", expect=422).json()["detail"]["code"] == "plan_not_for_sale"
    assert buy(c, org, plan="nope", expect=422).json()["detail"]["code"] == "plan_not_for_sale"
    assert c.post(f"{base(org)}/checkout", json={"kind": "pass", "sku": "nope"}).status_code == 422
    assert c.post(f"{base(org)}/checkout", json={"kind": "subscription"}).status_code == 422
    assert c.post(f"{base(org)}/checkout", json={"kind": "subscription", "plan": "lens", "cycle": "weekly"}).status_code == 422


def test_invoices_are_read_only_and_stay_inside_their_workspace(studio, make_client):
    c, org = studio.c, studio.org
    inv = buy_and_pay(c, org, plan="lens", cycle="monthly")
    detail = c.get(f"{base(org)}/invoices/{inv['id']}")
    assert detail.status_code == 200 and detail.json()["lines"] and detail.json()["review_note"]
    for method in (c.put, c.patch, c.delete):
        assert method(f"{base(org)}/invoices/{inv['id']}").status_code == 405
    other = make_client()
    register(other)
    assert other.get(f"{base(org_of(other))}/invoices/{inv['id']}").status_code == 404
    assert other.get(f"{base(org)}/invoices/{inv['id']}").status_code == 404
    listed = c.get(f"{base(org)}/invoices").json()[0]
    assert "lines" not in listed and "customer" not in listed


def test_an_unpaid_order_is_not_an_invoice(studio):
    c, org = studio.c, studio.org
    order = buy(c, org, plan="lens", cycle="monthly")
    assert c.get(f"{base(org)}/invoices").json() == []
    assert c.get(f"{base(org)}/invoices/{order['invoice']['id']}").status_code == 404


def test_cancelling_keeps_the_plan_to_the_end_and_can_be_withdrawn(studio):
    c, org = studio.c, studio.org
    assert c.post(f"{base(org)}/cancel").status_code == 409  # a free plan has nothing to cancel
    buy_and_pay(c, org, plan="lens", cycle="monthly")
    assert c.post(f"{base(org)}/cancel").json()["cancel_at_period_end"] is True
    assert c.get(base(org)).json()["current"]["plan_key"] == "lens"
    assert c.post(f"{base(org)}/resume").json()["cancel_at_period_end"] is False


# ---- the worker's pass -------------------------------------------------------------------------------
def test_the_sweep_moves_a_plan_through_grace_to_expired_and_never_touches_photos(studio, db):
    c, org = studio.c, studio.org
    buy_and_pay(c, org, plan="lens", cycle="monthly")
    ev = new_event(c)
    a = add_photo(c, ev["id"], [1])
    sub = db.get(Subscription, studio_org(db))
    now = datetime.now(UTC)
    sub.period_end = now - timedelta(minutes=1)
    db.commit()
    assert lifecycle.sweep(db, now=now)["past_due"] == 1
    db.expire_all()
    assert db.get(Subscription, studio_org(db)).state == "past_due"
    o = c.get(base(org)).json()
    assert o["current"]["state"] == "past_due" and o["limits"]["frames"] == 20000  # grace: nothing lost yet
    assert lifecycle.sweep(db, now=now + timedelta(days=8))["expired"] == 1
    db.expire_all()
    o = c.get(base(org)).json()
    assert o["current"]["state"] == "expired" and o["limits"]["frames"] == 2000  # Pinhole's limits
    assert db.get(MediaAsset, uuid_of(a)).deleted_at is None  # nothing was removed
    assert c.get(f"/api/events/{ev['id']}/assets").json()["items"][0]["id"] == a
    titles = [n["title"] for n in c.get("/api/notifications").json()["items"]]
    assert "Your plan has expired" in titles and "Your plan needs renewing" in titles
    buy_and_pay(c, org, plan="lens", cycle="monthly")  # paying brings it back at once
    assert c.get(base(org)).json()["current"]["state"] == "active"


def test_a_cancelled_plan_ends_without_grace(studio, db):
    c, org = studio.c, studio.org
    buy_and_pay(c, org, plan="lens", cycle="monthly")
    c.post(f"{base(org)}/cancel")
    sub = db.get(Subscription, studio_org(db))
    sub.period_end = datetime.now(UTC) - timedelta(minutes=1)
    db.commit()
    assert lifecycle.sweep(db)["canceled"] == 1
    assert c.get(base(org)).json()["current"]["state"] == "canceled"


def test_the_sweep_reminds_once_and_voids_stale_orders(studio, db):
    c, org = studio.c, studio.org
    buy_and_pay(c, org, plan="lens", cycle="monthly")
    sub = db.get(Subscription, studio_org(db))
    sub.period_end = datetime.now(UTC) + timedelta(days=3)
    db.commit()
    assert lifecycle.sweep(db)["reminded"] == 1
    assert lifecycle.sweep(db)["reminded"] == 0  # once per period
    order = buy(c, org, plan="prime", cycle="monthly")
    db.execute(text("UPDATE billing_invoice SET created_at = now() - interval '2 days' WHERE state = 'open'"))
    db.commit()
    assert lifecycle.sweep(db)["voided_orders"] == 1
    db.expire_all()
    voided = db.get(BillingInvoice, uuid_of(order["invoice"]["id"]))
    assert voided.state == "void" and voided.number is None
    late = c.post(f"{base(org)}/simulate/{order['invoice']['id']}", json={})  # paid after it was voided
    assert late.status_code == 200 and late.json()["invoice"]["state"] == "void"
    assert late.json()["invoice"]["number"] is None
    assert c.get(base(org)).json()["current"]["plan_key"] == "lens"  # not switched to Prime


# ---- what is recorded --------------------------------------------------------------------------------
def test_billing_audit_rows_hold_ids_and_amounts_only(studio, db):
    c, org = studio.c, studio.org
    buy_and_pay(c, org, plan="lens", cycle="monthly")
    c.put(f"{base(org)}/profile", json={"legal_name": "Rao Studio", "gstin": "27AAPFU0939F1ZV"})
    rows = list(db.scalars(select(AuditEvent).where(AuditEvent.action.like("billing.%"))))
    assert {r.action for r in rows} >= {"billing.checkout_started", "billing.paid", "billing.profile_saved"}
    blob = json.dumps([r.meta for r in rows])
    assert "Rao Studio" not in blob and "27AAPFU" not in blob and "secret" not in blob.lower()
    assert any(r.meta.get("total_paise") for r in rows if r.action == "billing.paid")


def test_seeded_plans_are_present_after_the_tables_are_emptied(db):
    db.execute(text("DELETE FROM plan"))
    db.commit()
    assert [p.key for p in catalog.list_plans(db)][:2] == ["pinhole", "lens"]
    p = db.get(Plan, "lens")
    p.name = "Lens edited"
    db.commit()
    catalog.ensure_seeded(db)  # never overwrites an administrator's edit
    db.commit()
    assert db.get(Plan, "lens").name == "Lens edited"
