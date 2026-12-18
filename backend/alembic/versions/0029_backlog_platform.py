"""backlog sweep (22.7)

Additive. Time-limited event assignments, hidden studio details, workspace name history, worker alert
state, and the database's own guarantee that album and folder names are unique (duplicates that an
older version may have allowed are renamed "name (2)" first, nothing is deleted).

Revision ID: 0029
Revises: 0028
Create Date: 2026-12-18

"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0029"
down_revision: str | Sequence[str] | None = "0028"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TS = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.add_column("event_assignment", sa.Column("expires_at", _TS))
    op.add_column("organization", sa.Column("guest_hidden", postgresql.JSONB(), server_default=sa.text("'[]'::jsonb"), nullable=False))
    op.add_column("platform_setting", sa.Column("worker_alert_state", sa.Text(), server_default=sa.text("'ok'"), nullable=False))
    op.add_column("platform_setting", sa.Column("worker_alert_at", _TS))
    op.create_table(
        "workspace_name_history",
        sa.Column("id", sa.Uuid(), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("org_id", sa.Uuid(), sa.ForeignKey("organization.id", ondelete="CASCADE"), nullable=False),
        sa.Column("old_name", sa.Text(), nullable=False),
        sa.Column("new_name", sa.Text(), nullable=False),
        sa.Column("changed_by", sa.Uuid(), sa.ForeignKey("app_user.id", ondelete="SET NULL")),
        sa.Column("changed_at", _TS, server_default=sa.text("now()"), nullable=False),
    )
    # proofing: a second person on the same selection, and a studio preview of one client's page
    op.add_column("proof_client", sa.Column("joint_with", sa.Uuid(), sa.ForeignKey("proof_client.id", ondelete="CASCADE")))
    op.add_column("access_grant", sa.Column("preview_client_id", sa.Uuid()))
    # CRM: a password and end date on a client's document link, receipts on expenses, the calendar feed
    op.add_column("crm_doc", sa.Column("link_password_hash", sa.Text()))
    op.add_column("crm_doc", sa.Column("link_expires_at", _TS))
    op.create_table(
        "expense_receipt",
        sa.Column("expense_id", sa.Uuid(), sa.ForeignKey("expense.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("org_id", sa.Uuid(), sa.ForeignKey("organization.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("content_type", sa.Text(), nullable=False),
        sa.Column("size", sa.Integer(), nullable=False),
        sa.Column("data", sa.LargeBinary(), nullable=False),
        sa.Column("created_at", _TS, server_default=sa.text("now()"), nullable=False),
    )
    op.create_index("ix_expense_receipt_org_id", "expense_receipt", ["org_id"])
    op.add_column("crm_settings", sa.Column("feed_version", sa.Integer(), server_default=sa.text("1"), nullable=False))
    op.add_column("crm_settings", sa.Column("feed_enabled", sa.Boolean(), server_default=sa.text("false"), nullable=False))
    op.add_column("crm_settings", sa.Column("feed_invoices", sa.Boolean(), server_default=sa.text("false"), nullable=False))
    # portfolio: the addresses a page used to have (they redirect, and nobody else can take them)
    op.create_table(
        "portfolio_old_slug",
        sa.Column("slug", sa.Text(), primary_key=True),
        sa.Column("org_id", sa.Uuid(), sa.ForeignKey("portfolio.org_id", ondelete="CASCADE"), nullable=False),
        sa.Column("retired_at", _TS, server_default=sa.text("now()"), nullable=False),
    )
    op.create_index("ix_portfolio_old_slug_org_id", "portfolio_old_slug", ["org_id"])
    # analytics: a password and end date on the report link, and a summary e-mailed to team members
    op.add_column("event_report_link", sa.Column("password_hash", sa.Text()))
    op.add_column("event_report_link", sa.Column("expires_at", _TS))
    op.add_column("event_report_link", sa.Column("schedule", sa.Text()))
    op.add_column("event_report_link", sa.Column("recipients", postgresql.JSONB(), server_default=sa.text("'[]'::jsonb"), nullable=False))
    op.add_column("event_report_link", sa.Column("last_sent_at", _TS))
    op.create_check_constraint(op.f("ck_event_report_link_report_schedule_valid"), "event_report_link", "schedule IN ('weekly','monthly')")
    # invitations: the guest list with personal links, plus-ones, and the log of what was sent
    op.create_table(
        "invitation_guest",
        sa.Column("id", sa.Uuid(), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("event_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("email", sa.Text()),
        sa.Column("phone", sa.Text()),
        sa.Column("plus_ones", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("invited_at", _TS),
        sa.Column("invited_via", sa.Text()),
        sa.Column("last_sent_at", _TS),
        sa.Column("created_at", _TS, server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["event_id", "org_id"], ["event.id", "event.org_id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["event_id"], ["invitation.event_id"], ondelete="CASCADE"),
        sa.CheckConstraint("length(trim(name)) BETWEEN 1 AND 100", name="ck_invitation_guest_name_length"),
        sa.CheckConstraint("plus_ones BETWEEN 0 AND 5", name="ck_invitation_guest_plus_ones_range"),
    )
    op.create_index("ix_invitation_guest_event_id_created_at", "invitation_guest", ["event_id", "created_at"])
    op.add_column("rsvp_response", sa.Column("guest_id", sa.Uuid(), sa.ForeignKey("invitation_guest.id", ondelete="SET NULL"), unique=True))
    op.add_column("rsvp_response", sa.Column("companions", postgresql.JSONB(), server_default=sa.text("'[]'::jsonb"), nullable=False))
    op.create_table(
        "invitation_reminder_log",
        sa.Column("id", sa.Uuid(), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("event_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("channel", sa.Text(), nullable=False),
        sa.Column("sent", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("skipped", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("by_user", sa.Uuid(), sa.ForeignKey("app_user.id", ondelete="SET NULL")),
        sa.Column("at", _TS, server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["event_id"], ["invitation.event_id"], ondelete="CASCADE"),
    )
    op.create_index("ix_invitation_reminder_log_event_id_at", "invitation_reminder_log", ["event_id", "at"])
    op.create_index("ix_workspace_name_history_org_id", "workspace_name_history", ["org_id", "changed_at"])
    # earlier versions only checked names in the application: make any duplicate unique, then guard it
    op.execute(
        """
        UPDATE album a SET title = a.title || ' (' || d.n || ')'
        FROM (SELECT id, row_number() OVER (PARTITION BY event_id, lower(trim(title)) ORDER BY created_at, id) AS n FROM album) d
        WHERE a.id = d.id AND d.n > 1
        """
    )
    op.execute(
        """
        UPDATE folder f SET name = f.name || ' (' || d.n || ')'
        FROM (SELECT id, row_number() OVER (PARTITION BY album_id, coalesce(parent_id, '00000000-0000-0000-0000-000000000000'::uuid), lower(trim(name)) ORDER BY created_at, id) AS n FROM folder) d
        WHERE f.id = d.id AND d.n > 1
        """
    )
    op.execute("ALTER TABLE album ADD COLUMN title_key text GENERATED ALWAYS AS (lower(trim(title))) STORED")
    op.execute("ALTER TABLE folder ADD COLUMN name_key text GENERATED ALWAYS AS (lower(trim(name))) STORED")
    op.execute(
        "ALTER TABLE folder ADD COLUMN parent_key uuid GENERATED ALWAYS AS (coalesce(parent_id, '00000000-0000-0000-0000-000000000000'::uuid)) STORED"
    )
    op.create_index("uq_album_event_title", "album", ["event_id", "title_key"], unique=True)
    op.create_index("uq_folder_album_parent_name", "folder", ["album_id", "parent_key", "name_key"], unique=True)


def downgrade() -> None:
    op.drop_constraint(op.f("ck_event_report_link_report_schedule_valid"), "event_report_link", type_="check")
    for col in ("last_sent_at", "recipients", "schedule", "expires_at", "password_hash"):
        op.drop_column("event_report_link", col)
    op.drop_table("portfolio_old_slug")
    op.drop_column("crm_settings", "feed_invoices")
    op.drop_column("crm_settings", "feed_enabled")
    op.drop_column("crm_settings", "feed_version")
    op.drop_table("expense_receipt")
    op.drop_column("crm_doc", "link_expires_at")
    op.drop_column("crm_doc", "link_password_hash")
    op.drop_table("invitation_reminder_log")
    op.drop_column("rsvp_response", "companions")
    op.drop_column("rsvp_response", "guest_id")
    op.drop_table("invitation_guest")
    op.drop_column("access_grant", "preview_client_id")
    op.drop_column("proof_client", "joint_with")
    op.drop_index("uq_folder_album_parent_name", table_name="folder")
    op.drop_index("uq_album_event_title", table_name="album")
    op.drop_column("folder", "parent_key")
    op.drop_column("folder", "name_key")
    op.drop_column("album", "title_key")
    op.drop_index("ix_workspace_name_history_org_id", table_name="workspace_name_history")
    op.drop_table("workspace_name_history")
    op.drop_column("platform_setting", "worker_alert_at")
    op.drop_column("platform_setting", "worker_alert_state")
    op.drop_column("organization", "guest_hidden")
    op.drop_column("event_assignment", "expires_at")
