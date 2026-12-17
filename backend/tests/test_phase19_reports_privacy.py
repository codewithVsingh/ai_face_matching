"""Phase 19: the dashboard and reports against a known fixture, CSV safety, what the audit trail may
hold, erasing a client, the follow-up sweep, and the rule that the CRM never touches guest or face data."""

from __future__ import annotations

import re
from datetime import timedelta
from pathlib import Path

from sqlalchemy import select

from app.models import AuditEvent, Contact, CrmDoc, CrmNote
from tests.conftest import new_event
from tests.crm_support import (
    H,
    base,
    contact,
    in_days,
    issued,
    job,
    line,
    loose_limits,
    now,
    studio,
)


def _fixture(owner, org):
    """Two clients, two jobs this month, one paid invoice, one part paid, one expense, one fee."""
    a = contact(owner, org, "Asha Rao")
    b = contact(owner, org, "Globex Events", kind="company", email="hello@globex.example.com")
    today = now().date().isoformat()
    j1 = job(owner, org, a["id"], "Rao wedding", shoot_start=in_days(1))
    j2 = job(owner, org, b["id"], "Globex gala", shoot_start=in_days(2))
    freelancer = contact(owner, org, "Dev Shah", kind="freelancer", email="dev@example.com")
    owner.post(f"{base(org)}/jobs/{j1['id']}/assignments", json={"contact_id": freelancer["id"], "fee_minor": 300000})
    i1 = issued(owner, org, a["id"], "invoice", job_id=j1["id"], lines=[line("Wedding", 1000000)])
    i2 = issued(owner, org, b["id"], "invoice", job_id=j2["id"], lines=[line("Gala", 2000000)])
    owner.post(f"{base(org)}/docs/{i1['id']}/payments", json={"amount_minor": 1000000, "received_on": today})
    owner.post(f"{base(org)}/docs/{i2['id']}/payments", json={"amount_minor": 500000, "received_on": today})
    owner.post(f"{base(org)}/expenses", json={"description": "Travel", "category": "travel", "amount_minor": 100000, "job_id": j1["id"], "incurred_on": today})
    return a, b, j1, j2, i1, i2


def _section(report, key):
    return next(s for s in report["sections"] if s["key"] == key)


# ---- numbers against a known fixture -----------------------------------------------------------------
def test_finance_report_matches_the_fixture(make_client):
    owner, org, _ = studio(make_client, ())
    _fixture(owner, org)
    rep = owner.get(f"{base(org)}/reports/finance", params={"to": in_days(30)}).json()
    month = next(r for r in _section(rep, "revenue")["rows"] if r["month"] == now().strftime("%Y-%m"))
    assert (month["invoiced_minor"], month["received_minor"], month["expenses_minor"]) == (3000000, 1500000, 100000)
    ageing = {r["bucket"]: r for r in _section(rep, "ageing")["rows"]}
    assert ageing["Not yet due"]["count"] == 1 and ageing["Not yet due"]["balance_minor"] == 1500000  # only Globex still owes
    assert _section(rep, "expenses")["rows"] == [{"category": "travel", "count": 1, "amount_minor": 100000}]
    profit = {r["job"]: r for r in _section(rep, "profit")["rows"]}
    assert profit["Rao wedding"]["profit_minor"] == 1000000 - 100000 - 300000
    assert profit["Globex gala"]["profit_minor"] == 500000
    assert len(owner.get(f"{base(org)}/reports/finance").json()["sections"][0]["rows"]) == 12  # twelve months by default


def test_refunds_reduce_what_was_received(make_client):
    owner, org, _ = studio(make_client, ())
    _a, _b, _j1, _j2, i1, _i2 = _fixture(owner, org)
    owner.post(f"{base(org)}/docs/{i1['id']}/payments", json={"amount_minor": -200000})
    month = next(r for r in _section(owner.get(f"{base(org)}/reports/finance").json(), "revenue")["rows"] if r["month"] == now().strftime("%Y-%m"))
    assert month["received_minor"] == 1300000


def test_sales_report_counts_stages_sources_and_conversion(make_client):
    owner, org, _ = studio(make_client, ())
    ids = [owner.post(f"{base(org)}/leads", json={"name": f"L{i}", "source": "referral" if i < 2 else "manual", "budget_minor": 100000}).json()["id"] for i in range(4)]
    owner.post(f"{base(org)}/leads/{ids[0]}/stage", json={"stage": "won"})
    owner.post(f"{base(org)}/leads/{ids[1]}/stage", json={"stage": "lost", "lost_reason": "Price"})
    owner.post(f"{base(org)}/leads/{ids[2]}/stage", json={"stage": "contacted"})
    rep = owner.get(f"{base(org)}/reports/sales").json()
    pipe = {r["stage"]: r["count"] for r in _section(rep, "pipeline")["rows"]}
    assert pipe == {"new": 1, "contacted": 1, "quoted": 0, "won": 1, "lost": 1}
    summary = {r["measure"]: r["value"] for r in _section(rep, "sales_summary")["rows"]}
    assert summary["Enquiries received"] == 4 and summary["Won"] == 1 and summary["Lost"] == 1 and summary["Win rate (won of won + lost)"] == 50
    assert {r["source"]: r["count"] for r in _section(rep, "sources")["rows"]} == {"referral": 2, "manual": 2}


def test_operations_report_counts_jobs_per_person_and_hides_fees_without_finance(make_client):
    owner, org, team = studio(make_client, ("photographer",), grants={"photographer": ["crm.view"]})
    _fixture(owner, org)
    rep = owner.get(f"{base(org)}/reports/operations").json()
    row = _section(rep, "team")["rows"][0]
    assert row["person"] == "Dev Shah (freelancer)" and row["jobs"] == 1 and row["fees_minor"] == 300000
    theirs = team["photographer"][0].get(f"{base(org)}/reports/operations").json()
    assert "fees_minor" not in _section(theirs, "team")["rows"][0]
    assert all(c["key"] != "fees_minor" for c in _section(theirs, "team")["columns"])


def test_report_ranges_are_checked(make_client):
    owner, org, _ = studio(make_client, ())
    assert owner.get(f"{base(org)}/reports/sales", params={"from": "2027-02-01", "to": "2027-01-01"}).status_code == 422
    assert owner.get(f"{base(org)}/reports/sales", params={"from": "2020-01-01", "to": "2027-01-01"}).status_code == 422
    assert owner.get(f"{base(org)}/reports/nonsense").status_code == 422


def test_dashboard_tiles_and_money_only_for_finance_viewers(make_client):
    owner, org, team = studio(make_client, ("photographer",), grants={"photographer": ["crm.view"]})
    _fixture(owner, org)
    owner.post(f"{base(org)}/leads", json={"name": "Fresh"})
    t = owner.get(f"{base(org)}/dashboard").json()["tiles"]
    assert t["open_leads"] == 1 and t["booked_jobs"] == 2 and t["upcoming_jobs_30d"] == 2
    assert (t["revenue_month_minor"], t["invoiced_month_minor"], t["outstanding_minor"], t["overdue_minor"]) == (1500000, 3000000, 1500000, 0)
    dash = team["photographer"][0].get(f"{base(org)}/dashboard").json()
    assert dash["tiles"]["booked_jobs"] == 2 and dash["tiles"]["revenue_month_minor"] is None and dash["tiles"]["outstanding_minor"] is None
    assert {i["kind"] for i in dash["next_14_days"]} <= {"shoot", "appointment", "delivery", "follow_up"}  # no invoice due dates


# ---- csv ----------------------------------------------------------------------------------------------------------
def test_csv_is_formula_safe_decimal_money_and_rate_limited(make_client, monkeypatch):
    loose_limits(monkeypatch, "crm.export")
    owner, org, _ = studio(make_client, ())
    c = contact(owner, org)
    job(owner, org, c["id"], '=HYPERLINK("http://x.example.com","go")', shoot_start=in_days(1))
    inv = issued(owner, org, c["id"], "invoice", lines=[line("x", 1234567)])
    owner.post(f"{base(org)}/docs/{inv['id']}/payments", json={"amount_minor": 1234567})
    r = owner.get(f"{base(org)}/reports/finance/profit.csv", params={"to": in_days(30)})
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    assert 'attachment; filename="finance-profit.csv"' == r.headers["content-disposition"]
    text = r.content.decode("utf-8-sig")
    assert "'=HYPERLINK" in text and "\r\n=HYPERLINK" not in text and ",=" not in text
    money_csv = owner.get(f"{base(org)}/reports/finance/revenue.csv").content.decode("utf-8-sig")
    assert "12345.67" in money_csv  # a plain decimal, no currency symbol or thousands separator
    assert owner.get(f"{base(org)}/reports/finance/nothing.csv").status_code == 404


def test_csv_downloads_are_rate_limited(make_client, monkeypatch):
    loose_limits(monkeypatch, "crm.export", value="2/3600")
    owner, org, _ = studio(make_client, ())
    codes = [owner.get(f"{base(org)}/reports/sales/pipeline.csv").status_code for _ in range(3)]
    assert codes == [200, 200, 429]


def test_the_finance_csv_needs_finance_view(make_client, monkeypatch):
    loose_limits(monkeypatch, "crm.export")
    _owner, org, team = studio(make_client, ("photographer",), grants={"photographer": ["crm.view"]})
    assert team["photographer"][0].get(f"{base(org)}/reports/finance/revenue.csv").status_code == 403
    assert team["photographer"][0].get(f"{base(org)}/reports/sales/pipeline.csv").status_code == 200


# ---- the audit trail -----------------------------------------------------------------------------------------------
def test_audit_rows_hold_ids_and_counts_but_no_names_addresses_or_amounts(make_client, db, monkeypatch):
    loose_limits(monkeypatch, "enquiry.submit", "enquiry.link", "enquiry.address", "enquiry.view", "doc.view", "doc.decide", "crm.export")
    owner, org, _ = studio(make_client, ())
    a, _b, _j1, _j2, _i1, _i2 = _fixture(owner, org)
    q = issued(owner, org, a["id"], "quote")
    tok = owner.get(f"{base(org)}/docs/{q['id']}/link").json()["path"].rsplit("/", 1)[1]
    make_client().post(f"/api/doc/{tok}/decision", json={"decision": "accepted", "confirm": True, "name": "Asha Rao"})
    etok = owner.get(f"{base(org)}/enquiry").json()["path"].rsplit("/", 1)[1]
    make_client().post(f"/api/enquire/{etok}", json={"name": "Meera Iyer", "email": "meera@example.com", "consent": True, "notice_version": 1, "website": ""})
    owner.post(f"{base(org)}/contacts/{a['id']}/erase", json={"confirm_text": "ERASE"})
    owner.get(f"{base(org)}/reports/finance/revenue.csv")
    rows = list(db.scalars(select(AuditEvent).where(AuditEvent.org_id == org, AuditEvent.action.like("crm.%"))))
    actions = {r.action for r in rows}
    assert {"crm.doc_issue", "crm.doc_decision", "crm.enquiry_received", "crm.contact_erase", "crm.payment_record", "crm.report_export"} <= actions
    blob = " ".join(f"{r.action} {r.object_type} {r.object_id} {r.meta}" for r in rows).lower()
    for needle in ("asha", "rao", "meera", "iyer", "globex", "example.com", "dev shah", "@", "http", tok.lower(), etok.lower(), "1000000", "500000", "1234567"):
        assert needle not in blob, needle
    assert not any(k in r.meta for r in rows for k in ("email", "name", "amount_minor", "total_minor", "phone", "token", "body", "title"))


def test_the_activity_page_has_a_studio_filter_that_lists_only_crm_actions(make_client):
    owner, org, _ = studio(make_client, ())
    contact(owner, org, "Asha Rao")
    r = owner.get("/api/activity", params={"category": "studio"}, headers={H: org})
    assert r.status_code == 200, r.text
    actions = {i["action"] for i in r.json()["items"]}
    assert "crm.contact_create" in actions
    assert all(a.startswith("crm.") for a in actions)
    assert "Asha" not in r.text


# ---- erasing a client ------------------------------------------------------------------------------------------------
def test_erasing_a_client_removes_personal_details_and_keeps_issued_records(make_client, db):
    owner, org, _ = studio(make_client, ())
    a = contact(owner, org, "Asha Rao", phone="+91 98000 11111", address="12 Lake Road", tax_id="GSTIN-X", notes="Allergic to flash")
    lead = owner.post(f"{base(org)}/leads", json={"name": "Asha", "email": "asha@example.com", "message": "Hello", "contact_id": a["id"]}).json()
    owner.post(f"{base(org)}/notes", json={"contact_id": a["id"], "body": "Likes candid shots"})
    owner.post(f"{base(org)}/notes", json={"lead_id": lead["id"], "kind": "follow_up", "body": "Ring", "due_at": now().isoformat()})
    j = job(owner, org, a["id"], "Rao wedding", notes="Mother is shy", shoot_start=in_days(5))
    ev = new_event(owner, "Rao wedding")
    owner.post(f"{base(org)}/jobs/{j['id']}/link-event", json={"event_id": ev["id"]})
    owner.patch(f"/api/events/{ev['id']}", json={"client_name": "Asha Rao", "client_email": "asha@example.com", "client_phone": "+91 98000 11111"})
    when = (now() + timedelta(days=3)).replace(microsecond=0)
    owner.post(f"{base(org)}/appointments", json={"title": "Call Asha", "starts_at": when.isoformat(), "ends_at": (when + timedelta(hours=1)).isoformat(), "contact_id": a["id"]})
    draft = owner.post(f"{base(org)}/docs", json={"kind": "quote", "contact_id": a["id"], "title": "Draft for Asha", "lines": [line()]}).json()
    inv = issued(owner, org, a["id"], "invoice", job_id=j["id"])
    owner.post(f"{base(org)}/docs/{inv['id']}/payments", json={"amount_minor": 100000})

    assert owner.post(f"{base(org)}/contacts/{a['id']}/erase", json={"confirm_text": "erase"}).status_code == 422  # exact word
    r = owner.post(f"{base(org)}/contacts/{a['id']}/erase", json={"confirm_text": "ERASE"})
    assert r.status_code == 200
    c = r.json()
    assert c["name"] == "Erased contact" and c["erased"] is True and not any(c.get(k) for k in ("email", "phone", "address", "tax_id", "notes"))
    assert owner.post(f"{base(org)}/contacts/{a['id']}/erase", json={"confirm_text": "ERASE"}).status_code == 409
    assert owner.post(f"{base(org)}/contacts/{a['id']}/unarchive").status_code == 409  # stays gone
    assert owner.patch(f"{base(org)}/contacts/{a['id']}", json={"email": "back@example.com"}).status_code == 409

    got_lead = owner.get(f"{base(org)}/leads/{lead['id']}").json()
    assert got_lead["name"] == "Erased contact" and got_lead["email"] is None and got_lead["message"] is None
    assert owner.get(f"{base(org)}/notes", params={"contact_id": a["id"]}).json() == []
    assert owner.get(f"{base(org)}/notes", params={"lead_id": lead["id"]}).json() == []
    assert db.scalar(select(CrmNote.id).where(CrmNote.org_id == org)) is None
    assert owner.get(f"{base(org)}/appointments").json() == []
    assert owner.get(f"{base(org)}/docs/{draft['id']}").status_code == 404
    jj = owner.get(f"{base(org)}/jobs/{j['id']}").json()
    assert jj["name"] == "Job of an erased contact" and jj["notes"] is None and jj["shoot_start"] == in_days(5)
    e = owner.get(f"/api/events/{ev['id']}").json()
    assert (e["client_name"], e["client_email"], e["client_phone"]) == (None, None, None)
    # the accounting records are exactly as issued
    kept = owner.get(f"{base(org)}/docs/{inv['id']}").json()
    assert kept["state"] == "issued" and kept["total_minor"] == inv["total_minor"] and kept["paid_minor"] == 100000 and kept["number"] == inv["number"]
    row = db.scalar(select(CrmDoc).where(CrmDoc.id == inv["id"]))
    assert row.client_snapshot["name"] == "Asha Rao"
    # the printable copy staff see carries the client block as issued (name, address, tax number; no e-mail or phone)
    assert kept["client"] == {"name": "Asha Rao", "address": "12 Lake Road", "tax_id": "GSTIN-X"}
    # and nothing new can be addressed to an erased client
    assert owner.post(f"{base(org)}/docs", json={"kind": "quote", "contact_id": a["id"], "title": "x", "lines": [line()]}).status_code == 409
    assert owner.post(f"{base(org)}/jobs", json={"contact_id": a["id"], "name": "x"}).status_code == 409
    assert db.scalar(select(Contact.erased_at).where(Contact.id == a["id"])) is not None


def test_erasing_needs_crm_manage_and_a_companys_people_are_only_detached(make_client):
    owner, org, team = studio(make_client, ("photographer",), grants={"photographer": ["crm.view"]})
    co = contact(owner, org, "Globex", kind="company", email="hello@globex.example.com")
    p = contact(owner, org, "Priya", company_id=co["id"], email="priya@example.com")
    assert team["photographer"][0].post(f"{base(org)}/contacts/{co['id']}/erase", json={"confirm_text": "ERASE"}).status_code == 403
    assert owner.post(f"{base(org)}/contacts/{co['id']}/erase", json={"confirm_text": "ERASE"}).status_code == 200
    person = owner.get(f"{base(org)}/contacts/{p['id']}").json()
    assert person["email"] == "priya@example.com" and person["company_id"] is None and person["erased"] is False


# ---- client account ----------------------------------------------------------------------------------------------------
def test_client_account_sums_a_companys_people_and_hides_money_without_finance(make_client):
    owner, org, team = studio(make_client, ("photographer",), grants={"photographer": ["crm.view"]})
    co = contact(owner, org, "Globex", kind="company", email="hello@globex.example.com")
    p = contact(owner, org, "Priya", company_id=co["id"], email="priya@example.com")
    j = job(owner, org, p["id"], "Annual meet", shoot_start=in_days(9))
    inv = issued(owner, org, p["id"], "invoice", job_id=j["id"], lines=[line("Coverage", 2000000)])
    owner.post(f"{base(org)}/docs/{inv['id']}/payments", json={"amount_minor": 500000})
    owner.post(f"{base(org)}/notes", json={"contact_id": co["id"], "body": "Prefers morning calls"})
    acc = owner.get(f"{base(org)}/contacts/{co['id']}/account").json()
    assert [x["name"] for x in acc["people"]] == ["Priya"] and [x["name"] for x in acc["jobs"]] == ["Annual meet"]
    assert [x["number"] for x in acc["docs"]] == [inv["number"]]
    assert (acc["billed_minor"], acc["paid_minor"], acc["owed_minor"]) == (2000000, 500000, 1500000)
    assert [n["body"] for n in acc["timeline"]] == ["Prefers morning calls"]
    seen = team["photographer"][0].get(f"{base(org)}/contacts/{co['id']}/account").json()
    assert seen["billed_minor"] is None and seen["paid_minor"] is None and seen["owed_minor"] is None
    assert all(d["kind"] != "invoice" for d in seen["docs"])


# ---- follow-up sweep -------------------------------------------------------------------------------------------------------
def test_the_sweep_tells_about_a_due_follow_up_once_and_not_after_it_is_done(make_client, db):
    from app.crm import sweep

    owner, org, _ = studio(make_client, ())
    lead = owner.post(f"{base(org)}/leads", json={"name": "Ravi"}).json()
    n1 = owner.post(f"{base(org)}/notes", json={"lead_id": lead["id"], "kind": "follow_up", "body": "Ring", "due_at": (now() - timedelta(hours=1)).isoformat()}).json()
    n2 = owner.post(f"{base(org)}/notes", json={"lead_id": lead["id"], "kind": "follow_up", "body": "Done already", "due_at": (now() - timedelta(hours=2)).isoformat()}).json()
    owner.post(f"{base(org)}/notes", json={"lead_id": lead["id"], "kind": "follow_up", "body": "Later", "due_at": (now() + timedelta(days=2)).isoformat()})
    owner.patch(f"{base(org)}/notes/{n2['id']}", json={"done": True})
    assert sweep.sweep(db)["follow_ups"] == 1
    assert sweep.sweep(db)["follow_ups"] == 0
    items = [n for n in owner.get("/api/notifications", headers={"X-Workspace-Id": org}).json()["items"] if n["kind"] == "crm.follow_up_due"]
    assert len(items) == 1 and items[0]["link"] == f"/app/crm/leads/{lead['id']}"
    assert n1["id"]


# ---- the CRM never reads guest, face or search data --------------------------------------------------------------------------
def test_crm_code_never_touches_guest_face_or_search_tables():
    root = Path(__file__).resolve().parents[1] / "app"
    files = [*(root / "crm").glob("*.py"), *root.joinpath("api").glob("crm_*.py")]
    assert len(files) >= 9
    banned = re.compile(r"\b(FaceEmbedding|GuestSession|GuestMatch|FaceSuppression|GuestSubscription|MediaAsset|SelfieCheck|AccessGrant)\b")
    allowed_progress = {"crm_ops.py"}  # the job progress reads photo counts and link state, nothing about people
    for f in files:
        hits = set(banned.findall(f.read_text(encoding="utf-8")))
        if f.name in allowed_progress:
            assert hits <= {"MediaAsset", "AccessGrant"}, (f.name, hits)
        else:
            assert not hits, (f.name, hits)
    ops = (root / "api" / "crm_ops.py").read_text(encoding="utf-8")
    assert "FaceEmbedding" not in ops and "GuestSession" not in ops and "GuestMatch" not in ops
