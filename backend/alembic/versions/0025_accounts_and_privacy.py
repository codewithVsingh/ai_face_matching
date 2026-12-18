"""accounts and privacy (22.2): address change, deletion with undo, one-time codes, privacy requests

Additive only.

Revision ID: 0025
Revises: 0024
Create Date: 2026-12-18

"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0025"
down_revision: str | Sequence[str] | None = "0024"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TS = sa.DateTime(timezone=True)


def _jsonb(name: str) -> sa.Column:
    return sa.Column(name, postgresql.JSONB(), server_default=sa.text("'[]'::jsonb"), nullable=False)


def upgrade() -> None:
    for name, kind in (
        ("pending_email", sa.Text()),
        ("previous_email", sa.Text()),
        ("previous_email_until", _TS),
        ("deletion_requested_at", _TS),
        ("deletion_due_at", _TS),
        ("deleted_at", _TS),
        ("totp_secret_enc", sa.Text()),
        ("totp_enabled_at", _TS),
        ("totp_last_step", sa.BigInteger()),
    ):
        op.add_column("app_user", sa.Column(name, kind, nullable=True))
    op.add_column("app_user", _jsonb("recovery_codes"))

    for name, kind in (
        ("deletion_requested_at", _TS),
        ("deletion_due_at", _TS),
        ("deletion_requested_by", sa.Uuid()),
        ("deleted_at", _TS),
    ):
        op.add_column("organization", sa.Column(name, kind, nullable=True))
    op.create_foreign_key(
        op.f("fk_organization_deletion_requested_by_app_user"),
        "organization", "app_user", ["deletion_requested_by"], ["id"], ondelete="SET NULL",
    )

    op.add_column("user_session", sa.Column("reauth_at", _TS, nullable=True))
    op.add_column("guest_match", sa.Column("face_id", sa.BigInteger(), nullable=True))

    op.create_table(
        "privacy_request",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("event_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("email", sa.Text(), nullable=True),
        sa.Column("message", sa.Text(), nullable=True),
        _jsonb("faces"),
        sa.Column("state", sa.Text(), server_default="unconfirmed", nullable=False),
        sa.Column("created_at", _TS, server_default=sa.func.now(), nullable=False),
        sa.Column("confirmed_at", _TS, nullable=True),
        sa.Column("resolved_at", _TS, nullable=True),
        sa.Column("resolved_by", sa.Uuid(), nullable=True),
        sa.Column("resolution", sa.Text(), nullable=True),
        sa.CheckConstraint(
            "kind IN ('remove_face', 'delete_data', 'copy', 'other')",
            name=op.f("ck_privacy_request_kind_valid"),
        ),
        sa.CheckConstraint(
            "state IN ('unconfirmed', 'open', 'done', 'declined')",
            name=op.f("ck_privacy_request_state_valid"),
        ),
        sa.CheckConstraint(
            "message IS NULL OR length(message) <= 1000",
            name=op.f("ck_privacy_request_message_length"),
        ),
        sa.ForeignKeyConstraint(
            ["event_id", "org_id"], ["event.id", "event.org_id"], ondelete="CASCADE",
            name=op.f("fk_privacy_request_event_id_event"),
        ),
        sa.ForeignKeyConstraint(
            ["resolved_by"], ["app_user.id"], ondelete="SET NULL",
            name=op.f("fk_privacy_request_resolved_by_app_user"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_privacy_request")),
    )
    op.create_index("ix_privacy_request_org_id_state", "privacy_request", ["org_id", "state"])


def downgrade() -> None:
    op.drop_table("privacy_request")
    op.drop_column("guest_match", "face_id")
    op.drop_column("user_session", "reauth_at")
    op.drop_constraint(
        op.f("fk_organization_deletion_requested_by_app_user"), "organization", type_="foreignkey"
    )
    for name in ("deleted_at", "deletion_requested_by", "deletion_due_at", "deletion_requested_at"):
        op.drop_column("organization", name)
    for name in (
        "recovery_codes", "totp_last_step", "totp_enabled_at", "totp_secret_enc", "deleted_at",
        "deletion_due_at", "deletion_requested_at", "previous_email_until", "previous_email",
        "pending_email",
    ):
        op.drop_column("app_user", name)
