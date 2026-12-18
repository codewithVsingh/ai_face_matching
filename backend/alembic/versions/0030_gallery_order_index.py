"""index for the guest gallery's first-photo lookups (Phase 23 load test)

Additive: one partial index. The guest home call asks for "the first visible photo of the gallery" in shot
order; without a matching index the database sorted every photo of the event (54 ms at 10,000 photos and
growing), with it the answer comes from the first index entry (0.05 ms). No data changes.

Revision ID: 0030
Revises: 0029
Create Date: 2026-12-18

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0030"
down_revision: str | Sequence[str] | None = "0029"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_index(
        "ix_media_asset_event_gallery_order",
        "media_asset",
        ["event_id", sa.text("captured_at ASC NULLS LAST"), "created_at", "id"],
        postgresql_where=sa.text("hidden_at IS NULL AND deleted_at IS NULL"),
    )


def downgrade() -> None:
    op.drop_index("ix_media_asset_event_gallery_order", table_name="media_asset")
