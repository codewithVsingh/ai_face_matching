"""Migration 0019 (Phase 19: studio CRM) against a database that already holds Phase 1-18 data.

A disposable database `afm_test_mig19` is built at revision 0018 with a workspace and an event, migrated
to head, rolled back to 0018 and migrated again. Existing rows must survive, the new tables must exist
only above 0018, their constraints must hold, the cross-workspace foreign keys must refuse a row that
points into another workspace, deleting an event must only detach its job, and the models must match the
migrations exactly. It never touches any other database."""

from __future__ import annotations

import os

import pytest
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError, OperationalError

from alembic import command
from app.config import get_settings
from app.db import Base
from tests.conftest import BACKEND

MIG_DB = os.environ.get("AFM_TEST_DB", "afm_test") + "_mig19"
NEW_TABLES = {
    "crm_settings",
    "contact",
    "crm_lead",
    "crm_note",
    "job",
    "job_assignment",
    "appointment",
    "crm_package",
    "crm_template",
    "crm_doc",
    "payment",
    "expense",
    "equipment",
    "equipment_booking",
}


@pytest.fixture(scope="module")
def mig():
    base = make_url(get_settings().database_url)
    admin = create_engine(base.set(database="postgres"), isolation_level="AUTOCOMMIT")
    try:
        with admin.connect() as c:
            c.execute(text(f'DROP DATABASE IF EXISTS "{MIG_DB}" WITH (FORCE)'))
            c.execute(text(f'CREATE DATABASE "{MIG_DB}"'))
    except OperationalError:
        pytest.skip("PostgreSQL not reachable - run: docker compose up -d db")
    url = base.set(database=MIG_DB).render_as_string(hide_password=False)
    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    engine = create_engine(url)
    try:
        yield cfg, engine
    finally:
        engine.dispose()
        with admin.connect() as c:
            c.execute(text(f'DROP DATABASE IF EXISTS "{MIG_DB}" WITH (FORCE)'))
        admin.dispose()


def _tables(engine) -> set[str]:
    return set(inspect(engine).get_table_names())


def _seed(engine) -> dict:
    with engine.begin() as c:
        org = c.execute(text("INSERT INTO organization (name) VALUES ('Old') RETURNING id")).scalar_one()
        other = c.execute(text("INSERT INTO organization (name) VALUES ('Other') RETURNING id")).scalar_one()
        event = c.execute(
            text("INSERT INTO event (org_id, name) VALUES (:o, 'Old wedding') RETURNING id"), {"o": org}
        ).scalar_one()
    return {"org": org, "other": other, "event": event}


def _counts(engine) -> dict[str, int]:
    with engine.connect() as c:
        return {t: c.execute(text(f"SELECT count(*) FROM {t}")).scalar_one() for t in ("organization", "event")}


def test_the_migration_is_additive_reversible_and_matches_the_models(mig):
    cfg, engine = mig
    command.upgrade(cfg, "0018")
    assert not (NEW_TABLES & _tables(engine))
    ids = _seed(engine)
    before = _counts(engine)

    command.upgrade(cfg, "head")
    assert NEW_TABLES <= _tables(engine)
    assert _counts(engine) == before  # nothing existing was touched
    with engine.connect() as c:
        diff = compare_metadata(MigrationContext.configure(c, opts={"compare_type": True}), Base.metadata)
        assert diff == []  # the models and the migration say the same thing

    with engine.begin() as c:
        ids["contact"] = c.execute(
            text("INSERT INTO contact (org_id, name) VALUES (:org, 'Asha') RETURNING id"), ids
        ).scalar_one()
        ids["foreign_contact"] = c.execute(
            text("INSERT INTO contact (org_id, name) VALUES (:other, 'Elsewhere') RETURNING id"), ids
        ).scalar_one()
        ids["job"] = c.execute(
            text("INSERT INTO job (org_id, contact_id, name, event_id) VALUES (:org, :contact, 'Wedding', :event) RETURNING id"),
            ids,
        ).scalar_one()
        ids["doc"] = c.execute(
            text(
                "INSERT INTO crm_doc (org_id, kind, title, contact_id, currency, state, number)"
                " VALUES (:org, 'invoice', 'Inv', :contact, 'INR', 'issued', 'INV-0001') RETURNING id"
            ),
            ids,
        ).scalar_one()
        row = c.execute(text("SELECT currency, quote_prefix FROM crm_settings WHERE org_id = :org"), ids).first()
        assert row is None  # settings rows are made on first use, not by the migration
        c.execute(text("INSERT INTO crm_settings (org_id) VALUES (:org)"), ids)
        row = c.execute(
            text("SELECT currency, default_tax_bp, payment_terms_days, next_invoice, enquiry_enabled FROM crm_settings WHERE org_id = :org"),
            ids,
        ).one()
        assert tuple(row) == ("INR", 0, 14, 1, True)

    bad = [
        # settings
        "UPDATE crm_settings SET currency = 'XXX' WHERE org_id = :org",
        "UPDATE crm_settings SET default_tax_bp = 10001 WHERE org_id = :org",
        "UPDATE crm_settings SET next_invoice = 0 WHERE org_id = :org",
        # contacts: a name, a known kind, never its own company
        "INSERT INTO contact (org_id, name) VALUES (:org, '  ')",
        "INSERT INTO contact (org_id, name, kind) VALUES (:org, 'x', 'martian')",
        "UPDATE contact SET company_id = id WHERE id = :contact",
        # a company in another workspace cannot be named
        "UPDATE contact SET company_id = :foreign_contact WHERE id = :contact",
        # enquiries: stage, source, a lost one needs a reason
        "INSERT INTO crm_lead (org_id, name, stage) VALUES (:org, 'x', 'dreaming')",
        "INSERT INTO crm_lead (org_id, name, source) VALUES (:org, 'x', 'psychic')",
        "INSERT INTO crm_lead (org_id, name, stage) VALUES (:org, 'x', 'lost')",
        "INSERT INTO crm_lead (org_id, name, budget_minor) VALUES (:org, 'x', -1)",
        # a lead cannot point at another workspace's contact
        "INSERT INTO crm_lead (org_id, name, contact_id) VALUES (:org, 'x', :foreign_contact)",
        # jobs: a client in the same workspace, ordered dates, a unique event
        "INSERT INTO job (org_id, contact_id, name) VALUES (:org, :foreign_contact, 'x')",
        "INSERT INTO job (org_id, contact_id, name, shoot_start, shoot_end) VALUES (:org, :contact, 'x', '2026-12-10', '2026-12-09')",
        "INSERT INTO job (org_id, contact_id, name, event_id) VALUES (:org, :contact, 'second', :event)",
        # assignments: exactly one person
        "INSERT INTO job_assignment (org_id, job_id) VALUES (:org, :job)",
        # notes: exactly one subject, only a follow-up has a due time
        "INSERT INTO crm_note (org_id, body) VALUES (:org, 'x')",
        "INSERT INTO crm_note (org_id, contact_id, job_id, body) VALUES (:org, :contact, :job, 'x')",
        "INSERT INTO crm_note (org_id, contact_id, body, due_at) VALUES (:org, :contact, 'x', now())",
        # appointments
        "INSERT INTO appointment (org_id, title, starts_at, ends_at) VALUES (:org, 'x', now(), now() - interval '1 hour')",
        # documents: draft has no number, issued has one, totals add up, numbers are unique
        "INSERT INTO crm_doc (org_id, kind, title, contact_id, currency, state, number) VALUES (:org, 'quote', 'x', :contact, 'INR', 'draft', 'Q-1')",
        "INSERT INTO crm_doc (org_id, kind, title, contact_id, currency, state) VALUES (:org, 'quote', 'x', :contact, 'INR', 'issued')",
        "INSERT INTO crm_doc (org_id, kind, title, contact_id, currency, total_minor) VALUES (:org, 'quote', 'x', :contact, 'INR', 5)",
        "INSERT INTO crm_doc (org_id, kind, title, contact_id, currency, state, number) VALUES (:org, 'invoice', 'x', :contact, 'INR', 'issued', 'INV-0001')",
        "INSERT INTO crm_doc (org_id, kind, title, contact_id, currency) VALUES (:org, 'receipt', 'x', :contact, 'INR')",
        "INSERT INTO crm_doc (org_id, kind, title, contact_id, currency) VALUES (:org, 'quote', 'x', :foreign_contact, 'INR')",
        # payments: never zero, a known method, only against an invoice of the same workspace
        "INSERT INTO payment (org_id, invoice_id, amount_minor, received_on) VALUES (:org, :doc, 0, '2026-12-01')",
        "INSERT INTO payment (org_id, invoice_id, amount_minor, method, received_on) VALUES (:org, :doc, 5, 'barter', '2026-12-01')",
        "INSERT INTO payment (org_id, invoice_id, amount_minor, received_on) VALUES (:other, :doc, 5, '2026-12-01')",
        # expenses and equipment
        "INSERT INTO expense (org_id, description, amount_minor, incurred_on, category) VALUES (:org, 'x', 5, '2026-12-01', 'yachts')",
        "INSERT INTO expense (org_id, description, amount_minor, incurred_on) VALUES (:org, 'x', -5, '2026-12-01')",
        "INSERT INTO equipment (org_id, name, status) VALUES (:org, 'x', 'lost')",
        "INSERT INTO equipment (org_id, name, cost_minor) VALUES (:org, 'x', -1)",
    ]
    for stmt in bad:
        with pytest.raises(IntegrityError), engine.begin() as c:
            for part in stmt.split(";"):
                c.execute(text(part), ids)

    # an invoice with a payment cannot be deleted from under it
    with engine.begin() as c:
        c.execute(
            text("INSERT INTO payment (org_id, invoice_id, amount_minor, received_on) VALUES (:org, :doc, 500, '2026-12-01')"), ids
        )
    with pytest.raises(IntegrityError), engine.begin() as c:
        c.execute(text("DELETE FROM crm_doc WHERE id = :doc"), ids)

    # deleting the event only detaches the job (the job and its client stay)
    with engine.begin() as c:
        c.execute(text("DELETE FROM event WHERE id = :event"), ids)
        assert c.execute(text("SELECT event_id FROM job WHERE id = :job"), ids).scalar_one() is None
        assert c.execute(text("SELECT count(*) FROM contact WHERE id = :contact"), ids).scalar_one() == 1

    # deleting the workspace removes everything the CRM held for it
    with engine.begin() as c:
        c.execute(text("DELETE FROM organization WHERE id = :org"), ids)
        for t in ("contact", "job", "crm_doc", "payment", "crm_settings"):
            assert c.execute(text(f"SELECT count(*) FROM {t} WHERE org_id = :org"), ids).scalar_one() == 0

    command.downgrade(cfg, "0018")
    assert not (NEW_TABLES & _tables(engine))
    with engine.connect() as c:  # the rows that existed before are still there
        assert c.execute(text("SELECT count(*) FROM organization")).scalar_one() >= 1
    command.upgrade(cfg, "head")
    assert NEW_TABLES <= _tables(engine)
