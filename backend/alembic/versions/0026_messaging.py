"""messaging (22.3): channels on the outbox, suppression, usage, push, phone numbers

Additive only (two columns become optional).

Revision ID: 0026
Revises: 0025
Create Date: 2026-12-18

"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0026"
down_revision: str | Sequence[str] | None = "0025"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TS = sa.DateTime(timezone=True)
_CHANNELS = "channel IN ('email', 'sms', 'whatsapp', 'push')"
# DRAFT monthly SMS + WhatsApp allowances (open decision D19); founders and custom plans have no limit
_ALLOWANCE = {"pinhole": 0, "lens": 100, "prime": 300, "zoom": 500, "wide": 1000, "panorama": 2000}


def _id() -> sa.Column:
    return sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False)


def _created() -> sa.Column:
    return sa.Column("created_at", _TS, server_default=sa.text("now()"), nullable=False)


def upgrade() -> None:
    op.create_table(
        "message_suppression",
        _id(),
        sa.Column("channel", sa.Text(), nullable=False),
        sa.Column("address_hash", sa.Text(), nullable=False),
        sa.Column("hint", sa.Text(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        _created(),
        sa.CheckConstraint(_CHANNELS, name=op.f("ck_message_suppression_channel_valid")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_message_suppression")),
        sa.UniqueConstraint("channel", "address_hash", name="uq_message_suppression_channel_address_hash"),
    )
    op.create_table(
        "message_usage",
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("month", sa.Date(), nullable=False),
        sa.Column("channel", sa.Text(), nullable=False),
        sa.Column("count", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.ForeignKeyConstraint(
            ["org_id"], ["organization.id"], name=op.f("fk_message_usage_org_id_organization"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("org_id", "month", "channel", name=op.f("pk_message_usage")),
    )
    op.create_table(
        "push_subscription",
        _id(),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("endpoint", sa.Text(), nullable=False),
        sa.Column("p256dh", sa.Text(), nullable=False),
        sa.Column("auth", sa.Text(), nullable=False),
        sa.Column("label", sa.Text(), nullable=True),
        _created(),
        sa.ForeignKeyConstraint(
            ["user_id"], ["app_user.id"], name=op.f("fk_push_subscription_user_id_app_user"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_push_subscription")),
        sa.UniqueConstraint("endpoint", name="uq_push_subscription_endpoint"),
    )
    op.create_index("ix_push_subscription_user_id", "push_subscription", ["user_id"])

    op.add_column("guest_subscription", sa.Column("push_endpoint", sa.Text(), nullable=True))
    op.add_column("guest_subscription", sa.Column("push_p256dh", sa.Text(), nullable=True))
    op.add_column("guest_subscription", sa.Column("push_auth", sa.Text(), nullable=True))
    op.alter_column("guest_subscription", "email", existing_type=sa.Text(), nullable=True)
    op.create_check_constraint(
        op.f("ck_guest_subscription_has_destination"), "guest_subscription",
        "email IS NOT NULL OR push_endpoint IS NOT NULL",
    )
    op.create_index(
        "uq_guest_subscription_event_id_push_endpoint", "guest_subscription", ["event_id", "push_endpoint"],
        unique=True, postgresql_where=sa.text("push_endpoint IS NOT NULL"),
    )

    for column in (
        sa.Column("channel", sa.Text(), server_default="email", nullable=False),
        sa.Column("to_phone", sa.Text(), nullable=True),
        sa.Column("purpose", sa.Text(), nullable=True),
        sa.Column("params", postgresql.JSONB(), nullable=True),
        sa.Column("push_subscription_id", sa.Uuid(), nullable=True),
        sa.Column("guest_subscription_id", sa.Uuid(), nullable=True),
        sa.Column("provider_message_id", sa.Text(), nullable=True),
        sa.Column("delivery", sa.Text(), nullable=True),
        sa.Column("delivery_at", _TS, nullable=True),
    ):
        op.add_column("outbound_message", column)
    op.alter_column("outbound_message", "to_email", existing_type=sa.Text(), nullable=True)
    for column, table in (("push_subscription_id", "push_subscription"), ("guest_subscription_id", "guest_subscription")):
        op.create_foreign_key(
            op.f(f"fk_outbound_message_{column}_{table}"), "outbound_message", table, [column], ["id"],
            ondelete="CASCADE",
        )
    op.create_check_constraint(op.f("ck_outbound_message_channel_valid"), "outbound_message", _CHANNELS)
    op.create_check_constraint(
        op.f("ck_outbound_message_has_destination"), "outbound_message",
        "(channel = 'email' AND to_email IS NOT NULL) OR "
        "(channel IN ('sms', 'whatsapp') AND to_phone IS NOT NULL) OR "
        "(channel = 'push' AND (push_subscription_id IS NOT NULL OR guest_subscription_id IS NOT NULL))",
    )
    op.create_index("ix_outbound_message_provider_message_id", "outbound_message", ["provider_message_id"])

    op.add_column("app_user", sa.Column("phone", sa.Text(), nullable=True))
    op.add_column("app_user", sa.Column("phone_verified_at", _TS, nullable=True))
    op.add_column("plan", sa.Column("message_allowance", sa.Integer(), nullable=True))
    for key, allowance in _ALLOWANCE.items():
        op.execute(
            sa.text("UPDATE plan SET message_allowance = :n WHERE key = :k").bindparams(n=allowance, k=key)
        )
    op.add_column("proof_client", sa.Column("phone", sa.Text(), nullable=True))
    op.add_column("proof_client", sa.Column("reminded_at", _TS, nullable=True))
    op.add_column("proofing", sa.Column("auto_remind", sa.Boolean(), server_default=sa.text("false"), nullable=False))
    op.add_column("proofing", sa.Column("deadline_notice_at", _TS, nullable=True))


def downgrade() -> None:
    op.drop_column("proofing", "deadline_notice_at")
    op.drop_column("proofing", "auto_remind")
    op.drop_column("proof_client", "reminded_at")
    op.drop_column("proof_client", "phone")
    op.drop_column("plan", "message_allowance")
    op.drop_column("app_user", "phone_verified_at")
    op.drop_column("app_user", "phone")
    op.execute("DELETE FROM outbound_message WHERE channel <> 'email'")
    op.drop_index("ix_outbound_message_provider_message_id", table_name="outbound_message")
    op.drop_constraint(op.f("ck_outbound_message_has_destination"), "outbound_message", type_="check")
    op.drop_constraint(op.f("ck_outbound_message_channel_valid"), "outbound_message", type_="check")
    op.alter_column("outbound_message", "to_email", existing_type=sa.Text(), nullable=False)
    for name in ("delivery_at", "delivery", "provider_message_id", "guest_subscription_id",
                 "push_subscription_id", "params", "purpose", "to_phone", "channel"):
        op.drop_column("outbound_message", name)
    op.drop_index("uq_guest_subscription_event_id_push_endpoint", table_name="guest_subscription")
    op.drop_constraint(op.f("ck_guest_subscription_has_destination"), "guest_subscription", type_="check")
    op.execute("DELETE FROM guest_subscription WHERE email IS NULL")
    op.alter_column("guest_subscription", "email", existing_type=sa.Text(), nullable=False)
    op.drop_column("guest_subscription", "push_auth")
    op.drop_column("guest_subscription", "push_p256dh")
    op.drop_column("guest_subscription", "push_endpoint")
    op.drop_index("ix_push_subscription_user_id", table_name="push_subscription")
    op.drop_table("push_subscription")
    op.drop_table("message_usage")
    op.drop_table("message_suppression")
