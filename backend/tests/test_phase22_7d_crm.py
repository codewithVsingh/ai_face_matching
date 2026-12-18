"""22.7: the CRM additions - a password and end date on a client's link, the document as a PDF,
receipts on expenses, the accounting CSV and the calendar subscription address."""

from __future__ import annotations

import io

import pytest
from PIL import Image

from tests.crm_support import (
    base,
    contact,
    in_days,
    issued,
    loose_limits,
    studio,
    token_of,
)

LIMITS = ("doc.view", "doc.decide", "doc.logo", "doc.pay", "crm.export", "crm.receipt", "crm.feed")


@pytest.fixture(autouse=True)
def _quiet(monkeypatch):
    loose_limits(monkeypatch, *LIMITS)


def _world(make_client, kind="invoice"):
    owner, org, team = studio(make_client, ("photographer",), grants={"photographer": ["crm.view", "crm.manage"]})
    c = contact(owner, org)
    d = issued(owner, org, c["id"], kind)
    tok = token_of(owner.get(f"{base(org)}/docs/{d['id']}/link").json()["path"])
    return owner, org, team, c, d, tok


# ---- password and end date -------------------------------------------------------------------------------
def test_a_password_hides_the_page_until_unlocked(make_client):
    owner, org, _t, _c, d, tok = _world(make_client)
    visitor = make_client()
    assert visitor.get(f"/api/doc/{tok}").status_code == 200  # no password: the link alone opens it
    r = owner.put(f"{base(org)}/docs/{d['id']}/link-settings", json={"password": "correct horse"})
    assert r.status_code == 200 and r.json()["has_password"] is True
    shut = visitor.get(f"/api/doc/{tok}")
    assert shut.status_code == 401 and shut.json()["detail"]["code"] == "password_required"
    assert "total" not in shut.text and "Asha" not in shut.text  # nothing about the document leaks
    assert visitor.post(f"/api/doc/{tok}/unlock", json={"password": "wrong password"}).status_code == 403
    ok = visitor.post(f"/api/doc/{tok}/unlock", json={"password": "correct horse"})
    assert ok.status_code == 200
    pass_ = ok.json()["pass"]
    assert visitor.get(f"/api/doc/{tok}", headers={"X-Doc-Pass": pass_}).status_code == 200
    assert visitor.get(f"/api/doc/{tok}", headers={"X-Doc-Pass": "1.deadbeef"}).status_code == 401
    assert visitor.get(f"/api/doc/{tok}/pdf").status_code == 404  # the page says "password"; the other doors just stay shut
    assert visitor.post(f"/api/doc/{tok}/decision", json={"decision": "accepted", "name": "Asha Rao", "confirm": True}).status_code == 404
    assert visitor.get(f"/api/doc/{tok}/pdf", headers={"X-Doc-Pass": pass_}).status_code == 200
    assert visitor.post(f"/api/doc/{tok}/pay", json={}).status_code in (401, 404)  # no pass, no payment either
    # a new password ends every page opened with the old one
    owner.put(f"{base(org)}/docs/{d['id']}/link-settings", json={"password": "another one"})
    assert visitor.get(f"/api/doc/{tok}", headers={"X-Doc-Pass": pass_}).status_code == 401
    # removing it opens the page again
    owner.put(f"{base(org)}/docs/{d['id']}/link-settings", json={"remove_password": True})
    assert visitor.get(f"/api/doc/{tok}").status_code == 200


def test_the_password_attempts_are_limited(make_client, monkeypatch):
    owner, org, _t, _c, d, tok = _world(make_client)
    owner.put(f"{base(org)}/docs/{d['id']}/link-settings", json={"password": "correct horse"})
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "rate_limit_enabled", True)
    visitor = make_client()
    codes = [visitor.post(f"/api/doc/{tok}/unlock", json={"password": f"guess number {i}"}).status_code for i in range(14)]
    assert 429 in codes
    assert visitor.post(f"/api/doc/{tok}/unlock", json={"password": "correct horse"}).status_code == 429  # even the right one


def test_an_end_date_stops_the_link_and_a_past_date_is_refused(make_client, db):
    from datetime import UTC, datetime, timedelta

    from sqlalchemy import update

    from app.models import CrmDoc

    owner, org, _t, _c, d, tok = _world(make_client)
    assert owner.put(f"{base(org)}/docs/{d['id']}/link-settings", json={"expires_on": in_days(-1)}).status_code == 422
    ok = owner.put(f"{base(org)}/docs/{d['id']}/link-settings", json={"expires_on": in_days(5)})
    assert ok.status_code == 200 and ok.json()["expires_at"]
    visitor = make_client()
    assert visitor.get(f"/api/doc/{tok}").status_code == 200
    db.execute(update(CrmDoc).where(CrmDoc.id == d["id"]).values(link_expires_at=datetime.now(UTC) - timedelta(minutes=1)))
    db.commit()
    assert visitor.get(f"/api/doc/{tok}").status_code == 404  # the same answer as for a link that never existed
    owner.put(f"{base(org)}/docs/{d['id']}/link-settings", json={})  # no end date: open again
    assert visitor.get(f"/api/doc/{tok}").status_code == 200


def test_link_settings_need_the_right_to_write_that_document(make_client):
    owner, org, team, _c, d, _tok = _world(make_client)  # the photographer has crm.manage but not finance.manage
    ph = team["photographer"][0]
    assert ph.get(f"{base(org)}/docs/{d['id']}/link-settings").status_code == 403
    assert ph.put(f"{base(org)}/docs/{d['id']}/link-settings", json={"password": "correct horse"}).status_code == 403
    assert owner.put(f"{base(org)}/docs/{d['id']}/link-settings", json={"password": "short"}).status_code == 422
    assert owner.put(f"{base(org)}/docs/{d['id']}/link-settings", json={"password": "correct horse", "remove_password": True}).status_code == 422


# ---- PDF ---------------------------------------------------------------------------------------------------
def test_pdf_for_staff_and_client(make_client):
    owner, org, _t, c, d, tok = _world(make_client)
    r = owner.get(f"{base(org)}/docs/{d['id']}/pdf")
    assert r.status_code == 200 and r.headers["content-type"] == "application/pdf"
    assert r.content.startswith(b"%PDF-") and len(r.content) > 1500
    assert "attachment" in r.headers["content-disposition"]
    visitor = make_client()
    assert visitor.get(f"/api/doc/{tok}/pdf").content.startswith(b"%PDF-")
    assert visitor.get("/api/doc/not-a-token/pdf").status_code == 404
    draft = owner.post(f"{base(org)}/docs", json={"kind": "quote", "contact_id": c["id"], "title": "Draft", "lines": [{"description": "Album", "qty_x100": 100, "unit_minor": 100000, "discount_bp": 0, "tax_bp": 1800}]}).json()
    assert owner.get(f"{base(org)}/docs/{draft['id']}/pdf").status_code == 200  # a draft can be checked before issuing


def test_pdf_handles_devanagari_and_the_rupee_sign(make_client):
    owner, org, _t, c, _d, _tok = _world(make_client)
    d = issued(owner, org, c["id"], "quote", title="शादी की फोटोग्राफी ₹", lines=[{"description": "स्टूडियो एल्बम — 30 pages", "qty_x100": 100, "unit_minor": 250000, "discount_bp": 0, "tax_bp": 1800}])
    r = owner.get(f"{base(org)}/docs/{d['id']}/pdf")
    assert r.status_code == 200 and r.content.startswith(b"%PDF-")


# ---- receipts -----------------------------------------------------------------------------------------------
def _png() -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (40, 30), (200, 30, 30)).save(out, "PNG")
    return out.getvalue()


def test_receipts_attach_download_and_go_with_the_expense(make_client):
    owner, org, team, _c, _d, _t = _world(make_client)
    e = owner.post(f"{base(org)}/expenses", json={"description": "Memory cards", "amount_minor": 450000, "category": "equipment"}).json()
    assert e["receipt_name"] is None
    up = owner.put(f"{base(org)}/expenses/{e['id']}/receipt", files={"file": ("bill.png", _png(), "image/png")})
    assert up.status_code == 200 and up.json()["receipt_name"] == "bill.png"
    got = owner.get(f"{base(org)}/expenses/{e['id']}/receipt")
    assert got.status_code == 200 and got.content == _png() and got.headers["content-type"] == "image/png"
    assert got.headers["x-content-type-options"] == "nosniff"
    assert owner.get(f"{base(org)}/expenses").json()[0]["receipt_name"] == "bill.png"
    pdf = owner.put(f"{base(org)}/expenses/{e['id']}/receipt", files={"file": ("bill.pdf", b"%PDF-1.4 minimal", "application/pdf")})
    assert pdf.status_code == 200 and pdf.json()["receipt_name"] == "bill.pdf"  # replaces
    # who may: the photographer has neither finance right
    ph = team["photographer"][0]
    assert ph.get(f"{base(org)}/expenses/{e['id']}/receipt").status_code == 403
    assert ph.put(f"{base(org)}/expenses/{e['id']}/receipt", files={"file": ("x.png", _png(), "image/png")}).status_code == 403
    assert owner.delete(f"{base(org)}/expenses/{e['id']}/receipt").status_code == 204
    assert owner.get(f"{base(org)}/expenses/{e['id']}/receipt").status_code == 404
    owner.put(f"{base(org)}/expenses/{e['id']}/receipt", files={"file": ("bill.png", _png(), "image/png")})
    assert owner.delete(f"{base(org)}/expenses/{e['id']}").status_code == 204  # the receipt goes with it
    assert owner.get(f"{base(org)}/expenses/{e['id']}/receipt").status_code == 404


def test_receipts_are_checked_by_content_not_by_name(make_client):
    owner, org, _t, _c, _d, _tok = _world(make_client)
    e = owner.post(f"{base(org)}/expenses", json={"description": "Fuel", "amount_minor": 90000}).json()
    url = f"{base(org)}/expenses/{e['id']}/receipt"
    assert owner.put(url, files={"file": ("receipt.pdf", b"<html><script>alert(1)</script>", "application/pdf")}).status_code == 422
    assert owner.put(url, files={"file": ("receipt.png", b"MZ\x90\x00 an executable", "image/png")}).status_code == 422
    assert owner.put(url, files={"file": ("big.png", b"\x89PNG\r\n\x1a\n" + b"0" * (3 * 1024 * 1024), "image/png")}).status_code == 413
    other = owner.post(f"{base(org)}/expenses", json={"description": "x", "amount_minor": 1}).json()
    assert owner.put(f"{base(org)}/expenses/{other['id']}/receipt", files={"file": ("a.png", _png(), "image/png")}).status_code == 200
    # a different workspace cannot reach it
    stranger, org2, _t2 = studio(make_client, ())
    assert stranger.get(f"{base(org2)}/expenses/{other['id']}/receipt").status_code == 404


# ---- accounting CSV --------------------------------------------------------------------------------------------
def test_accounting_csv_for_invoices_payments_and_expenses(make_client):
    owner, org, team, _c, d, _tok = _world(make_client)
    owner.post(f"{base(org)}/docs/{d['id']}/payments", json={"amount_minor": 1000000, "method": "upi", "reference": "=HYPERLINK(1)"})
    owner.post(f"{base(org)}/expenses", json={"description": "+cmd|' /C calc'!A0", "amount_minor": 12345, "billable": True})
    inv = owner.get(f"{base(org)}/accounting.csv", params={"what": "invoices"})
    assert inv.status_code == 200 and inv.headers["content-type"].startswith("text/csv")
    body = inv.content.decode("utf-8-sig").splitlines()
    assert body[0].startswith("Date,Number,Client") and "50000.00" in body[1] and "10000.00" in body[1] and "40000.00" in body[1]
    pay = owner.get(f"{base(org)}/accounting.csv", params={"what": "payments"}).content.decode("utf-8-sig")
    assert "10000.00" in pay and "'=HYPERLINK(1)" in pay  # a formula is shown as text, never run
    exp = owner.get(f"{base(org)}/accounting.csv", params={"what": "expenses"}).content.decode("utf-8-sig")
    assert "123.45" in exp and "'+cmd" in exp
    assert owner.get(f"{base(org)}/accounting.csv", params={"what": "everything"}).status_code == 422
    assert team["photographer"][0].get(f"{base(org)}/accounting.csv", params={"what": "invoices"}).status_code == 403
    assert owner.get(f"{base(org)}/accounting.csv", params={"what": "invoices", "from": in_days(30), "to": in_days(60)}).content.decode("utf-8-sig").count("\n") == 1


# ---- calendar subscription address ---------------------------------------------------------------------------------
def test_the_calendar_feed_can_be_switched_on_replaced_and_off(make_client):
    owner, org, team, _c, _d, _tok = _world(make_client)
    feed = f"{base(org)}/calendar-feed"
    off = owner.get(feed).json()
    assert off == {"enabled": False, "invoices": False, "path": None}
    assert make_client().get("/api/studio-feed/forged.token.ics").status_code == 404
    on = owner.put(feed, json={"enabled": True, "invoices": True}).json()
    assert on["enabled"] and on["path"].startswith("/api/studio-feed/") and on["path"].endswith(".ics")
    anon = make_client()
    r = anon.get(on["path"])
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/calendar")
    text = r.content.decode()
    assert text.startswith("BEGIN:VCALENDAR") and "X-WR-CALNAME" in text and "REFRESH-INTERVAL" in text
    assert "Invoice" in text and "due" in text  # the due date is there ...
    assert "50000" not in text and "Asha" not in text  # ... an amount and a client name are not
    again = owner.post(f"{feed}/replace").json()
    assert again["path"] != on["path"]
    assert anon.get(on["path"]).status_code == 404 and anon.get(again["path"]).status_code == 200
    owner.put(feed, json={"enabled": False})
    assert anon.get(again["path"]).status_code == 404
    # who may switch it on
    ph = team["photographer"][0]
    assert ph.get(feed).status_code == 200  # crm.manage
    assert ph.put(feed, json={"enabled": True, "invoices": True}).status_code == 403  # invoice dates need finance access


# ---- follow-ups on the client's timeline (P19-12) -------------------------------------------------------------------
def test_a_follow_up_made_on_the_enquiry_stays_on_the_client_after_converting(make_client):
    from tests.crm_support import lead

    owner, org, _t = studio(make_client, ())
    r = lead(owner, org, "Meera Shah")
    owner.post(f"{base(org)}/notes", json={"lead_id": r["id"], "kind": "follow_up", "body": "Send album ideas", "due_at": f"{in_days(3)}T10:00:00+00:00"})
    owner.post(f"{base(org)}/notes", json={"lead_id": r["id"], "body": "Prefers evening calls"})
    c = owner.post(f"{base(org)}/leads/{r['id']}/convert").json()
    acc = owner.get(f"{base(org)}/contacts/{c['id']}/account").json()
    assert sorted(n["body"] for n in acc["timeline"]) == ["Prefers evening calls", "Send album ideas"]
