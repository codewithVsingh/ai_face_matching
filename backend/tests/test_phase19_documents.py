"""Phase 19: settings and numbering, quotations / contracts / invoices from draft to frozen, the
client's private link and their answer, payments and refunds, derived invoice state, packages,
templates and who may see which money."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

from sqlalchemy import select

from app.models import CrmDoc, CrmSettings
from tests.crm_support import (
    CRM_ALL,
    base,
    contact,
    doc,
    in_days,
    issued,
    job,
    line,
    loose_limits,
    now,
    studio,
    token_of,
)


def _client_doc(c, org, d):
    return token_of(c.get(f"{base(org)}/docs/{d['id']}/link").json()["path"])


def _open(visitor, token):
    return visitor.get(f"/api/doc/{token}")


# ---- settings and numbering ---------------------------------------------------------------------------
def test_settings_default_to_inr_and_only_finance_managers_change_them(make_client):
    owner, org, team = studio(make_client, ("photographer",), grants={"photographer": ["crm.view", "crm.manage"]})
    s = owner.get(f"{base(org)}/settings").json()
    assert s["currency"] == "INR" and s["next_invoice"] == 1 and s["currency_locked"] is False
    assert {"code": "JPY", "decimals": 0} in s["currencies"]
    assert team["photographer"][0].get(f"{base(org)}/settings").status_code == 200
    assert team["photographer"][0].patch(f"{base(org)}/settings", json={"default_tax_bp": 900}).status_code == 403
    out = owner.patch(f"{base(org)}/settings", json={"currency": "USD", "default_tax_bp": 1800, "invoice_prefix": "INV-<b>/", "payment_terms_days": 14}).json()
    assert out["currency"] == "USD" and out["invoice_prefix"] == "INV-b/" and out["payment_terms_days"] == 14
    assert owner.patch(f"{base(org)}/settings", json={"currency": "XXX"}).status_code == 422
    assert owner.patch(f"{base(org)}/settings", json={"default_tax_bp": 20000}).status_code == 422
    assert owner.patch(f"{base(org)}/settings", json={"surprise": 1}).status_code == 422


def test_numbers_are_gapless_per_kind_and_only_move_forward(make_client):
    owner, org, _ = studio(make_client, ())
    c = contact(owner, org)
    owner.patch(f"{base(org)}/settings", json={"quote_prefix": "Q-", "invoice_prefix": "INV-"})
    nums = [issued(owner, org, c["id"], "quote")["number"] for _ in range(3)]
    assert nums == ["Q-0001", "Q-0002", "Q-0003"]
    assert issued(owner, org, c["id"], "invoice")["number"] == "INV-0001"  # its own counter
    draft = doc(owner, org, c["id"], "quote")
    assert draft["number"] is None  # a draft has none, so deleting one leaves no gap
    assert owner.delete(f"{base(org)}/docs/{draft['id']}").status_code == 204
    assert issued(owner, org, c["id"], "quote")["number"] == "Q-0004"
    assert owner.patch(f"{base(org)}/settings", json={"next_quote": 2}).status_code == 409  # never reuse
    assert owner.patch(f"{base(org)}/settings", json={"next_quote": 100}).status_code == 200
    assert issued(owner, org, c["id"], "quote")["number"] == "Q-0100"


def test_numbers_stay_unique_when_documents_are_issued_at_the_same_moment(make_client):
    owner, org, _ = studio(make_client, ())
    c = contact(owner, org)
    ids = [doc(owner, org, c["id"], "invoice")["id"] for _ in range(6)]

    def go(i):
        return owner.post(f"{base(org)}/docs/{i}/issue")

    with ThreadPoolExecutor(max_workers=6) as ex:
        results = list(ex.map(go, ids))
    assert [r.status_code for r in results] == [200] * 6
    numbers = sorted(r.json()["number"] for r in results)
    assert numbers == [f"INV-{n:04d}" for n in range(1, 7)]


def test_currency_is_locked_once_something_is_issued_or_spent(make_client):
    owner, org, _ = studio(make_client, ())
    c = contact(owner, org)
    assert owner.patch(f"{base(org)}/settings", json={"currency": "EUR"}).status_code == 200
    issued(owner, org, c["id"], "quote")
    s = owner.get(f"{base(org)}/settings").json()
    assert s["currency_locked"] is True and s["currency"] == "EUR"
    assert owner.patch(f"{base(org)}/settings", json={"currency": "GBP"}).status_code == 409
    assert owner.patch(f"{base(org)}/settings", json={"currency": "EUR", "default_tax_bp": 500}).status_code == 200  # same value is fine


# ---- drafts, issuing, freezing ---------------------------------------------------------------------------
def test_totals_come_from_the_server_and_a_draft_can_change_until_issued(make_client):
    owner, org, _ = studio(make_client, ())
    owner.patch(f"{base(org)}/settings", json={"default_tax_bp": 1800})
    c = contact(owner, org)
    d = doc(owner, org, c["id"], lines=[line("Coverage", 5000000, tax_bp=None), line("Album", 1250050, qty_x100=200, tax_bp=0)])
    assert d["subtotal_minor"] == 5000000 + 2500100 and d["tax_minor"] == 900000 and d["total_minor"] == 8400100
    assert d["lines"][0]["tax_bp"] == 1800 and d["state"] == "draft" and d["currency"] == "INR"
    upd = owner.patch(f"{base(org)}/docs/{d['id']}", json={"lines": [line("Only", 100000, tax_bp=None)], "title": "Quote for {{client_name}}"}).json()
    assert upd["total_minor"] == 118000
    fixed = owner.post(f"{base(org)}/docs/{d['id']}/issue").json()
    assert fixed["state"] == "issued" and fixed["title"] == "Quote for Asha Rao" and fixed["issued_on"] == now().date().isoformat()
    assert owner.patch(f"{base(org)}/docs/{d['id']}", json={"title": "Changed"}).status_code == 409
    assert owner.post(f"{base(org)}/docs/{d['id']}/issue").status_code == 409
    assert owner.delete(f"{base(org)}/docs/{d['id']}").status_code == 409
    owner.patch(f"{base(org)}/contacts/{c['id']}", json={"name": "Asha Rao-Menon"})
    again = owner.get(f"{base(org)}/docs/{d['id']}").json()
    assert again["total_minor"] == fixed["total_minor"] and again["title"] == "Quote for Asha Rao"  # frozen


def test_an_empty_quote_or_unknown_variable_is_refused_and_a_contract_may_have_no_prices(make_client):
    owner, org, _ = studio(make_client, ())
    c = contact(owner, org)
    empty = doc(owner, org, c["id"], "quote", lines=[])
    assert owner.post(f"{base(org)}/docs/{empty['id']}/issue").status_code == 422
    assert owner.post(f"{base(org)}/docs", json={"kind": "quote", "contact_id": c["id"], "title": "x", "body": "Hi {{secret_key}}", "lines": [line()]}).status_code == 422
    assert owner.post(f"{base(org)}/docs", json={"kind": "quote", "contact_id": c["id"], "title": "x", "lines": [{"description": "a", "unit_minor": 1, "surprise": 1}]}).status_code == 422
    contract = issued(owner, org, c["id"], "contract", body="Between {{studio_name}} and {{client_name}}. Total {{total}}.")
    assert contract["total_minor"] == 0 and "Asha Rao" in contract["body"] and "{{" not in contract["body"]
    # the editor saves a price-less contract with an empty list of lines (found in the browser walkthrough)
    draft = doc(owner, org, c["id"], "contract")
    saved = owner.patch(f"{base(org)}/docs/{draft['id']}", json={"title": "Agreement", "body": "Text", "lines": []})
    assert saved.status_code == 200 and saved.json()["total_minor"] == 0
    assert owner.patch(f"{base(org)}/docs/{empty['id']}", json={"lines": []}).status_code == 422  # a quote still needs lines
    past = doc(owner, org, c["id"], "invoice", due_on=(now() - timedelta(days=2)).date().isoformat())
    assert owner.post(f"{base(org)}/docs/{past['id']}/issue").status_code == 422


def test_package_template_and_default_text_fill_a_new_document(make_client):
    owner, org, _ = studio(make_client, ())
    c = contact(owner, org)
    pkg = owner.post(f"{base(org)}/packages", json={"name": "Gold", "lines": [line("Two photographers", 7500000, tax_bp=1800)]}).json()
    assert pkg["total_minor"] == 8850000
    tpl = owner.post(f"{base(org)}/templates", json={"kind": "contract", "name": "Standard", "body": "Agreement for {{job_name}} on {{event_date}}"}).json()
    assert owner.post(f"{base(org)}/templates", json={"kind": "contract", "name": "Bad", "body": "{{nope}}"}).status_code == 422
    j = job(owner, org, c["id"], "Rao wedding", shoot_start="2027-02-14")
    d = doc(owner, org, c["id"], "contract", job_id=j["id"], template_id=tpl["id"])
    assert issued_body(owner, org, d) == "Agreement for Rao wedding on 14 Feb 2027"
    q = doc(owner, org, c["id"], "quote", package_id=pkg["id"])
    assert q["total_minor"] == 8850000 and q["lines"][0]["description"] == "Two photographers"
    wrong = owner.post(f"{base(org)}/docs", json={"kind": "quote", "contact_id": c["id"], "title": "x", "template_id": tpl["id"], "lines": [line()]})
    assert wrong.status_code == 422  # a contract template is not quote terms
    assert "client_name" in owner.get(f"{base(org)}/template-variables").json()
    owner.patch(f"{base(org)}/settings", json={"invoice_terms": "Pay within {{due_date}}."})
    inv = doc(owner, org, c["id"], "invoice")
    assert inv["body"] == "Pay within {{due_date}}."
    assert owner.post(f"{base(org)}/docs/{inv['id']}/issue").json()["body"].startswith("Pay within ")


def issued_body(owner, org, d):
    return owner.post(f"{base(org)}/docs/{d['id']}/issue").json()["body"]


def test_voiding_needs_a_reason_and_an_invoice_with_payments_must_be_refunded_first(make_client):
    owner, org, _ = studio(make_client, ())
    c = contact(owner, org)
    q = issued(owner, org, c["id"], "quote")
    assert owner.post(f"{base(org)}/docs/{q['id']}/void", json={}).status_code == 422
    v = owner.post(f"{base(org)}/docs/{q['id']}/void", json={"reason": "Wrong dates"}).json()
    assert v["state"] == "void" and v["void_reason"] == "Wrong dates"
    assert owner.post(f"{base(org)}/docs/{q['id']}/void", json={"reason": "again"}).status_code == 409
    inv = issued(owner, org, c["id"], "invoice")
    owner.post(f"{base(org)}/docs/{inv['id']}/payments", json={"amount_minor": 100000})
    assert owner.post(f"{base(org)}/docs/{inv['id']}/void", json={"reason": "x"}).status_code == 409
    owner.post(f"{base(org)}/docs/{inv['id']}/payments", json={"amount_minor": -100000})
    assert owner.post(f"{base(org)}/docs/{inv['id']}/void", json={"reason": "Reissue"}).status_code == 200
    assert owner.post(f"{base(org)}/docs/{inv['id']}/payments", json={"amount_minor": 100}).status_code == 409  # void takes no money


# ---- the client's link ---------------------------------------------------------------------------------
def test_the_client_opens_accepts_once_and_the_studio_is_told(make_client, monkeypatch):
    loose_limits(monkeypatch, "doc.view", "doc.decide", "doc.logo")
    owner, org, _ = studio(make_client, ())
    c = contact(owner, org)
    q = issued(owner, org, c["id"], "quote")
    tok = _client_doc(owner, org, q)
    visitor = make_client()
    r = _open(visitor, tok)
    assert r.status_code == 200 and r.headers["x-robots-tag"].startswith("noindex") and "no-store" in r.headers["cache-control"]
    body = r.json()
    assert body["number"] == q["number"] and body["client_name"] == "Asha Rao" and body["can_decide"] is True
    assert body["total_minor"] == q["total_minor"] and "email" not in str(body).lower().replace("e-mail", "")
    assert owner.get(f"{base(org)}/docs/{q['id']}").json()["viewed_at"]
    no_tick = visitor.post(f"/api/doc/{tok}/decision", json={"decision": "accepted"})
    assert no_tick.status_code == 422
    ok = visitor.post(f"/api/doc/{tok}/decision", json={"decision": "accepted", "confirm": True, "name": "Asha Rao", "note": "Looking forward"})
    assert ok.status_code == 200 and ok.json()["decision"] == "accepted" and ok.json()["can_decide"] is False
    assert visitor.post(f"/api/doc/{tok}/decision", json={"decision": "declined"}).status_code == 409  # one answer only
    mine = owner.get(f"{base(org)}/docs/{q['id']}").json()
    assert mine["decision"] == "accepted" and mine["decided_name"] == "Asha Rao" and mine["decision_note"] == "Looking forward"
    note = [n for n in owner.get("/api/notifications", headers={"X-Workspace-Id": org}).json()["items"] if n["kind"] == "crm.doc_decided"]
    assert len(note) == 1 and note[0]["link"] == f"/app/crm/docs/{q['id']}"


def test_a_client_can_decline_and_a_contract_needs_the_typed_name(make_client, monkeypatch):
    loose_limits(monkeypatch, "doc.view", "doc.decide")
    owner, org, _ = studio(make_client, ())
    c = contact(owner, org)
    q = issued(owner, org, c["id"], "quote")
    v = make_client()
    assert v.post(f"/api/doc/{_client_doc(owner, org, q)}/decision", json={"decision": "declined", "note": "Too expensive"}).json()["decision"] == "declined"
    ct = issued(owner, org, c["id"], "contract", body="Terms")
    tok = _client_doc(owner, org, ct)
    assert v.post(f"/api/doc/{tok}/decision", json={"decision": "accepted", "confirm": True}).status_code == 422  # wrong answer for a contract
    assert v.post(f"/api/doc/{tok}/decision", json={"decision": "agreed", "confirm": True}).status_code == 422  # name needed
    assert v.post(f"/api/doc/{tok}/decision", json={"decision": "agreed", "name": "Asha Rao"}).status_code == 422  # tick needed
    done = v.post(f"/api/doc/{tok}/decision", json={"decision": "agreed", "name": "Asha  Rao", "confirm": True}).json()
    assert done["decision"] == "agreed" and done["decided_name"] == "Asha Rao" and done["fingerprint"] and len(done["fingerprint"]) == 64
    got = owner.get(f"{base(org)}/docs/{ct['id']}").json()
    assert got["decided_at"] and got["decided_name"] == "Asha Rao"


def test_an_invoice_link_shows_money_and_cannot_be_answered(make_client, monkeypatch):
    loose_limits(monkeypatch, "doc.view", "doc.decide")
    owner, org, _ = studio(make_client, ())
    owner.patch(f"{base(org)}/settings", json={"payment_instructions": "UPI: studio@example"})
    c = contact(owner, org)
    inv = issued(owner, org, c["id"], "invoice")
    tok = _client_doc(owner, org, inv)
    owner.post(f"{base(org)}/docs/{inv['id']}/payments", json={"amount_minor": 1000000})
    v = make_client()
    page = _open(v, tok).json()
    assert page["status"] == "part_paid" and page["paid_minor"] == 1000000 and page["balance_minor"] == inv["total_minor"] - 1000000
    assert page["payment_instructions"] == "UPI: studio@example" and page["can_decide"] is False
    assert v.post(f"/api/doc/{tok}/decision", json={"decision": "accepted", "confirm": True}).status_code == 409


def test_an_expired_quote_cannot_be_accepted(make_client, monkeypatch, db):
    loose_limits(monkeypatch, "doc.view", "doc.decide")
    owner, org, _ = studio(make_client, ())
    c = contact(owner, org)
    q = issued(owner, org, c["id"], "quote")
    row = db.scalar(select(CrmDoc).where(CrmDoc.id == q["id"]))
    row.due_on = (now() - timedelta(days=1)).date()
    db.commit()
    v = make_client()
    tok = _client_doc(owner, org, q)
    assert _open(v, tok).json()["can_decide"] is False and owner.get(f"{base(org)}/docs/{q['id']}").json()["expired"] is True
    assert v.post(f"/api/doc/{tok}/decision", json={"decision": "accepted", "confirm": True}).status_code == 409


def test_replaced_voided_forged_and_borrowed_links_all_answer_alike(make_client, monkeypatch):
    loose_limits(monkeypatch, "doc.view", "doc.decide", "doc.logo")
    owner, org, _ = studio(make_client, ())
    c = contact(owner, org)
    q = issued(owner, org, c["id"], "quote")
    old = _client_doc(owner, org, q)
    v = make_client()
    assert _open(v, old).status_code == 200
    new = token_of(owner.post(f"{base(org)}/docs/{q['id']}/replace-link").json()["path"])
    assert new != old
    gone = _open(v, old)
    assert gone.status_code == 404
    assert v.post(f"/api/doc/{old}/decision", json={"decision": "declined"}).status_code == 404
    assert v.get(f"/api/doc/{old}/logo").status_code == 404
    assert _open(v, new).status_code == 200
    owner.post(f"{base(org)}/docs/{q['id']}/void", json={"reason": "Mistake"})
    assert _open(v, new).json() == gone.json()
    assert _open(v, "garbage").json() == gone.json()
    assert _open(v, new[:-3] + "abc").json() == gone.json()
    import uuid

    from app import mailtokens

    assert _open(v, mailtokens.sign("invite", uuid.UUID(q["id"]), "1")).status_code == 404  # right id, wrong purpose
    draft = doc(owner, org, c["id"], "quote")
    assert owner.get(f"{base(org)}/docs/{draft['id']}/link").status_code == 409  # nothing to share yet
    assert _open(v, mailtokens.sign("doc", uuid.UUID(draft["id"]), "1")).status_code == 404  # a draft is never public


def test_only_people_who_manage_that_kind_of_document_get_its_link(make_client):
    owner, org, team = studio(make_client, ("admin", "photographer"), grants={"admin": ["crm.view", "crm.manage"], "photographer": ["crm.view", "finance.view"]})
    c = contact(owner, org)
    q, inv = issued(owner, org, c["id"], "quote"), issued(owner, org, c["id"], "invoice")
    a, p = team["admin"][0], team["photographer"][0]
    assert a.get(f"{base(org)}/docs/{q['id']}/link").status_code == 200
    assert a.get(f"{base(org)}/docs/{inv['id']}/link").status_code == 403  # invoices need finance.manage
    assert p.get(f"{base(org)}/docs/{q['id']}/link").status_code == 403  # view is not manage
    assert p.get(f"{base(org)}/docs/{inv['id']}").status_code == 200  # finance.view reads it


# ---- turning a quote into work and money --------------------------------------------------------------------
def test_an_accepted_quote_becomes_a_job_and_an_invoice(make_client, monkeypatch):
    loose_limits(monkeypatch, "doc.view", "doc.decide")
    owner, org, _ = studio(make_client, ())
    lead = owner.post(f"{base(org)}/leads", json={"name": "Asha", "email": "asha@example.com", "wanted_date": "2027-03-01", "location": "Goa"}).json()
    c = owner.post(f"{base(org)}/leads/{lead['id']}/convert").json()
    q = issued(owner, org, c["id"], "quote", lead_id=lead["id"])
    assert owner.get(f"{base(org)}/leads/{lead['id']}").json()["stage"] == "quoted"
    assert owner.post(f"{base(org)}/docs/{q['id']}/to-invoice").status_code == 409  # not accepted yet
    assert owner.post(f"{base(org)}/docs/{q['id']}/create-job").status_code == 409
    make_client().post(f"/api/doc/{_client_doc(owner, org, q)}/decision", json={"decision": "accepted", "confirm": True})
    jid = owner.post(f"{base(org)}/docs/{q['id']}/create-job").json()["job_id"]
    j = owner.get(f"{base(org)}/jobs/{jid}").json()
    assert j["shoot_start"] == "2027-03-01" and j["venue"] == "Goa" and j["contact_id"] == c["id"]
    assert owner.get(f"{base(org)}/leads/{lead['id']}").json()["stage"] == "won"
    assert owner.post(f"{base(org)}/docs/{q['id']}/create-job").status_code == 409
    inv = owner.post(f"{base(org)}/docs/{q['id']}/to-invoice")
    assert inv.status_code == 201
    i = inv.json()
    assert i["kind"] == "invoice" and i["state"] == "draft" and i["source_doc_id"] == q["id"] and i["total_minor"] == q["total_minor"] and i["job_id"] == jid


# ---- payments ----------------------------------------------------------------------------------------------------
def test_payments_refunds_and_the_derived_status(make_client, db):
    owner, org, _ = studio(make_client, ())
    c = contact(owner, org)
    inv = issued(owner, org, c["id"], "invoice", lines=[line("Shoot", 1000000)])
    total = inv["total_minor"]
    assert inv["status"] == "unpaid" and inv["paid_minor"] == 0 and inv["balance_minor"] == total
    pay = f"{base(org)}/docs/{inv['id']}/payments"
    assert owner.post(pay, json={"amount_minor": 0}).status_code == 422
    assert owner.post(pay, json={"amount_minor": total + 1}).status_code == 409  # more than owed
    assert owner.post(pay, json={"amount_minor": -1}).status_code == 409  # nothing to refund
    p1 = owner.post(pay, json={"amount_minor": 400000, "method": "upi", "reference": "UTR 1234"}).json()
    assert p1["method"] == "upi" and p1["invoice_number"] == inv["number"] and p1["contact_name"] == "Asha Rao"
    assert owner.get(f"{base(org)}/docs/{inv['id']}").json()["status"] == "part_paid"
    owner.post(pay, json={"amount_minor": total - 400000})
    got = owner.get(f"{base(org)}/docs/{inv['id']}").json()
    assert got["status"] == "paid" and got["balance_minor"] == 0
    assert owner.post(pay, json={"amount_minor": -(total + 1)}).status_code == 409  # refund beyond paid
    ref = owner.post(pay, json={"amount_minor": -250000, "method": "bank", "note": "Date change"})
    assert ref.status_code == 201 and ref.json()["amount_minor"] == -250000
    assert owner.get(f"{base(org)}/docs/{inv['id']}").json()["status"] == "part_paid"
    assert owner.get(f"{base(org)}/docs/{inv['id']}").json()["paid_minor"] == total - 250000
    over = owner.post(pay, json={"amount_minor": 999999999, "allow_overpay": True})
    assert over.status_code == 201  # deliberate, ticked
    assert len(owner.get(pay).json()) == 4
    assert len(owner.get(f"{base(org)}/payments").json()) == 4
    assert owner.delete(f"{base(org)}/payments/{p1['id']}").status_code == 204
    # a payment cannot be recorded against a quote
    q = issued(owner, org, c["id"], "quote")
    assert owner.post(f"{base(org)}/docs/{q['id']}/payments", json={"amount_minor": 100}).status_code == 409


def test_an_unpaid_invoice_turns_overdue_after_its_due_date_and_the_worker_tells_once(make_client, db):
    from app.crm import sweep

    owner, org, _ = studio(make_client, ())
    c = contact(owner, org)
    inv = issued(owner, org, c["id"], "invoice", due_on=in_days(1))
    row = db.scalar(select(CrmDoc).where(CrmDoc.id == inv["id"]))
    assert owner.get(f"{base(org)}/docs/{inv['id']}").json()["status"] == "unpaid"
    row.due_on = (now() - timedelta(days=3)).date()
    db.commit()
    assert owner.get(f"{base(org)}/docs/{inv['id']}").json()["status"] == "overdue"
    owner.post(f"{base(org)}/docs/{inv['id']}/payments", json={"amount_minor": 1000})
    assert owner.get(f"{base(org)}/docs/{inv['id']}").json()["status"] == "overdue"  # part paid but late
    sweep.sweep(db)
    sweep.sweep(db)
    db.commit()
    got = [n for n in owner.get("/api/notifications", headers={"X-Workspace-Id": org}).json()["items"] if n["kind"] == "crm.invoice_overdue"]
    assert len(got) == 1
    owner.post(f"{base(org)}/docs/{inv['id']}/payments", json={"amount_minor": inv["total_minor"] - 1000})
    assert owner.get(f"{base(org)}/docs/{inv['id']}").json()["status"] == "paid"


def test_two_payments_at_once_cannot_together_overpay(make_client):
    owner, org, _ = studio(make_client, ())
    c = contact(owner, org)
    inv = issued(owner, org, c["id"], "invoice", lines=[line("Shoot", 1000000)])
    pay = f"{base(org)}/docs/{inv['id']}/payments"
    half = inv["total_minor"] * 6 // 10

    with ThreadPoolExecutor(max_workers=2) as ex:
        codes = sorted(r.status_code for r in ex.map(lambda _: owner.post(pay, json={"amount_minor": half}), range(2)))
    assert codes == [201, 409]


# ---- who sees which money ----------------------------------------------------------------------------------------
def test_quotes_are_visible_to_crm_viewers_but_invoices_and_payments_need_finance(make_client):
    owner, org, team = studio(make_client, ("photographer", "admin"), grants={"photographer": ["crm.view", "crm.manage"], "admin": CRM_ALL})
    c = contact(owner, org)
    q, inv = issued(owner, org, c["id"], "quote"), issued(owner, org, c["id"], "invoice")
    p, a = team["photographer"][0], team["admin"][0]
    assert p.get(f"{base(org)}/docs/{q['id']}").status_code == 200
    assert p.get(f"{base(org)}/docs/{inv['id']}").status_code == 403
    assert p.get(f"{base(org)}/docs", params={"kind": "invoice"}).status_code == 403
    assert {d["kind"] for d in p.get(f"{base(org)}/docs").json()} == {"quote"}  # the mixed list leaves invoices out
    assert p.post(f"{base(org)}/docs/{inv['id']}/payments", json={"amount_minor": 1}).status_code == 403
    assert p.post(f"{base(org)}/docs", json={"kind": "invoice", "contact_id": c["id"], "title": "x", "lines": [line()]}).status_code == 403
    assert p.post(f"{base(org)}/docs", json={"kind": "quote", "contact_id": c["id"], "title": "x", "lines": [line()]}).status_code == 201
    assert a.post(f"{base(org)}/docs/{inv['id']}/payments", json={"amount_minor": 100}).status_code == 201


def test_documents_payments_and_expenses_of_another_workspace_do_not_exist(make_client):
    a, org_a, _ = studio(make_client, ())
    b, org_b, _ = studio(make_client, ())
    c = contact(a, org_a)
    inv = issued(a, org_a, c["id"], "invoice")
    pay = a.post(f"{base(org_a)}/docs/{inv['id']}/payments", json={"amount_minor": 100}).json()
    assert b.get(f"{base(org_b)}/docs/{inv['id']}").status_code == 404
    assert b.post(f"{base(org_b)}/docs/{inv['id']}/payments", json={"amount_minor": 100}).status_code == 404
    assert b.delete(f"{base(org_b)}/payments/{pay['id']}").status_code == 404
    assert b.post(f"{base(org_b)}/docs", json={"kind": "quote", "contact_id": c["id"], "title": "x", "lines": [line()]}).status_code == 422
    assert b.get(f"{base(org_a)}/docs/{inv['id']}").status_code == 404


# ---- expenses -----------------------------------------------------------------------------------------------------
def test_expenses_need_finance_and_lock_the_currency(make_client):
    owner, org, team = studio(make_client, ("photographer",), grants={"photographer": ["crm.view", "crm.manage"]})
    c = contact(owner, org)
    vendor = contact(owner, org, "Print Lab", kind="vendor", email="lab@example.com")
    j = job(owner, org, c["id"])
    e = owner.post(f"{base(org)}/expenses", json={"description": "Taxi to venue", "category": "travel", "amount_minor": 45000, "job_id": j["id"], "vendor_id": vendor["id"], "incurred_on": "2027-02-14", "billable": True})
    assert e.status_code == 201 and e.json()["job_name"] == j["name"] and e.json()["vendor_name"] == "Print Lab"
    assert owner.post(f"{base(org)}/expenses", json={"description": "x", "amount_minor": 1, "vendor_id": c["id"]}).status_code == 422  # a client is not a vendor
    assert owner.post(f"{base(org)}/expenses", json={"description": "x", "amount_minor": -5}).status_code == 422
    assert team["photographer"][0].get(f"{base(org)}/expenses").status_code == 403
    assert owner.get(f"{base(org)}/settings").json()["currency_locked"] is True
    assert owner.patch(f"{base(org)}/settings", json={"currency": "USD"}).status_code == 409
    rows = owner.get(f"{base(org)}/expenses").json()
    assert len(rows) == 1
    assert owner.delete(f"{base(org)}/expenses/{rows[0]['id']}").status_code == 204


def test_the_counter_row_is_created_on_first_use(make_client, db):
    owner, org, _ = studio(make_client, ())
    owner.get(f"{base(org)}/settings")
    assert db.scalar(select(CrmSettings).where(CrmSettings.org_id == org)) is not None


def test_two_first_requests_for_a_new_studio_do_not_collide(make_client):
    """The settings page asks for settings and the enquiry form together; both create the row on first use."""
    from concurrent.futures import ThreadPoolExecutor

    owner, org, _ = studio(make_client, ())
    with ThreadPoolExecutor(4) as pool:
        codes = list(pool.map(lambda path: owner.get(f"{base(org)}/{path}").status_code, ["settings", "enquiry", "settings", "enquiry"]))
    assert codes == [200, 200, 200, 200]
