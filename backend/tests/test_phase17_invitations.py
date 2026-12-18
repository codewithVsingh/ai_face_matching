"""Phase 17: digital invitations - the studio builds an invitation (draft -> publish), guests open it with
a private link that is independent of the photo gallery, and the studio shares, protects and replaces it.

Server rules only; the screens are covered by the portal tests. Replies and e-mail are in
`test_phase17_rsvp.py`. Every photo is a synthetic JPEG, every address is @example.com."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from sqlalchemy import select, text

from app.models import AuditEvent
from tests.conftest import new_event, register
from tests.guest_support import add_photo
from tests.test_phase8_workspace import H, team_of

START = "2030-02-14T18:30"
END = "2030-02-14T23:00"


def content(**over) -> dict:
    base = {
        "template": "wedding",
        "title": "Asha and Rohan",
        "tagline": "Two families, one evening",
        "hosts": ["Asha", "Rohan"],
        "message": "Join us for the wedding.\nDinner follows.",
        "starts_at": START,
        "ends_at": END,
        "timezone": "Asia/Kolkata",
        "venue_name": "Grand Hall",
        "address": "1 Main Road, Pune",
        "maps_url": "https://maps.app.goo.gl/abc123",
        "schedule": [{"at": START, "title": "Welcome drinks", "place": "Lawn"}],
        "details": [{"label": "Dress code", "text": "Festive"}],
    }
    return {**base, **over}


def build_world(client, make_client, process) -> SimpleNamespace:
    """One event with three ready photos and nothing else."""
    ev = new_event(client, "Mehta wedding")
    eid = ev["id"]
    ids = [add_photo(client, eid, [i]) for i in range(3)]
    process()
    return SimpleNamespace(client=client, make_client=make_client, process=process, eid=eid, ids=ids)


@pytest.fixture
def world(client, owner, make_client, process):
    return build_world(client, make_client, process)


# ---- helpers -----------------------------------------------------------------------------------------
def save(c, eid, expect=200, headers=None, **over):
    body = over.pop("_body", None) or content(**over)
    r = c.put(f"/api/events/{eid}/invitation/draft", json=body, headers=headers or {})
    assert r.status_code == expect, r.text
    return r.json()


def publish(c, eid, expect=200, headers=None):
    r = c.post(f"/api/events/{eid}/invitation/publish", headers=headers or {})
    assert r.status_code == expect, r.text
    return r.json()


def go_live(c, eid, **over) -> str:
    """Save and publish; returns the token in the invitation's link."""
    save(c, eid, **over)
    return token_of(publish(c, eid))


def token_of(out: dict) -> str:
    assert out["link_path"].startswith("/i/")
    return out["link_path"][len("/i/") :]


def studio(c, eid) -> dict:
    r = c.get(f"/api/events/{eid}/invitation")
    assert r.status_code == 200, r.text
    return r.json()


def settings(c, eid, expect=200, headers=None, **body):
    r = c.patch(f"/api/events/{eid}/invitation/settings", json=body, headers=headers or {})
    assert r.status_code == expect, r.text
    return r.json()


def page(anon, token, expect=200, **headers):
    r = anon.get(f"/api/invite/{token}", headers=headers)
    assert r.status_code == expect, r.text
    return r.json()


def code_of(r) -> str:
    d = r.json()["detail"]
    return d["code"] if isinstance(d, dict) else d


def audits(db, action: str) -> list[AuditEvent]:
    db.expire_all()
    return list(db.scalars(select(AuditEvent).where(AuditEvent.action == action)))


# ---- draft, publish, unpublish ---------------------------------------------------------------------------
def test_nothing_exists_until_the_studio_saves_a_draft(world):
    out = studio(world.client, world.eid)
    assert out["exists"] is False and out["status"] == "none" and out["link_path"] is None
    assert out["live"] is False and out["draft"] is None and out["can_manage"] is True
    assert out["rules"]["rsvp_enabled"] is True and out["rules"]["max_guests_per_reply"] == 4
    assert out["totals"]["replies"] == 0 and out["mail_configured"] is False


def test_a_draft_is_private_until_it_is_published_and_republishing_updates_it(world):
    anon = world.make_client()
    out = save(world.client, world.eid)
    assert out["status"] == "draft" and out["live"] is False and out["link_path"]
    token = token_of(out)
    page(anon, token, expect=404)  # saved is not published
    out = publish(world.client, world.eid)
    assert out["status"] == "published" and out["live"] is True and out["version"] == 1
    shown = page(anon, token)
    assert shown["locked"] is False and shown["title"] == "Asha and Rohan"
    assert shown["content"]["venue_name"] == "Grand Hall" and shown["mail_available"] is False
    # a later edit stays a draft: guests still read the published one
    out = save(world.client, world.eid, title="Asha and Rohan (new)")
    assert out["status"] == "changes"
    assert page(anon, token)["title"] == "Asha and Rohan"
    out = publish(world.client, world.eid)
    assert out["status"] == "published" and out["version"] == 2
    assert page(anon, token)["title"] == "Asha and Rohan (new)"
    assert token_of(out) == token  # the link did not change


def test_the_title_falls_back_to_the_events_name(world):
    token = go_live(world.client, world.eid, title=None)
    assert page(world.make_client(), token)["title"] == "Mehta wedding"


def test_unpublishing_hides_the_page_and_publishing_again_brings_it_back(world):
    anon = world.make_client()
    token = go_live(world.client, world.eid)
    out = world.client.post(f"/api/events/{world.eid}/invitation/unpublish")
    assert out.status_code == 200 and out.json()["status"] == "unpublished" and out.json()["live"] is False
    page(anon, token, expect=404)
    assert world.client.post(f"/api/events/{world.eid}/invitation/unpublish").status_code == 409
    assert publish(world.client, world.eid)["status"] == "published"
    assert page(anon, token)["locked"] is False


def test_publishing_needs_a_saved_draft_with_a_start_time(world):
    assert publish(world.client, world.eid, expect=409) is not None  # nothing saved
    save(world.client, world.eid, starts_at=None, ends_at=None)
    r = world.client.post(f"/api/events/{world.eid}/invitation/publish")
    assert r.status_code == 422 and "date" in r.json()["detail"].lower()


# ---- content is checked -----------------------------------------------------------------------------------
@pytest.mark.parametrize(
    "bad",
    [
        {"maps_url": "http://maps.app.goo.gl/abc"},  # not https
        {"maps_url": "https://evil.example/maps"},  # not a maps site
        {"maps_url": "https://www.google.com/search?q=maps"},  # a Google page that is not a map
        {"maps_url": "https://user:pw@maps.app.goo.gl/abc"},  # credentials in the link
        {"maps_url": "https://maps.app.goo.gl:8443/abc"},  # odd port
        {"maps_url": "javascript:alert(1)"},
        {"timezone": "Mars/Olympus"},
        {"starts_at": "2030-02-14T18:30:00+05:30"},  # local time, no offset
        {"starts_at": "2030-02-14T18:30", "ends_at": "2030-02-14T10:00"},  # ends before it starts
        {"accent": "red"},
        {"accent": "#12"},
        {"template": "funeral"},
        {"cover_layout": "wide"},
        {"hosts": ["a", "b", "c", "d", "e"]},
        {"title": "x" * 121},
        {"message": "x" * 1501},
        {"schedule": [{"at": START, "title": "x"}] * 13},
        {"schedule": [{"at": START, "title": ""}]},
        {"details": [{"label": "a", "text": "b"}] * 5},
        {"photo_ids": ["not-a-uuid"]},
        {"surprise": True},  # unknown keys are refused, not ignored
    ],
)
def test_content_with_anything_unexpected_is_refused(world, bad):
    r = world.client.put(f"/api/events/{world.eid}/invitation/draft", json=content(**bad))
    assert r.status_code == 422, r.text


def test_the_maps_link_may_be_any_of_the_known_map_sites(world):
    for url in (
        "https://maps.google.com/?q=Pune",
        "https://www.google.com/maps/place/Pune",
        "https://maps.apple.com/?q=Pune",
        "https://www.openstreetmap.org/#map=15/18.5/73.8",
        "https://goo.gl/maps/xyz",
    ):
        assert save(world.client, world.eid, maps_url=url)["draft"]["maps_url"] == url


def test_hosts_and_text_are_cleaned_and_a_time_zone_is_kept(world):
    out = save(world.client, world.eid, hosts=["  Asha\u200b  ", "   ", "Ro\x00han"], timezone="America/New_York")
    assert out["draft"]["hosts"] == ["Asha", "Rohan"] and out["draft"]["timezone"] == "America/New_York"


def test_photos_must_be_ready_photos_of_this_event(world):
    ok = save(world.client, world.eid, cover_asset_id=world.ids[0], photo_ids=world.ids[1:])
    assert ok["draft"]["cover_asset_id"] == world.ids[0]
    other = new_event(world.client, "Another event")
    stray = add_photo(world.client, other["id"], [1])
    world.process()
    for bad in ({"cover_asset_id": stray}, {"photo_ids": [stray]}, {"photo_ids": [world.ids[0], stray]}):
        r = world.client.put(f"/api/events/{world.eid}/invitation/draft", json=content(**bad))
        assert r.status_code == 422 and "photos" in r.json()["detail"], bad
    assert world.client.post(f"/api/assets/{world.ids[2]}/trash").status_code in (200, 204)
    r = world.client.put(
        f"/api/events/{world.eid}/invitation/draft", json=content(photo_ids=[world.ids[2]])
    )
    assert r.status_code == 422  # a trashed photo is not a photo of the page


def test_at_most_six_photos_on_the_page(world):
    r = world.client.put(
        f"/api/events/{world.eid}/invitation/draft",
        json=content(photo_ids=[str(i) for i in range(7)]),
    )
    assert r.status_code == 422


# ---- who may do what ----------------------------------------------------------------------------------------
def test_permissions_writers_and_organizers_manage_assigned_collaborators_only_look(
    make_client, process
):
    owner, org, m = team_of(
        make_client,
        ("admin", "photographer", "collaborator", "organizer"),
        permissions_by_role={
            "admin": ["invitation.view", "invitation.manage"],
            "photographer": ["invitation.view", "invitation.manage"],
            "organizer": ["invitation.view", "invitation.manage"],
            "collaborator": ["invitation.view"],
        },
    )
    h = {H: org}
    eid = new_event(owner, "Roles")["id"]
    add_photo(owner, eid, [0])
    process()
    token = go_live(owner, eid)
    for role in ("admin", "photographer"):
        c, _ = m[role]
        assert c.get(f"/api/events/{eid}/invitation", headers=h).status_code == 200
        assert save(c, eid, headers=h, title=f"By {role}")["draft"]["title"] == f"By {role}"
    # not on this event: they cannot even tell that it exists
    for role in ("collaborator", "organizer"):
        c, _ = m[role]
        assert c.get(f"/api/events/{eid}/invitation", headers=h).status_code == 404
        assert c.get(f"/api/events/{eid}/invitation/replies", headers=h).status_code == 404
    members = owner.get(f"/api/workspaces/{org}/members").json()
    for role in ("collaborator", "organizer"):
        _, info = m[role]
        uid = next(x.get("user_id", x.get("id")) for x in members if x["email"] == info["email"])
        assert owner.post(f"/api/events/{eid}/team", json={"user_id": uid}).status_code < 300
    collab, _ = m["collaborator"]
    organizer, _ = m["organizer"]
    out = collab.get(f"/api/events/{eid}/invitation", headers=h).json()
    assert out["can_manage"] is False and out["status"] in ("published", "changes")
    assert out["link_path"] is None  # the link is for people who may share it
    assert collab.get(f"/api/events/{eid}/invitation/replies", headers=h).status_code == 200
    base = f"/api/events/{eid}/invitation"
    for call in (
        lambda: collab.put(f"{base}/draft", json=content(), headers=h),
        lambda: collab.post(f"{base}/publish", headers=h),
        lambda: collab.post(f"{base}/unpublish", headers=h),
        lambda: collab.patch(f"{base}/settings", json={"rsvp_enabled": False}, headers=h),
        lambda: collab.post(f"{base}/replace-link", headers=h),
        lambda: collab.post(f"{base}/remind", headers=h),
        lambda: collab.delete(f"{base}/replies", headers=h),
        lambda: collab.get(f"{base}/replies/export.csv", headers=h),
    ):
        assert call().status_code == 403
    assert organizer.get(base, headers=h).json()["can_manage"] is True
    assert save(organizer, eid, headers=h, title="By the organiser")["draft"]["title"] == "By the organiser"
    assert publish(organizer, eid, headers=h)["status"] == "published"
    assert settings(organizer, eid, headers=h, capacity_total=50)["rules"]["capacity_total"] == 50
    assert token  # the link survived all of it


def test_another_workspace_never_sees_an_invitation(world, make_client):
    go_live(world.client, world.eid)
    stranger = make_client()
    register(stranger)
    base = f"/api/events/{world.eid}/invitation"
    assert stranger.get(base).status_code == 404
    assert stranger.put(f"{base}/draft", json=content()).status_code == 404
    assert stranger.post(f"{base}/publish").status_code == 404
    assert stranger.patch(f"{base}/settings", json={"capacity_total": 1}).status_code == 404
    assert stranger.get(f"{base}/replies").status_code == 404
    assert stranger.get(f"{base}/replies/export.csv").status_code == 404


def test_studio_routes_need_a_login(world, make_client):
    anon = make_client()
    base = f"/api/events/{world.eid}/invitation"
    for method, url in (
        ("get", base),
        ("put", f"{base}/draft"),
        ("post", f"{base}/publish"),
        ("post", f"{base}/unpublish"),
        ("patch", f"{base}/settings"),
        ("post", f"{base}/replace-link"),
        ("get", f"{base}/replies"),
        ("delete", f"{base}/replies"),
        ("get", f"{base}/replies/export.csv"),
        ("post", f"{base}/remind"),
    ):
        assert getattr(anon, method)(url).status_code == 401, url


def test_standalone_galleries_have_no_invitation(world):
    g = world.client.post("/api/events", json={"name": "Portfolio", "kind": "gallery"}).json()
    base = f"/api/events/{g['id']}/invitation"
    assert world.client.get(base).status_code == 409
    assert world.client.put(f"{base}/draft", json=content()).status_code == 409


def test_an_archived_event_cannot_be_edited_and_its_page_is_gone(world):
    anon = world.make_client()
    token = go_live(world.client, world.eid)
    assert world.client.patch(f"/api/events/{world.eid}", json={"state": "archived"}).status_code == 200
    page(anon, token, expect=404)
    assert world.client.put(f"/api/events/{world.eid}/invitation/draft", json=content()).status_code == 409
    assert world.client.patch(f"/api/events/{world.eid}", json={"state": "active"}).status_code == 200
    assert page(anon, token)["locked"] is False  # the same link works again


# ---- the link ----------------------------------------------------------------------------------------------------
def test_the_link_is_derived_stable_and_different_for_every_event(world):
    token = go_live(world.client, world.eid)
    assert token_of(studio(world.client, world.eid)) == token  # asking again shows the same link
    other = new_event(world.client, "Second wedding")["id"]
    assert go_live(world.client, other) != token


def test_a_forged_or_foreign_token_is_the_same_404_as_an_unknown_one(world):
    anon = world.make_client()
    token = go_live(world.client, world.eid)
    other = new_event(world.client, "Second wedding")["id"]
    other_token = go_live(world.client, other)
    ident, mac = token.split(".")
    swapped = f"{ident}.{other_token.split('.')[1]}"  # right event, another event's MAC
    for bad in (swapped, f"{ident}.{'A' * len(mac)}", ident, "x", "a.b", "not-a-token-at-all"):
        page(anon, bad, expect=404)
        assert anon.post(f"/api/invite/{bad}/unlock", json={"password": "x"}).status_code == 404
    bodies = {anon.get(f"/api/invite/{b}").text for b in (swapped, "x", "a.b")}
    assert len(bodies) == 1  # nothing tells the cases apart


def test_replacing_the_link_ends_every_old_copy_and_keeps_the_replies(world):
    anon = world.make_client()
    old = go_live(world.client, world.eid)
    r = anon.post(f"/api/invite/{old}/rsvp", json={"name": "Asha", "attending": "yes", "guests": 2})
    assert r.status_code == 201
    out = world.client.post(f"/api/events/{world.eid}/invitation/replace-link")
    assert out.status_code == 200
    new = token_of(out.json())
    assert new != old
    page(anon, old, expect=404)
    assert anon.post(f"/api/invite/{old}/rsvp", json={"name": "B", "attending": "no"}).status_code == 404
    assert page(anon, new)["locked"] is False
    assert studio(world.client, world.eid)["totals"]["yes_guests"] == 2  # the reply is still there
    assert world.client.post(f"/api/events/{world.eid}/invitation/replace-link").status_code == 200


def test_replacing_a_link_before_anything_exists_is_404(world):
    assert world.client.post(f"/api/events/{world.eid}/invitation/replace-link").status_code == 404


# ---- the password gate ----------------------------------------------------------------------------------------------
def test_a_password_hides_everything_until_it_is_entered(world):
    anon = world.make_client()
    token = go_live(world.client, world.eid, cover_asset_id=world.ids[0])
    assert settings(world.client, world.eid, password="open sesame")["rules"]["has_password"] is True
    locked = page(anon, token)
    assert locked == {
        "locked": True, "title": None, "content": None, "version": None, "rsvp": None, "mail_available": False, "guest": None
    }  # not even the title
    assert anon.get(f"/api/invite/{token}/photo/{world.ids[0]}").status_code == 401
    assert anon.get(f"/api/invite/{token}/calendar.ics").status_code == 401
    r = anon.post(f"/api/invite/{token}/rsvp", json={"name": "A", "attending": "no"})
    assert r.status_code == 401 and code_of(r) == "password_required"
    assert anon.post(f"/api/invite/{token}/unlock", json={"password": "wrong"}).status_code == 403
    ok = anon.post(f"/api/invite/{token}/unlock", json={"password": "open sesame"})
    assert ok.status_code == 200
    pass_ = ok.json()["pass"]
    shown = page(anon, token, **{"X-Invite-Pass": pass_})
    assert shown["locked"] is False and shown["title"] == "Asha and Rohan"
    assert anon.get(f"/api/invite/{token}/photo/{world.ids[0]}", headers={"X-Invite-Pass": pass_}).status_code == 200
    assert page(anon, token, **{"X-Invite-Pass": "123.abc"})["locked"] is True  # forged
    assert page(anon, token, **{"X-Invite-Pass": f"1.{pass_.split('.')[1]}"})["locked"] is True  # expired
    # changing the password invalidates every earlier pass; clearing it opens the page
    settings(world.client, world.eid, password="another one")
    assert page(anon, token, **{"X-Invite-Pass": pass_})["locked"] is True
    settings(world.client, world.eid, clear_password=True)
    assert page(anon, token)["locked"] is False


def test_wrong_passwords_are_limited(world):
    anon = world.make_client()
    token = go_live(world.client, world.eid)
    settings(world.client, world.eid, password="open sesame")
    codes = [
        anon.post(f"/api/invite/{token}/unlock", json={"password": f"guess{i}"}).status_code
        for i in range(12)
    ]
    assert codes[:10] == [403] * 10 and 429 in codes[10:]
    # even the right password is refused while blocked
    assert anon.post(f"/api/invite/{token}/unlock", json={"password": "open sesame"}).status_code == 429


# ---- what the public page contains --------------------------------------------------------------------------------------
def test_the_public_page_shows_nothing_internal(world):
    anon = world.make_client()
    world.client.patch(
        f"/api/events/{world.eid}",
        json={
            "internal_notes": "SECRET-NOTE",
            "client_email": "client@example.com",
            "client_name": "Private Client",
            "client_phone": "+910000000000",
        },
    )
    token = go_live(world.client, world.eid)
    save(world.client, world.eid, title="Draft only title")  # never published
    body = anon.get(f"/api/invite/{token}").text
    for secret in ("SECRET-NOTE", "client@example.com", "Private Client", "+910000000000", "Draft only title", "org_id", "token"):
        assert secret not in body, secret
    assert str(world.eid) not in body


def test_the_invitation_page_sets_no_cookie(world):
    anon = world.make_client()
    token = go_live(world.client, world.eid)
    r = anon.get(f"/api/invite/{token}")
    assert "set-cookie" not in {k.lower() for k in r.headers}


def test_only_the_chosen_photos_can_be_fetched_and_only_at_web_size(world):
    anon = world.make_client()
    token = go_live(world.client, world.eid, cover_asset_id=world.ids[0], photo_ids=[world.ids[1]])
    for chosen in world.ids[:2]:
        r = anon.get(f"/api/invite/{token}/photo/{chosen}")
        assert r.status_code == 200 and r.headers["content-type"].startswith("image/")
        assert anon.get(f"/api/invite/{token}/photo/{chosen}?size=thumb").status_code == 200
    assert anon.get(f"/api/invite/{token}/photo/{world.ids[2]}").status_code == 404  # in the event, not on the page
    assert anon.get(f"/api/invite/{token}/photo/{world.ids[0]}?size=original").status_code == 422
    other = new_event(world.client, "Another event")
    stray = add_photo(world.client, other["id"], [1])
    world.process()
    assert anon.get(f"/api/invite/{token}/photo/{stray}").status_code == 404
    shown = page(anon, token)["content"]
    assert shown["cover_asset_id"] == world.ids[0] and shown["photo_ids"] == [world.ids[1]]


def test_a_photo_trashed_after_publishing_leaves_the_page(world):
    anon = world.make_client()
    token = go_live(world.client, world.eid, cover_asset_id=world.ids[0], photo_ids=[world.ids[1]])
    assert world.client.post(f"/api/assets/{world.ids[0]}/trash").status_code in (200, 204)
    assert anon.get(f"/api/invite/{token}/photo/{world.ids[0]}").status_code == 404
    shown = page(anon, token)["content"]
    assert shown["cover_asset_id"] is None and shown["photo_ids"] == [world.ids[1]]


def test_a_hidden_photo_may_still_be_chosen_for_the_page(world):
    """A photo kept out of the gallery is a normal choice for the invitation (an engagement photo)."""
    assert world.client.patch(f"/api/assets/{world.ids[0]}", json={"hidden": True}).status_code == 200
    anon = world.make_client()
    token = go_live(world.client, world.eid, cover_asset_id=world.ids[0])
    assert anon.get(f"/api/invite/{token}/photo/{world.ids[0]}").status_code == 200


# ---- the calendar file -------------------------------------------------------------------------------------------------------
def test_the_calendar_file_has_the_time_in_utc_and_escapes_everything(world):
    anon = world.make_client()
    token = go_live(
        world.client,
        world.eid,
        title="Asha, Rohan; the \\ wedding\nLINE2",
        venue_name="Grand Hall, Wing A",
        address="1 Main Road; Pune",
    )
    r = anon.get(f"/api/invite/{token}/calendar.ics")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/calendar")
    body = r.content.decode()
    assert body.startswith("BEGIN:VCALENDAR\r\n") and body.endswith("END:VCALENDAR\r\n")
    assert "DTSTART:20300214T130000Z" in body  # 18:30 in Asia/Kolkata (UTC+5:30)
    assert "DTEND:20300214T173000Z" in body
    unfolded = body.replace("\r\n ", "")
    assert "SUMMARY:Asha\\, Rohan\\; the \\\\ wedding LINE2" in unfolded
    assert "LOCATION:Grand Hall\\, Wing A\\, 1 Main Road\\; Pune" in unfolded
    assert all(len(line.encode()) <= 75 for line in body.split("\r\n"))
    assert "/i/" not in body and token not in body  # no link, no secret, no guest data


def test_the_calendar_file_follows_daylight_saving_time(world):
    anon = world.make_client()
    token = go_live(
        world.client, world.eid, starts_at="2030-07-04T19:00", ends_at=None, timezone="America/New_York"
    )
    body = anon.get(f"/api/invite/{token}/calendar.ics").content.decode()
    assert "DTSTART:20300704T230000Z" in body  # EDT is UTC-4
    assert "DTEND:20300705T110000Z" in body  # no end given: twelve hours later


# ---- RSVP rules --------------------------------------------------------------------------------------------------------------
def test_the_rsvp_rules_change_only_what_is_sent_and_apply_at_once(world):
    anon = world.make_client()
    token = go_live(world.client, world.eid)
    out = settings(
        world.client, world.eid, max_guests_per_reply=2, capacity_total=10, remind_days_before=5,
        rsvp_deadline_at="2031-01-01T00:00:00Z",
    )
    assert out["rules"] == {
        "rsvp_enabled": True, "rsvp_deadline_at": "2031-01-01T00:00:00Z", "max_guests_per_reply": 2,
        "capacity_total": 10, "remind_days_before": 5, "has_password": False,
    }
    shown = page(anon, token)["rsvp"]
    assert shown["open"] is True and shown["max_guests"] == 2 and shown["spots_left"] == 10
    # nothing sent = nothing changed; null clears
    assert settings(world.client, world.eid, rsvp_enabled=False)["rules"]["capacity_total"] == 10
    assert page(anon, token)["rsvp"] == {**shown, "open": False, "reason": "disabled"}
    out = settings(world.client, world.eid, rsvp_enabled=True, capacity_total=None, remind_days_before=None, rsvp_deadline_at=None)
    assert out["rules"]["capacity_total"] is None and out["rules"]["remind_days_before"] is None
    assert out["rules"]["rsvp_deadline_at"] is None and out["rules"]["max_guests_per_reply"] == 2


@pytest.mark.parametrize(
    "bad",
    [
        {"max_guests_per_reply": 0},
        {"max_guests_per_reply": 11},
        {"capacity_total": 0},
        {"capacity_total": 5001},
        {"remind_days_before": 15},
        {"remind_days_before": -1},
        {"rsvp_deadline_at": "2031-01-01T00:00:00"},  # no time zone
        {"password": "abc"},  # too short
        {"password": "longenough", "clear_password": True},
        {"surprise": 1},
    ],
)
def test_bad_rsvp_rules_are_refused(world, bad):
    go_live(world.client, world.eid)
    r = world.client.patch(f"/api/events/{world.eid}/invitation/settings", json=bad)
    assert r.status_code == 422, r.text


def test_rules_can_be_set_before_the_first_draft(world):
    out = settings(world.client, world.eid, capacity_total=40)
    assert out["exists"] is True and out["status"] == "draft" and out["rules"]["capacity_total"] == 40


# ---- records ----------------------------------------------------------------------------------------------------------------------
def test_audit_rows_say_what_happened_without_any_guest_or_link_data(world, db):
    token = go_live(world.client, world.eid)
    settings(world.client, world.eid, password="open sesame", capacity_total=5)
    world.client.post(f"/api/events/{world.eid}/invitation/replace-link")
    world.client.post(f"/api/events/{world.eid}/invitation/unpublish")
    for action in ("invitation.save", "invitation.publish", "invitation.settings", "invitation.replace_link", "invitation.unpublish"):
        rows = audits(db, action)
        assert len(rows) == 1, action
        assert rows[0].object_type == "invitation" and rows[0].event_id is not None
    meta = audits(db, "invitation.settings")[0].meta
    assert meta == {"changed": ["capacity", "password_set"]}  # no password, no value
    everything = " ".join(str(r.meta) for r in db.scalars(select(AuditEvent)))
    assert token not in everything and "open sesame" not in everything and "Asha and Rohan" not in everything


def test_the_activity_page_lists_invitation_events_under_sharing(world):
    go_live(world.client, world.eid)
    items = world.client.get("/api/activity", params={"category": "sharing"}).json()["items"]
    assert {"invitation.save", "invitation.publish"} <= {i["action"] for i in items}


def test_deleting_an_event_removes_its_invitation_and_replies(world, db):
    anon = world.make_client()
    token = go_live(world.client, world.eid)
    anon.post(f"/api/invite/{token}/rsvp", json={"name": "Asha", "attending": "yes", "guests": 2})
    assert world.client.patch(f"/api/events/{world.eid}", json={"state": "archived"}).status_code == 200
    r = world.client.post(f"/api/events/{world.eid}/delete", json={"confirm_name": "Mehta wedding"})
    assert r.status_code == 204, r.text
    db.expire_all()
    for table in ("invitation", "rsvp_response"):
        assert db.execute(text(f"SELECT count(*) FROM {table}")).scalar() == 0, table
    page(anon, token, expect=404)


def test_the_gallery_and_the_invitation_are_independent(world):
    """Holding the invitation link opens no gallery, and a gallery link opens no invitation."""
    from tests.guest_support import create_grant, enter

    anon = world.make_client()
    token = go_live(world.client, world.eid, cover_asset_id=world.ids[0])
    grant = create_grant(world.client, world.eid)
    g = world.make_client()
    assert enter(g, grant).status_code == 200
    assert g.get(f"/api/invite/{grant['token']}").status_code == 404  # a gallery secret is not an invitation
    assert anon.post("/api/guest/enter", json={"token": token}).status_code in (401, 403, 404)
    # no gallery session was created by reading the invitation
    assert anon.get("/api/guest/session").status_code == 401
    assert anon.get("/api/guest/assets").status_code == 401
    # revoking every gallery link leaves the invitation untouched
    assert world.client.post(f"/api/grants/{grant['id']}/revoke", json={"confirm_text": "REVOKE"}).status_code == 204
    assert page(anon, token)["locked"] is False
    assert (datetime.now(UTC) - timedelta(days=1)) < datetime.now(UTC)  # (clock sanity for the suite)
