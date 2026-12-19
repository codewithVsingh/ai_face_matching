"""Phase 26.1: a link for ONE photo (the quick share link)

Additive: one nullable column on `access_grant`. A link may now be scoped to a single photo, never
together with an album or a collection. No existing link changes.

Revision ID: 0033
Revises: 0032
Create Date: 2026-12-19

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0033"
down_revision: str | Sequence[str] | None = "0032"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("access_grant", sa.Column("asset_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        op.f("fk_access_grant_asset_id_media_asset"),
        "access_grant",
        "media_asset",
        ["asset_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.drop_constraint(op.f("ck_access_grant_one_scope"), "access_grant", type_="check")
    op.create_check_constraint(
        op.f("ck_access_grant_one_scope"),
        "access_grant",
        "(CASE WHEN album_id IS NULL THEN 0 ELSE 1 END)"
        " + (CASE WHEN collection_id IS NULL THEN 0 ELSE 1 END)"
        " + (CASE WHEN asset_id IS NULL THEN 0 ELSE 1 END) <= 1",
    )
    op.create_index(
        "ix_access_grant_asset_id", "access_grant", ["asset_id"], postgresql_where=sa.text("asset_id IS NOT NULL")
    )


def downgrade() -> None:
    op.drop_index("ix_access_grant_asset_id", table_name="access_grant")
    op.execute("DELETE FROM access_grant WHERE asset_id IS NOT NULL")  # a one-photo link has no older meaning
    op.drop_constraint(op.f("ck_access_grant_one_scope"), "access_grant", type_="check")
    op.create_check_constraint(
        op.f("ck_access_grant_one_scope"), "access_grant", "album_id IS NULL OR collection_id IS NULL"
    )
    op.drop_constraint(op.f("fk_access_grant_asset_id_media_asset"), "access_grant", type_="foreignkey")
    op.drop_column("access_grant", "asset_id")
