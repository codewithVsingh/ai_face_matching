"""Phase 18: sponsors and the photo overlay - who may manage them, what a logo upload is turned into,
what guests may fetch, and that a stamp is applied to web-size photos only, immediately after every
change, without ever touching an original. Synthetic pictures only."""

from __future__ import annotations

import io
import threading
from types import SimpleNamespace

import pytest
from PIL import Image, ImageChops
from sqlalchemy import text

from app import watermark
from app.mediastrip import strip_metadata
from tests.conftest import jpeg_bytes, new_event, register
from tests.guest_support import add_photo, create_grant, enter
from tests.test_phase8_workspace import H, team_of


def png_bytes(size=(300, 120), color=(200, 30, 30, 255), text_chunk=True) -> bytes:
    from PIL.PngImagePlugin import PngInfo

    im = Image.new("RGBA", size, color)
    info = PngInfo()
    if text_chunk:
        info.add_text("Author", "secret-person")
    out = io.BytesIO()
    im.save(out, "PNG", pnginfo=info)
    return out.getvalue()


@pytest.fixture
def world(client, owner, make_client, process):
    ev = new_event(client, "Brand day")
    eid = ev["id"]
    client.patch(f"/api/events/{eid}", json={"watermark_text": "Studio"})
    ids = [add_photo(client, eid, [i]) for i in range(2)]
    process()
    link = create_grant(client, eid, can_download=True)
    return SimpleNamespace(client=client, make_client=make_client, eid=eid, ids=ids, link=link)


def sponsors(c, eid):
    r = c.get(f"/api/events/{eid}/sponsors")
    assert r.status_code == 200, r.text
    return r.json()


def add(c, eid, expect=201, **body):
    r = c.post(f"/api/events/{eid}/sponsors", json={"name": "Acme", **body})
    assert r.status_code == expect, r.text
    return r.json()


def put_logo(c, eid, sid, data=None, expect=200, name="logo.png", ctype="image/png"):
    r = c.put(f"/api/events/{eid}/sponsors/{sid}/logo", files={"file": (name, png_bytes() if data is None else data, ctype)})
    assert r.status_code == expect, r.text
    return r.json()


def guest_photo(w, kind="preview", i=0, client=None):
    g = client or w.make_client()
    if client is None:
        assert enter(g, w.link).status_code == 200
    return g.get(f"/api/guest/assets/{w.ids[i]}/{kind}")


# ---- sponsors ---------------------------------------------------------------------------------------------
def test_adding_editing_and_removing_a_sponsor(world):
    c, eid = world.client, world.eid
    s = add(c, eid, url="https://acme.example.com/hello", name="  Acme   Corp ")
    assert s["name"] == "Acme Corp" and s["has_logo"] is False and s["show_in_gallery"] is True
    assert s["use_in_overlay"] is False and s["url"] == "https://acme.example.com/hello"
    out = c.patch(f"/api/events/{eid}/sponsors/{s['id']}", json={"name": "Acme Ltd", "show_in_gallery": False, "sort_order": 3})
    assert out.status_code == 200 and out.json()["name"] == "Acme Ltd" and out.json()["show_in_gallery"] is False
    assert c.patch(f"/api/events/{eid}/sponsors/{s['id']}", json={"url": ""}).json()["url"] is None
    assert [x["id"] for x in sponsors(c, eid)] == [s["id"]]
    assert c.delete(f"/api/events/{eid}/sponsors/{s['id']}").status_code == 204
    assert sponsors(c, eid) == []
    assert c.delete(f"/api/events/{eid}/sponsors/{s['id']}").status_code == 404


@pytest.mark.parametrize(
    "body",
    [
        {"name": "   "},
        {"name": "x" * 81},
        {"name": "A", "url": "http://insecure.example.com"},
        {"name": "A", "url": "javascript:alert(1)"},
        {"name": "A", "url": "https://user:pw@acme.example.com"},
        {"name": "A", "url": "https://has space.example.com"},
        {"name": "A", "url": "https://nodot"},
        {"name": "A", "url": "https://" + "a" * 400 + ".com"},
        {"name": "A", "surprise": 1},
    ],
)
def test_bad_sponsor_details_are_refused(world, body):
    r = world.client.post(f"/api/events/{world.eid}/sponsors", json=body)
    assert r.status_code == 422, r.text
    assert sponsors(world.client, world.eid) == []


def test_at_most_six_sponsors_even_when_added_at_once(world, make_client):
    c, eid = world.client, world.eid
    for i in range(3):
        add(c, eid, name=f"S{i}")
    results: list[int] = []

    def worker(i):
        other = make_client()
        other.post("/api/auth/login", json={"email": c.get("/api/auth/me").json()["email"], "password": "correct horse battery staple"})
        results.append(other.post(f"/api/events/{eid}/sponsors", json={"name": f"Late{i}"}).status_code)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(5)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert sorted(results).count(201) == 3 and sorted(results).count(409) == 2
    assert len(sponsors(c, eid)) == 6


def test_only_writers_manage_sponsors_and_only_for_their_own_event(make_client, process):
    owner, org, m = team_of(
        make_client,
        ("admin", "photographer", "collaborator", "organizer"),
        permissions_by_role={
            "admin": ["sponsors.manage"],
            "photographer": ["sponsors.manage"],
        },
    )
    h = {H: org}
    eid = new_event(owner, "Roles")["id"]
    base = f"/api/events/{eid}"
    for role in ("admin", "photographer"):
        c, _ = m[role]
        assert c.get(f"{base}/sponsors", headers=h).status_code == 200
    members = owner.get(f"/api/workspaces/{org}/members").json()
    for role in ("collaborator", "organizer"):
        _, info = m[role]
        uid = next(x.get("user_id", x.get("id")) for x in members if x["email"] == info["email"])
        assert owner.post(f"{base}/team", json={"user_id": uid}).status_code < 300
        c, _ = m[role]
        for call in (
            lambda c=c: c.get(f"{base}/sponsors", headers=h),
            lambda c=c: c.post(f"{base}/sponsors", json={"name": "X"}, headers=h),
            lambda c=c: c.get(f"{base}/overlay", headers=h),
            lambda c=c: c.put(f"{base}/overlay", json={}, headers=h),
            lambda c=c: c.post(f"{base}/overlay/preview", json={}, headers=h),
        ):
            assert call().status_code == 403
    stranger = make_client()
    register(stranger)
    assert stranger.get(f"{base}/sponsors").status_code == 404
    assert stranger.get(f"{base}/overlay").status_code == 404
    assert make_client().get(f"{base}/sponsors").status_code == 401


def test_a_sponsor_of_another_event_cannot_be_reached(world):
    other = new_event(world.client, "Other")["id"]
    s = add(world.client, other)
    for r in (
        world.client.patch(f"/api/events/{world.eid}/sponsors/{s['id']}", json={"name": "Hijack"}),
        world.client.delete(f"/api/events/{world.eid}/sponsors/{s['id']}"),
        world.client.get(f"/api/events/{world.eid}/sponsors/{s['id']}/logo"),
    ):
        assert r.status_code == 404
    assert sponsors(world.client, other)[0]["name"] == "Acme"


# ---- logos ------------------------------------------------------------------------------------------------
def test_a_logo_is_re_encoded_small_and_without_metadata(world):
    s = add(world.client, world.eid)
    raw = png_bytes(size=(1200, 400))
    assert b"secret-person" in raw
    out = put_logo(world.client, world.eid, s["id"], raw)
    assert out["has_logo"] and out["logo_url"].startswith(f"/api/events/{world.eid}/sponsors/{s['id']}/logo?v=")
    got = world.client.get(out["logo_url"])
    assert got.status_code == 200 and got.headers["content-type"] == "image/png"
    assert got.headers["x-content-type-options"] == "nosniff"
    assert b"secret-person" not in got.content and b"tEXt" not in got.content
    im = Image.open(io.BytesIO(got.content))
    assert im.format == "PNG" and max(im.size) == 256 and im.size == (256, 85)
    jpeg = io.BytesIO()
    Image.new("RGB", (50, 50), "blue").save(jpeg, "JPEG")
    assert put_logo(world.client, world.eid, s["id"], jpeg.getvalue(), ctype="image/jpeg")["has_logo"]
    assert world.client.delete(f"/api/events/{world.eid}/sponsors/{s['id']}/logo").json()["has_logo"] is False
    assert world.client.get(f"/api/events/{world.eid}/sponsors/{s['id']}/logo").status_code == 404


@pytest.mark.parametrize(
    "data",
    [b"not an image", b"GIF89a\x01\x00\x01\x00\x00\x00\x00;", b"<svg xmlns='http://www.w3.org/2000/svg'/>", b""],
)
def test_things_that_are_not_logos_are_refused(world, data):
    s = add(world.client, world.eid)
    put_logo(world.client, world.eid, s["id"], data, expect=422)
    assert sponsors(world.client, world.eid)[0]["has_logo"] is False


def test_an_animated_logo_is_refused(world):
    s = add(world.client, world.eid)
    frames = [Image.new("P", (20, 20), i) for i in range(3)]
    out = io.BytesIO()
    frames[0].save(out, "GIF", save_all=True, append_images=frames[1:])
    put_logo(world.client, world.eid, s["id"], out.getvalue(), expect=422)


def test_an_oversized_logo_is_refused(world, monkeypatch):
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "logo_max_bytes", 2048)
    s = add(world.client, world.eid)
    put_logo(world.client, world.eid, s["id"], png_bytes(size=(600, 600)) + b"0" * 4000, expect=413)


# ---- what guests may fetch ----------------------------------------------------------------------------------------
def test_guests_see_only_sponsors_marked_for_the_gallery(world):
    c, eid = world.client, world.eid
    shown = add(c, eid, name="Shown", url="https://shown.example.com")
    hidden = add(c, eid, name="Overlay only", show_in_gallery=False, use_in_overlay=True)
    for s in (shown, hidden):
        put_logo(c, eid, s["id"])
    g = world.make_client()
    assert g.get("/api/guest/corporate").status_code == 401  # needs a guest session
    assert enter(g, world.link).status_code == 200
    out = g.get("/api/guest/corporate").json()
    assert [s["name"] for s in out["sponsors"]] == ["Shown"] and out["lead"] is None
    assert set(out["sponsors"][0]) == {"id", "name", "url", "logo_url"}
    assert g.get(out["sponsors"][0]["logo_url"]).status_code == 200
    assert g.get(f"/api/guest/sponsors/{hidden['id']}/logo").status_code == 404
    other = new_event(c, "Other")["id"]
    foreign = add(c, other, name="Foreign")
    put_logo(c, other, foreign["id"])
    assert g.get(f"/api/guest/sponsors/{foreign['id']}/logo").status_code == 404


# ---- the overlay -------------------------------------------------------------------------------------------------------
def overlay(c, eid, expect=200, **body):
    r = c.put(f"/api/events/{eid}/overlay", json=body)
    assert r.status_code == expect, r.text
    return r.json()


def test_the_overlay_starts_as_the_old_watermark_and_validates_what_is_saved(world):
    c, eid = world.client, world.eid
    o = c.get(f"/api/events/{eid}/overlay").json()
    assert o["is_default"] is True and o["watermark_text"] == "Studio"
    assert (o["text_position"], o["text_opacity"], o["logo_source"]) == ("tiled", 59, "none")
    for bad in (
        {"text_opacity": 9},
        {"text_opacity": 101},
        {"logo_scale": 7},
        {"logo_scale": 41},
        {"logo_opacity": 5},
        {"text_position": "diagonal"},
        {"logo_position": "bottom"},
        {"logo_source": "sponsor"},  # no sponsor chosen
        {"logo_source": "workspace"},  # the workspace has no logo
        {"surprise": True},
    ):
        overlay(c, eid, expect=422, **bad)
    s = add(c, eid)
    overlay(c, eid, expect=422, logo_source="sponsor", sponsor_id=s["id"])  # no logo uploaded yet
    put_logo(c, eid, s["id"])
    saved = overlay(c, eid, logo_source="sponsor", sponsor_id=s["id"], logo_position="top_left", text_position="center")
    assert saved["is_default"] is False and [x["id"] for x in saved["sponsors_with_logo"]] == [s["id"]]
    other = new_event(c, "Other")["id"]
    foreign = add(c, other)
    put_logo(c, other, foreign["id"])
    overlay(c, eid, expect=422, logo_source="sponsor", sponsor_id=foreign["id"])  # another event's sponsor


def test_the_workspace_logo_can_be_the_overlay(world):
    c, eid = world.client, world.eid
    org = c.get("/api/auth/me").json()["memberships"][0]["org_id"]
    assert c.put(f"/api/workspaces/{org}/logo", files={"file": ("l.png", png_bytes(), "image/png")}).status_code == 200
    assert c.get(f"/api/events/{eid}/overlay").json()["workspace_logo"] is True
    overlay(c, eid, logo_source="workspace")
    before = guest_photo(world, "thumb").content
    overlay(c, eid, logo_source="none")
    assert guest_photo(world, "thumb").content != before  # the logo was on the first one


def test_the_default_overlay_is_byte_for_byte_the_old_stamp(world, db, storage):
    plain = guest_photo(world).content  # no overlay row at all
    overlay(world.client, world.eid)  # an explicit row with every default
    assert guest_photo(world).content == plain
    key = db.execute(text("SELECT key FROM storage_object WHERE asset_id = :a AND kind = 'preview'"), {"a": world.ids[0]}).scalar()
    assert plain == watermark.apply_watermark(storage.read_bytes(key), "Studio")


def test_every_change_shows_at_once_and_no_stale_stamp_is_served(world):
    c, eid = world.client, world.eid
    seen = {guest_photo(world).content}
    for body in (
        {"text_position": "center"},
        {"text_position": "bottom_right"},
        {"text_position": "tiled", "text_opacity": 100},
        {"text_position": "tiled", "text_opacity": 30},
    ):
        overlay(c, eid, **body)
        data = guest_photo(world).content
        assert data not in seen  # the new settings, not a cached older stamp
        seen.add(data)
    assert guest_photo(world).content == guest_photo(world).content  # and it is stable once chosen
    c.patch(f"/api/events/{eid}", json={"watermark_text": "Another studio"})
    assert guest_photo(world).content not in seen


def test_a_logo_overlay_works_without_any_text_and_follows_the_logo(world):
    c, eid = world.client, world.eid
    c.patch(f"/api/events/{eid}", json={"watermark_text": None})
    plain = guest_photo(world, "preview").content
    s = add(c, eid, use_in_overlay=True)
    put_logo(c, eid, s["id"], png_bytes(color=(255, 0, 0, 255)))
    overlay(c, eid, logo_source="sponsor", sponsor_id=s["id"], logo_position="bottom_right")
    red = guest_photo(world).content
    assert red != plain
    put_logo(c, eid, s["id"], png_bytes(color=(0, 0, 255, 255)))  # a new logo: a new stamp
    assert guest_photo(world).content != red
    c.delete(f"/api/events/{eid}/sponsors/{s['id']}")  # the sponsor goes: the stamp goes with it
    assert guest_photo(world).content == plain
    assert c.get(f"/api/events/{eid}/overlay").json()["sponsors_with_logo"] == []


def test_originals_and_the_photographers_own_views_are_never_stamped(world, make_client):
    c, eid = world.client, world.eid
    original = create_grant(c, eid, can_download=True, download_quality="original")
    g = make_client()
    assert enter(g, original).status_code == 200
    raw = g.get(f"/api/guest/assets/{world.ids[0]}/download")
    assert raw.status_code == 200
    stored = c.get(f"/api/assets/{world.ids[0]}/original")  # the photographer's file
    if stored.status_code == 200:
        assert raw.content == strip_metadata(stored.content)
    # the photographer's own thumbnail is the stored derivative, not the guest's stamped copy
    own = c.get(f"/api/assets/{world.ids[0]}/thumb")
    assert own.status_code == 200
    assert own.content != guest_photo(world, "thumb").content


def test_the_zip_a_guest_downloads_carries_the_same_stamp(world, build_exports, make_client):
    g = world.make_client()
    assert enter(g, world.link).status_code == 200
    r = g.post("/api/guest/exports", json={"scope": "all"})
    assert r.status_code in (200, 201, 202)
    build_exports()
    e = g.get(f"/api/guest/exports/{r.json()['id']}").json()
    import zipfile

    z = zipfile.ZipFile(io.BytesIO(g.get(e["download_url"]).content))
    inside = {z.read(n) for n in z.namelist()}
    shown = {g.get(f"/api/guest/assets/{i}/preview").content for i in world.ids}
    assert inside == shown  # the ZIP holds exactly the stamped copies the gallery shows


def test_the_preview_shows_a_made_up_picture_and_saves_nothing(world):
    c, eid = world.client, world.eid
    r = c.post(f"/api/events/{eid}/overlay/preview", json={"text_position": "center"})
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg"
    assert r.headers["cache-control"] == "no-store"
    assert Image.open(io.BytesIO(r.content)).size == (1200, 800)
    assert c.get(f"/api/events/{eid}/overlay").json()["is_default"] is True  # nothing was saved
    assert c.post(f"/api/events/{eid}/overlay/preview", json={"logo_source": "sponsor"}).status_code == 422


# ---- the stamper itself --------------------------------------------------------------------------------------------------
def _flat(size=(800, 600)) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", size, (90, 120, 160)).save(out, "JPEG", quality=95)
    return out.getvalue()


def _changed_box(spec: watermark.Spec):
    base = Image.open(io.BytesIO(_flat())).convert("RGB")
    stamped = Image.open(io.BytesIO(watermark.apply_overlay(_flat(), spec))).convert("RGB")
    diff = ImageChops.difference(base, stamped).convert("L").point(lambda v: 255 if v > 24 else 0)
    return diff.getbbox(), base.size


@pytest.mark.parametrize(
    "position,expect",
    [
        ("top_left", lambda b, s: b[2] < s[0] / 2 and b[3] < s[1] / 2),
        ("top_right", lambda b, s: b[0] > s[0] / 2 and b[3] < s[1] / 2),
        ("bottom_left", lambda b, s: b[2] < s[0] / 2 and b[1] > s[1] / 2),
        ("bottom_right", lambda b, s: b[0] > s[0] / 2 and b[1] > s[1] / 2),
        ("center", lambda b, s: b[0] > s[0] * 0.2 and b[2] < s[0] * 0.8),
    ],
)
def test_a_logo_goes_where_it_is_told(position, expect):
    spec = watermark.Spec(logo=png_bytes(color=(255, 255, 255, 255), text_chunk=False), logo_sha256="x", logo_position=position)
    box, size = _changed_box(spec)
    assert box is not None and expect(box, size), (position, box)


def test_the_overlay_fingerprint_changes_with_every_setting():
    base = watermark.Spec(text="T", logo=b"x", logo_sha256="a")
    variants = [
        watermark.Spec(text="U", logo=b"x", logo_sha256="a"),
        watermark.Spec(text="T", text_position="center", logo=b"x", logo_sha256="a"),
        watermark.Spec(text="T", text_opacity=30, logo=b"x", logo_sha256="a"),
        watermark.Spec(text="T", logo=b"x", logo_sha256="b"),
        watermark.Spec(text="T", logo=b"x", logo_sha256="a", logo_position="center"),
        watermark.Spec(text="T", logo=b"x", logo_sha256="a", logo_opacity=40),
        watermark.Spec(text="T", logo=b"x", logo_sha256="a", logo_scale=30),
        watermark.Spec(text="T"),
    ]
    assert len({base.key(), *(v.key() for v in variants)}) == len(variants) + 1


def test_a_broken_logo_never_breaks_the_photo():
    spec = watermark.Spec(text="T", logo=b"definitely not a png", logo_sha256="z")
    out = watermark.apply_overlay(_flat(), spec)
    assert Image.open(io.BytesIO(out)).size == (800, 600)


def test_text_in_a_corner_stays_inside_even_on_a_tiny_picture():
    out = watermark.apply_overlay(_flat((60, 40)), watermark.Spec(text="A very long watermark text", text_position="top_left"))
    assert Image.open(io.BytesIO(out)).size == (60, 40)
    assert jpeg_bytes  # the helper is shared with the other suites


# ---- conference look ------------------------------------------------------------------------------------
def test_the_conference_theme_and_sessions_layout_are_ordinary_design_choices(client, owner):
    from app import gallery_design

    eid = new_event(client, "Annual summit")["id"]
    url = f"/api/events/{eid}/design"
    r = client.put(url, json={"theme": "conference", "photo_layout": "sessions"})
    assert r.status_code == 200, r.text
    assert (r.json()["working"]["theme"], r.json()["working"]["photo_layout"]) == ("conference", "sessions")
    assert client.post(f"{url}/publish").status_code == 200
    assert gallery_design.parse({"theme": "conference", "photo_layout": "sessions"}).photo_layout == "sessions"
    # nothing else about the fixed set of choices opened up
    assert client.put(url, json={"theme": "conferences"}).status_code == 422
    assert client.put(url, json={"photo_layout": "sessions2"}).status_code == 422


def test_fetching_sponsor_logo_from_website_parses_icon_and_blocks_private_ips(world, monkeypatch):
    import httpx
    from app import logo_fetch

    logo_png = png_bytes((180, 180), (20, 90, 200, 255), text_chunk=False)

    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/":
            html = '<html><head><link rel="apple-touch-icon" href="/brand/apple-icon.png"></head></html>'
            return httpx.Response(200, content=html.encode(), headers={"content-type": "text/html"})
        if req.url.path == "/brand/apple-icon.png":
            return httpx.Response(200, content=logo_png, headers={"content-type": "image/png"})
        return httpx.Response(404)

    png, src = logo_fetch.fetch_logo_from_url(
        "https://acme.example.com/",
        transport=httpx.MockTransport(handler),
        check_public=False,
    )
    assert src == "https://acme.example.com/brand/apple-icon.png"
    assert Image.open(io.BytesIO(png)).format == "PNG"

    # SSRF guard blocks loopback and private targets
    assert logo_fetch._is_public_url("https://127.0.0.1/logo.png") is False
    assert logo_fetch._is_public_url("https://192.168.1.1/logo.png") is False
    assert logo_fetch._is_public_url("http://acme.example.com/logo.png") is False

    # Endpoint saves fetched logo cleanly and enforces https URL presence
    c, eid = world.client, world.eid
    s_no_url = add(c, eid, name="No URL Co")
    assert c.post(f"/api/events/{eid}/sponsors/{s_no_url['id']}/logo/fetch", json={}).status_code == 422

    s_with_url = add(c, eid, name="Tutors Parliament", url="https://www.tutorsparliament.com/")
    monkeypatch.setattr(
        logo_fetch,
        "fetch_logo_from_url",
        lambda url: (logo_png, "https://www.tutorsparliament.com/apple-touch-icon.png"),
    )
    res = c.post(f"/api/events/{eid}/sponsors/{s_with_url['id']}/logo/fetch", json={})
    assert res.status_code == 200 and res.json()["has_logo"] is True
    assert res.json()["logo_url"] is not None
