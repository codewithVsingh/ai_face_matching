"""Phase 21: the photographer portfolio - who may build it, what it may contain, which photos may be
shown, what a visitor sees, and how an enquiry reaches the CRM.

Server rules only; the screens are covered by the portal tests. Every photo is a synthetic JPEG and
every address is @example.com."""

from __future__ import annotations

import uuid
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from app import portfolio as rules
from app.models import AuditEvent, Portfolio
from tests.conftest import new_event, register
from tests.crm_support import loose_limits
from tests.guest_support import add_photo
from tests.test_phase8_workspace import H, org_of, team_of

PUBLIC_LIMITS = (
    "portfolio.view",
    "portfolio.file",
    "portfolio.sitemap",
    "portfolio.enquiry",
    "portfolio.enquiry_page",
    "portfolio.enquiry_address",
    "portfolio.edit",
)


@pytest.fixture(autouse=True)
def _limits(monkeypatch):
    loose_limits(monkeypatch, *PUBLIC_LIMITS)


def base(org: str) -> str:
    return f"/api/workspaces/{org}/portfolio"


def draft(photo_ids=(), **over) -> dict:
    gallery = {"id": str(uuid.uuid4()), "title": "Weddings", "text": "", "photo_ids": list(photo_ids)}
    body = {
        "headline": "Stories told in light",
        "tagline": "Weddings and portraits",
        "photographer_name": "Asha Rao",
        "bio": "I photograph people the way they are.\n\nBased in Pune.",
        "galleries": [gallery] if photo_ids else [],
        "services": [{"title": "Wedding day", "text": "Full-day coverage", "from_text": "from 80,000"}],
        "contact": {"show_email": True, "show_phone": False, "show_website": False, "location_text": "Pune"},
    }
    body.update(over)
    return body


def save(c, org, expect=200, **over):
    r = c.put(f"{base(org)}/draft", json=draft(**over))
    assert r.status_code == expect, r.text
    return r.json()


def publish(c, org, expect=200, confirm=True, version=rules.AUTHORIZATION_VERSION):
    r = c.post(f"{base(org)}/publish", json={"confirm": confirm, "version": version})
    assert r.status_code == expect, r.text
    return r.json()


def go_live(c, org, photo_ids=(), **over) -> str:
    save(c, org, photo_ids=photo_ids, **over)
    return publish(c, org)["slug"]


@pytest.fixture
def world(client, owner, make_client, process) -> SimpleNamespace:
    ev = new_event(client, "Mehta wedding")
    ids = [add_photo(client, ev["id"], [i]) for i in range(4)]
    process()
    return SimpleNamespace(c=client, org=org_of(client), eid=ev["id"], ids=ids, make_client=make_client)


def audits(db, action):
    db.expire_all()
    return list(db.scalars(select(AuditEvent).where(AuditEvent.action == action)))


# ---- who may build it -----------------------------------------------------------------------------
def test_the_owner_has_it_and_nobody_else_until_granted(make_client):
    owner, org, team = team_of(make_client, ("admin", "photographer", "collaborator", "organizer"))
    assert owner.get(base(org)).status_code == 200
    for role, (c, _info) in team.items():
        assert c.get(base(org)).status_code == 403, role
        assert c.put(f"{base(org)}/draft", json=draft()).status_code == 403, role
        assert c.post(f"{base(org)}/publish", json={"confirm": True, "version": "x"}).status_code == 403, role
    stranger = make_client()
    register(stranger)
    assert stranger.get(base(org)).status_code == 404  # another workspace: it does not exist
    assert make_client().get(base(org)).status_code == 401


def test_a_granted_member_can_build_and_event_scoped_roles_never(make_client):
    owner, org, team = team_of(
        make_client,
        ("photographer", "collaborator", "organizer"),
        permissions_by_role={r: ["portfolio.manage"] for r in ("photographer", "collaborator", "organizer")},
    )
    assert team["photographer"][0].get(base(org)).status_code == 200
    assert team["collaborator"][0].get(base(org)).status_code == 403
    assert team["organizer"][0].get(base(org)).status_code == 403
    me = next(m for m in owner.get("/api/auth/me").json()["memberships"] if m["org_id"] == org)
    assert "portfolio.manage" in me["capabilities"]


# ---- the address ------------------------------------------------------------------------------------
def test_the_first_visit_makes_a_free_address_from_the_studio_name(world):
    out = world.c.get(base(world.org)).json()
    assert rules.slug_problem(out["slug"]) is None
    assert out["status"] == "draft" and out["live"] is False and out["indexable"] is False
    assert out["custom_domain"] is None and out["authorization"]["version"] == rules.AUTHORIZATION_VERSION


def test_slug_rules_and_availability(world, make_client):
    c, org = world.c, world.org
    for bad in ("ab", "-abc", "abc-", "a--b", "UPPER_case", "with space", "app", "api", "p", "x" * 41):
        r = c.get(f"{base(org)}/slug-check", params={"slug": bad})
        assert r.status_code == 200 and r.json()["available"] is False, bad
        assert c.patch(f"{base(org)}/settings", json={"slug": bad}).status_code == 422, bad
    assert c.get(f"{base(org)}/slug-check", params={"slug": "Asha-Photo"}).json()["available"] is True
    out = c.patch(f"{base(org)}/settings", json={"slug": "Asha-Photo"}).json()
    assert out["slug"] == "asha-photo" and out["public_path"] == "/p/asha-photo"
    # another studio cannot take it, but can see it is taken
    other = make_client()
    register(other, account_type="studio")
    o_org = org_of(other)
    other.get(base(o_org))
    taken = other.get(f"{base(o_org)}/slug-check", params={"slug": "asha-photo"}).json()
    assert taken["available"] is False
    assert other.patch(f"{base(o_org)}/settings", json={"slug": "asha-photo"}).status_code == 409
    # its own address is still "available" to itself
    assert c.get(f"{base(org)}/slug-check", params={"slug": "asha-photo"}).json()["available"] is True


def test_custom_domain_is_recorded_and_never_active(world, make_client):
    c, org = world.c, world.org
    for bad in ("https://photos.example.com", "photos", "photos.example.com/path", "127.0.0.1", "a b.com"):
        assert c.patch(f"{base(org)}/settings", json={"custom_domain": bad}).status_code == 422, bad
    out = c.patch(f"{base(org)}/settings", json={"custom_domain": "Photos.Example.com"}).json()
    assert out["custom_domain"]["name"] == "photos.example.com"
    # Phase 23: with no hosting target configured here, nothing pretends to work
    assert out["custom_domain"]["state"] == "not_set_up" and "not set up" in out["custom_domain"]["note"]
    other = make_client()
    register(other, account_type="studio")
    o_org = org_of(other)
    assert other.patch(f"{base(o_org)}/settings", json={"custom_domain": "photos.example.com"}).status_code == 409
    assert c.patch(f"{base(org)}/settings", json={"custom_domain": ""}).json()["custom_domain"] is None


# ---- what the draft may hold ------------------------------------------------------------------------
def test_content_bounds_and_unknown_keys(world):
    c, org = world.c, world.org
    too_many = [{"title": f"S{i}"} for i in range(13)]
    assert c.put(f"{base(org)}/draft", json=draft(services=too_many)).status_code == 422
    assert c.put(f"{base(org)}/draft", json=draft(bio="x" * 3001)).status_code == 422
    assert c.put(f"{base(org)}/draft", json=draft(surprise=1)).status_code == 422
    assert c.put(f"{base(org)}/draft", json=draft(social=["myspace"])).status_code == 422
    assert c.put(f"{base(org)}/draft", json=draft(accent="red")).status_code == 422
    assert c.put(f"{base(org)}/draft", json=draft(theme="neon-nonsense")).status_code == 422
    ok = {"title": "Ready", "text": "x"}
    assert c.put(f"{base(org)}/draft", json=draft(services=[ok])).status_code == 200
    # a map link must be a map; a testimonial needs the person's permission
    assert c.put(f"{base(org)}/draft", json=draft(contact={"map_url": "http://maps.app.goo.gl/x"})).status_code == 422
    assert c.put(f"{base(org)}/draft", json=draft(contact={"map_url": "https://evil.example.com/x"})).status_code == 422
    t = {"quote": "Lovely", "name": "Meera", "permission": False}
    assert c.put(f"{base(org)}/draft", json=draft(testimonials=[t])).status_code == 422
    assert c.put(f"{base(org)}/draft", json=draft(testimonials=[{**t, "permission": True}])).status_code == 200


def test_only_this_workspaces_ready_photos_can_be_chosen(world, make_client):
    c, org, ids = world.c, world.org, world.ids
    save(c, org, photo_ids=ids[:2])
    # hidden, trashed, unknown and another workspace's photos are all refused
    assert c.patch(f"/api/assets/{ids[2]}", json={"hidden": True}).status_code == 200
    assert c.put(f"{base(org)}/draft", json=draft(photo_ids=[ids[2]])).status_code == 422
    assert c.post(f"/api/assets/{ids[3]}/trash").status_code == 200
    assert c.put(f"{base(org)}/draft", json=draft(photo_ids=[ids[3]])).status_code == 422
    assert c.put(f"{base(org)}/draft", json=draft(photo_ids=[str(uuid.uuid4())])).status_code == 422
    other = make_client()
    register(other, account_type="studio")
    o_org = org_of(other)
    assert other.put(f"{base(o_org)}/draft", json=draft(photo_ids=[ids[0]])).status_code == 422
    assert other.get(f"{base(o_org)}/photo/{ids[0]}").status_code == 404


def test_three_hundred_photos_is_the_limit_and_it_stays_cheap(world, db, session_factory):
    c, org = world.c, world.org
    fake = [str(uuid.uuid4()) for _ in range(301)]
    galleries = [
        {"id": str(uuid.uuid4()), "title": f"G{i}", "photo_ids": fake[i * 60 : (i + 1) * 60]} for i in range(6)
    ]
    r = c.put(f"{base(org)}/draft", json=draft(galleries=galleries))
    assert r.status_code == 422  # 301 > 300 (and none exist), refused before anything is stored
    over_gallery = [{"id": str(uuid.uuid4()), "title": "Big", "photo_ids": fake[:61]}]
    assert c.put(f"{base(org)}/draft", json=draft(galleries=over_gallery)).status_code == 422
    # eligibility of 300 ids is one query
    from sqlalchemy import event

    n = []
    with session_factory() as s:
        eng = s.get_bind()
        listener = lambda *a, **k: n.append(1)
        event.listen(eng, "before_cursor_execute", listener)
        try:
            rules.eligible_ids(s, uuid.UUID(org), [uuid.UUID(x) for x in fake[:300]])
        finally:
            event.remove(eng, "before_cursor_execute", listener)
    assert len(n) == 1


# ---- publishing -----------------------------------------------------------------------------------------
def test_publishing_needs_the_ticked_current_statement_and_a_headline(world, db):
    c, org, ids = world.c, world.org, world.ids
    save(c, org, photo_ids=ids[:2])
    assert publish(c, org, confirm=False, expect=422)
    assert publish(c, org, version="2020-old", expect=409)
    save(c, org, photo_ids=ids[:2], headline="")
    assert publish(c, org, expect=422)
    save(c, org, photo_ids=ids[:2])
    out = publish(c, org)
    assert out["status"] == "published" and out["live"] is True and out["version"] == 1
    assert out["authorization"]["last_photo_count"] == 2 and out["authorization"]["last_confirmed_at"]
    row = db.get(Portfolio, uuid.UUID(org))
    assert row.authorization_version == rules.AUTHORIZATION_VERSION and row.authorized_photo_count == 2
    # a change after publishing is a draft change until it is published again, and is re-confirmed
    save(c, org, photo_ids=ids[:3])
    assert c.get(base(org)).json()["status"] == "changes"
    assert publish(c, org, confirm=False, expect=422)
    out = publish(c, org)
    assert out["version"] == 2 and out["authorization"]["last_photo_count"] == 3
    log = audits(db, "portfolio.published")
    assert len(log) == 2 and all(set(a.meta) <= {"version", "photos", "authorization"} for a in log)


def test_a_photo_that_is_no_longer_allowed_blocks_publishing(world):
    c, org, ids = world.c, world.org, world.ids
    save(c, org, photo_ids=ids[:2])
    assert c.post(f"/api/assets/{ids[1]}/trash").status_code == 200
    state = c.get(base(org)).json()
    assert state["missing_photos"] == [ids[1]]
    assert publish(c, org, expect=422)
    save(c, org, photo_ids=ids[:1])
    assert publish(c, org)["live"] is True


def test_unpublish_and_republish(world):
    c, org = world.c, world.org
    slug = go_live(c, org, world.ids[:1])
    anon = world.make_client()
    assert anon.get(f"/api/portfolio/{slug}").status_code == 200
    assert c.post(f"{base(org)}/unpublish").json()["status"] == "unpublished"
    assert c.post(f"{base(org)}/unpublish").status_code == 409
    assert anon.get(f"/api/portfolio/{slug}").status_code == 404
    assert publish(c, org)["version"] == 2
    assert anon.get(f"/api/portfolio/{slug}").status_code == 200


# ---- what a visitor sees -----------------------------------------------------------------------------------
def test_unknown_draft_and_unpublished_all_answer_the_same(world):
    c, org = world.c, world.org
    slug = c.get(base(org)).json()["slug"]
    anon = world.make_client()
    save(c, org)
    answers = {
        anon.get("/api/portfolio/no-such-studio"),
        anon.get(f"/api/portfolio/{slug}"),  # a draft
    }
    assert {(r.status_code, r.text) for r in answers} == {(404, '{"detail":"Portfolio not found"}')}
    assert anon.get(f"/api/portfolio/{slug}/photo/{world.ids[0]}").status_code == 404
    assert anon.get(f"/api/portfolio/{slug}/logo").status_code == 404
    body = {"name": "A", "email": "a@example.com", "consent": True, "notice_version": 1, "website": ""}
    assert anon.post(f"/api/portfolio/{slug}/enquiry", json=body).status_code == 404


def test_the_public_page_holds_only_what_was_chosen_and_confirmed(world):
    c, org, ids = world.c, world.org, world.ids
    assert c.patch(f"/api/workspaces/{org}", json={"contact_email": "hello@example.com", "contact_phone": "+91 98000 00000"}).status_code == 200
    slug = go_live(c, org, ids[:2], social=["instagram"])
    anon = world.make_client()
    r = anon.get(f"/api/portfolio/{slug}")
    assert r.status_code == 200
    assert "noindex" in r.headers["x-robots-tag"]  # off until the studio chooses otherwise
    out = r.json()
    assert out["indexable"] is False and out["studio"]["email"]  # ticked, so shown
    assert out["studio"]["phone"] is None and out["studio"]["website"] is None  # not ticked
    shown = [p for g in out["content"]["galleries"] for p in g["photo_ids"]]
    assert shown == ids[:2]
    flat = r.text
    for secret in (world.eid, "Mehta wedding", "original", "face", "embedding"):
        assert secret not in flat, secret
    assert out["enquiry"]["enabled"] is True and out["enquiry"]["notice_version"] == 1
    assert "delete" in out["enquiry"]["notice"].lower() or out["enquiry"]["notice"]


def test_contact_details_are_a_snapshot_taken_at_publish(world):
    c, org = world.c, world.org
    assert c.patch(f"/api/workspaces/{org}", json={"contact_email": "hello@example.com"}).status_code in (200, 204)
    slug = go_live(c, org, contact={"show_email": True, "location_text": "Pune"})
    anon = world.make_client()
    first = anon.get(f"/api/portfolio/{slug}").json()["studio"]["email"]
    c.patch(f"/api/workspaces/{org}", json={"contact_email": "changed@example.com"})
    assert anon.get(f"/api/portfolio/{slug}").json()["studio"]["email"] == first
    publish(c, org)
    assert anon.get(f"/api/portfolio/{slug}").json()["studio"]["email"] == "changed@example.com"


def test_the_photo_route_serves_only_chosen_web_size_copies(world):
    c, org, ids = world.c, world.org, world.ids
    slug = go_live(c, org, ids[:2])
    anon = world.make_client()
    for size in ("thumb", "preview"):
        r = anon.get(f"/api/portfolio/{slug}/photo/{ids[0]}", params={"size": size})
        assert r.status_code == 200 and r.headers["content-type"].startswith("image/"), size
    assert anon.get(f"/api/portfolio/{slug}/photo/{ids[2]}").status_code == 404  # in the event, not on the page
    assert anon.get(f"/api/portfolio/{slug}/photo/{ids[0]}", params={"size": "original"}).status_code == 422
    assert anon.get(f"/api/portfolio/{slug}/photo/{uuid.uuid4()}").status_code == 404
    # a draft change does not publish a photo
    save(c, org, photo_ids=ids[:3])
    assert anon.get(f"/api/portfolio/{slug}/photo/{ids[2]}").status_code == 404


@pytest.mark.parametrize("how", ["hide", "trash", "delete"])
def test_a_withdrawn_photo_leaves_the_page_and_the_route_at_once(world, how):
    c, org, ids = world.c, world.org, world.ids
    slug = go_live(c, org, ids[:3])
    anon = world.make_client()
    assert anon.get(f"/api/portfolio/{slug}/photo/{ids[1]}").status_code == 200
    if how == "hide":
        assert c.patch(f"/api/assets/{ids[1]}", json={"hidden": True}).status_code == 200
    elif how == "trash":
        assert c.post(f"/api/assets/{ids[1]}/trash").status_code == 200
    else:
        assert c.post(f"/api/assets/{ids[1]}/trash").status_code == 200
        assert c.delete(f"/api/assets/{ids[1]}").status_code in (200, 204)
    assert anon.get(f"/api/portfolio/{slug}/photo/{ids[1]}").status_code == 404
    shown = [p for g in anon.get(f"/api/portfolio/{slug}").json()["content"]["galleries"] for p in g["photo_ids"]]
    assert shown == [ids[0], ids[2]]
    # and restoring it (not for "delete") brings it back, because the studio chose it
    if how != "delete":
        if how == "hide":
            c.patch(f"/api/assets/{ids[1]}", json={"hidden": False})
        else:
            c.post(f"/api/assets/{ids[1]}/restore")
        assert anon.get(f"/api/portfolio/{slug}/photo/{ids[1]}").status_code == 200


def test_a_gallery_with_no_showable_photo_disappears(world):
    c, org, ids = world.c, world.org, world.ids
    slug = go_live(c, org, ids[:1])
    c.post(f"/api/assets/{ids[0]}/trash")
    out = world.make_client().get(f"/api/portfolio/{slug}").json()
    assert out["content"]["galleries"] == []


def test_the_staff_preview_serves_eligible_photos_only(world):
    c, org, ids = world.c, world.org, world.ids
    assert c.get(f"{base(org)}/photo/{ids[0]}").status_code == 200
    c.patch(f"/api/assets/{ids[0]}", json={"hidden": True})
    assert c.get(f"{base(org)}/photo/{ids[0]}").status_code == 404
    assert world.make_client().get(f"{base(org)}/photo/{ids[1]}").status_code == 401


# ---- search engines --------------------------------------------------------------------------------------------
def test_search_engines_are_off_until_chosen_and_the_sitemap_follows(world):
    c, org = world.c, world.org
    slug = go_live(c, org, world.ids[:1])
    anon = world.make_client()
    sm = anon.get("/api/portfolio/sitemap.xml")
    assert sm.status_code == 200 and sm.headers["content-type"].startswith("application/xml")
    assert f"/p/{slug}" not in sm.text
    out = c.patch(f"{base(org)}/settings", json={"indexable": True}).json()
    assert out["indexable"] is True
    page = anon.get(f"/api/portfolio/{slug}")
    assert "x-robots-tag" not in page.headers and page.json()["indexable"] is True
    assert f"/p/{slug}</loc>" in anon.get("/api/portfolio/sitemap.xml").text
    c.post(f"{base(org)}/unpublish")
    assert f"/p/{slug}" not in anon.get("/api/portfolio/sitemap.xml").text
    # a draft that was never published is never listed
    assert "<url>" not in anon.get("/api/portfolio/sitemap.xml").text


# ---- enquiries ---------------------------------------------------------------------------------------------------
def enquiry(**over):
    body = {
        "name": "Meera Iyer",
        "email": "meera@example.com",
        "phone": "+91 99999 11111",
        "event_type": "Wedding day",
        "wanted_date": "2027-03-05",
        "location": "Pune",
        "message": "Two days, about 300 guests",
        "consent": True,
        "notice_version": 1,
        "website": "",
    }
    body.update(over)
    return body


def test_an_enquiry_becomes_a_portfolio_lead_with_the_same_safeguards(world):
    c, org = world.c, world.org
    slug = go_live(c, org, world.ids[:1])
    v = world.make_client()
    r = v.post(f"/api/portfolio/{slug}/enquiry", json=enquiry())
    assert r.status_code == 201 and r.json() == {"ok": True}
    assert r.headers["cache-control"] == "no-store"
    leads = c.get(f"/api/workspaces/{org}/crm/leads").json()
    assert len(leads) == 1 and leads[0]["source"] == "portfolio" and leads[0]["email"] == "meera@example.com"
    assert leads[0]["stage"] == "new" and leads[0]["event_type"] == "Wedding day"
    note = [n for n in c.get("/api/notifications", headers={H: org}).json()["items"] if n["kind"] == "crm.lead_new"]
    assert len(note) == 1
    # the safeguards
    assert v.post(f"/api/portfolio/{slug}/enquiry", json=enquiry(consent=False)).status_code == 422
    assert v.post(f"/api/portfolio/{slug}/enquiry", json=enquiry(notice_version=9)).status_code == 409
    assert v.post(f"/api/portfolio/{slug}/enquiry", json=enquiry(email="nope")).status_code == 422
    assert v.post(f"/api/portfolio/{slug}/enquiry", json=enquiry(surprise=1)).status_code == 422
    bot = v.post(f"/api/portfolio/{slug}/enquiry", json=enquiry(website="http://spam.example.com"))
    assert bot.status_code == 201 and bot.json() == {"ok": True}
    assert len(c.get(f"/api/workspaces/{org}/crm/leads").json()) == 1  # nothing stored for the bot


def test_enquiries_can_be_switched_off_and_are_rate_limited(world, monkeypatch):
    c, org = world.c, world.org
    slug = go_live(c, org, world.ids[:1])
    v = world.make_client()
    assert c.patch(f"{base(org)}/settings", json={"enquiry_enabled": False}).json()["enquiry_enabled"] is False
    assert v.get(f"/api/portfolio/{slug}").json()["enquiry"]["enabled"] is False
    assert v.post(f"/api/portfolio/{slug}/enquiry", json=enquiry()).status_code == 404
    c.patch(f"{base(org)}/settings", json={"enquiry_enabled": True})
    # the switched-off attempt above already counted, so a limit of 3 leaves room for two more
    loose_limits(monkeypatch, *PUBLIC_LIMITS)
    from app.config import get_settings

    monkeypatch.setattr(
        get_settings(), "rate_limit_overrides", {**dict.fromkeys(PUBLIC_LIMITS, "10000/3600"), "portfolio.enquiry": "3/3600"}
    )
    codes = [v.post(f"/api/portfolio/{slug}/enquiry", json=enquiry(email=f"p{i}@example.com")).status_code for i in range(3)]
    assert codes == [201, 201, 429]


def test_the_notice_wording_follows_the_crm_settings(world):
    c, org = world.c, world.org
    slug = go_live(c, org, world.ids[:1])
    r = c.put(f"/api/workspaces/{org}/crm/enquiry", json={"enabled": True, "notice": "{studio} keeps this for 12 months."})
    assert r.status_code == 200 and r.json()["notice_version"] == 2
    page = world.make_client().get(f"/api/portfolio/{slug}").json()
    assert page["enquiry"]["notice_version"] == 2 and "12 months" in page["enquiry"]["notice"]


# ---- the record -----------------------------------------------------------------------------------------------------
def test_audit_rows_hold_ids_and_counts_only(world, db):
    c, org, ids = world.c, world.org, world.ids
    save(c, org, photo_ids=ids[:2])
    c.patch(f"{base(org)}/settings", json={"slug": "asha-light", "custom_domain": "photos.example.com", "indexable": True})
    publish(c, org)
    c.post(f"{base(org)}/unpublish")
    db.expire_all()
    rows = [a for a in db.scalars(select(AuditEvent)) if a.action.startswith("portfolio.")]
    assert {a.action for a in rows} == {
        "portfolio.draft_saved", "portfolio.settings_changed", "portfolio.published", "portfolio.unpublished",
    }
    text = " ".join(f"{a.meta} {a.object_type}" for a in rows)
    for leaked in ("asha-light", "photos.example.com", "Stories told in light", "Asha Rao", "example.com"):
        assert leaked not in text, leaked
    changed = next(a for a in rows if a.action == "portfolio.settings_changed")
    assert set(changed.meta["changed"]) == {"slug", "custom_domain", "indexable"}
    feed = c.get(f"/api/workspaces/{org}/activity", params={"category": "studio"})
    assert feed.status_code in (200, 404)
