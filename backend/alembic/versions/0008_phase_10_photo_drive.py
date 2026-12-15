"""phase 10 photo drive: favourites, tags, collection covers, worker heartbeat

Additive only. Existing photos, albums, folders and links are untouched:
* media_asset.favorite (default false) and media_asset.tags (default empty) with a GIN index
* album.cover_asset_id and folder.cover_asset_id (optional, ON DELETE SET NULL)
* worker_heartbeat: one row per background worker, so the portal can tell when none is running

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-15
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = '0008'
down_revision: Union[str, Sequence[str], None] = '0007'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('media_asset', sa.Column('favorite', sa.Boolean(), server_default=sa.text('false'), nullable=False))
    op.add_column('media_asset', sa.Column('tags', postgresql.ARRAY(sa.Text()), server_default=sa.text("'{}'"), nullable=False))
    op.create_index('ix_media_asset_tags', 'media_asset', ['tags'], postgresql_using='gin')
    for table, name in (('album', 'fk_album_cover_asset'), ('folder', 'fk_folder_cover_asset')):
        op.add_column(table, sa.Column('cover_asset_id', sa.Uuid(), nullable=True))
        op.create_foreign_key(name, table, 'media_asset', ['cover_asset_id'], ['id'], ondelete='SET NULL')
    op.create_table('worker_heartbeat',
        sa.Column('worker_id', sa.Text(), nullable=False),
        sa.Column('started_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('seen_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.PrimaryKeyConstraint('worker_id', name=op.f('pk_worker_heartbeat')),
    )


def downgrade() -> None:
    op.drop_table('worker_heartbeat')
    for table, name in (('folder', 'fk_folder_cover_asset'), ('album', 'fk_album_cover_asset')):
        op.drop_constraint(name, table, type_='foreignkey')
        op.drop_column(table, 'cover_asset_id')
    op.drop_index('ix_media_asset_tags', table_name='media_asset')
    op.drop_column('media_asset', 'tags')
    op.drop_column('media_asset', 'favorite')
