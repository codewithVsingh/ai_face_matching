"""Phase 27.1: guests may add photos through links that allow it

Additive only:
* `access_grant.can_upload`: a per-link switch, off for every existing link.
* `media_asset.source_grant_id`: the link a guest photo came through (never a person). Cleared if the
  link is deleted; used to count and, if wanted, find the photos one link brought in.

Revision ID: 0035
Revises: 0034
Create Date: 2026-12-19

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0035"
down_revision: str | Sequence[str] | None = "0034"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("access_grant", sa.Column("can_upload", sa.Boolean(), server_default=sa.text("false"), nullable=False))
    op.add_column("media_asset", sa.Column("source_grant_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        op.f("fk_media_asset_source_grant_id_access_grant"),
        "media_asset",
        "access_grant",
        ["source_grant_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index(
        "ix_media_asset_source_grant_id", "media_asset", ["source_grant_id"], postgresql_where=sa.text("source_grant_id IS NOT NULL")
    )


def downgrade() -> None:
    op.drop_index("ix_media_asset_source_grant_id", table_name="media_asset")
    op.drop_constraint(op.f("fk_media_asset_source_grant_id_access_grant"), "media_asset", type_="foreignkey")
    op.drop_column("media_asset", "source_grant_id")
    op.drop_column("access_grant", "can_upload")
