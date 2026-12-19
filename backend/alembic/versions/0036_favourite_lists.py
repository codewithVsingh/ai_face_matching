"""Phase 27.2: a guest's favourites e-mailed to them, optionally shared with the studio

Additive only: `favourite_list` (a snapshot of photo ids). It deliberately has no session, link or lead
column. An address is kept only when the guest asked to share the picks with the studio (CHECK).

Revision ID: 0036
Revises: 0035
Create Date: 2026-12-19

"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0036"
down_revision: str | Sequence[str] | None = "0035"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "favourite_list",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("event_id", sa.Uuid(), nullable=False),
        sa.Column("asset_ids", postgresql.JSONB(), nullable=False),
        sa.Column("share_requested", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("share_confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("email", sa.Text(), nullable=True),
        sa.Column("notice_text", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "share_requested OR (email IS NULL AND notice_text IS NULL)",
            name=op.f("ck_favourite_list_email_only_when_shared"),
        ),
        sa.ForeignKeyConstraint(["event_id"], ["event.id"], name=op.f("fk_favourite_list_event_id_event"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_favourite_list")),
    )
    op.create_index("ix_favourite_list_event", "favourite_list", ["event_id"])


def downgrade() -> None:
    op.drop_index("ix_favourite_list_event", table_name="favourite_list")
    op.drop_table("favourite_list")
