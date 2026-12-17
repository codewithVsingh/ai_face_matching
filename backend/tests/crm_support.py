"""Helpers shared by the Phase 19 CRM tests. Every address is @example.com."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from tests.conftest import register
from tests.test_phase8_workspace import H, org_of, team_of

__all__ = ["H", "base", "contact", "doc", "job", "lead", "now", "org_of", "register", "studio", "team_of"]

CRM_ALL = ["crm.view", "crm.manage", "finance.view", "finance.manage"]


def now() -> datetime:
    return datetime.now(UTC)


def base(org: str) -> str:
    return f"/api/workspaces/{org}/crm"


def studio(make_client, roles=("admin", "photographer", "collaborator", "organizer"), grants=None):
    """An owner plus one member per role; `grants` maps a role to the permissions the owner gave them."""
    return team_of(make_client, roles, permissions_by_role=grants or {})


def contact(c, org, name="Asha Rao", expect=201, **over):
    body = {"name": name, "kind": "person", "email": "asha@example.com", **over}
    r = c.post(f"{base(org)}/contacts", json=body)
    assert r.status_code == expect, r.text
    return r.json()


def lead(c, org, name="Ravi Menon", expect=201, **over):
    r = c.post(f"{base(org)}/leads", json={"name": name, "email": "ravi@example.com", **over})
    assert r.status_code == expect, r.text
    return r.json()


def job(c, org, contact_id, name="Rao wedding", expect=201, **over):
    r = c.post(f"{base(org)}/jobs", json={"contact_id": contact_id, "name": name, **over})
    assert r.status_code == expect, r.text
    return r.json()


def line(desc="Wedding coverage", unit=5000000, **over):
    return {"description": desc, "qty_x100": 100, "unit_minor": unit, "discount_bp": 0, "tax_bp": 0, **over}


def doc(c, org, contact_id, kind="quote", expect=201, **over):
    body = {"kind": kind, "contact_id": contact_id, "title": f"A {kind}", **over}
    if kind != "contract" and "lines" not in over and "package_id" not in over:
        body["lines"] = [line()]
    r = c.post(f"{base(org)}/docs", json=body)
    assert r.status_code == expect, r.text
    return r.json()


def issued(c, org, contact_id, kind="quote", **over):
    d = doc(c, org, contact_id, kind, **over)
    r = c.post(f"{base(org)}/docs/{d['id']}/issue")
    assert r.status_code == 200, r.text
    return r.json()


def token_of(path: str) -> str:
    return path.rsplit("/", 1)[1]


def in_days(n: int):
    return (now() + timedelta(days=n)).date().isoformat()


def loose_limits(monkeypatch, *names, value="10000/3600"):
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "rate_limit_overrides", dict.fromkeys(names, value))
