"""offline payment details: add payment_channel, payment_details, collected_by to billing_invoice

Additive: tracks how offline payments were collected (bank transfer, UPI, cash, cheque, card, other)
alongside structured verification metadata (UTR, VPA, bank name, payer name, etc.) and which
platform admin collected the payment.

Revision ID: 0024
Revises: 0023
Create Date: 2026-12-17

"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0024"
down_revision: str | Sequence[str] | None = "0023"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("billing_invoice", sa.Column("payment_channel", sa.Text(), nullable=True))
    op.add_column(
        "billing_invoice",
        sa.Column(
            "payment_details",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
    )
    op.add_column("billing_invoice", sa.Column("collected_by", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        op.f("fk_billing_invoice_collected_by_app_user"),
        "billing_invoice",
        "app_user",
        ["collected_by"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_check_constraint(
        op.f("ck_billing_invoice_payment_channel_valid"),
        "billing_invoice",
        "payment_channel IS NULL OR payment_channel IN ('gateway', 'bank', 'upi', 'cash', 'cheque', 'card', 'other')",
    )
    op.create_index("ix_billing_invoice_state_created_at", "billing_invoice", ["state", "created_at"])
    op.create_index("ix_billing_invoice_payment_channel", "billing_invoice", ["payment_channel"])
    op.execute(
        """
        UPDATE billing_invoice
        SET payment_channel = CASE
            WHEN paid_method = 'gateway' THEN 'gateway'
            WHEN paid_method = 'offline' THEN 'other'
            ELSE NULL
        END
        WHERE payment_channel IS NULL AND paid_method IN ('gateway', 'offline')
        """
    )


def downgrade() -> None:
    op.drop_index("ix_billing_invoice_payment_channel", table_name="billing_invoice")
    op.drop_index("ix_billing_invoice_state_created_at", table_name="billing_invoice")
    op.drop_constraint(op.f("ck_billing_invoice_payment_channel_valid"), "billing_invoice", type_="check")
    op.drop_constraint(op.f("fk_billing_invoice_collected_by_app_user"), "billing_invoice", type_="foreignkey")
    op.drop_column("billing_invoice", "collected_by")
    op.drop_column("billing_invoice", "payment_details")
    op.drop_column("billing_invoice", "payment_channel")
