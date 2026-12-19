"""Phase 27.2: "e-mail me my favourites", and the optional, confirmed share with the studio."""

from __future__ import annotations

import re
from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import select

from app import favourites
from app.config import get_settings
from app.models import Event, FavouriteList, MediaAsset, OutboundMessage
from tests.conftest import new_event, register
from tests.guest_support import add_photo, create_grant, enter

ADDR = "reader@example.com"


@pytest.fixture
def world(client, owner, make_client, process, db, monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "smtp_host", "mail.example.com")
    monkeypatch.setattr(s, "mail_from_address", "noreply@example.com")
    monkeypatch.setattr(s, "quiet_hours_start", 0)
    monkeypatch.setattr(s, "quiet_hours_end", 0)
    ev = new_event(client, "Wedding")
    eid = ev["id"]
    ids = [add_photo(client, eid, [i], name=f"IMG_{i}.jpg") for i in range(3)]
    process()

    class W:
        pass

    w = W()
    w.client, w.ev, w.eid, w.ids, w.db, w.make_client = client, ev, eid, ids, db, make_client
    w.guest = make_client()
    assert enter(w.guest, create_grant(client, eid)).status_code == 200
    w.anon = make_client()

    def heart(*which, who=None):
        for i in which:
            assert (who or w.guest).put(f"/api/guest/favorites/{ids[i]}").status_code == 204

    def send(email=ADDR, share=False, who=None):
        return (who or w.guest).post(
            "/api/guest/favorites/email", json={"email": email, "share_with_studio": share}
        )

    def token_of(address=ADDR):
        db.expire_all()
        m = db.scalars(
            select(OutboundMessage)
            .where(OutboundMessage.to_email == address)
            .order_by(OutboundMessage.created_at.desc())
        ).first()
        assert m is not None, "no mail was queued"
        return re.search(r"/f/(\S+)", m.body).group(1)

    w.heart, w.send, w.token_of = heart, send, token_of
    return w


def _rows(w):
    w.db.expire_all()
    return list(w.db.scalars(select(FavouriteList)))


def test_the_mail_is_refused_honestly_when_no_mail_server_or_no_hearts(world, monkeypatch):
    assert (
        world.send().status_code == 409 and world.send().json()["detail"]["code"] == "no_favourites"
    )
    world.heart(0)
    monkeypatch.setattr(get_settings(), "smtp_host", "")
    assert world.send().json()["detail"]["code"] == "email_not_configured"
    assert _rows(world) == []


def test_the_list_holds_only_this_guests_hearts_and_no_address(world):
    other = world.make_client()
    assert enter(other, create_grant(world.client, world.eid)).status_code == 200
    world.heart(0, 1)
    world.heart(2, who=other)
    r = world.send()
    assert r.status_code == 202 and r.json() == {"status": "check_your_inbox"}
    (row,) = _rows(world)
    assert sorted(row.asset_ids) == sorted([world.ids[0], world.ids[1]])
    assert row.email is None and row.notice_text is None and row.share_requested is False
    mail = world.db.scalars(select(OutboundMessage).where(OutboundMessage.to_email == ADDR)).one()
    assert "2 favourite photos" in mail.body and "/f/" in mail.body
    cols = {c.name for c in FavouriteList.__table__.columns}
    assert not cols & {"guest_session_id", "session_id", "grant_id", "lead_id", "name"}


def test_the_link_works_without_a_session_and_shows_only_the_listed_visible_photos(world):
    world.heart(0, 1)
    world.send()
    tok = world.token_of()
    page = world.anon.get(f"/api/favlist/{tok}")
    assert page.status_code == 200
    d = page.json()
    assert (
        {i["id"] for i in d["items"]} == {world.ids[0], world.ids[1]}
        and d["share"] == "none"
        and d["notice"] is None
    )
    assert world.anon.get(f"/api/favlist/{tok}/photos/{world.ids[0]}/thumb").status_code == 200
    assert world.anon.get(f"/api/favlist/{tok}/photos/{world.ids[0]}/preview").status_code == 200
    assert (
        world.anon.get(f"/api/favlist/{tok}/photos/{world.ids[2]}/thumb").status_code == 404
    )  # not on the list
    assert world.anon.get(f"/api/favlist/{tok}/photos/{world.ids[0]}/download").status_code in (
        404,
        422,
    )
    for bad in ("x", tok[:-3] + "abc", "AAAA.BBBB"):
        assert world.anon.get(f"/api/favlist/{bad}").status_code == 404
    assert page.headers["cache-control"] == "no-store"


def test_hidden_and_trashed_photos_drop_out_of_the_list(world):
    world.heart(0, 1, 2)
    world.send()
    tok = world.token_of()
    assert (
        world.client.patch(f"/api/assets/{world.ids[0]}", json={"hidden": True}).status_code == 200
    )
    assert world.client.post(f"/api/assets/{world.ids[1]}/trash").status_code in (200, 204)
    got = [i["id"] for i in world.anon.get(f"/api/favlist/{tok}").json()["items"]]
    assert got == [world.ids[2]]
    assert world.anon.get(f"/api/favlist/{tok}/photos/{world.ids[0]}/thumb").status_code == 404


def test_the_watermark_is_stamped_like_in_the_gallery(world, monkeypatch):
    from app import watermark

    world.heart(0)
    world.send()
    tok = world.token_of()
    world.client.patch(f"/api/events/{world.eid}", json={"watermark_text": "PROOF"})
    seen = []
    real = watermark.watermarked
    monkeypatch.setattr(
        watermark, "watermarked", lambda *a, **k: (seen.append(1), real(*a, **k))[1]
    )
    assert world.anon.get(f"/api/favlist/{tok}/photos/{world.ids[0]}/preview").status_code == 200
    assert seen


def test_a_pin_gallery_a_preview_and_a_closed_link_give_no_list(world):
    world.heart(0)
    world.send()
    tok = world.token_of()
    assert (
        world.client.put(f"/api/events/{world.eid}/access", json={"view_pin": "4821"}).status_code
        == 200
    )
    assert world.send("two@example.com").json()["detail"]["code"] == "email_not_available"
    assert (
        world.anon.get(f"/api/favlist/{tok}").status_code == 404
    )  # a PIN set later closes old links too
    world.client.put(f"/api/events/{world.eid}/access", json={"view_pin": None})
    assert world.anon.get(f"/api/favlist/{tok}").status_code == 200
    row = _rows(world)[0]
    row.expires_at = datetime.now(UTC) - timedelta(minutes=1)
    world.db.commit()
    assert world.anon.get(f"/api/favlist/{tok}").status_code == 404
    pv = world.client.post(f"/api/events/{world.eid}/guest-preview", json={})
    assert pv.status_code == 201
    assert world.client.post("/api/guest/favorites/email", json={"email": ADDR}).status_code == 403


def test_sharing_with_the_studio_needs_a_yes_on_the_page_before_the_studio_sees_anything(world):
    world.heart(0, 1)
    world.send(share=True)
    (row,) = _rows(world)
    assert row.share_requested and row.email == ADDR and "prints or albums" in row.notice_text
    base = f"/api/events/{world.eid}/favourite-lists"
    tok = world.token_of()
    page = world.anon.get(f"/api/favlist/{tok}").json()
    assert page["share"] == "asked" and "contact me at this address" in page["notice"]
    seen = world.client.get(base).json()
    assert seen["total"] == 0 and seen["waiting_for_guest"] == 1 and seen["items"] == []
    assert world.client.get(f"{base}.csv").content.count(b"\n") == 1  # header only
    assert world.anon.post(f"/api/favlist/{tok}/share").status_code == 204
    again = world.anon.post(f"/api/favlist/{tok}/share")
    assert again.status_code == 204
    assert world.anon.get(f"/api/favlist/{tok}").json()["share"] == "confirmed"
    got = world.client.get(base).json()
    assert got["total"] == 1 and got["waiting_for_guest"] == 0
    item = got["items"][0]
    assert item["email"] == ADDR and item["photos"] == 2 and len(item["thumb_urls"]) == 2
    assert world.client.get(item["thumb_urls"][0]).status_code == 200


def test_an_unshared_list_never_reaches_the_studio_and_cannot_be_confirmed(world):
    world.heart(0)
    world.send()
    tok = world.token_of()
    assert world.anon.post(f"/api/favlist/{tok}/share").status_code == 404
    assert world.client.get(f"/api/events/{world.eid}/favourite-lists").json()["total"] == 0


def test_withdrawing_deletes_the_list_and_the_address_and_kills_the_link(world):
    world.heart(0)
    world.send(share=True)
    tok = world.token_of()
    world.anon.post(f"/api/favlist/{tok}/share")
    assert world.anon.post(f"/api/favlist/{tok}/withdraw").status_code == 204
    assert _rows(world) == []
    assert world.anon.get(f"/api/favlist/{tok}").status_code == 404
    assert world.anon.post(f"/api/favlist/{tok}/withdraw").status_code == 404
    assert world.client.get(f"/api/events/{world.eid}/favourite-lists").json()["total"] == 0


def test_the_studio_can_delete_a_list_and_gets_a_safe_csv(world):
    world.heart(0, 1)
    world.send(share=True)
    tok = world.token_of()
    world.anon.post(f"/api/favlist/{tok}/share")
    a = world.db.get(MediaAsset, world.ids[0])
    a.original_filename = "=cmd.jpg"
    world.db.commit()
    csv = world.client.get(f"/api/events/{world.eid}/favourite-lists.csv")
    assert csv.status_code == 200 and csv.headers["x-content-type-options"] == "nosniff"
    text = csv.content.decode("utf-8-sig")
    assert ADDR in text and "'=cmd.jpg" in text and "prints or albums" in text
    lid = world.client.get(f"/api/events/{world.eid}/favourite-lists").json()["items"][0]["id"]
    assert world.client.delete(f"/api/events/{world.eid}/favourite-lists/{lid}").status_code == 204
    assert world.client.delete(f"/api/events/{world.eid}/favourite-lists/{lid}").status_code == 404
    assert world.anon.get(f"/api/favlist/{tok}").status_code == 404


def test_only_the_studio_that_owns_the_event_sees_the_lists(world, make_client):
    world.heart(0)
    world.send(share=True)
    base = f"/api/events/{world.eid}/favourite-lists"
    assert world.anon.get(base).status_code == 401
    stranger = make_client()
    register(stranger)
    assert stranger.get(base).status_code in (403, 404)
    assert stranger.get(f"{base}.csv").status_code in (403, 404)


def test_the_tidy_up_removes_what_must_not_be_kept(world):
    world.heart(0)
    world.send()
    world.send("b@example.com", share=True)
    world.send("c@example.com", share=True)
    rows = {(r.email or ""): r for r in _rows(world)}
    now = datetime.now(UTC)
    rows["c@example.com"].share_confirmed_at = now  # said yes
    rows[""].expires_at = now - timedelta(minutes=1)  # the unshared link ran out
    rows["b@example.com"].created_at = now - timedelta(hours=49)  # nobody said yes
    world.db.commit()
    out = favourites.sweep(world.db)
    assert out["ended"] == 1 and out["stale"] == 1
    assert [r.email for r in _rows(world)] == ["c@example.com"]
    ev = world.db.get(Event, world.eid)
    ev.event_date = date.today() - timedelta(days=100)
    world.db.commit()
    assert favourites.sweep(world.db)["deleted"] == 1 and _rows(world) == []


def test_an_archived_event_loses_its_lists(world):
    world.heart(0)
    world.send(share=True)
    world.anon.post(f"/api/favlist/{world.token_of()}/share")
    assert (
        world.client.patch(f"/api/events/{world.eid}", json={"state": "archived"}).status_code
        == 200
    )
    favourites.sweep(world.db)
    assert _rows(world) == []


def test_nobody_can_be_mailed_in_bulk(world, monkeypatch):
    monkeypatch.setattr(get_settings(), "rate_limit_enabled", True)
    monkeypatch.setattr(get_settings(), "rate_limit_overrides", {"guest.favmail_address": "1/3600"})
    world.heart(0)
    assert world.send().status_code == 202
    assert world.send().status_code == 429
    assert len(_rows(world)) == 1


def test_a_mail_that_cannot_be_queued_keeps_nothing_and_answers_the_same(world):
    from app import outbox

    world.heart(0)
    real = outbox.enqueue
    outbox.enqueue = lambda *a, **k: "suppressed"
    try:
        r = world.send(share=True)
    finally:
        outbox.enqueue = real
    assert r.status_code == 202 and r.json() == {"status": "check_your_inbox"}
    assert _rows(world) == []
