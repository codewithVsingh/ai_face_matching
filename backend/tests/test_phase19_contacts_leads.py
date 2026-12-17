"""Phase 19: who may use the CRM, contacts, notes and follow-ups, leads and their stages, the public
enquiry form, and copying a confirmed guest e-mail from an event's lead card into the CRM."""

from __future__ import annotations

from datetime import timedelta

import pytest

from app.config import get_settings
from app.models import Lead
from tests.conftest import new_event
from tests.crm_support import (
    CRM_ALL,
    H,
    base,
    contact,
    lead,
    loose_limits,
    now,
    org_of,
    studio,
    token_of,
)


# ---- who may use it -----------------------------------------------------------------------------
def test_the_owner_has_it_and_everyone_else_has_nothing_until_granted(make_client):
    owner, org, team = studio(make_client)
    assert owner.get(f"{base(org)}/settings").status_code == 200
    for role, (c, _info) in team.items():
        assert c.get(f"{base(org)}/settings").status_code == 403, role
        assert c.get(f"{base(org)}/leads").status_code == 403, role
        assert c.post(f"{base(org)}/leads", json={"name": "x"}).status_code == 403, role
    stranger = make_client()
    from tests.conftest import register

    register(stranger)
    assert stranger.get(f"{base(org)}/leads").status_code == 404  # another workspace: it does not exist


def test_a_view_grant_reads_but_cannot_change_and_money_needs_finance(make_client):
    owner, org, team = studio(make_client, ("admin", "photographer"), grants={"admin": ["crm.view"], "photographer": ["crm.view", "crm.manage"]})
    admin, photog = team["admin"][0], team["photographer"][0]
    contact(owner, org)
    assert admin.get(f"{base(org)}/contacts").status_code == 200
    assert admin.post(f"{base(org)}/contacts", json={"name": "Nope"}).status_code == 403
    assert photog.post(f"{base(org)}/contacts", json={"name": "Yes"}).status_code == 201
    # money is a separate permission: neither of them may read invoices, payments, expenses or reports
    for c in (admin, photog):
        assert c.get(f"{base(org)}/payments").status_code == 403
        assert c.get(f"{base(org)}/expenses").status_code == 403
        assert c.get(f"{base(org)}/reports/finance").status_code == 403
        assert c.get(f"{base(org)}/docs", params={"kind": "invoice"}).status_code == 403
        assert c.get(f"{base(org)}/reports/sales").status_code == 200
    assert photog.patch(f"{base(org)}/settings", json={"default_tax_bp": 500}).status_code == 403


def test_event_scoped_roles_can_never_hold_the_crm_even_if_the_owner_tries(make_client):
    owner, org, team = studio(make_client, ("collaborator", "organizer"), grants={"collaborator": CRM_ALL, "organizer": CRM_ALL})
    for role, (c, _i) in team.items():
        assert c.get(f"{base(org)}/leads").status_code == 403, role
        assert c.get(f"{base(org)}/dashboard").status_code == 403, role
        me = next(m for m in c.get("/api/auth/me").json()["memberships"] if m["org_id"] == org)
        assert "crm.view" not in me["capabilities"], role  # the portal never shows them the item either
    owner_caps = next(m for m in owner.get("/api/auth/me").json()["memberships"] if m["org_id"] == org)["capabilities"]
    assert {"crm.view", "crm.manage", "finance.view", "finance.manage"} <= set(owner_caps)


# ---- contacts -------------------------------------------------------------------------------------
def test_contacts_people_companies_and_what_is_refused(make_client):
    owner, org, _ = studio(make_client, ())
    co = contact(owner, org, "Globex Events", kind="company", email="hello@globex.example.com")
    p = contact(owner, org, "Priya N", company_id=co["id"], email="Priya@Example.com", phone="+91 98765 43210")
    assert p["email"] == "priya@example.com" and p["company_name"] == "Globex Events"
    assert owner.post(f"{base(org)}/contacts", json={"name": "x", "company_id": p["id"]}).status_code == 422  # not a company
    assert owner.post(f"{base(org)}/contacts", json={"name": "x", "phone": "call me"}).status_code == 422
    assert owner.post(f"{base(org)}/contacts", json={"name": "   "}).status_code == 422
    assert owner.post(f"{base(org)}/contacts", json={"name": "x", "email": "not-an-address"}).status_code == 422
    assert owner.post(f"{base(org)}/contacts", json={"name": "x", "surprise": 1}).status_code == 422
    found = owner.get(f"{base(org)}/contacts", params={"q": "priya"}).json()
    assert [x["name"] for x in found] == ["Priya N"]
    assert [x["name"] for x in owner.get(f"{base(org)}/contacts", params={"kind": "company"}).json()] == ["Globex Events"]
    # a contact cannot be its own company, and a company never has one
    assert owner.patch(f"{base(org)}/contacts/{co['id']}", json={"company_id": co['id']}).status_code == 422
    upd = owner.patch(f"{base(org)}/contacts/{p['id']}", json={"name": "Priya Nair", "notes": "Prefers WhatsApp"}).json()
    assert upd["name"] == "Priya Nair" and upd["notes"] == "Prefers WhatsApp"


def test_archive_hides_a_contact_and_unarchive_brings_it_back(make_client):
    owner, org, _ = studio(make_client, ())
    c = contact(owner, org)
    assert owner.post(f"{base(org)}/contacts/{c['id']}/archive").json()["archived"] is True
    assert owner.get(f"{base(org)}/contacts").json() == []
    assert len(owner.get(f"{base(org)}/contacts", params={"archived": True}).json()) == 1
    assert owner.post(f"{base(org)}/contacts/{c['id']}/unarchive").json()["archived"] is False


def test_contacts_of_another_workspace_do_not_exist(make_client):
    a, org_a, _ = studio(make_client, ())
    b, org_b, _ = studio(make_client, ())
    c = contact(a, org_a)
    assert b.get(f"{base(org_b)}/contacts/{c['id']}").status_code == 404
    assert b.get(f"{base(org_a)}/contacts/{c['id']}").status_code == 404
    assert b.patch(f"{base(org_b)}/contacts/{c['id']}", json={"name": "Hijack"}).status_code == 404


# ---- leads ------------------------------------------------------------------------------------------
def test_a_lead_moves_through_its_stages_and_losing_needs_a_reason(make_client):
    owner, org, _ = studio(make_client, ())
    r = lead(owner, org, event_type="Wedding", wanted_date="2027-02-14", budget_minor=15000000)
    assert r["stage"] == "new" and r["source"] == "manual" and r["owner_name"]
    moves = [("contacted", None), ("quoted", None), ("won", None)]
    for stage, reason in moves:
        out = owner.post(f"{base(org)}/leads/{r['id']}/stage", json={"stage": stage, "lost_reason": reason}).json()
        assert out["stage"] == stage
    assert out["closed_at"] is not None
    assert owner.post(f"{base(org)}/leads/{r['id']}/stage", json={"stage": "lost"}).status_code == 422
    lost = owner.post(f"{base(org)}/leads/{r['id']}/stage", json={"stage": "lost", "lost_reason": "Chose another studio"}).json()
    assert lost["lost_reason"] == "Chose another studio"
    reopened = owner.post(f"{base(org)}/leads/{r['id']}/stage", json={"stage": "contacted"}).json()
    assert reopened["lost_reason"] is None and reopened["closed_at"] is None
    assert owner.post(f"{base(org)}/leads/{r['id']}/stage", json={"stage": "dreaming"}).status_code == 422
    assert [x["id"] for x in owner.get(f"{base(org)}/leads", params={"stage": "contacted"}).json()] == [r["id"]]
    assert owner.get(f"{base(org)}/leads", params={"source": "psychic"}).status_code == 422


def test_convert_makes_one_contact_and_is_idempotent_and_delete_takes_the_notes_along(make_client):
    owner, org, _ = studio(make_client, ())
    r = lead(owner, org, phone="+91 90000 00000")
    c1 = owner.post(f"{base(org)}/leads/{r['id']}/convert").json()
    c2 = owner.post(f"{base(org)}/leads/{r['id']}/convert").json()
    assert c1["id"] == c2["id"] and c1["email"] == "ravi@example.com" and c1["phone"] == "+91 90000 00000"
    note = owner.post(f"{base(org)}/notes", json={"lead_id": r["id"], "body": "Called, will decide Friday"}).json()
    assert owner.delete(f"{base(org)}/leads/{r['id']}").status_code == 204
    assert owner.get(f"{base(org)}/leads/{r['id']}").status_code == 404
    assert owner.patch(f"{base(org)}/notes/{note['id']}", json={"done": True}).status_code == 404  # went with the lead
    assert len(owner.get(f"{base(org)}/contacts").json()) == 1  # the contact stays


def test_the_lead_owner_must_be_someone_who_can_use_the_crm(make_client):
    owner, org, team = studio(make_client, ("admin", "photographer"), grants={"admin": ["crm.view"]})
    me_admin = team["admin"][1]
    admin_id = next(m["user_id"] for m in owner.get(f"/api/workspaces/{org}/members").json() if m["email"] == me_admin["email"])
    photog_id = next(m["user_id"] for m in owner.get(f"/api/workspaces/{org}/members").json() if m["email"] == team["photographer"][1]["email"])
    assert lead(owner, org, owner_user_id=admin_id)["owner_user_id"] == admin_id
    assert owner.post(f"{base(org)}/leads", json={"name": "x", "owner_user_id": photog_id}).status_code == 422  # no CRM access


def test_a_lead_cannot_point_at_another_workspaces_contact(make_client):
    a, org_a, _ = studio(make_client, ())
    b, org_b, _ = studio(make_client, ())
    foreign = contact(b, org_b)
    assert a.post(f"{base(org_a)}/leads", json={"name": "x", "contact_id": foreign["id"]}).status_code == 404


# ---- notes and follow-ups ---------------------------------------------------------------------------
def test_follow_ups_have_a_due_time_and_show_up_overdue_until_done(make_client):
    owner, org, _ = studio(make_client, ())
    r = lead(owner, org)
    late = (now() - timedelta(hours=3)).isoformat()
    soon = (now() + timedelta(days=2)).isoformat()
    assert owner.post(f"{base(org)}/notes", json={"lead_id": r["id"], "kind": "follow_up", "body": "Ring back"}).status_code == 422
    assert owner.post(f"{base(org)}/notes", json={"lead_id": r["id"], "kind": "note", "body": "x", "due_at": soon}).status_code == 422
    assert owner.post(f"{base(org)}/notes", json={"body": "belongs to nobody"}).status_code == 422
    assert owner.post(f"{base(org)}/notes", json={"lead_id": r["id"], "contact_id": r["id"], "body": "two"}).status_code == 422
    n1 = owner.post(f"{base(org)}/notes", json={"lead_id": r["id"], "kind": "follow_up", "body": "Ring back", "due_at": late}).json()
    n2 = owner.post(f"{base(org)}/notes", json={"lead_id": r["id"], "kind": "follow_up", "body": "Send album ideas", "due_at": soon}).json()
    assert n1["overdue"] is True and n2["overdue"] is False
    got = owner.get(f"{base(org)}/leads/{r['id']}").json()
    assert got["follow_up_overdue"] is True and got["next_follow_up"].startswith(n1["due_at"][:16])
    due = owner.get(f"{base(org)}/follow-ups", params={"due_within_days": 0}).json()
    assert [x["id"] for x in due] == [n1["id"]] and due[0]["subject_type"] == "lead" and due[0]["subject_name"] == "Ravi Menon"
    owner.patch(f"{base(org)}/notes/{n1['id']}", json={"done": True})
    assert owner.get(f"{base(org)}/leads/{r['id']}").json()["follow_up_overdue"] is False
    assert [x["id"] for x in owner.get(f"{base(org)}/follow-ups").json()] == [n2["id"]]
    assert owner.get(f"{base(org)}/notes").status_code == 422  # say whose notes
    assert len(owner.get(f"{base(org)}/notes", params={"lead_id": r["id"]}).json()) == 2


# ---- the public enquiry form --------------------------------------------------------------------------
def _path(owner, org) -> str:
    return owner.get(f"{base(org)}/enquiry").json()["path"]


def _enquiry(extra=None, **over):
    body = {"name": "Meera Iyer", "email": "meera@example.com", "phone": "+91 99999 11111", "event_type": "Wedding",
            "wanted_date": "2027-03-05", "location": "Pune", "message": "Two days, about 300 guests", "consent": True,
            "notice_version": 1, "website": "", **(extra or {}), **over}
    return body


def test_the_enquiry_form_creates_a_lead_and_tells_the_team(make_client, monkeypatch):
    loose_limits(monkeypatch, "enquiry.submit", "enquiry.link", "enquiry.address", "enquiry.view")
    owner, org, _ = studio(make_client, ())
    tok = token_of(_path(owner, org))
    visitor = make_client()
    page = visitor.get(f"/api/enquire/{tok}")
    assert page.status_code == 200 and page.headers["x-robots-tag"].startswith("noindex")
    out = page.json()
    assert out["studio_name"] and "delete them" in out["notice"] and out["notice_version"] == 1
    r = visitor.post(f"/api/enquire/{tok}", json=_enquiry())
    assert r.status_code == 201 and r.json() == {"ok": True}
    leads = owner.get(f"{base(org)}/leads").json()
    assert len(leads) == 1
    got = leads[0]
    assert got["source"] == "enquiry_form" and got["stage"] == "new" and got["email"] == "meera@example.com"
    assert got["event_type"] == "Wedding" and got["wanted_date"] == "2027-03-05" and got["owner_user_id"] is None
    note = [n for n in owner.get("/api/notifications", headers={H: org}).json()["items"] if n["kind"] == "crm.lead_new"]
    assert len(note) == 1 and note[0]["link"] == f"/app/crm/leads/{got['id']}"


def test_the_form_refuses_a_missing_tick_a_stale_wording_and_swallows_bots(make_client, monkeypatch):
    loose_limits(monkeypatch, "enquiry.submit", "enquiry.link", "enquiry.address", "enquiry.view")
    owner, org, _ = studio(make_client, ())
    tok = token_of(_path(owner, org))
    v = make_client()
    assert v.post(f"/api/enquire/{tok}", json=_enquiry(consent=False)).status_code == 422
    assert v.post(f"/api/enquire/{tok}", json=_enquiry(notice_version=7)).status_code == 409
    assert v.post(f"/api/enquire/{tok}", json=_enquiry(email="no-at-sign")).status_code == 422
    assert v.post(f"/api/enquire/{tok}", json=_enquiry(phone="call")).status_code == 422
    assert v.post(f"/api/enquire/{tok}", json=_enquiry(surprise=1)).status_code == 422
    bot = v.post(f"/api/enquire/{tok}", json=_enquiry(website="http://spam.example.com"))
    assert bot.status_code == 201 and bot.json() == {"ok": True}  # the same answer, nothing stored
    assert owner.get(f"{base(org)}/leads").json() == []


def test_the_notice_is_the_studios_own_and_its_version_moves_with_it(make_client, monkeypatch):
    loose_limits(monkeypatch, "enquiry.submit", "enquiry.link", "enquiry.address", "enquiry.view")
    owner, org, _ = studio(make_client, ())
    tok = token_of(_path(owner, org))
    r = owner.put(f"{base(org)}/enquiry", json={"enabled": True, "notice": "{studio} keeps this for 12 months."}).json()
    assert r["notice_version"] == 2 and r["path"].endswith(tok)  # same link, new wording
    page = make_client().get(f"/api/enquire/{tok}").json()
    assert page["notice"].endswith("keeps this for 12 months.") and page["notice_version"] == 2
    assert owner.put(f"{base(org)}/enquiry", json={"enabled": True, "notice": "{studio} keeps this for 12 months."}).json()["notice_version"] == 2
    v = make_client()
    assert v.post(f"/api/enquire/{tok}", json=_enquiry(notice_version=1)).status_code == 409


def test_replace_switch_off_forged_and_borrowed_links_all_answer_the_same_404(make_client, monkeypatch):
    loose_limits(monkeypatch, "enquiry.submit", "enquiry.link", "enquiry.address", "enquiry.view")
    owner, org, _ = studio(make_client, ())
    old = token_of(_path(owner, org))
    v = make_client()
    assert v.get(f"/api/enquire/{old}").status_code == 200
    new = token_of(owner.post(f"{base(org)}/enquiry/replace").json()["path"])
    assert new != old
    gone = v.get(f"/api/enquire/{old}")
    assert gone.status_code == 404 and v.post(f"/api/enquire/{old}", json=_enquiry()).status_code == 404
    assert v.get(f"/api/enquire/{new}").status_code == 200
    owner.put(f"{base(org)}/enquiry", json={"enabled": False, "notice": ""})
    off = v.get(f"/api/enquire/{new}")
    assert off.status_code == 404 and off.json() == gone.json()
    owner.put(f"{base(org)}/enquiry", json={"enabled": True, "notice": ""})
    assert v.get(f"/api/enquire/{new}").status_code == 200
    assert v.get("/api/enquire/not-a-token").json() == gone.json()
    assert v.get(f"/api/enquire/{new[:-2]}xx").status_code == 404
    # an invitation-style token for the same workspace is not an enquiry token
    import uuid

    from app import mailtokens

    borrowed = mailtokens.sign("invite", uuid.UUID(org), "1")
    assert v.get(f"/api/enquire/{borrowed}").status_code == 404


def test_the_form_is_rate_limited_per_address_and_per_link(make_client, monkeypatch):
    monkeypatch.setattr(get_settings(), "rate_limit_overrides", {"enquiry.submit": "1000/3600", "enquiry.link": "1000/3600", "enquiry.address": "2/86400"})
    owner, org, _ = studio(make_client, ())
    tok = token_of(_path(owner, org))
    v = make_client()
    assert v.post(f"/api/enquire/{tok}", json=_enquiry()).status_code == 201
    assert v.post(f"/api/enquire/{tok}", json=_enquiry()).status_code == 201
    assert v.post(f"/api/enquire/{tok}", json=_enquiry()).status_code == 429
    assert v.post(f"/api/enquire/{tok}", json=_enquiry(email="other@example.com")).status_code == 201
    monkeypatch.setattr(get_settings(), "rate_limit_overrides", {"enquiry.submit": "1000/3600", "enquiry.link": "2/3600", "enquiry.address": "1000/86400"})
    w = make_client()
    codes = [w.post(f"/api/enquire/{tok}", json=_enquiry(email=f"p{i}@example.com")).status_code for i in range(4)]
    assert codes.count(429) >= 2


def test_only_crm_managers_can_see_or_change_the_enquiry_link(make_client):
    _owner, org, team = studio(make_client, ("admin", "photographer"), grants={"admin": ["crm.view"], "photographer": ["crm.manage"]})
    assert team["admin"][0].get(f"{base(org)}/enquiry").status_code == 403  # the link is a credential
    assert team["photographer"][0].get(f"{base(org)}/enquiry").status_code == 200
    assert team["admin"][0].post(f"{base(org)}/enquiry/replace").status_code == 403


# ---- from an event's guest lead card ------------------------------------------------------------------
@pytest.fixture
def guest_world(client, owner, db):
    org = org_of(client)
    ev = new_event(client, "Launch night")
    g = Lead(org_id=org, event_id=ev["id"], name="Gita", email="gita@example.com", company="Acme", state="confirmed", notice_version=3, notice_text="n")
    pending = Lead(org_id=org, event_id=ev["id"], email="pending@example.com", state="pending", notice_version=3, notice_text="n")
    db.add_all([g, pending])
    db.commit()
    return org, ev, g, pending


def test_a_confirmed_guest_email_can_be_copied_once_and_nothing_else_comes_along(client, guest_world):
    org, ev, g, pending = guest_world
    assert client.post(f"/api/events/{ev['id']}/leads/{pending.id}/to-crm").status_code == 409  # not confirmed
    r = client.post(f"/api/events/{ev['id']}/leads/{g.id}/to-crm")
    assert r.status_code == 201
    got = client.get(f"{base(org)}/leads/{r.json()['lead_id']}").json()
    assert got["source"] == "event_guest" and got["email"] == "gita@example.com"
    assert got["name"] == "Gita (Acme)" and got["source_detail"] == "Guest card, Launch night"
    assert got["phone"] is None and got["message"] is None  # only what the guest typed on the card
    assert client.post(f"/api/events/{ev['id']}/leads/{g.id}/to-crm").status_code == 409  # not twice


def test_copying_needs_both_the_events_lead_permission_and_crm_manage(make_client, db):
    owner, org, team = studio(make_client, ("photographer",), grants={"photographer": ["leads.manage"]})
    ev = new_event(owner, "Fair")
    g = Lead(org_id=org, event_id=ev["id"], email="x@example.com", state="confirmed", notice_version=1, notice_text="n")
    db.add(g)
    db.commit()
    p = team["photographer"][0]
    assert p.post(f"/api/events/{ev['id']}/leads/{g.id}/to-crm").status_code == 403  # no crm.manage
    assert owner.post(f"/api/events/{ev['id']}/leads/{g.id}/to-crm").status_code == 201


def test_notes_of_another_workspace_cannot_be_reached(make_client):
    a, org_a, _ = studio(make_client, ())
    b, org_b, _ = studio(make_client, ())
    r = lead(a, org_a)
    n = a.post(f"{base(org_a)}/notes", json={"lead_id": r["id"], "body": "private"}).json()
    assert b.get(f"{base(org_b)}/notes", params={"lead_id": r["id"]}).json() == []
    assert b.patch(f"{base(org_b)}/notes/{n['id']}", json={"done": True}).status_code == 404
    assert b.delete(f"{base(org_b)}/notes/{n['id']}").status_code == 404
    assert b.post(f"{base(org_b)}/notes", json={"lead_id": r["id"], "body": "x"}).status_code == 404


_ = timedelta
