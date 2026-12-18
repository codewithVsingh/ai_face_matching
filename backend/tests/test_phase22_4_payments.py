"""22.4: automatic payment, the payment window's answer, refunds, and studios' own payment accounts.
No test talks to a real gateway: `fake` reports through signed webhooks, and Razorpay's calls are
replaced at the one function that would go out."""

from __future__ import annotations

import hashlib
import hmac
import json
import uuid
from datetime import timedelta
from types import SimpleNamespace

import pytest
from sqlalchemy import select, text

from app.billing import catalog, gateway, lifecycle
from app.config import get_settings
from app.models import (
    BillingInvoice,
    GatewayRefund,
    GatewaySubscription,
    Notification,
    Payment,
    StudioGateway,
    Subscription,
)
from tests.conftest import register
from tests.crm_support import base, contact, issued, loose_limits, token_of

PASSWORD = "correct horse battery staple"


@pytest.fixture(autouse=True)
def _setup(db, monkeypatch):
    loose_limits(monkeypatch, "billing.edit", "billing.webhook", "doc.pay", "billing.keys")
    catalog.ensure_seeded(db)
    db.commit()
    monkeypatch.setattr(get_settings(), "billing_provider", "fake")


def org_of(client) -> str:
    return client.get("/api/auth/me").json()["memberships"][0]["org_id"]


def billing(client) -> str:
    return f"/api/workspaces/{org_of(client)}/billing"


def buy(client, *, autopay_on=True, plan="lens", cycle="monthly") -> dict:
    r = client.post(
        f"{billing(client)}/checkout",
        json={"kind": "subscription", "plan": plan, "cycle": cycle, "autopay": autopay_on},
    )
    assert r.status_code == 201, r.text
    return r.json()


def pay(client, invoice_id: str, outcome="paid") -> dict:
    r = client.post(f"{billing(client)}/simulate/{invoice_id}", json={"outcome": outcome})
    assert r.status_code == 200, r.text
    return r.json()


def report(client, event: str, ref: str | None = None) -> str:
    r = client.post(f"{billing(client)}/autopay/simulate", json={"event": event, "subscription_ref": ref})
    assert r.status_code == 200, r.text
    return r.json()["result"]


def state_of(client) -> dict:
    return client.get(billing(client)).json()


def invoices_of(client) -> list[dict]:
    return client.get(f"{billing(client)}/invoices").json()


# ---- automatic payment -------------------------------------------------------------------------
def test_a_plan_with_automatic_payment_charges_again_and_gets_an_invoice_each_time(client, owner, db):
    bought = buy(client)
    assert bought["checkout"]["subscription_ref"].startswith("sim_sub_")
    assert pay(client, bought["invoice"]["id"])["invoice"]["state"] == "paid"
    now = state_of(client)
    assert now["autopay"]["state"] == "active" and now["current"]["plan_key"] == "lens"
    first_end = now["current"]["period_end"]

    assert report(client, "charged") == "applied"
    assert state_of(client)["current"]["period_end"] > first_end
    paid = invoices_of(client)
    assert len(paid) == 2 and len({i["number"] for i in paid}) == 2
    assert {i["total_paise"] for i in paid} == {now["autopay"]["amount_paise"]}


def test_a_replayed_charge_changes_nothing(client, owner, db):
    bought = buy(client)
    pay(client, bought["invoice"]["id"])
    gw = gateway.get_gateway()
    ref = db.scalar(select(GatewaySubscription.ref))
    body, sig = gw.simulate_body(
        "subscription.charged", None, bought["invoice"]["total_paise"], subscription_ref=ref, payment_ref="sim_pay_once"
    )
    post = lambda b, s: client.post("/api/billing/webhook/fake", content=b, headers={"x-signature": s})
    assert post(body, sig).json() == {"status": "applied"}
    assert post(body, sig).json() == {"status": "duplicate"}
    again, sig2 = gw.simulate_body(
        "subscription.charged", None, bought["invoice"]["total_paise"], subscription_ref=ref, payment_ref="sim_pay_once"
    )
    assert post(again, sig2).json() == {"status": "duplicate"}  # same money under a new event id
    wrong, sig3 = gw.simulate_body("subscription.charged", None, 100, subscription_ref=ref)
    assert post(wrong, sig3).json() == {"status": "amount_mismatch"}
    assert post(wrong, "0" * 64).status_code == 400
    assert len(invoices_of(client)) == 2


def test_turning_it_off_stops_charges_and_keeps_the_paid_period(client, owner, db):
    bought = buy(client)
    pay(client, bought["invoice"]["id"])
    end = state_of(client)["current"]["period_end"]
    assert client.post(f"{billing(client)}/autopay/off").json()["state"] == "off"
    assert db.scalar(select(GatewaySubscription.state)) == "cancelled"
    assert state_of(client)["current"]["period_end"] == end
    # money taken anyway is recorded, gives nothing, and the owners are told
    ref = db.scalar(select(GatewaySubscription.ref))
    assert report(client, "charged", ref) == "applied"
    assert state_of(client)["current"]["period_end"] == end
    assert db.scalar(select(Notification).where(Notification.kind == "billing.charged_after_stop"))


def test_buying_another_way_ends_the_old_mandate(client, owner, db):
    first = buy(client)
    pay(client, first["invoice"]["id"])
    once = buy(client, autopay_on=False, plan="prime")
    pay(client, once["invoice"]["id"])
    db.expire_all()
    assert db.scalar(select(GatewaySubscription.state)) == "cancel_pending"
    lifecycle.sweep(db)
    assert db.scalar(select(GatewaySubscription.state)) == "cancelled"
    assert state_of(client)["autopay"]["state"] == "off"


def test_failed_charges_are_reported_and_reminded(client, owner, db):
    bought = buy(client)
    pay(client, bought["invoice"]["id"])
    assert report(client, "pending") == "applied"
    assert state_of(client)["autopay"]["state"] == "retrying"
    org = uuid.UUID(org_of(client))
    db.expire_all()
    end = db.get(Subscription, org).period_end
    lifecycle.sweep(db, now=end + timedelta(hours=1))  # the charge is still being tried
    assert db.get(Subscription, org).state == "active"
    lifecycle.sweep(db, now=end + timedelta(days=3))
    db.expire_all()
    sub = db.get(Subscription, org)
    assert sub.state == "past_due"
    lifecycle.sweep(db, now=sub.grace_until - timedelta(hours=6))
    lifecycle.sweep(db, now=sub.grace_until - timedelta(hours=5))
    titles = db.scalars(select(Notification.title).where(Notification.org_id == org)).all()
    assert titles.count("Last day to renew your plan") == 1
    assert report(client, "halted") == "applied"
    assert state_of(client)["autopay"]["state"] == "halted"
    assert report(client, "charged") == "applied"  # the bank got through after all
    db.expire_all()
    assert db.get(Subscription, org).state == "active" and db.get(Subscription, org).dunning_step == 0


def test_automatic_payment_can_be_added_to_a_running_plan(client, owner, db):
    once = buy(client, autopay_on=False)
    pay(client, once["invoice"]["id"])
    r = client.post(f"{billing(client)}/autopay/on")
    assert r.status_code == 201, r.text
    assert r.json()["first_charge_at"] == state_of(client)["current"]["period_end"]
    assert report(client, "authenticated") == "applied"
    assert state_of(client)["autopay"]["state"] == "active"
    assert client.post(f"{billing(client)}/autopay/on").status_code == 409
    assert len(invoices_of(client)) == 1  # nothing was charged now, and no order was left behind
    assert db.query(BillingInvoice).count() == 1


def test_deleting_the_workspace_ends_automatic_payment(client, owner, db):
    bought = buy(client)
    pay(client, bought["invoice"]["id"])
    org = org_of(client)
    r = client.post(
        f"/api/workspaces/{org}/delete",
        json={"current_password": PASSWORD, "confirm_name": client.get(f"/api/workspaces/{org}").json()["name"]},
    )
    assert r.status_code == 200, r.text
    assert db.scalar(select(GatewaySubscription.state)) == "cancelled"


# ---- the payment window's answer (Razorpay, with its calls replaced) -----------------------------
@pytest.fixture
def razorpay(monkeypatch):
    s = get_settings()
    for key, value in (
        ("billing_provider", "razorpay"), ("razorpay_key_id", "rzp_test_dummy"),
        ("razorpay_key_secret", "dummy-key-secret"), ("razorpay_webhook_secret", "dummy-hook-secret"),
    ):
        monkeypatch.setattr(s, key, value)
    calls: list[tuple] = []
    payments: dict[str, dict] = {}

    def call(self, method, path, *, json_body=None, headers=None):
        calls.append((method, path, json_body, headers))
        if path == "/orders":
            return {"id": f"order_{len(calls)}"}
        if path == "/plans":
            return {"id": f"plan_{len(calls)}"}
        if path == "/subscriptions":
            return {"id": f"sub_{len(calls)}"}
        if path.endswith("/refund"):
            return {"id": f"rfnd_{len(calls)}", "status": "processed"}
        if method == "GET":
            return payments[path.rsplit("/", 1)[1]]
        return {}

    monkeypatch.setattr(gateway.RazorpayGateway, "_call", call)
    return calls, payments


def signed(text: str, secret="dummy-key-secret") -> str:
    return hmac.new(secret.encode(), text.encode(), hashlib.sha256).hexdigest()


def test_an_order_is_confirmed_only_with_a_true_signature_and_captured_money(client, owner, razorpay):
    _calls, payments = razorpay
    bought = buy(client, autopay_on=False)
    order, total = bought["checkout"]["order_ref"], bought["invoice"]["total_paise"]
    url = f"{billing(client)}/checkout/confirm"
    body = {"invoice_id": bought["invoice"]["id"], "payment_ref": "pay_1", "signature": "0" * 64}
    assert client.post(url, json=body).status_code == 400
    body["signature"] = signed(f"{order}|pay_1")
    payments["pay_1"] = {"status": "authorized", "amount": total, "order_id": order}
    assert client.post(url, json=body).json()["state"] == "waiting"
    payments["pay_1"] = {"status": "captured", "amount": total - 100, "order_id": order}
    assert client.post(url, json=body).json()["state"] == "waiting"
    payments["pay_1"] = {"status": "captured", "amount": total, "order_id": order}
    done = client.post(url, json=body).json()
    assert done["state"] == "paid" and done["invoice"]["state"] == "paid" and not done["invoice"]["simulated"]
    assert client.post(url, json=body).json()["state"] == "paid"
    assert len(invoices_of(client)) == 1


def test_a_mandate_signature_is_checked_the_other_way_round(client, owner, razorpay):
    calls, payments = razorpay
    bought = buy(client)
    ref, total = bought["checkout"]["subscription_ref"], bought["invoice"]["total_paise"]
    plan_call = next(c for c in calls if c[1] == "/plans")[2]
    assert plan_call["period"] == "monthly" and plan_call["item"]["amount"] == total
    payments["pay_9"] = {"status": "captured", "amount": total, "order_id": "order_internal"}
    r = client.post(
        f"{billing(client)}/checkout/confirm",
        json={"invoice_id": bought["invoice"]["id"], "payment_ref": "pay_9", "signature": signed(f"pay_9|{ref}")},
    )
    assert r.status_code == 200 and r.json()["state"] == "paid", r.text
    assert state_of(client)["autopay"]["state"] == "active"
    # the same price is not created at the gateway twice
    buy(client)
    assert sum(1 for c in calls if c[1] == "/plans") == 1
    # and the webhook that follows for the same payment adds no second invoice
    hook = json.dumps({
        "event": "subscription.charged",
        "payload": {"subscription": {"entity": {"id": ref}},
                    "payment": {"entity": {"id": "pay_9", "amount": total, "order_id": "order_internal"}}},
    }).encode()
    r = client.post(
        "/api/billing/webhook/razorpay", content=hook,
        headers={"x-razorpay-signature": signed(hook.decode(), "dummy-hook-secret"), "x-razorpay-event-id": "evt_1"},
    )
    assert r.json() == {"status": "duplicate"} and len(invoices_of(client)) == 1


# ---- refunds of the platform's invoices ----------------------------------------------------------
@pytest.fixture
def boss(make_client, db):
    admin = make_client()
    info = register(admin)
    db.execute(text("UPDATE app_user SET is_platform_admin = true WHERE email = :e"), {"e": info["email"]})
    db.commit()
    return admin


def paid_invoice(client) -> dict:
    bought = buy(client, autopay_on=False, plan="prime")
    return pay(client, bought["invoice"]["id"])["invoice"]


def test_part_refunds_make_credit_notes_that_add_up_to_the_invoice(client, owner, boss, db):
    inv = paid_invoice(client)
    url = f"/api/admin/invoices/{inv['id']}"
    part = inv["total_paise"] // 3
    assert client.post(f"{url}/refund", json={"reason": "not mine"}).status_code == 404
    r = boss.post(f"{url}/refund", json={"amount_paise": part, "reason": "one month unused"})
    assert r.status_code == 200 and r.json()["state"] == "processed", r.text
    seen = boss.get(url).json()
    assert (seen["credited_paise"], seen["refundable_paise"]) == (part, inv["total_paise"] - part)
    assert seen["state"] == "paid"
    assert boss.post(f"{url}/refund", json={"amount_paise": inv["total_paise"], "reason": "too much"}).status_code == 422
    assert boss.post(f"{url}/refund", json={"reason": "the rest of it"}).status_code == 200
    seen = boss.get(url).json()
    assert seen["state"] == "credited" and seen["refundable_paise"] == 0 and len(seen["refunds"]) == 2
    notes = db.scalars(select(BillingInvoice).where(BillingInvoice.series == "CN")).all()
    for part_name in ("subtotal_paise", "cgst_paise", "sgst_paise", "igst_paise", "total_paise"):
        assert sum(getattr(n, part_name) for n in notes) == inv[part_name]
    assert boss.post(f"{url}/refund", json={"reason": "again please"}).status_code == 409


def test_a_refund_whose_answer_is_lost_is_not_paid_twice(client, owner, boss, razorpay, db, monkeypatch):
    calls, payments = razorpay
    bought = buy(client, autopay_on=False)
    order, total = bought["checkout"]["order_ref"], bought["invoice"]["total_paise"]
    payments["pay_1"] = {"status": "captured", "amount": total, "order_id": order}
    client.post(
        f"{billing(client)}/checkout/confirm",
        json={"invoice_id": bought["invoice"]["id"], "payment_ref": "pay_1", "signature": signed(f"{order}|pay_1")},
    )
    url = f"/api/admin/invoices/{bought['invoice']['id']}"
    working = gateway.RazorpayGateway._call

    def lost(self, method, path, **kw):
        if path.endswith("/refund"):
            calls.append((method, path, kw.get("json_body"), kw.get("headers")))
            raise gateway.GatewayError("gateway_unavailable", "no answer")
        return working(self, method, path, **kw)

    monkeypatch.setattr(gateway.RazorpayGateway, "_call", lost)
    assert boss.post(f"{url}/refund", json={"reason": "asked for it"}).status_code == 502
    assert boss.get(url).json()["refundable_paise"] == 0  # held while the outcome is unknown
    monkeypatch.setattr(gateway.RazorpayGateway, "_call", working)
    again = boss.post(f"{url}/refund", json={"amount_paise": total, "reason": "asked for it"})
    assert again.status_code == 200, again.text
    keys = [c[3]["X-Refund-Idempotency"] for c in calls if c[1].endswith("/refund")]
    assert len(keys) == 2 and keys[0] == keys[1]
    assert db.query(GatewayRefund).count() == 1 and db.query(BillingInvoice).filter_by(series="CN").count() == 1


def test_a_refund_made_at_the_gateway_is_recorded_too(client, owner, db):
    inv = paid_invoice(client)
    gw = gateway.get_gateway()
    payment_ref = db.scalar(select(BillingInvoice.provider_payment_ref))
    body, sig = gw.simulate_body(
        "refund.processed", None, 500, payment_ref=payment_ref, refund_ref="rfnd_dashboard"
    )
    r = client.post("/api/billing/webhook/fake", content=body, headers={"x-signature": sig})
    assert r.json() == {"status": "applied"}
    note = db.scalar(select(BillingInvoice).where(BillingInvoice.series == "CN"))
    assert note.total_paise == 500 and str(note.credit_note_of) == inv["id"]


# ---- a studio's own payment account --------------------------------------------------------------
KEYS = {"provider": "fake", "key_id": "rzp_studio_dummy", "key_secret": "studio-key-secret",
        "webhook_secret": "studio-hook-secret", "current_password": PASSWORD}


@pytest.fixture
def studio_world(client, owner):
    org = org_of(client)
    crm = base(org)
    person = contact(client, org)
    inv = issued(client, org, person["id"], "invoice")
    token = token_of(client.get(f"{crm}/docs/{inv['id']}/link").json()["path"])
    return SimpleNamespace(org=org, crm=crm, doc=inv, token=token, contact=person)


def pay_online(anon, w, outcome="paid") -> str:
    order = anon.post(f"/api/doc/{w.token}/pay")
    assert order.status_code == 200, order.text
    ref = order.json()["order_ref"]
    return anon.post(f"/api/doc/{w.token}/pay/simulate", json={"order_ref": ref, "outcome": outcome}).json()["result"]


def test_keys_are_for_the_owner_stored_encrypted_and_never_sent_back(client, studio_world, make_client, db):
    url = f"{studio_world.crm}/gateway"
    anon = make_client()
    assert anon.get(url).status_code == 401
    assert client.get(url).json()["configured"] is False
    assert anon.get(f"/api/doc/{studio_world.token}").json()["online_pay"] is None
    assert client.put(url, json={**KEYS, "current_password": "wrong"}).status_code == 403
    assert client.put(url, json={k: v for k, v in KEYS.items() if k != "key_secret"}).status_code == 422
    saved = client.put(url, json=KEYS)
    assert saved.status_code == 200, saved.text
    assert "studio-key-secret" not in saved.text and "studio-hook-secret" not in client.get(url).text
    row = db.scalar(select(StudioGateway))
    assert "studio-key-secret" not in row.key_secret_enc + row.webhook_secret_enc
    assert saved.json()["webhook_url"].endswith(f"/api/billing/studio/{row.hook_id}")
    assert anon.get(f"/api/doc/{studio_world.token}").json()["online_pay"] == {"simulated": True}
    assert client.post(f"{url}/remove", json={"current_password": PASSWORD}).json()["configured"] is False
    assert anon.post(f"/api/doc/{studio_world.token}/pay").status_code == 409


def test_a_client_pays_the_studio_and_the_invoice_shows_it(client, studio_world, make_client, db):
    w = studio_world
    client.put(f"{w.crm}/gateway", json=KEYS)
    anon = make_client()
    assert pay_online(anon, w, "failed") == "failed_payment"
    assert anon.get(f"/api/doc/{w.token}").json()["paid_minor"] == 0
    assert pay_online(anon, w) == "applied"
    page = anon.get(f"/api/doc/{w.token}").json()
    assert (page["status"], page["balance_minor"], page["online_pay"]) == ("paid", 0, None)
    paid = client.get(f"{w.crm}/docs/{w.doc['id']}/payments").json()
    assert len(paid) == 1 and paid[0]["method"] == "online"
    assert client.delete(f"{w.crm}/payments/{paid[0]['id']}").status_code == 409  # real money: refund it
    assert db.scalar(select(Notification).where(Notification.kind == "crm.paid_online"))
    assert anon.post(f"/api/doc/{w.token}/pay").status_code == 409


def test_the_studio_webhook_needs_that_studios_signature_and_refunds_are_recorded(
    client, studio_world, make_client, db
):
    w = studio_world
    client.put(f"{w.crm}/gateway", json=KEYS)
    anon = make_client()
    order = anon.post(f"/api/doc/{w.token}/pay").json()
    row = db.scalar(select(StudioGateway))
    hook = f"/api/billing/studio/{row.hook_id}"
    sim = gateway.FakeGateway("studio-hook-secret")
    body, sig = sim.simulate_body("payment.captured", order["order_ref"], order["amount_paise"], payment_ref="pay_c1")
    platform_body, platform_sig = gateway.get_gateway().simulate_body(
        "payment.captured", order["order_ref"], order["amount_paise"]
    )
    assert anon.post(hook, content=platform_body, headers={"x-signature": platform_sig}).status_code == 400
    assert anon.post("/api/billing/studio/nothing", content=body, headers={"x-signature": sig}).status_code == 404
    assert anon.post(hook, content=body, headers={"x-signature": sig}).json() == {"status": "applied"}
    assert anon.post(hook, content=body, headers={"x-signature": sig}).json() == {"status": "duplicate"}

    payment = db.scalar(select(Payment))
    url = f"{w.crm}/payments/{payment.id}/refund"
    total = order["amount_paise"]
    assert client.post(url, json={"amount_minor": total + 1, "reason": "too much"}).status_code == 422
    r = client.post(url, json={"amount_minor": 1000, "reason": "one hour short"})
    assert r.status_code == 200 and r.json()["state"] == "processed", r.text
    assert anon.get(f"/api/doc/{w.token}").json()["paid_minor"] == total - 1000
    back, back_sig = sim.simulate_body(
        "refund.processed", None, 500, payment_ref="pay_c1", refund_ref="rfnd_at_gateway"
    )
    assert anon.post(hook, content=back, headers={"x-signature": back_sig}).json() == {"status": "applied"}
    assert anon.get(f"/api/doc/{w.token}").json()["paid_minor"] == total - 1500
    assert client.post(url, json={"amount_minor": total - 1000, "reason": "over what is left"}).status_code == 422
