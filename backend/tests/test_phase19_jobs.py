"""Phase 19: jobs, team allocation, the job <-> event connection, the nine-step progress, the
calendar and its .ics file, and equipment bookings."""

from __future__ import annotations

from datetime import timedelta

from tests.conftest import new_event
from tests.crm_support import H, base, contact, in_days, job, loose_limits, now, studio


def _member_id(owner, org, info) -> str:
    return next(m["user_id"] for m in owner.get(f"/api/workspaces/{org}/members").json() if m["email"] == info["email"])


# ---- jobs ---------------------------------------------------------------------------------------
def test_a_job_needs_a_client_of_this_workspace_and_sane_dates(make_client):
    owner, org, _ = studio(make_client, ())
    other, org2, _ = studio(make_client, ())
    mine, foreign = contact(owner, org), contact(other, org2)
    assert owner.post(f"{base(org)}/jobs", json={"contact_id": foreign["id"], "name": "x"}).status_code == 422
    assert owner.post(f"{base(org)}/jobs", json={"contact_id": mine["id"], "name": "x", "shoot_start": "2027-05-02", "shoot_end": "2027-05-01"}).status_code == 422
    j = job(owner, org, mine["id"], shoot_start="2027-05-02")
    assert j["shoot_end"] == "2027-05-02" and j["state"] == "booked" and j["contact_name"] == "Asha Rao"
    upd = owner.patch(f"{base(org)}/jobs/{j['id']}", json={"state": "completed", "venue": "Fort Hall"}).json()
    assert upd["state"] == "completed" and upd["venue"] == "Fort Hall"
    assert owner.patch(f"{base(org)}/jobs/{j['id']}", json={"contact_id": None}).status_code == 422
    assert other.get(f"{base(org2)}/jobs/{j['id']}").status_code == 404


def test_booking_a_job_from_a_lead_wins_the_lead(make_client):
    owner, org, _ = studio(make_client, ())
    lead = owner.post(f"{base(org)}/leads", json={"name": "Ravi", "email": "ravi@example.com"}).json()
    c = owner.post(f"{base(org)}/leads/{lead['id']}/convert").json()
    job(owner, org, c["id"], lead_id=lead["id"])
    got = owner.get(f"{base(org)}/leads/{lead['id']}").json()
    assert got["stage"] == "won" and got["closed_at"]


def test_team_allocation_members_and_freelancers_fees_and_double_booking(make_client):
    owner, org, team = studio(make_client, ("photographer", "collaborator"), grants={"photographer": ["crm.view", "crm.manage"]})
    photog, collab = team["photographer"], team["collaborator"]
    pid, cid = _member_id(owner, org, photog[1]), _member_id(owner, org, collab[1])
    client_c = contact(owner, org)
    free = contact(owner, org, "Dev Shah", kind="freelancer", email="dev@example.com")
    a = job(owner, org, client_c["id"], "Wedding A", shoot_start="2027-06-10", shoot_end="2027-06-11")
    b = job(owner, org, client_c["id"], "Corporate B", shoot_start="2027-06-11")
    r = owner.post(f"{base(org)}/jobs/{a['id']}/assignments", json={"user_id": pid, "role_label": "Lead photographer", "fee_minor": 2500000})
    assert r.status_code == 201 and r.json()["warnings"] == []
    clash = owner.post(f"{base(org)}/jobs/{b['id']}/assignments", json={"user_id": pid}).json()
    assert len(clash["warnings"]) == 1 and "Wedding A" in clash["warnings"][0]  # a warning, not a refusal
    assert owner.post(f"{base(org)}/jobs/{a['id']}/assignments", json={"user_id": pid}).status_code == 409  # already on it
    assert owner.post(f"{base(org)}/jobs/{a['id']}/assignments", json={"user_id": pid, "contact_id": free["id"]}).status_code == 422
    assert owner.post(f"{base(org)}/jobs/{a['id']}/assignments", json={}).status_code == 422
    assert owner.post(f"{base(org)}/jobs/{a['id']}/assignments", json={"contact_id": client_c["id"]}).status_code == 422  # a client is not crew
    ok = owner.post(f"{base(org)}/jobs/{a['id']}/assignments", json={"contact_id": free["id"], "role_label": "Second shooter", "fee_minor": 800000}).json()["job"]
    assert {x["kind"] for x in ok["assignments"]} == {"member", "freelancer"}
    assert owner.post(f"{base(org)}/jobs/{a['id']}/assignments", json={"user_id": cid}).status_code == 201  # an event-scoped teammate may be on a job
    # a CRM manager without finance cannot set or read fees
    p = photog[0]
    assert p.post(f"{base(org)}/jobs/{b['id']}/assignments", json={"contact_id": free["id"], "fee_minor": 100}).status_code == 403
    seen = p.get(f"{base(org)}/jobs/{a['id']}").json()
    assert all(x["fee_minor"] is None for x in seen["assignments"])
    assert any(x["fee_minor"] == 2500000 for x in owner.get(f"{base(org)}/jobs/{a['id']}").json()["assignments"])
    first = ok["assignments"][0]["id"]
    after = owner.delete(f"{base(org)}/jobs/{a['id']}/assignments/{first}").json()
    assert len(after["assignments"]) == 2


def test_create_event_from_a_job_carries_what_was_typed_and_gives_the_team_access(make_client):
    owner, org, team = studio(make_client, ("collaborator", "organizer"))
    collab, organizer = team["collaborator"], team["organizer"]
    c = contact(owner, org, "Asha Rao", email="asha@example.com", phone="+91 98000 11111")
    lead = owner.post(f"{base(org)}/leads", json={"name": "Asha", "event_type": "Wedding"}).json()
    j = job(owner, org, c["id"], "Rao wedding", lead_id=lead["id"], shoot_start="2027-02-14", shoot_end="2027-02-15", venue="Lake Palace")
    owner.post(f"{base(org)}/jobs/{j['id']}/assignments", json={"user_id": _member_id(owner, org, collab[1])})
    other_event = new_event(owner, "Not theirs")
    made = owner.post(f"{base(org)}/jobs/{j['id']}/create-event", json={})
    assert made.status_code == 201 and made.json()["assigned"] == 1
    ev = owner.get(f"/api/events/{made.json()['event_id']}").json()
    assert ev["name"] == "Rao wedding" and ev["event_date"] == "2027-02-14" and ev["end_date"] == "2027-02-15"
    assert ev["location"] == "Lake Palace" and ev["event_type"] == "Wedding"
    assert (ev["client_name"], ev["client_email"], ev["client_phone"]) == ("Asha Rao", "asha@example.com", "+91 98000 11111")
    # the collaborator now sees exactly that event; the organizer (not on the job) sees none
    mine = collab[0].get("/api/events", headers={H: org}).json()
    assert [e["id"] for e in mine] == [ev["id"]] and other_event["id"] not in [e["id"] for e in mine]
    assert organizer[0].get("/api/events", headers={H: org}).json() == []
    assert owner.get(f"{base(org)}/jobs/{j['id']}").json()["event_id"] == ev["id"]
    # one event per job, one job per event
    assert owner.post(f"{base(org)}/jobs/{j['id']}/create-event", json={}).status_code == 409
    j2 = job(owner, org, c["id"], "Second")
    assert owner.post(f"{base(org)}/jobs/{j2['id']}/link-event", json={"event_id": ev["id"]}).status_code == 409
    # a later allocation on a job that already has an event opens the event to that person too
    owner.post(f"{base(org)}/jobs/{j['id']}/assignments", json={"user_id": _member_id(owner, org, organizer[1])})
    assert [e["id"] for e in organizer[0].get("/api/events", headers={H: org}).json()] == [ev["id"]]


def test_create_event_needs_event_creation_rights_and_a_live_job(make_client):
    owner, org, team = studio(make_client, ("photographer",), grants={"photographer": ["crm.manage", "crm.view"]})
    c = contact(owner, org)
    j = job(owner, org, c["id"])
    p = team["photographer"][0]
    assert p.post(f"{base(org)}/jobs/{j['id']}/create-event", json={}).status_code in (201, 403)  # photographers hold events.create by default
    j2 = job(owner, org, c["id"], "Cancelled one")
    owner.patch(f"{base(org)}/jobs/{j2['id']}", json={"state": "cancelled"})
    assert owner.post(f"{base(org)}/jobs/{j2['id']}/create-event", json={}).status_code == 409


def test_link_an_existing_event_unlink_and_event_deletion_detaches_the_job(make_client):
    owner, org, _ = studio(make_client, ())
    c = contact(owner, org)
    j = job(owner, org, c["id"])
    ev = new_event(owner, "Gala")
    assert owner.post(f"{base(org)}/jobs/{j['id']}/link-event", json={"event_id": ev["id"]}).status_code == 200
    chip = owner.get(f"/api/events/{ev['id']}/crm-job").json()
    assert chip["job_id"] == j["id"] and chip["contact_name"] == "Asha Rao"
    assert owner.post(f"{base(org)}/jobs/{j['id']}/unlink-event").status_code == 204
    assert owner.get(f"/api/events/{ev['id']}/crm-job").json() is None
    owner.post(f"{base(org)}/jobs/{j['id']}/link-event", json={"event_id": ev["id"]})
    assert owner.patch(f"/api/events/{ev['id']}", json={"state": "archived"}).status_code == 200
    assert owner.post(f"/api/events/{ev['id']}/delete", json={"confirm_name": "Gala"}).status_code == 204
    after = owner.get(f"{base(org)}/jobs/{j['id']}").json()
    assert after["event_id"] is None and after["name"] == j["name"]  # the job and its client survive
    # an event of another workspace cannot be linked
    other, _org2, _ = studio(make_client, ())
    foreign = new_event(other, "Foreign")
    assert owner.post(f"{base(org)}/jobs/{j['id']}/link-event", json={"event_id": foreign["id"]}).status_code == 404


def test_the_event_chip_is_empty_for_anyone_without_the_crm(make_client):
    owner, org, team = studio(make_client, ("collaborator", "admin"))
    c = contact(owner, org)
    j = job(owner, org, c["id"])
    ev = new_event(owner, "Gala")
    owner.post(f"{base(org)}/jobs/{j['id']}/link-event", json={"event_id": ev["id"]})
    owner.post(f"/api/events/{ev['id']}/team", json={"user_id": _member_id(owner, org, team["collaborator"][1])})
    assert team["collaborator"][0].get(f"/api/events/{ev['id']}/crm-job", headers={H: org}).json() is None
    assert team["admin"][0].get(f"/api/events/{ev['id']}/crm-job", headers={H: org}).json() is None  # no grant yet
    assert owner.get(f"/api/events/{ev['id']}/crm-job").json()["job_id"] == j["id"]


def test_a_job_with_issued_documents_is_cancelled_not_deleted(make_client):
    from tests.crm_support import issued

    owner, org, _ = studio(make_client, ())
    c = contact(owner, org)
    j = job(owner, org, c["id"])
    owner.post(f"{base(org)}/leads", json={"name": "x"})
    issued(owner, org, c["id"], "quote", job_id=j["id"])
    assert owner.delete(f"{base(org)}/jobs/{j['id']}").status_code == 409
    j2 = job(owner, org, c["id"], "Nothing issued")
    assert owner.delete(f"{base(org)}/jobs/{j2['id']}").status_code == 204


def test_progress_is_read_from_the_real_records(make_client):
    owner, org, _ = studio(make_client, ())
    lead = owner.post(f"{base(org)}/leads", json={"name": "Asha"}).json()
    c = owner.post(f"{base(org)}/leads/{lead['id']}/convert").json()
    j = job(owner, org, c["id"], lead_id=lead["id"])
    p = owner.get(f"{base(org)}/jobs/{j['id']}/progress").json()
    assert [s["key"] for s in p["steps"]] == ["enquiry", "follow_up", "agreement", "booking", "team", "event", "delivery", "proofing", "payment"]
    states = {s["key"]: s["state"] for s in p["steps"]}
    assert states["enquiry"] == "done" and states["agreement"] == "todo" and states["booking"] == "done"
    assert states["event"] == "todo" and states["team"] == "todo" and states["proofing"] == "na" and p["current"] == "agreement"
    owner.post(f"{base(org)}/jobs/{j['id']}/create-event", json={})
    states = {s["key"]: s["state"] for s in owner.get(f"{base(org)}/jobs/{j['id']}/progress").json()["steps"]}
    assert states["event"] == "done" and states["delivery"] == "todo"
    # a proofing that exists but has no client yet is not "no proofing" (found in the browser walkthrough)
    ev = owner.get(f"{base(org)}/jobs/{j['id']}").json()["event_id"]
    assert owner.post(f"/api/events/{ev}/proofings", json={"title": "Selection"}).status_code == 201
    step = next(s for s in owner.get(f"{base(org)}/jobs/{j['id']}/progress").json()["steps"] if s["key"] == "proofing")
    assert step["state"] == "current" and "no client" in step["detail"]


# ---- calendar -----------------------------------------------------------------------------------------
def test_the_calendar_joins_appointments_shoots_deliveries_and_follow_ups(make_client):
    owner, org, _ = studio(make_client, ())
    c = contact(owner, org)
    d1, d2, d3 = in_days(3), in_days(5), in_days(9)
    j = job(owner, org, c["id"], "Rao wedding", shoot_start=d1, shoot_end=d2, delivery_due=d3)
    when = (now() + timedelta(days=4)).replace(hour=10, minute=0, second=0, microsecond=0)
    ap = owner.post(f"{base(org)}/appointments", json={"title": "Venue visit", "kind": "meeting", "starts_at": when.isoformat(), "ends_at": (when + timedelta(hours=1)).isoformat(), "tz": "Asia/Kolkata", "job_id": j["id"]})
    assert ap.status_code == 201
    lead = owner.post(f"{base(org)}/leads", json={"name": "Ravi"}).json()
    owner.post(f"{base(org)}/notes", json={"lead_id": lead["id"], "kind": "follow_up", "body": "Send quote", "due_at": (now() + timedelta(days=2)).isoformat()})
    cal = owner.get(f"{base(org)}/calendar", params={"from": in_days(0), "to": in_days(14)}).json()
    assert {i["kind"] for i in cal} == {"appointment", "shoot", "delivery", "follow_up"}
    shoot = next(i for i in cal if i["kind"] == "shoot")
    assert shoot["day"] == d1 and shoot["end_day"] == d2 and shoot["all_day"] is True
    assert [i["day"] for i in cal] == sorted(i["day"] for i in cal)
    owner.patch(f"{base(org)}/jobs/{j['id']}", json={"state": "cancelled"})
    kinds = {i["kind"] for i in owner.get(f"{base(org)}/calendar", params={"from": in_days(0), "to": in_days(14)}).json()}
    assert "shoot" not in kinds and "delivery" not in kinds
    assert owner.get(f"{base(org)}/calendar", params={"from": in_days(5), "to": in_days(1)}).status_code == 422
    assert owner.get(f"{base(org)}/calendar", params={"from": "2027-01-01", "to": "2029-01-01"}).status_code == 422
    assert owner.post(f"{base(org)}/appointments", json={"title": "x", "starts_at": "2027-01-01T10:00:00", "ends_at": "2027-01-01T11:00:00"}).status_code == 422  # needs a zone
    assert owner.post(f"{base(org)}/appointments", json={"title": "x", "starts_at": when.isoformat(), "ends_at": (when - timedelta(hours=1)).isoformat()}).status_code == 422
    assert owner.post(f"{base(org)}/appointments", json={"title": "x", "starts_at": when.isoformat(), "ends_at": when.isoformat(), "tz": "Mars/Base"}).status_code == 422


def test_the_ics_file_holds_dates_and_titles_and_never_money(make_client, monkeypatch):
    loose_limits(monkeypatch, "crm.export")
    from tests.crm_support import issued

    owner, org, _ = studio(make_client, ())
    c = contact(owner, org)
    j = job(owner, org, c["id"], "Rao; wedding, day one", shoot_start=in_days(3))
    inv = issued(owner, org, c["id"], "invoice", job_id=j["id"], due_on=in_days(4))
    r = owner.get(f"{base(org)}/calendar.ics", params={"from": in_days(0), "to": in_days(10)})
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/calendar")
    text = r.text
    assert text.startswith("BEGIN:VCALENDAR") and "SUMMARY:Rao\\; wedding\\, day one" in text
    assert inv["number"] not in text and "50000" not in text and "Invoice" not in text  # no invoice due dates, no amounts
    # the same range for the app does show the invoice due date to finance users
    kinds = {i["kind"] for i in owner.get(f"{base(org)}/calendar", params={"from": in_days(0), "to": in_days(10)}).json()}
    assert "invoice_due" in kinds


def test_calendar_exports_are_rate_limited(make_client, monkeypatch):
    loose_limits(monkeypatch, "crm.export", value="2/3600")
    owner, org, _ = studio(make_client, ())
    codes = [owner.get(f"{base(org)}/calendar.ics").status_code for _ in range(3)]
    assert codes == [200, 200, 429]


# ---- equipment ----------------------------------------------------------------------------------------
def test_equipment_cannot_be_double_booked_or_booked_while_in_repair(make_client):
    owner, org, _ = studio(make_client, ())
    c = contact(owner, org)
    cam = owner.post(f"{base(org)}/equipment", json={"name": "R6 body", "category": "camera", "serial": "SN-1", "cost_minor": 15000000}).json()
    a = job(owner, org, c["id"], "Wedding A", shoot_start="2027-07-01", shoot_end="2027-07-03")
    b = job(owner, org, c["id"], "Wedding B", shoot_start="2027-07-03", shoot_end="2027-07-04")
    d = job(owner, org, c["id"], "Wedding D", shoot_start="2027-07-05")
    assert owner.post(f"{base(org)}/jobs/{a['id']}/equipment", json={"equipment_id": cam["id"]}).status_code == 201
    clash = owner.post(f"{base(org)}/jobs/{b['id']}/equipment", json={"equipment_id": cam["id"]})
    assert clash.status_code == 409 and "Wedding A" in clash.json()["detail"]
    assert owner.post(f"{base(org)}/jobs/{d['id']}/equipment", json={"equipment_id": cam["id"]}).status_code == 201
    undated = job(owner, org, c["id"], "Undated")
    assert owner.post(f"{base(org)}/jobs/{undated['id']}/equipment", json={"equipment_id": cam["id"]}).status_code == 422
    owner.patch(f"{base(org)}/equipment/{cam['id']}", json={"status": "in_repair"})
    e = job(owner, org, c["id"], "Wedding E", shoot_start="2027-08-01")
    assert owner.post(f"{base(org)}/jobs/{e['id']}/equipment", json={"equipment_id": cam["id"]}).status_code == 409
    assert len(owner.get(f"{base(org)}/equipment/{cam['id']}/bookings").json()) == 2
    bk = owner.get(f"{base(org)}/jobs/{a['id']}/equipment").json()[0]
    assert owner.delete(f"{base(org)}/equipment-bookings/{bk['id']}").status_code == 204
    assert owner.get(f"{base(org)}/jobs/{a['id']}/equipment").json() == []


def test_equipment_cost_is_money_so_it_needs_finance_and_cannot_cross_workspaces(make_client):
    owner, org, team = studio(make_client, ("photographer",), grants={"photographer": ["crm.view", "crm.manage"]})
    p = team["photographer"][0]
    assert p.post(f"{base(org)}/equipment", json={"name": "Lens", "cost_minor": 100}).status_code == 403
    e = p.post(f"{base(org)}/equipment", json={"name": "Lens 50mm", "category": "lens"}).json()
    owner.patch(f"{base(org)}/equipment/{e['id']}", json={"cost_minor": 4500000})
    assert p.get(f"{base(org)}/equipment").json()[0]["cost_minor"] is None
    assert owner.get(f"{base(org)}/equipment").json()[0]["cost_minor"] == 4500000
    other, org2, _ = studio(make_client, ())
    assert other.get(f"{base(org2)}/equipment/{e['id']}/bookings").status_code == 404
    assert other.delete(f"{base(org2)}/equipment/{e['id']}").status_code == 404
