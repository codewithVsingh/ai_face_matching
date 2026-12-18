# ruff: noqa: F811
"""Phase 23: a studio's own domain: DNS check, the certificate gate, the page on that host, proxy-safe
addresses (P21-2, P21-9, P225-2)."""

from __future__ import annotations

import pytest

from app import own_domain
from app.billing import catalog
from app.config import get_settings
from app.models import Subscription
from app.web_security import validate_runtime_config
from tests.crm_support import loose_limits
from tests.test_phase21_portfolio import PUBLIC_LIMITS, base, go_live, world  # noqa: F401

TOKEN = "t" * 40
DOMAIN = "photos.raostudio.example"


@pytest.fixture(autouse=True)
def _setup(monkeypatch, db, tmp_path):
    loose_limits(monkeypatch, *PUBLIC_LIMITS)
    catalog.ensure_seeded(db)
    db.commit()
    s = get_settings()
    monkeypatch.setattr(s, "custom_domain_target", "sites.eventlens.example")
    monkeypatch.setattr(s, "internal_token", TOKEN)
    index = tmp_path / "index.html"
    index.write_text(
        '<!doctype html><html><head><meta charset="UTF-8" />'
        '<meta name="robots" content="noindex, nofollow" /><title>EventLens</title></head>'
        '<body><div id="root"></div></body></html>',
        encoding="utf-8",
    )
    monkeypatch.setattr(s, "portal_index_path", str(index))
    dns: dict[str, frozenset[str]] = {"sites.eventlens.example": frozenset({"203.0.113.10"})}
    monkeypatch.setattr(own_domain, "resolver", lambda host: dns.get(host, frozenset()))
    own_domain.forget()
    yield dns
    own_domain.forget()


def live_with_domain(world, dns, *, points=True):
    slug = go_live(world.c, world.org, world.ids[:1])
    r = world.c.patch(f"{base(world.org)}/settings", json={"custom_domain": DOMAIN})
    assert r.status_code == 200, r.text
    if points:
        dns[DOMAIN] = frozenset({"203.0.113.10"})
        own_domain.forget()
    return slug


def ask(client, domain, k=TOKEN):
    return client.get("/internal/domain-ok", params={"domain": domain, "k": k})


def test_the_domain_waits_for_dns_and_then_goes_live(world, _setup):
    live_with_domain(world, _setup, points=False)
    st = world.c.get(base(world.org)).json()["custom_domain"]
    assert st["state"] == "waiting" and st["target"] == "sites.eventlens.example"
    assert "CNAME" in st["note"] and DOMAIN in st["note"]
    _setup[DOMAIN] = frozenset({"203.0.113.10", "198.51.100.7"})  # an overlap is enough
    own_domain.forget()
    st = world.c.get(base(world.org)).json()["custom_domain"]
    assert st["state"] == "live" and st["target"] is None


def test_a_domain_pointing_somewhere_else_is_not_live(world, _setup):
    live_with_domain(world, _setup, points=False)
    _setup[DOMAIN] = frozenset({"192.0.2.99"})
    own_domain.forget()
    assert world.c.get(base(world.org)).json()["custom_domain"]["state"] == "waiting"


def test_certificates_are_only_for_recorded_published_domains_pointing_here(world, make_client, _setup):
    out = make_client()
    live_with_domain(world, _setup, points=False)
    assert ask(out, DOMAIN).status_code == 404  # recorded, but DNS does not point here yet
    _setup[DOMAIN] = frozenset({"203.0.113.10"})
    own_domain.forget()
    assert ask(out, DOMAIN).status_code == 200
    assert ask(out, DOMAIN.upper()).status_code == 200  # host names are case-insensitive
    assert ask(out, "unknown.example").status_code == 404
    assert ask(out, DOMAIN, k="wrong").status_code == 404  # the second lock
    assert ask(out, DOMAIN, k="").status_code == 404
    assert out.get("/internal/domain-ok", params={"domain": DOMAIN}).status_code == 422


def test_the_gate_is_shut_without_a_token_configured(world, make_client, monkeypatch, _setup):
    live_with_domain(world, _setup)
    monkeypatch.setattr(get_settings(), "internal_token", "")
    assert ask(make_client(), DOMAIN, k="").status_code == 404


def test_an_unpublished_page_or_a_plan_without_the_feature_gets_no_certificate(world, make_client, db, _setup):
    live_with_domain(world, _setup)
    out = make_client()
    assert ask(out, DOMAIN).status_code == 200
    # a plan without the feature (Lens has no own domain)
    db.add(Subscription(org_id=world.org, plan_key="lens", state="active"))
    db.commit()
    assert ask(out, DOMAIN).status_code == 404
    assert world.c.get(base(world.org)).json()["custom_domain"]["state"] == "plan"
    assert out.get("/_own", headers={"host": DOMAIN}).status_code == 404
    # back to a plan that has it, then unpublish
    sub = db.get(Subscription, world.org)
    sub.plan_key = "panorama"
    db.commit()
    assert ask(out, DOMAIN).status_code == 200
    r = world.c.post(f"{base(world.org)}/unpublish")
    assert r.status_code == 200, r.text
    assert ask(out, DOMAIN).status_code == 404


def test_not_set_up_installations_serve_nothing(world, make_client, monkeypatch, _setup):
    live_with_domain(world, _setup)
    monkeypatch.setattr(get_settings(), "custom_domain_target", "")
    assert world.c.get(base(world.org)).json()["custom_domain"]["state"] == "not_set_up"
    assert ask(make_client(), DOMAIN).status_code == 404
    assert make_client().get("/_own", headers={"host": DOMAIN}).status_code == 404


def test_the_page_on_the_own_domain_uses_the_domain_as_its_address(world, make_client, _setup):
    slug = live_with_domain(world, _setup)
    world.c.patch(f"{base(world.org)}/settings", json={"indexable": True})
    r = make_client().get("/_own", headers={"host": DOMAIN})
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/html")
    html = r.text
    assert f'<link rel="canonical" href="https://{DOMAIN}/" />' in html
    assert f'<meta name="afm-portfolio" content="{slug}" />' in html
    assert f"https://{DOMAIN}/api/portfolio/{slug}/photo/" in html or "og:image" not in html
    assert "<h1>" in html
    # another host gets nothing, and so does a host that is only similar
    assert make_client().get("/_own", headers={"host": "other.example"}).status_code == 404
    assert make_client().get("/_own", headers={"host": "x" + DOMAIN}).status_code == 404


def test_platform_addresses_use_the_configured_public_address_behind_the_proxy(world, make_client, monkeypatch, _setup):
    slug = go_live(world.c, world.org, world.ids[:1])
    world.c.patch(f"{base(world.org)}/settings", json={"indexable": True})
    s = get_settings()
    monkeypatch.setattr(s, "env", "production")
    monkeypatch.setattr(s, "public_url", "https://app.eventlens.example")
    c = make_client()
    sm = c.get("/api/portfolio/sitemap.xml", headers={"host": "api:8000"}).text
    assert f"<loc>https://app.eventlens.example/p/{slug}</loc>" in sm
    page = c.get(f"/p/{slug}", headers={"host": "api:8000"}).text
    assert f'href="https://app.eventlens.example/p/{slug}"' in page


def test_the_service_refuses_to_start_with_domains_but_no_internal_token(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "env", "production")
    monkeypatch.setattr(s, "secret_key", "s" * 40)
    monkeypatch.setattr(s, "encryption_key", "e" * 40)
    monkeypatch.setattr(s, "register_enabled", False)
    monkeypatch.setattr(s, "public_url", "https://app.eventlens.example")
    monkeypatch.setattr(s, "internal_token", "")
    with pytest.raises(RuntimeError, match="AFM_INTERNAL_TOKEN"):
        validate_runtime_config()
    monkeypatch.setattr(s, "internal_token", TOKEN)
    validate_runtime_config()


def test_html_pages_do_not_carry_the_apis_lock_everything_policy(world, make_client, _setup):
    """Found in the container run: the page's own policy (from the web server) plus `default-src 'none'`
    from the API would stop the page loading. Data answers keep the strict policy."""
    slug = live_with_domain(world, _setup)
    c = make_client()
    for r in (c.get(f"/p/{slug}"), c.get("/_own", headers={"host": DOMAIN})):
        assert r.status_code == 200 and "content-security-policy" not in r.headers
    assert "default-src 'none'" in c.get(f"/api/portfolio/{slug}").headers["content-security-policy"]
    assert "content-security-policy" in c.get("/healthz").headers
