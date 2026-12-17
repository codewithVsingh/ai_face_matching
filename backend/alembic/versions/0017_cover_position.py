"""album cover focal point coordinates

Additive only:
* album.cover_x (SmallInteger, default 50, check 0..100)
* album.cover_y (SmallInteger, default 50, check 0..100)

Revision ID: 0017
Revises: 0016
Create Date: 2026-12-16
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = '0017'
down_revision: str | Sequence[str] | None = '0016'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        'album',
        sa.Column('cover_x', sa.SmallInteger(), server_default=sa.text('50'), nullable=False),
    )
    op.add_column(
        'album',
        sa.Column('cover_y', sa.SmallInteger(), server_default=sa.text('50'), nullable=False),
    )
    op.create_check_constraint(
        op.f('ck_album_cover_x_range'), 'album', 'cover_x BETWEEN 0 AND 100'
    )
    op.create_check_constraint(
        op.f('ck_album_cover_y_range'), 'album', 'cover_y BETWEEN 0 AND 100'
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint(op.f('ck_album_cover_y_range'), 'album', type_='check')
    op.drop_constraint(op.f('ck_album_cover_x_range'), 'album', type_='check')
    op.drop_column('album', 'cover_y')
    op.drop_column('album', 'cover_x')
