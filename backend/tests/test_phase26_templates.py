"""Phase 26: reusable design templates, watermark presets, the wider look catalogue and the finer
watermark placement. Synthetic pictures and @example.com addresses only."""

from __future__ import annotations

import io

import pytest
from PIL import Image
from sqlalchemy import text

from app import gallery_design as gd
from app import watermark
from tests.conftest import jpeg_bytes, new_event, register
from tests.guest_support import add_photo, create_grant, enter
from tests.test_phase8_workspace import H, org_of, team_of


def png_bytes() -> bytes:
    out = io.BytesIO()
    Image.new("RGBA", (300, 120), (200, 30, 30, 255)).save(out, "PNG")
    return out.getvalue()


def design_url(eid: str) -> str:
    return f"/api/events/{eid}/design"


def tpl_url(org: str, tid: str = "") -> str:
    return f"/api/workspaces/{org}/design-templates" + (f"/{tid}" if tid else "")


def preset_url(org: str, pid: str = "") -> str:
    return f"/api/workspaces/{org}/watermark-presets" + (f"/{pid}" if pid else "")


@pytest.fixture
def world(client, owner):
    org = org_of(client)
    return type("W", (), {"c": client, "org": org})


def save_template(w, name="Soft evening", **look):
    cfg = {"v": 1, "theme": "linen", "heading_font": "lora", "photo_size": "large", **look}
    r = w.c.post(tpl_url(w.org), json={"name": name, "config": cfg})
    assert r.status_code == 201, r.text
    return r.json()


# ---- the wider catalogue ----------------------------------------------------------------------------
def test_the_default_look_is_unchanged_and_new_fields_default_to_todays_sizes(world):
    eid = new_event(world.c, "Look")["id"]
    d = world.c.get(design_url(eid)).json()["working"]
    assert d["theme"] == "classic" and d["cover_layout"] == "full"
    assert d["photo_size"] == "medium" and d["photo_gap"] == "normal"


def test_every_new_catalogue_value_can_be_saved_and_an_old_design_still_loads(world):
    eid = new_event(world.c, "Look")["id"]
    for theme in ("linen", "noir", "botanical", "terracotta", "harbour", "festival"):
        assert world.c.put(design_url(eid), json={"theme": theme}).status_code == 200, theme
    for cover in ("framed", "stacked", "banner"):
        assert world.c.put(design_url(eid), json={"cover_layout": cover}).status_code == 200, cover
    for font in ("lora", "libre_baskerville", "montserrat", "bodoni_moda", "josefin_sans"):
        assert world.c.put(design_url(eid), json={"heading_font": font}).status_code == 200, font
    for font in ("lora", "work_sans", "manrope"):
        assert world.c.put(design_url(eid), json={"body_font": font}).status_code == 200, font
    r = world.c.put(design_url(eid), json={"photo_size": "small", "photo_gap": "wide"})
    assert r.json()["working"]["photo_size"] == "small"
    assert world.c.put(design_url(eid), json={"theme": "neon"}).status_code == 422
    # a design stored before Phase 26 has no size or gap: it reads back with today's values
    old = {k: v for k, v in gd.dump(gd.DEFAULT).items() if k not in ("photo_size", "photo_gap")}
    cfg = gd.parse(old)
    assert (cfg.photo_size, cfg.photo_gap) == ("medium", "normal")


# ---- design templates -------------------------------------------------------------------------------
def test_a_template_keeps_the_look_and_drops_what_belongs_to_one_event(world):
    eid = new_event(world.c, "Source")["id"]
    t = save_template(
        world,
        headline="Only for this event",
        description="Private words",
        cover_x=10,
        cover_y=90,
    )
    assert set(t["config"]) == set(gd.TEMPLATE_FIELDS)
    assert t["config"]["theme"] == "linen" and t["config"]["photo_size"] == "large"
    assert "headline" not in t["config"] and "cover_asset_id" not in t["config"]
    assert [x["id"] for x in world.c.get(tpl_url(world.org)).json()] == [t["id"]]
    assert eid


def test_applying_a_template_changes_the_draft_only_and_keeps_the_events_own_parts(world):
    a = new_event(world.c, "A")["id"]
    b = new_event(world.c, "B")["id"]
    t = save_template(world)
    world.c.put(design_url(b), json={"headline": "Mine", "description": "My words", "cover_x": 20})
    world.c.post(f"{design_url(b)}/publish")
    published = world.c.get(design_url(b)).json()["published"]
    r = world.c.post(f"{design_url(b)}/apply-template", json={"template_id": t["id"]})
    assert r.status_code == 200, r.text
    work = r.json()["working"]
    assert work["theme"] == "linen" and work["heading_font"] == "lora" and work["photo_size"] == "large"
    assert work["headline"] == "Mine" and work["description"] == "My words" and work["cover_x"] == 20
    assert r.json()["status"] == "draft"
    assert r.json()["published"] == published  # guests keep seeing what was published
    # an event that never had a design gets one from the template, still unpublished
    r2 = world.c.post(f"{design_url(a)}/apply-template", json={"template_id": t["id"]})
    assert r2.json()["status"] == "draft" and r2.json()["published"] is None


def test_deleting_or_renaming_a_template_never_changes_a_gallery_that_used_it(world):
    eid = new_event(world.c, "A")["id"]
    t = save_template(world)
    world.c.post(f"{design_url(eid)}/apply-template", json={"template_id": t["id"]})
    world.c.post(f"{design_url(eid)}/publish")
    assert world.c.patch(tpl_url(world.org, t["id"]), json={"name": "Renamed"}).json()["name"] == "Renamed"
    assert world.c.delete(tpl_url(world.org, t["id"])).status_code == 204
    assert world.c.get(design_url(eid)).json()["published"]["theme"] == "linen"
    assert world.c.post(f"{design_url(eid)}/apply-template", json={"template_id": t["id"]}).status_code == 404


def test_template_names_are_plain_unique_per_workspace_and_limited_in_number(world):
    save_template(world, "Evening")
    cfg = {"theme": "noir"}
    assert world.c.post(tpl_url(world.org), json={"name": "evening", "config": cfg}).status_code == 409
    assert world.c.post(tpl_url(world.org), json={"name": "   ", "config": cfg}).status_code == 422
    assert world.c.post(tpl_url(world.org), json={"name": "x" * 61, "config": cfg}).status_code == 422
    assert world.c.post(tpl_url(world.org), json={"name": "Bad\nname", "config": cfg}).status_code in (201, 422)
    for i in range(30):
        r = world.c.post(tpl_url(world.org), json={"name": f"T{i}", "config": cfg})
        if r.status_code == 409:
            assert "at most 30" in r.json()["detail"]
            break
    else:
        pytest.fail("the 30-template limit was not enforced")
    assert len(world.c.get(tpl_url(world.org)).json()) == 30


def test_a_template_refuses_unknown_keys_and_html(world):
    bad = {"name": "Bad", "config": {"theme": "linen", "css": "body{display:none}"}}
    assert world.c.post(tpl_url(world.org), json=bad).status_code == 422
    assert world.c.post(tpl_url(world.org), json={"name": "Bad", "config": {"accent": "red"}}).status_code == 422


def test_templates_follow_permissions_and_never_cross_workspaces(client, make_client):
    owner, org, m = team_of(
        make_client,
        permissions_by_role={"photographer": ["design.manage"]},
    )
    h = {H: org}
    t = owner.post(tpl_url(org), json={"name": "Shared", "config": {"theme": "noir"}}).json()
    photog, _ = m["photographer"]
    assert photog.get(tpl_url(org), headers=h).status_code == 200
    assert photog.post(tpl_url(org), json={"name": "Mine", "config": {}}, headers=h).status_code == 201
    collab, _ = m["collaborator"]
    assert collab.get(tpl_url(org), headers=h).status_code in (403, 404)
    assert collab.post(tpl_url(org), json={"name": "No", "config": {}}, headers=h).status_code in (403, 404)
    # another workspace sees nothing and cannot use the template
    stranger = make_client()
    register(stranger)
    assert stranger.get(tpl_url(org)).status_code == 404
    other_event = new_event(stranger, "Theirs")["id"]
    r = stranger.post(f"{design_url(other_event)}/apply-template", json={"template_id": t["id"]})
    assert r.status_code == 404
    assert stranger.delete(tpl_url(org, t["id"])).status_code == 404


def test_the_audit_trail_records_that_a_template_was_used_but_never_its_name(world, db):
    eid = new_event(world.c, "A")["id"]
    t = save_template(world, "Secret studio look")
    world.c.post(f"{design_url(eid)}/apply-template", json={"template_id": t["id"]})
    rows = db.execute(
        text("SELECT action, meta::text FROM audit_event WHERE action LIKE 'design.template%'")
    ).all()
    assert {r[0] for r in rows} >= {"design.template_saved", "design.template_applied"}
    assert all("Secret studio look" not in r[1] and "linen" not in r[1] for r in rows)


# ---- watermark presets ------------------------------------------------------------------------------
def make_preset(w, name="Corner mark", **cfg):
    r = w.c.post(preset_url(w.org), json={"name": name, "config": cfg})
    assert r.status_code == 201, r.text
    return r.json()


def overlay(c, eid):
    r = c.get(f"/api/events/{eid}/overlay")
    assert r.status_code == 200, r.text
    return r.json()


def test_a_preset_is_copied_into_the_events_overlay(world):
    eid = new_event(world.c, "A")["id"]
    p = make_preset(
        world, text="© Studio", text_position="bottom_center", text_opacity=70, padding=5
    )
    r = world.c.post(f"/api/events/{eid}/overlay/apply-preset", json={"preset_id": p["id"]})
    assert r.status_code == 200, r.text
    o = r.json()
    assert (o["text_position"], o["text_opacity"], o["padding"]) == ("bottom_center", 70, 5)
    assert o["watermark_text"] == "© Studio"
    # editing or deleting the preset afterwards leaves the event alone
    world.c.patch(preset_url(world.org, p["id"]), json={"name": "Renamed"})
    world.c.delete(preset_url(world.org, p["id"]))
    assert overlay(world.c, eid)["text_position"] == "bottom_center"


def test_a_preset_without_text_keeps_the_events_own_watermark_text(world):
    eid = new_event(world.c, "A")["id"]
    world.c.patch(f"/api/events/{eid}", json={"watermark_text": "Event text"})
    p = make_preset(world, text_position="center")
    o = world.c.post(f"/api/events/{eid}/overlay/apply-preset", json={"preset_id": p["id"]}).json()
    assert o["watermark_text"] == "Event text" and o["text_position"] == "center"


def test_a_preset_cannot_carry_a_sponsor_logo_and_the_workspace_logo_needs_one(world):
    eid = new_event(world.c, "A")["id"]
    bad = {"name": "Sponsor", "config": {"logo_source": "sponsor"}}
    assert world.c.post(preset_url(world.org), json=bad).status_code == 422
    p = make_preset(world, "With logo", logo_source="workspace")
    r = world.c.post(f"/api/events/{eid}/overlay/apply-preset", json={"preset_id": p["id"]})
    assert r.status_code == 422  # the workspace has no logo yet
    assert world.c.put(f"/api/workspaces/{world.org}/logo", files={"file": ("l.png", png_bytes(), "image/png")}).status_code == 200
    r = world.c.post(f"/api/events/{eid}/overlay/apply-preset", json={"preset_id": p["id"]})
    assert r.status_code == 200 and r.json()["logo_source"] == "workspace"


def test_the_default_preset_is_applied_to_every_new_event_and_only_one_can_be_default(world):
    a = make_preset(world, "A", text="Brand", text_position="band")
    b = make_preset(world, "B", text_position="top_right")
    assert world.c.patch(preset_url(world.org, a["id"]), json={"is_default": True}).json()["is_default"]
    assert world.c.patch(preset_url(world.org, b["id"]), json={"is_default": True}).json()["is_default"]
    flags = {p["name"]: p["is_default"] for p in world.c.get(preset_url(world.org)).json()}
    assert flags == {"A": False, "B": True}
    ev = new_event(world.c, "Fresh")
    assert overlay(world.c, ev["id"])["text_position"] == "top_right"
    world.c.patch(preset_url(world.org, b["id"]), json={"is_default": False})
    ev2 = new_event(world.c, "Plain")
    assert overlay(world.c, ev2["id"])["is_default"] is True  # no default preset: the old stamp


def test_a_default_preset_with_a_missing_logo_does_not_block_a_new_event(world):
    p = make_preset(world, "Logo default", logo_source="workspace", text="Brand")
    world.c.patch(preset_url(world.org, p["id"]), json={"is_default": True})
    ev = new_event(world.c, "Fresh")  # new_event asserts a 201
    o = overlay(world.c, ev["id"])
    assert o["logo_source"] == "none"


def test_preset_names_limits_and_permissions(client, make_client):
    owner, org, m = team_of(make_client, permissions_by_role={"photographer": ["sponsors.manage"]})
    h = {H: org}
    assert owner.post(preset_url(org), json={"name": "Mark", "config": {}}).status_code == 201
    assert owner.post(preset_url(org), json={"name": "MARK", "config": {}}).status_code == 409
    assert owner.post(preset_url(org), json={"name": "", "config": {}}).status_code == 422
    assert owner.post(preset_url(org), json={"name": "Odd", "config": {"text": "日本語"}}).status_code == 422
    photog, _ = m["photographer"]
    assert photog.get(preset_url(org), headers=h).status_code == 200
    collab, _ = m["collaborator"]
    assert collab.get(preset_url(org), headers=h).status_code in (403, 404)
    for i in range(29):
        assert owner.post(preset_url(org), json={"name": f"P{i}", "config": {}}).status_code == 201
    r = owner.post(preset_url(org), json={"name": "One too many", "config": {}})
    assert r.status_code == 409 and "at most 30" in r.json()["detail"]
    stranger = make_client()
    register(stranger)
    assert stranger.get(preset_url(org)).status_code == 404
    ev = new_event(stranger, "Theirs")["id"]
    pid = owner.get(preset_url(org)).json()[0]["id"]
    r = stranger.post(f"/api/events/{ev}/overlay/apply-preset", json={"preset_id": pid})
    assert r.status_code == 404


def test_the_audit_trail_records_preset_actions_but_never_the_text(world, db):
    eid = new_event(world.c, "A")["id"]
    p = make_preset(world, "Hidden", text="Very private watermark")
    world.c.post(f"/api/events/{eid}/overlay/apply-preset", json={"preset_id": p["id"]})
    rows = db.execute(
        text("SELECT action, meta::text FROM audit_event WHERE action LIKE 'overlay.preset%'")
    ).all()
    assert {r[0] for r in rows} >= {"overlay.preset_saved", "overlay.preset_applied"}
    assert all("Very private" not in r[1] and "Hidden" not in r[1] for r in rows)


# ---- the finer watermark ----------------------------------------------------------------------------
POSITIONS = (
    "tiled", "center", "top_left", "top_center", "top_right", "middle_left", "middle_right",
    "bottom_left", "bottom_center", "bottom_right", "band",
)  # fmt: skip


def test_every_text_position_and_the_band_render_and_differ():
    base = jpeg_bytes(3, size=(640, 480))
    seen = set()
    for pos in POSITIONS:
        out = watermark.apply_overlay(base, watermark.Spec(text="Studio", text_position=pos))
        Image.open(io.BytesIO(out)).verify()
        seen.add(out)
    assert len(seen) == len(POSITIONS)


def test_padding_moves_the_stamp_and_the_default_stays_byte_identical():
    base = jpeg_bytes(4, size=(640, 480))
    plain = watermark.apply_overlay(base, watermark.Spec(text="Studio", text_position="bottom_right"))
    same = watermark.apply_overlay(
        base, watermark.Spec(text="Studio", text_position="bottom_right", padding=None)
    )
    moved = watermark.apply_overlay(
        base, watermark.Spec(text="Studio", text_position="bottom_right", padding=12)
    )
    assert plain == same and plain != moved
    assert watermark.Spec(text="a").key() != watermark.Spec(text="a", padding=3).key()
    legacy = watermark.apply_watermark(base, "Studio")
    assert legacy == watermark.apply_overlay(base, watermark.Spec(text="Studio"))


def test_the_overlay_api_accepts_the_new_positions_and_padding_and_the_guest_sees_them(world, make_client):
    eid = new_event(world.c, "Stamp")["id"]
    world.c.patch(f"/api/events/{eid}", json={"watermark_text": "Studio"})
    add_photo(world.c, eid, [0])
    link = create_grant(world.c, eid, can_download=True)
    for pos in ("top_center", "middle_left", "band"):
        body = {"text_position": pos, "padding": 6}
        r = world.c.put(f"/api/events/{eid}/overlay", json=body)
        assert r.status_code == 200 and r.json()["padding"] == 6 and r.json()["text_position"] == pos
    assert world.c.put(f"/api/events/{eid}/overlay", json={"padding": 40}).status_code == 422
    assert world.c.put(f"/api/events/{eid}/overlay", json={"text_position": "diagonal"}).status_code == 422
    assert enter(make_client(), link).status_code == 200


def test_guests_receive_the_published_size_and_gap_and_the_new_cover_and_theme(world, make_client):
    eid = new_event(world.c, "Guests")["id"]
    add_photo(world.c, eid, [0])
    link = create_grant(world.c, eid)
    look = {"theme": "festival", "cover_layout": "banner", "photo_size": "large", "photo_gap": "wide"}
    assert world.c.put(design_url(eid), json=look).status_code == 200
    assert world.c.post(f"{design_url(eid)}/publish").status_code == 200
    g = make_client()
    r = enter(g, link)
    assert r.status_code == 200, r.text
    d = g.get("/api/guest/session").json()["design"]
    assert (d["theme"], d["cover_layout"], d["photo_size"], d["photo_gap"]) == (
        "festival",
        "banner",
        "large",
        "wide",
    )
