"""22.5: what each plan includes, the gallery closing window, event add-ons, the free-workspace limit,
the culling allowance and the Darkroom request. Plan contents are drafts the administrator can change."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select, text

from app import outbox
from app.billing import catalog, keepsake
from app.config import get_settings
from app.models import Event, Notification, Subscription
from tests.conftest import new_event, register
from tests.crm_support import base, contact, loose_limits
from tests.guest_support import create_grant, enter
from tests.test_phase8_workspace import org_of


@pytest.fixture(autouse=True)
def _setup(db, monkeypatch):
    loose_limits(monkeypatch, "billing.edit", "workspace.create", "device.create", "device.pair",
                 "device.call", "workspace.logo", "admin.read", "admin.write")
    catalog.ensure_seeded(db)
    db.commit()
    monkeypatch.setattr(get_settings(), "billing_provider", "fake")


def set_plan(db, org: str, plan: str, state: str = "active", period_end: datetime | None = None) -> None:
    sub = db.get(Subscription, org)
    if sub is None:
        sub = Subscription(org_id=org, plan_key=plan)
        db.add(sub)
    sub.plan_key, sub.state, sub.period_end = plan, state, period_end
    db.commit()


def refused(r, feature: str, from_plan: str | None = None) -> None:
    assert r.status_code == 402, r.text
    detail = r.json()["detail"]
    assert detail["code"] == "plan_feature" and detail["what"] == feature, detail
    if from_plan:
        assert detail["from_plan"] == from_plan


def features(client) -> set[str]:
    return set(client.get("/api/auth/me").json()["memberships"][0]["features"])


def billing(client) -> str:
    return f"/api/workspaces/{org_of(client)}/billing"


def buy(client, expect=201, **body):
    r = client.post(f"{billing(client)}/checkout", json=body)
    assert r.status_code == expect, r.text
    return r.json()


def pay(client, invoice_id: str) -> None:
    r = client.post(f"{billing(client)}/simulate/{invoice_id}", json={"outcome": "paid"})
    assert r.status_code == 200 and r.json()["result"] == "applied", r.text


# ---- what a plan includes -----------------------------------------------------------------------
def test_the_free_plan_refuses_what_it_does_not_include(client, owner, db):
    ev = new_event(client)
    org = org_of(client)
    set_plan(db, org, "pinhole")
    assert features(client) == set()
    refused(client.post(f"/api/events/{ev['id']}/proofings", json={"title": "Pick"}), "proofing", "prime")
    refused(client.post(f"/api/events/{ev['id']}/invitation/publish"), "invitations", "zoom")
    refused(client.post(f"{base(org)}/contacts", json={"name": "A", "kind": "person"}), "crm", "wide")
    refused(client.post(f"/api/workspaces/{org}/devices/pairings"), "desktop", "lens")
    refused(client.patch(f"/api/events/{ev['id']}", json={"watermark_text": "Rao"}), "watermark", "prime")
    refused(client.put(f"/api/workspaces/{org}/logo", files={"file": ("l.png", b"x", "image/png")}), "logo", "lens")
    refused(client.get(f"/api/events/{ev['id']}/analytics"), "analytics_basic", "zoom")


def test_a_larger_plan_includes_more(client, owner, db):
    ev = new_event(client)
    org = org_of(client)
    set_plan(db, org, "lens")
    assert features(client) == {"logo", "desktop"}
    assert client.post(f"/api/workspaces/{org}/devices/pairings").status_code == 201
    refused(client.post(f"/api/events/{ev['id']}/proofings", json={"title": "Pick"}), "proofing")
    set_plan(db, org, "wide")
    assert client.post(f"/api/events/{ev['id']}/proofings", json={"title": "Pick"}).status_code == 201
    contact(client, org)
    assert client.get(f"/api/events/{ev['id']}/analytics").status_code == 200
    assert client.get(f"/api/events/{ev['id']}/analytics/export.csv").status_code == 200


def test_founding_workspaces_keep_everything(client, owner):
    assert features(client) == set(catalog.FEATURES)
    contact(client, org_of(client))


def test_losing_a_feature_leaves_it_readable_and_removable(client, owner, db):
    org = org_of(client)
    ev = new_event(client)
    proofing = client.post(f"/api/events/{ev['id']}/proofings", json={"title": "Pick"}).json()
    made = contact(client, org)
    on = client.put(f"{base(org)}/enquiry", json={"enabled": True, "notice": "We reply by e-mail."})
    assert on.status_code == 200, on.text
    set_plan(db, org, "pinhole")

    assert client.get(f"{base(org)}/contacts").status_code == 200
    assert client.get(f"/api/proofings/{proofing['id']}").status_code == 200
    refused(client.patch(f"/api/proofings/{proofing['id']}", json={"title": "New"}), "proofing")
    # stopping and removing stay possible
    closed = client.patch(
        f"/api/proofings/{proofing['id']}",
        json={"deadline_at": (datetime.now(UTC) - timedelta(minutes=1)).isoformat()},
    )
    assert closed.status_code == 200, closed.text
    assert client.put(f"{base(org)}/enquiry", json={"enabled": False, "notice": ""}).status_code == 200
    refused(client.put(f"{base(org)}/enquiry", json={"enabled": True, "notice": "Again"}), "crm")
    assert client.post(f"{base(org)}/contacts/{made['id']}/archive").status_code == 200


def test_an_outsider_learns_nothing_about_another_workspaces_plan(client, owner, make_client, db):
    org = org_of(client)
    set_plan(db, org, "pinhole")
    stranger = make_client()
    register(stranger)
    r = stranger.post(f"{base(org)}/contacts", json={"name": "A", "kind": "person"})
    assert r.status_code == 404


def test_the_administrator_decides_what_a_plan_includes(client, owner, make_client, db):
    boss = make_client()
    info = register(boss)
    db.execute(text("UPDATE app_user SET is_platform_admin = true WHERE email = :e"), {"e": info["email"]})
    db.commit()
    ev = new_event(client)
    set_plan(db, org_of(client), "pinhole")
    plans = {p["key"]: p for p in boss.get("/api/admin/plans").json()}
    assert plans["pinhole"]["features"] == [] and plans["pinhole"]["gallery_days"] == 60
    edit = {"name": "Pinhole", "frame_limit": 2000, "event_limit": 2, "seat_limit": 1, "reason": "trial month"}
    assert boss.put("/api/admin/plans/pinhole", json={**edit, "features": ["nonsense"]}).status_code == 422
    assert boss.put("/api/admin/plans/pinhole", json={**edit, "features": ["proofing"]}).status_code == 200
    assert client.post(f"/api/events/{ev['id']}/proofings", json={"title": "Pick"}).status_code == 201
    # an edit that does not mention features leaves them alone
    assert boss.put("/api/admin/plans/pinhole", json=edit).status_code == 200
    assert features(client) == {"proofing"}


# ---- the gallery window -------------------------------------------------------------------------
def test_a_free_gallery_closes_to_guests_and_a_plan_opens_it_again(client, owner, make_client, db):
    org = org_of(client)
    old = new_event(client)  # made as a founding workspace: never closes
    set_plan(db, org, "pinhole")
    ev = new_event(client)
    closes = client.get(f"/api/events/{ev['id']}").json()["closes_at"]
    assert closes is not None
    assert timedelta(days=59) < datetime.fromisoformat(closes) - datetime.now(UTC) <= timedelta(days=60)
    assert client.get(f"/api/events/{old['id']}").json()["closes_at"] is None

    link = create_grant(client, ev["id"])
    guest = make_client()
    assert enter(guest, link).status_code == 200
    assert guest.get("/api/guest/session").json()["platform_badge"] is True
    db.execute(
        text("UPDATE event SET keepsake_from = now() - interval '61 days' WHERE id = :e"), {"e": ev["id"]}
    )
    db.commit()
    shut = guest.get("/api/guest/session")
    assert shut.status_code == 410 and shut.json()["detail"]["code"] == "gallery_closed", shut.text
    assert enter(make_client(), link).status_code == 410
    assert client.get(f"/api/events/{ev['id']}").json()["closed"] is True
    assert client.get(f"/api/events/{ev['id']}/assets").status_code == 200  # the studio keeps everything

    set_plan(db, org, "prime", period_end=datetime.now(UTC) + timedelta(days=30))
    shown = make_client()
    assert enter(shown, link).status_code == 200
    assert shown.get("/api/guest/session").json()["platform_badge"] is False
    set_plan(db, org, "lens", period_end=datetime.now(UTC) + timedelta(days=30))
    assert client.get(f"/api/events/{ev['id']}").json()["closes_at"] is None
    assert enter(make_client(), link).status_code == 200
    ended = datetime.now(UTC) - timedelta(days=5)
    set_plan(db, org, "lens", state="expired", period_end=ended)
    until = datetime.fromisoformat(client.get(f"/api/events/{ev['id']}").json()["closes_at"])
    assert abs(until - (ended + timedelta(days=30))) < timedelta(seconds=5)


def test_the_owners_are_warned_once_before_a_gallery_closes(client, owner, db):
    set_plan(db, org_of(client), "pinhole")
    ev = new_event(client)
    assert keepsake.warn(db) == 0
    db.execute(
        text("UPDATE event SET keepsake_from = now() - interval '55 days' WHERE id = :e"), {"e": ev["id"]}
    )
    db.commit()
    assert keepsake.warn(db) == 1 and keepsake.warn(db) == 0
    assert db.scalar(select(Notification).where(Notification.kind == "billing.gallery_closing")) is not None


def test_a_keepsake_extension_keeps_one_gallery_open_a_year_longer(client, owner, db):
    set_plan(db, org_of(client), "pinhole")
    ev = new_event(client)
    before = datetime.fromisoformat(client.get(f"/api/events/{ev['id']}").json()["closes_at"])
    bought = buy(client, kind="event_addon", addon="keepsake", event_id=ev["id"])
    assert bought["invoice"]["subtotal_paise"] == 19_900
    pay(client, bought["invoice"]["id"])
    after = datetime.fromisoformat(client.get(f"/api/events/{ev['id']}").json()["closes_at"])
    assert abs((after - before) - timedelta(days=365)) < timedelta(minutes=1)


def test_an_event_add_on_belongs_to_the_buyers_own_event(client, owner, make_client, db):
    ev = new_event(client)
    stranger = make_client()
    register(stranger)
    set_plan(db, org_of(stranger), "pinhole")
    buy(stranger, expect=404, kind="event_addon", addon="sponsor", event_id=ev["id"])
    # a gallery that never closes has nothing to extend
    set_plan(db, org_of(client), "pinhole")
    assert buy(client, expect=422, kind="event_addon", addon="keepsake", event_id=ev["id"])["detail"]["code"] == "nothing_to_extend"


def test_sponsors_need_the_sponsor_strip(client, owner, db):
    set_plan(db, org_of(client), "lens")
    ev = new_event(client)
    url = f"/api/events/{ev['id']}/sponsors"
    refused(client.post(url, json={"name": "Acme"}), "sponsor_strip")
    assert client.get(url).status_code == 200
    bought = buy(client, kind="event_addon", addon="sponsor", event_id=ev["id"])
    assert bought["invoice"]["subtotal_paise"] == 99_900
    pay(client, bought["invoice"]["id"])
    assert client.post(url, json={"name": "Acme"}).status_code == 201
    assert client.get(f"/api/events/{ev['id']}").json()["sponsor_strip"] is True


# ---- workspaces, culling, Darkroom --------------------------------------------------------------
def test_one_person_cannot_pile_up_free_workspaces(client, db, monkeypatch):
    monkeypatch.setattr(get_settings(), "new_workspace_plan", "pinhole")
    register(client, account_type="studio")
    made = client.post("/api/workspaces", json={"name": "Second"})
    assert made.status_code == 201, made.text
    third = client.post("/api/workspaces", json={"name": "Third"})
    assert third.status_code == 402 and third.json()["detail"]["what"] == "workspaces", third.text
    set_plan(db, made.json()["id"], "lens")  # a paid one does not count
    assert client.post("/api/workspaces", json={"name": "Third"}).status_code == 201


def test_culling_is_counted_by_the_month_and_leaves_messages_alone(client, owner, make_client, db):
    org = org_of(client)
    set_plan(db, org, "lens")
    code = client.post(f"/api/workspaces/{org}/devices/pairings").json()["code"]
    pc = make_client()
    token = pc.post("/api/device/pair", json={"code": code, "label": "PC"}).json()["token"]
    headers = {"Authorization": f"Bearer {token}"}

    def cull(n):
        return pc.post("/api/device/cull", json={"photos": n}, headers=headers)

    assert cull(900).json() == {"allowed": True, "used": 900, "limit": 1000}
    over = cull(200)
    assert over.status_code == 402 and over.json()["detail"]["what"] == "cull", over.text
    assert cull(100).status_code == 200
    assert sum(outbox.used_this_month(db, org).values()) == 0
    set_plan(db, org, "pinhole")
    refused(cull(1), "desktop")


def test_a_studio_asks_about_darkroom_and_the_administrator_sees_it(client, owner, make_client, db):
    boss = make_client()
    info = register(boss)
    db.execute(text("UPDATE app_user SET is_platform_admin = true WHERE email = :e"), {"e": info["email"]})
    db.commit()
    ask = {"contact_name": "Asha Rao", "email": "asha@example.com", "message": "We cover college fests."}
    assert client.post(f"{billing(client)}/darkroom", json=ask).status_code == 201
    listed = boss.get("/api/admin/darkroom").json()
    assert [r["email"] for r in listed] == ["asha@example.com"] and listed[0]["handled_at"] is None
    assert client.get("/api/admin/darkroom").status_code == 404
    assert boss.post(f"/api/admin/darkroom/{listed[0]['id']}/handled").status_code == 200
    assert boss.get("/api/admin/darkroom").json()[0]["handled_at"] is not None


def test_events_made_before_the_window_existed_are_untouched(db, client, owner):
    ev = new_event(client)
    row = db.get(Event, ev["id"])
    assert row.keepsake_from is None and keepsake.closes_at(db, row) is None
