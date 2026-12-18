"""payments (22.4): automatic payment, gateway refunds, studios' own payment accounts

Additive only. The payment method list gains `online`.

Revision ID: 0027
Revises: 0026
Create Date: 2026-12-18

"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0027"
down_revision: str | Sequence[str] | None = "0026"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TS = sa.DateTime(timezone=True)
_METHODS = "method IN ('cash', 'bank', 'upi', 'card', 'cheque', 'other', 'online')"
_OLD_METHODS = "method IN ('cash', 'bank', 'upi', 'card', 'cheque', 'other')"


def _id() -> sa.Column:
    return sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False)


def _org() -> tuple[sa.Column, sa.ForeignKeyConstraint]:
    return (
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(["org_id"], ["organization.id"], ondelete="CASCADE"),
    )


def _at(name: str) -> sa.Column:
    return sa.Column(name, _TS, server_default=sa.func.now(), nullable=False)


def _who(name: str) -> tuple[sa.Column, sa.ForeignKeyConstraint]:
    return sa.Column(name, sa.Uuid()), sa.ForeignKeyConstraint([name], ["app_user.id"], ondelete="SET NULL")


def upgrade() -> None:
    op.add_column("subscription", sa.Column("dunning_step", sa.Integer(), server_default=sa.text("0"), nullable=False))
    op.add_column("payment", sa.Column("gateway_ref", sa.Text()))
    op.create_unique_constraint("uq_payment_org_id_gateway_ref", "payment", ["org_id", "gateway_ref"])
    op.drop_constraint(op.f("ck_payment_method_valid"), "payment", type_="check")
    op.create_check_constraint(op.f("ck_payment_method_valid"), "payment", _METHODS)

    org, org_fk = _org()
    by, by_fk = _who("created_by")
    op.create_table(
        "gateway_subscription", _id(), org,
        sa.Column("provider", sa.Text(), nullable=False),
        sa.Column("ref", sa.Text(), nullable=False),
        sa.Column("purchase", postgresql.JSONB(), nullable=False),
        sa.Column("lines", postgresql.JSONB(), nullable=False),
        sa.Column("amounts", postgresql.JSONB(), nullable=False),
        sa.Column("state", sa.Text(), server_default="created", nullable=False),
        by, _at("created_at"), _at("updated_at"),
        sa.PrimaryKeyConstraint("id"), org_fk, by_fk,
        sa.CheckConstraint(
            "state IN ('created', 'active', 'retrying', 'halted', 'cancel_pending', 'cancelled', 'completed')",
            name=op.f("ck_gateway_subscription_state_valid"),
        ),
        sa.UniqueConstraint("provider", "ref", name="uq_gateway_subscription_provider_ref"),
    )
    op.create_index("ix_gateway_subscription_org_id", "gateway_subscription", ["org_id"])

    op.create_table(
        "gateway_plan", _id(),
        sa.Column("provider", sa.Text(), nullable=False),
        sa.Column("period", sa.Text(), nullable=False),
        sa.Column("every", sa.Integer(), nullable=False),
        sa.Column("amount_paise", sa.BigInteger(), nullable=False),
        sa.Column("ref", sa.Text(), nullable=False),
        _at("created_at"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("provider", "period", "every", "amount_paise", name="uq_gateway_plan_price"),
    )

    org, org_fk = _org()
    by, by_fk = _who("created_by")
    op.create_table(
        "gateway_refund", _id(), org,
        sa.Column("scope", sa.Text(), nullable=False),
        sa.Column("provider", sa.Text(), nullable=False),
        sa.Column("payment_ref", sa.Text(), nullable=False),
        sa.Column("ref", sa.Text()),
        sa.Column("amount_paise", sa.BigInteger(), nullable=False),
        sa.Column("state", sa.Text(), server_default="pending", nullable=False),
        sa.Column("reason", sa.Text()),
        sa.Column("invoice_id", sa.Uuid()),
        sa.Column("credit_note_id", sa.Uuid()),
        by, _at("created_at"), _at("updated_at"),
        sa.PrimaryKeyConstraint("id"), org_fk, by_fk,
        sa.CheckConstraint("state IN ('pending', 'processed', 'failed')", name=op.f("ck_gateway_refund_state_valid")),
        sa.CheckConstraint("scope IN ('platform', 'studio')", name=op.f("ck_gateway_refund_scope_valid")),
        sa.CheckConstraint("amount_paise > 0", name=op.f("ck_gateway_refund_amount_positive")),
        sa.UniqueConstraint("org_id", "ref", name="uq_gateway_refund_org_id_ref"),
    )
    op.create_index("ix_gateway_refund_payment_ref", "gateway_refund", ["payment_ref"])

    org, org_fk = _org()
    by, by_fk = _who("updated_by")
    op.create_table(
        "studio_gateway", org,
        sa.Column("provider", sa.Text(), nullable=False),
        sa.Column("key_id", sa.Text(), nullable=False),
        sa.Column("key_secret_enc", sa.Text(), nullable=False),
        sa.Column("webhook_secret_enc", sa.Text(), nullable=False),
        sa.Column("hook_id", sa.Text(), nullable=False),
        sa.Column("enabled", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        by, _at("created_at"), _at("updated_at"),
        sa.PrimaryKeyConstraint("org_id"), org_fk, by_fk,
        sa.UniqueConstraint("hook_id", name="uq_studio_gateway_hook_id"),
    )

    org, org_fk = _org()
    op.create_table(
        "studio_order", _id(), org,
        sa.Column("invoice_id", sa.Uuid(), nullable=False),
        sa.Column("provider", sa.Text(), nullable=False),
        sa.Column("order_ref", sa.Text(), nullable=False),
        sa.Column("amount_minor", sa.BigInteger(), nullable=False),
        sa.Column("state", sa.Text(), server_default="created", nullable=False),
        sa.Column("payment_ref", sa.Text()),
        _at("created_at"), _at("updated_at"),
        sa.PrimaryKeyConstraint("id"), org_fk,
        sa.CheckConstraint("state IN ('created', 'paid', 'failed')", name=op.f("ck_studio_order_state_valid")),
        sa.CheckConstraint("amount_minor > 0", name=op.f("ck_studio_order_amount_positive")),
        sa.UniqueConstraint("org_id", "order_ref", name="uq_studio_order_org_id_order_ref"),
    )
    op.create_index("ix_studio_order_invoice_id", "studio_order", ["invoice_id"])


def downgrade() -> None:
    for table in ("studio_order", "studio_gateway", "gateway_refund", "gateway_plan", "gateway_subscription"):
        op.drop_table(table)
    # money already taken online stays recorded, under the old list's "other"
    op.execute("UPDATE payment SET method = 'other' WHERE method = 'online'")
    op.drop_constraint(op.f("ck_payment_method_valid"), "payment", type_="check")
    op.create_check_constraint(op.f("ck_payment_method_valid"), "payment", _OLD_METHODS)
    op.drop_constraint("uq_payment_org_id_gateway_ref", "payment", type_="unique")
    op.drop_column("payment", "gateway_ref")
    op.drop_column("subscription", "dunning_step")
