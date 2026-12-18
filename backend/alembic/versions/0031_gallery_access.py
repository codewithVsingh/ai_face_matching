"""Phase 25: gallery access controls (view PIN, download PIN, gallery expiry, view-only)

Additive: four nullable or defaulted columns on `event` and one nullable column on `guest_session`.
Nothing existing changes: no PIN, no expiry and downloads as the link says is exactly what every
gallery had before.

Revision ID: 0031
Revises: 0030
Create Date: 2026-12-19

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0031"
down_revision: str | Sequence[str] | None = "0030"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("event", sa.Column("view_pin_enc", sa.Text(), nullable=True))
    op.add_column("event", sa.Column("download_pin_enc", sa.Text(), nullable=True))
    op.add_column("event", sa.Column("gallery_expires_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column(
        "event", sa.Column("view_only", sa.Boolean(), server_default=sa.text("false"), nullable=False)
    )
    op.add_column(
        "guest_session", sa.Column("downloads_unlocked_at", sa.DateTime(timezone=True), nullable=True)
    )


def downgrade() -> None:
    op.drop_column("guest_session", "downloads_unlocked_at")
    op.drop_column("event", "view_only")
    op.drop_column("event", "gallery_expires_at")
    op.drop_column("event", "download_pin_enc")
    op.drop_column("event", "view_pin_enc")
