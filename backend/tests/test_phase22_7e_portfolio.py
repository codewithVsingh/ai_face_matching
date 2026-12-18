# ruff: noqa: F811
"""22.7: the portfolio as HTML for crawlers, addresses that redirect after a change, captions and the
studio's stamp on the photos."""

from __future__ import annotations

import io

import pytest
from PIL import Image

from app.config import get_settings
from tests.crm_support import loose_limits
from tests.test_phase21_portfolio import PUBLIC_LIMITS, base, draft, go_live, publish, save, world  # noqa: F401


@pytest.fixture(autouse=True)
def _limits(monkeypatch):
    loose_limits(monkeypatch, *PUBLIC_LIMITS)


@pytest.fixture
def shell(tmp_path, monkeypatch):
    index = tmp_path / "index.html"
    index.write_text(
        '<!doctype html><html lang="en"><head><meta charset="UTF-8" />'
        '<meta name="robots" content="noindex, nofollow" />'
        '<meta name="description" content="Sign in to manage your events." /><title>EventLens</title>'
        '</head><body><div id="root"></div></body></html>',
        encoding="utf-8",
    )
    monkeypatch.setattr(get_settings(), "portal_index_path", str(index))
    return index


# ---- HTML for crawlers ----------------------------------------------------------------------------------------------
def test_a_published_page_comes_with_its_own_tags_and_text(world, make_client, shell):
    c, org = world.c, world.org
    slug = go_live(c, org, world.ids[:2], seo={"title": "Asha Rao Photography", "description": "Weddings in Pune", "image_asset_id": None})
    c.patch(f"{base(org)}/settings", json={"indexable": True})
    r = make_client().get(f"/p/{slug}")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/html")
    html = r.text
    assert "<title>Asha Rao Photography</title>" in html and "EventLens</title>" not in html
    assert '<meta name="robots" content="index, follow" />' in html and 'noindex' not in html.split("</head>")[0]
    assert '<meta name="description" content="Weddings in Pune" />' in html
    assert f'<link rel="canonical" href="http://testserver/p/{slug}" />' in html
    assert 'property="og:title"' in html and 'application/ld+json' in html
    assert "<h1>Stories told in light</h1>" in html and "Full-day coverage" in html  # the words are in the page itself
    assert html.count('<div id="root">') == 1


def test_a_page_that_is_not_indexable_says_so_and_nothing_is_injected_unescaped(world, make_client, shell):
    c, org = world.c, world.org
    slug = go_live(c, org, world.ids[:1], headline='</title><script>alert(1)</script>', bio='x" onload="y\n\n<b>bold</b>')
    html = make_client().get(f"/p/{slug}").text
    assert 'content="noindex, nofollow"' in html
    assert "<script>alert(1)</script>" not in html and "<b>bold</b>" not in html
    assert "&lt;script&gt;" in html
    ld = html.split('application/ld+json">')[1].split("</script>")[0]
    assert "<" not in ld  # a name cannot close the block


def test_an_unpublished_or_unknown_address_gets_the_plain_page_with_404_and_noindex(world, make_client, shell):
    c, org = world.c, world.org
    save(c, org)  # saved, never published
    slug = c.get(base(org)).json()["slug"]
    anon = make_client()
    for s in (slug, "no-such-studio"):
        r = anon.get(f"/p/{s}")
        assert r.status_code == 404 and r.headers["x-robots-tag"] == "noindex, nofollow"
        assert "<title>EventLens</title>" in r.text  # the app's own page: it shows "not available"
    c.post(f"{base(org)}/publish", json={"confirm": True, "version": "2026-12-v1"})
    assert anon.get(f"/p/{slug}").status_code == 200
    c.post(f"{base(org)}/unpublish")
    assert anon.get(f"/p/{slug}").status_code == 404


def test_without_the_portal_page_configured_the_route_is_simply_absent(world, make_client, monkeypatch):
    monkeypatch.setattr(get_settings(), "portal_index_path", "")
    assert make_client().get("/p/anything").status_code == 404


# ---- addresses that were changed -----------------------------------------------------------------------------------------
def test_the_old_address_redirects_and_cannot_be_taken_by_someone_else(world, make_client, shell):
    c, org = world.c, world.org
    old = go_live(c, org, world.ids[:1])
    assert c.patch(f"{base(org)}/settings", json={"slug": "asha-photo"}).status_code == 200
    anon = make_client()
    r = anon.get(f"/p/{old}", follow_redirects=False)
    assert r.status_code == 301 and r.headers["location"] == "/p/asha-photo"
    api = anon.get(f"/api/portfolio/{old}", follow_redirects=False)
    assert api.status_code == 301 and api.headers["location"] == "/api/portfolio/asha-photo"
    assert anon.get(f"/api/portfolio/{old}").status_code == 200  # a browser follows it
    # another studio cannot claim the old address, but the studio can take it back
    other = make_client()
    from tests.conftest import register
    from tests.test_phase8_workspace import org_of

    register(other, account_type="studio")
    o_org = org_of(other)
    other.get(base(o_org))
    assert other.get(f"{base(o_org)}/slug-check", params={"slug": old}).json()["available"] is False
    assert other.patch(f"{base(o_org)}/settings", json={"slug": old}).status_code == 409
    assert c.patch(f"{base(org)}/settings", json={"slug": old}).status_code == 200
    assert anon.get(f"/p/{old}", follow_redirects=False).status_code == 200  # live again under its own name
    assert anon.get("/p/asha-photo", follow_redirects=False).status_code == 301  # and the middle one now redirects


def test_an_unpublished_page_does_not_redirect(world, make_client, shell):
    c, org = world.c, world.org
    old = go_live(c, org, world.ids[:1])
    c.patch(f"{base(org)}/settings", json={"slug": "asha-photo"})
    c.post(f"{base(org)}/unpublish")
    assert make_client().get(f"/p/{old}", follow_redirects=False).status_code == 404


def test_only_the_last_few_old_addresses_are_kept(world, make_client, shell):
    c, org = world.c, world.org
    first = go_live(c, org, world.ids[:1])
    for i in range(8):
        assert c.patch(f"{base(org)}/settings", json={"slug": f"studio-{i}x"}).status_code == 200
    anon = make_client()
    assert anon.get(f"/p/{first}", follow_redirects=False).status_code == 404  # fell out of the list of 5
    assert anon.get("/p/studio-6x", follow_redirects=False).status_code == 301


# ---- captions -------------------------------------------------------------------------------------------------------------
def test_captions_belong_to_photos_of_the_gallery_and_reach_the_visitor(world, make_client):
    c, org = world.c, world.org
    a, b, outsider = world.ids[0], world.ids[1], world.ids[2]
    gallery = {"id": "00000000-0000-4000-8000-000000000001", "title": "Weddings", "text": "", "photo_ids": [a, b],
               "captions": {a: "  The first dance  ", b: "", outsider: "not in this gallery"}}
    save(c, org, galleries=[gallery])
    saved = c.get(base(org)).json()["draft"]["galleries"][0]["captions"]
    assert saved == {a: "The first dance"}  # trimmed; empty and stray ones dropped
    slug = publish(c, org)["slug"]
    pub = make_client().get(f"/api/portfolio/{slug}").json()
    assert pub["content"]["galleries"][0]["captions"] == {a: "The first dance"}
    long = dict(gallery, captions={a: "x" * 141})
    assert c.put(f"{base(org)}/draft", json=draft(galleries=[long])).status_code == 422


# ---- the studio's stamp ---------------------------------------------------------------------------------------------------
def test_a_page_can_stamp_the_studio_name_on_its_photos(world, make_client, db):
    c, org = world.c, world.org
    slug = go_live(c, org, world.ids[:1], watermark=False)
    anon = make_client()
    plain = anon.get(f"/api/portfolio/{slug}/photo/{world.ids[0]}?size=preview").content
    save(c, org, galleries=[{"id": "00000000-0000-4000-8000-000000000001", "title": "W", "text": "", "photo_ids": [world.ids[0]]}], watermark=True)
    publish(c, org)
    stamped = anon.get(f"/api/portfolio/{slug}/photo/{world.ids[0]}?size=preview")
    assert stamped.status_code == 200 and stamped.headers["content-type"] == "image/jpeg"
    assert stamped.content != plain
    Image.open(io.BytesIO(stamped.content)).verify()


def test_a_name_the_stamp_cannot_draw_blocks_publishing_with_a_stamp(world):
    c, org = world.c, world.org
    c.patch(f"/api/workspaces/{org}", json={"name": "தமிழ் Studio"})
    save(c, org, watermark=True)
    r = c.post(f"{base(org)}/publish", json={"confirm": True, "version": "2026-12-v1"})
    assert r.status_code == 422 and "stamped" in r.text
    save(c, org, watermark=False)
    assert c.post(f"{base(org)}/publish", json={"confirm": True, "version": "2026-12-v1"}).status_code == 200
