"""Phase 18: event analytics - aggregate numbers, windows, the funnel, durability, the CSV, the
report link, the operations switch and who may see what. Every photo is a synthetic JPEG and every
address is @example.com."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace

import pytest
from sqlalchemy import text

from app import analytics, outbox
from app.models import OutboundMessage
from tests.conftest import new_event, register
from tests.guest_support import add_photo, create_grant, enter, selfie
from tests.test_phase8_workspace import H, org_of, team_of


def build(client, make_client, process, *, label="Lobby QR", **grant) -> SimpleNamespace:
    ev = new_event(client, "Summit")
    eid = ev["id"]
    assert client.patch(f"/api/events/{eid}", json={"face_search_enabled": True}).status_code == 200
    ids = [add_photo(client, eid, [i]) for i in range(3)]
    process()
    link = create_grant(client, eid, label=label, can_download=True, **grant)
    return SimpleNamespace(client=client, make_client=make_client, eid=eid, ids=ids, link=link)


@pytest.fixture
def world(client, owner, make_client, process):
    return build(client, make_client, process)


def numbers(c, eid, expect=200, **params):
    r = c.get(f"/api/events/{eid}/analytics", params=params)
    assert r.status_code == expect, r.text
    return r.json()


def guest_in(w, *, src=None, cookie_from=None):
    g = cookie_from or w.make_client()
    body = {"token": w.link["token"], **({"src": src} if src else {})}
    r = g.post("/api/guest/enter", json=body)
    assert r.status_code == 200, r.text
    return g


def run_visits(w, build_exports) -> None:
    """Three visits (one from a QR code, one returning browser), two searches (one finds photos),
    a single download, a ZIP, a share."""
    g1 = guest_in(w, src="qr")
    assert selfie(g1, [0]).json()["count"] == 1  # finds the photo of person 0
    assert g1.get(f"/api/guest/assets/{w.ids[0]}/download").status_code == 200
    assert g1.post("/api/guest/share").status_code == 204
    g2 = guest_in(w)
    assert selfie(g2, [9]).json()["count"] == 0  # nobody matches person 9
    r = g2.post("/api/guest/exports", json={"scope": "all"})
    assert r.status_code in (200, 201, 202), r.text
    build_exports()
    e = g2.get(f"/api/guest/exports/{r.json()['id']}").json()
    assert g2.get(e["download_url"]).status_code == 200
    guest_in(w, cookie_from=g1)  # the same browser comes back with a valid session


# ---- the numbers ----------------------------------------------------------------------------------------
def test_the_numbers_add_up_and_say_what_they_mean(world, build_exports):
    run_visits(world, build_exports)
    a = numbers(world.client, world.eid)
    assert (a["visits"], a["unique_visitors"], a["returning_visits"]) == (3, 2, 1)
    assert a["unclassified_visits"] == 0
    assert a["sources"] == {"qr": 1, "link": 2, "alert_email": 0, "other": 0}
    d = a["discovery"]
    assert (d["searches"], d["found"], d["found_nothing"]) == (2, 1, 1)
    assert d["nothing_rate"] is None and d["enough_data"] is False  # two searches say nothing yet
    assert a["registrations"]["face_search_consents"] == 2
    dl = a["downloads"]
    assert (dl["single"], dl["single_web"], dl["single_original"]) == (1, 1, 0)
    assert (dl["zip_requests"], dl["zip_downloads"], dl["zip_photos"], dl["shares"]) == (1, 1, 3, 1)
    assert a["funnel"] == {"visits": 3, "consented": 2, "searched": 2, "found": 1, "downloaded": 2}
    pts = a["series"]
    assert sum(p["visits"] for p in pts) == 3 and sum(p["searches"] for p in pts) == 2
    assert sum(p["downloads"] for p in pts) == 2 and sum(p["shares"] for p in pts) == 1
    assert len(pts) == 30 and pts[-1]["visits"] == 3  # today is the last bucket; empty days are zeros
    assert {"visits", "unique_visitors", "funnel", "registrations"} <= set(a["definitions"])
    assert "lower" in a["unique_note"] or "estimate" in a["unique_note"]


def test_a_staff_preview_is_not_a_visitor(world):
    c = world.client
    guest_in(world)
    r = c.post(f"/api/events/{world.eid}/guest-preview", json={})
    assert r.status_code == 201, r.text
    assert c.post("/api/guest/share").status_code == 204  # the photographer, looking at the guest page
    a = numbers(c, world.eid)
    assert a["visits"] == 1 and a["downloads"]["shares"] == 0


def test_per_link_numbers_are_durable_after_the_sessions_are_purged(world, db):
    guest_in(world)
    guest_in(world)
    c = world.client
    before = {x["id"]: x for x in numbers(c, world.eid)["links"]}[world.link["id"]]
    assert (before["visits"], before["state"], before["label"]) == (2, "active", "Lobby QR")
    db.execute(text("DELETE FROM guest_session"))  # what the retention sweep does a week after expiry
    db.commit()
    after = {x["id"]: x for x in numbers(c, world.eid)["links"]}[world.link["id"]]
    assert after["visits"] == 2
    listed = {g["id"]: g for g in c.get(f"/api/events/{world.eid}/grants").json()}
    assert listed[world.link["id"]]["visits"] == 2  # the Sharing tab no longer shrinks either


def test_old_visits_without_the_new_fields_are_reported_honestly(world, db):
    guest_in(world)
    db.execute(text("UPDATE audit_event SET meta = meta - 'returning' - 'src' - 'grant' WHERE action = 'guest.enter'"))
    db.commit()
    a = numbers(world.client, world.eid)
    assert (a["visits"], a["unique_visitors"], a["unclassified_visits"]) == (1, 0, 1)
    assert {x["id"]: x for x in a["links"]}[world.link["id"]]["visits"] == 1  # found through the session


def test_nothing_rate_appears_only_with_enough_searches(world, db):
    org = db.execute(text("SELECT org_id FROM event WHERE id = :e"), {"e": world.eid}).scalar()
    rows = [{"e": world.eid, "o": org, "n": 0 if i < 15 else 2} for i in range(analytics.MIN_SEARCHES_FOR_RATE)]
    db.execute(
        text(
            "INSERT INTO audit_event (org_id, event_id, action, object_type, object_id, meta) VALUES "
            "(:o, :e, 'guest.search', 'guest_session', gen_random_uuid()::text, "
            "jsonb_build_object('result_count', cast(:n as int)))"
        ),
        rows,
    )
    db.commit()
    d = numbers(world.client, world.eid)["discovery"]
    assert (d["searches"], d["found_nothing"], d["found"]) == (20, 15, 5)
    assert d["enough_data"] is True and d["nothing_rate"] == 0.75
    # the AI Delivery tab uses the same rule instead of its old fixed 40 % guess
    g = world.client.get(f"/api/events/{world.eid}/ai-delivery").json()["guests"]
    assert g["enough_data"] is True and g["searches_without_results"] == 15


# ---- windows, grains, zones ------------------------------------------------------------------------------
def test_window_rules(world):
    c, eid = world.client, world.eid
    assert numbers(c, eid, tz="Nowhere/Land", expect=422) is not None
    assert numbers(c, eid, **{"from": "2030-01-10", "to": "2030-01-01"}, expect=422) is not None
    assert numbers(c, eid, **{"from": "2020-01-01", "to": "2026-12-31"}, expect=422) is not None  # > 400 days
    assert numbers(c, eid, grain="week", expect=422) is not None
    assert numbers(c, eid, **{"from": "2026-01-01", "to": "2026-03-01"}, grain="hour", expect=422) is not None
    ok = numbers(c, eid, **{"from": "2026-01-01", "to": "2026-01-02"}, grain="hour")
    assert len(ok["series"]) == 48 and ok["series"][0]["t"] == "2026-01-01T00:00"
    month = numbers(c, eid, **{"from": "2026-01-15", "to": "2026-03-10"}, grain="month")
    assert [p["t"][:7] for p in month["series"]] == ["2026-01", "2026-02", "2026-03"]


def test_an_old_zone_name_a_browser_still_sends_works_instead_of_failing(world):
    # Chromium reports "Asia/Calcutta"; Python accepts it but current PostgreSQL does not (found in the
    # Phase 18 browser walkthrough as a 500). It is renamed to the current name and answered normally.
    for old, new in (("Asia/Calcutta", "Asia/Kolkata"), ("Europe/Kiev", "Europe/Kyiv")):
        a = numbers(world.client, world.eid, tz=old)
        assert a["tz"] == new
        assert a["series"], old


def test_hourly_buckets_follow_the_viewers_zone_across_a_clock_change(world):
    c, eid = world.client, world.eid
    # New York leaves summer time on 1 Nov 2026: that local day has 25 hours, the repeated 01:00 is one bucket
    day = numbers(c, eid, **{"from": "2026-11-01", "to": "2026-11-01"}, grain="hour", tz="America/New_York")
    assert len(day["series"]) == 24 and day["series"][1]["t"] == "2026-11-01T01:00"
    spring = numbers(c, eid, **{"from": "2026-03-08", "to": "2026-03-08"}, grain="hour", tz="America/New_York")
    assert len(spring["series"]) == 23 and "2026-03-08T02:00" not in [p["t"] for p in spring["series"]]


def test_an_event_in_the_evening_is_counted_on_the_local_day(world, db):
    guest_in(world)
    # 23:30 on 5 Jan in Asia/Kolkata is 18:00 UTC the same day; 00:30 on 6 Jan local is 19:00 UTC on the 5th
    db.execute(text("UPDATE audit_event SET created_at = '2026-01-05 19:00:00+00' WHERE action = 'guest.enter'"))
    db.commit()
    a = numbers(world.client, world.eid, **{"from": "2026-01-05", "to": "2026-01-06"}, tz="Asia/Kolkata", grain="day")
    by_day = {p["t"][:10]: p["visits"] for p in a["series"]}
    assert by_day == {"2026-01-05": 0, "2026-01-06": 1}
    utc = numbers(world.client, world.eid, **{"from": "2026-01-05", "to": "2026-01-06"}, tz="UTC", grain="day")
    assert {p["t"][:10]: p["visits"] for p in utc["series"]} == {"2026-01-05": 1, "2026-01-06": 0}


# ---- processing, storage, photographers, mail ----------------------------------------------------------------
def test_processing_storage_and_photographers(world):
    a = numbers(world.client, world.eid)
    p = a["processing"]
    assert (p["photos_ready"], p["photos_failed"], p["jobs_failed"]) == (3, 0, 0)
    assert p["jobs_succeeded"] >= 3 and p["failure_rate"] == 0.0
    assert a["storage"]["original_bytes"] > 0 and a["storage"]["preview_bytes"] > 0
    assert len(a["photographers"]) == 1 and a["photographers"][0]["photos"] == 3
    assert a["photographers"][0]["name"].startswith("User ")


def test_a_photo_from_someone_who_left_is_not_named(world, db):
    db.execute(text("UPDATE media_asset SET uploaded_by = NULL"))
    db.commit()
    names = [x["name"] for x in numbers(world.client, world.eid)["photographers"]]
    assert names == ["Former or unknown member"]


def test_mail_outcomes_are_kept_after_the_outbox_forgets_the_rows(world, db):
    now = datetime.now(UTC)
    for kind, state, code in (
        ("guest.alert", "sent", None),
        ("guest.alert", "sent", None),
        ("invitation.reminder", "failed", "smtp_auth"),
        ("guest.confirm", "failed", "expired"),
    ):
        row = OutboundMessage(
            org_id=None, event_id=world.eid, kind=kind, to_email="a@example.com", subject="s", body="b"
        )
        db.add(row)
        db.flush()
        outbox._finish(row, state, now, code)
    db.commit()
    db.execute(text("DELETE FROM outbound_message"))  # the housekeeping after two weeks
    db.commit()
    m = numbers(world.client, world.eid)["mail"]
    assert (m["sent"], m["failed"], m["expired"], m["waiting"]) == (2, 1, 1, 0)
    assert m["by_family"]["guest"] == {"sent": 2, "expired": 1}
    assert m["by_family"]["invitation"] == {"failed": 1}


# ---- the file -----------------------------------------------------------------------------------------------
def test_csv_is_safe_for_spreadsheets_audited_and_never_stored(world, db, build_exports):
    c = world.client
    g = c.post(f"/api/events/{world.eid}/grants", json={"kind": "invite", "label": "=HYPERLINK(\"x\")"})
    assert g.status_code == 201
    run_visits(world, build_exports)
    r = c.get(f"/api/events/{world.eid}/analytics/export.csv")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    assert r.headers["cache-control"] == "no-store" and "attachment" in r.headers["content-disposition"]
    body = r.content.decode("utf-8-sig")
    assert body.splitlines()[0] == "section,period,metric,value"
    assert "'=HYPERLINK" in body and ',=HYPERLINK' not in body  # shown as text, never run
    assert "Summary" in body and "Funnel" in body and "Activity" in body
    assert world.link["token"] not in body
    rows = db.execute(text("SELECT meta::text FROM audit_event WHERE action = 'analytics.export'")).all()
    assert len(rows) == 1 and "HYPERLINK" not in rows[0][0]


# ---- who may look ------------------------------------------------------------------------------------------------
def test_who_may_see_the_numbers_and_who_may_change_things(make_client, process):
    owner, org, m = team_of(
        make_client,
        ("admin", "photographer", "collaborator", "organizer"),
        permissions_by_role={
            "admin": ["analytics.view", "analytics.manage"],
            "photographer": ["analytics.view", "analytics.manage"],
            "collaborator": ["analytics.view"],
            "organizer": ["analytics.view", "leads.manage"],
        },
    )
    h = {H: org}
    eid = new_event(owner, "Roles")["id"]
    add_photo(owner, eid, [0])
    process()
    base = f"/api/events/{eid}"
    for role in ("admin", "photographer"):
        c, _ = m[role]
        assert c.get(f"{base}/analytics", headers=h).status_code == 200
        assert c.get(f"{base}/operations", headers=h).status_code == 200
        assert c.get(f"{base}/report-link", headers=h).status_code == 200
    for role in ("collaborator", "organizer"):  # not on this event: it does not exist for them
        c, _ = m[role]
        assert c.get(f"{base}/analytics", headers=h).status_code == 404
    members = owner.get(f"/api/workspaces/{org}/members").json()
    for role in ("collaborator", "organizer"):
        _, info = m[role]
        uid = next(x.get("user_id", x.get("id")) for x in members if x["email"] == info["email"])
        assert owner.post(f"{base}/team", json={"user_id": uid}).status_code < 300
    for role in ("collaborator", "organizer"):  # assigned: the numbers yes, the controls no
        c, _ = m[role]
        assert c.get(f"{base}/analytics", headers=h).status_code == 200
        assert c.get(f"{base}/analytics/export.csv", headers=h).status_code == 200
        for call in (
            lambda c=c: c.get(f"{base}/operations", headers=h),
            lambda c=c: c.post(f"{base}/operations/pause", json={}, headers=h),
            lambda c=c: c.post(f"{base}/operations/resume", headers=h),
            lambda c=c: c.get(f"{base}/report-link", headers=h),
            lambda c=c: c.post(f"{base}/report-link", headers=h),
            lambda c=c: c.delete(f"{base}/report-link", headers=h),
            lambda c=c: c.get(f"/api/workspaces/{org}/analytics", headers=h),
        ):
            assert call().status_code == 403
    access = {x["id"]: x for x in m["organizer"][0].get("/api/events", headers=h).json()}[eid]["access"]
    assert "analytics.view" in access and "analytics.manage" not in access
    assert "leads.manage" in access and "sponsors.manage" not in access


def test_other_workspaces_and_visitors_without_a_login_see_nothing(world, make_client):
    base = f"/api/events/{world.eid}"
    stranger = make_client()
    register(stranger)
    anon = make_client()
    for c, codes in ((stranger, (404,)), (anon, (401,))):
        for method, url in (
            ("get", f"{base}/analytics"),
            ("get", f"{base}/analytics/export.csv"),
            ("get", f"{base}/operations"),
            ("post", f"{base}/operations/pause"),
            ("get", f"{base}/report-link"),
            ("post", f"{base}/report-link"),
        ):
            r = getattr(c, method)(url, **({"json": {}} if method == "post" and "pause" in url else {}))
            assert r.status_code in codes, (url, r.status_code)
    assert stranger.get(f"/api/workspaces/{org_of(world.client)}/analytics").status_code == 404


# ---- the workspace and the dashboard ----------------------------------------------------------------------------
def test_workspace_totals_and_the_dashboard_tile(world, make_client, process):
    guest_in(world)
    second = new_event(world.client, "Second")["id"]
    add_photo(world.client, second, [1])
    process()
    g2 = create_grant(world.client, second)
    assert enter(make_client(), g2).status_code == 200
    assert enter(make_client(), g2).status_code == 200
    org = org_of(world.client)
    w = world.client.get(f"/api/workspaces/{org}/analytics").json()
    assert w["visits"] == 3 and [e["visits"] for e in w["events"]] == [2, 1]
    assert {"id", "name", "visits", "searches", "downloads"} == set(w["events"][0])
    d = world.client.get("/api/dashboard").json()["guest_activity"]
    assert (d["days"], d["visits"]) == (30, 3)


# ---- the read-only report link ---------------------------------------------------------------------------------------
def test_the_report_link_shows_engagement_only_and_can_be_replaced(world, make_client, build_exports):
    run_visits(world, build_exports)
    c, base = world.client, f"/api/events/{world.eid}"
    assert c.get(f"{base}/report-link").json() == {"enabled": False, "path": None}
    on = c.post(f"{base}/report-link").json()
    assert on["enabled"] and on["path"].startswith("/r/")
    token = on["path"][len("/r/") :]
    anon = make_client()
    r = anon.get(f"/api/report/{token}")
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    assert "noindex" in r.headers["x-robots-tag"]
    rep = r.json()
    assert rep["visits"] == 3 and rep["event_name"] == "Summit"
    assert set(rep) == {
        "event_name", "event_date", "first", "last", "tz", "grain", "visits", "unique_visitors",
        "sources", "registrations", "discovery", "downloads", "funnel", "series", "definitions",
    }  # fmt: skip
    text_ = r.text
    for secret in (world.link["token"], world.link["id"], "Lobby QR", "photographers", "storage", "processing"):
        assert secret not in text_
    assert c.post(f"{base}/report-link").json()["path"] == on["path"]  # asking again changes nothing
    new = c.post(f"{base}/report-link", params={"replace": "true"}).json()
    assert new["path"] != on["path"]
    assert anon.get(f"/api/report/{token}").status_code == 404  # the old address is dead
    assert anon.get(f"/api/report{new['path'][2:]}").status_code == 200
    assert c.delete(f"{base}/report-link").status_code == 204
    assert anon.get(f"/api/report{new['path'][2:]}").status_code == 404
    assert c.get(f"{base}/report-link").json()["enabled"] is False


def test_forged_report_tokens_and_archived_events_are_the_same_404(world, make_client):
    c, base = world.client, f"/api/events/{world.eid}"
    path = c.post(f"{base}/report-link").json()["path"]
    anon = make_client()
    token = path[len("/r/") :]
    for bad in ("x", token[:-3] + "AAA", token.split(".")[0] + "." + "A" * 24, "....", "a.b"):
        assert anon.get(f"/api/report/{bad}").status_code == 404
    assert anon.get(f"/api/report/{token}", params={"tz": "Nowhere/Land"}).status_code == 422
    assert c.patch(base, json={"state": "archived"}).status_code == 200
    assert anon.get(f"/api/report/{token}").status_code == 404


# ---- operations and the pause ---------------------------------------------------------------------------------
def test_the_operations_panel_and_pausing_guests(world, make_client):
    c, base = world.client, f"/api/events/{world.eid}"
    guest = guest_in(world)
    ops = c.get(f"{base}/operations").json()
    assert ops["paused"] is False and ops["active_sessions"] == 1 and ops["visits_15m"] == 1
    assert ops["jobs_waiting"] == 0 and ops["photos_processing"] == 0
    assert guest.get("/api/guest/session").status_code == 200

    paused = c.post(f"{base}/operations/pause", json={"note": "  Back in  five\nminutes "}).json()
    assert paused["paused"] is True and paused["pause_note"] == "Back in five minutes"
    # a browsing guest is stopped at the next request, a new one cannot get in, both with the host's words
    r = guest.get("/api/guest/session")
    assert r.status_code == 503 and r.json()["detail"]["code"] == "guest_paused"
    assert r.json()["detail"]["message"] == "Back in five minutes" and r.headers["retry-after"] == "60"
    r = make_client().post("/api/guest/enter", json={"token": world.link["token"]})
    assert r.status_code == 503 and r.json()["detail"]["code"] == "guest_paused"
    # the photographer still sees the guest page (a preview is not a guest)
    assert c.post(f"{base}/guest-preview", json={}).status_code == 201
    assert c.get("/api/guest/session").status_code == 200
    ev = {e["id"]: e for e in c.get("/api/events").json()}[world.eid]
    assert ev["guest_paused"] is True and ev["guest_pause_note"] == "Back in five minutes"

    assert c.post(f"{base}/operations/resume").json()["paused"] is False
    assert guest.get("/api/guest/session").status_code == 200  # the same browser carries on
    assert enter(make_client(), world.link).status_code == 200


def test_pausing_is_audited_without_the_note(world, db):
    c, base = world.client, f"/api/events/{world.eid}"
    c.post(f"{base}/operations/pause", json={"note": "secret wording"})
    c.post(f"{base}/operations/resume")
    rows = db.execute(
        text("SELECT action, meta::text FROM audit_event WHERE action LIKE 'event.guest_%' ORDER BY id")
    ).all()
    assert [r[0] for r in rows] == ["event.guest_pause", "event.guest_resume"]
    assert all("secret wording" not in r[1] for r in rows)
    assert c.post(f"{base}/operations/pause", json={"note": "x" * 201}).status_code == 422
    assert c.post(f"{base}/operations/pause", json={"surprise": 1}).status_code == 422


def test_a_busy_queue_shows_up(world, db):
    db.execute(text("UPDATE media_asset SET status = 'processing' WHERE id = (SELECT id FROM media_asset LIMIT 1)"))
    db.execute(text("UPDATE processing_job SET state = 'queued', finished_at = NULL WHERE id = (SELECT min(id) FROM processing_job)"))
    db.commit()
    ops = world.client.get(f"/api/events/{world.eid}/operations").json()
    assert ops["jobs_waiting"] == 1 and ops["photos_processing"] == 1
    assert date.fromisoformat(ops["checked_at"][:10]) <= date.today() + timedelta(days=1)
