"""phase 15: gallery design (draft/published), collections, standalone galleries

Additive only. Nothing existing changes meaning:
* event.kind: "event" for every existing row, "gallery" for a standalone gallery
* gallery_design: the draft and published look of an event's guest gallery (no row = today's look)
* collection / collection_item: named photo sets that can span albums (manual or by tag, optionally private)
* access_grant.collection_id: a link scoped to one collection (never together with an album);
  access_grant.preview_draft: a photographer's preview that shows the unpublished design

Revision ID: 0011
Revises: 0010
Create Date: 2026-12-16
"""
from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

# revision identifiers, used by Alembic.
revision: str = '0011'
down_revision: str | Sequence[str] | None = '0010'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('gallery_design',
    sa.Column('event_id', sa.Uuid(), nullable=False),
    sa.Column('org_id', sa.Uuid(), nullable=False),
    sa.Column('draft', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    sa.Column('published', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    sa.Column('previous', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    sa.Column('version', sa.Integer(), server_default=sa.text('0'), nullable=False),
    sa.Column('draft_updated_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('draft_updated_by', sa.Uuid(), nullable=True),
    sa.Column('published_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('published_by', sa.Uuid(), nullable=True),
    sa.ForeignKeyConstraint(['draft_updated_by'], ['app_user.id'], name=op.f('fk_gallery_design_draft_updated_by_app_user'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['event_id', 'org_id'], ['event.id', 'event.org_id'], name=op.f('fk_gallery_design_event_id_event'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['published_by'], ['app_user.id'], name=op.f('fk_gallery_design_published_by_app_user'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('event_id', name=op.f('pk_gallery_design'))
    )
    op.create_table('collection',
    sa.Column('id', sa.Uuid(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('org_id', sa.Uuid(), nullable=False),
    sa.Column('event_id', sa.Uuid(), nullable=False),
    sa.Column('title', sa.Text(), nullable=False),
    sa.Column('description', sa.Text(), nullable=True),
    sa.Column('kind', sa.Text(), server_default='manual', nullable=False),
    sa.Column('tag', sa.Text(), nullable=True),
    sa.Column('private', sa.Boolean(), server_default=sa.text('false'), nullable=False),
    sa.Column('position', sa.Integer(), server_default=sa.text('0'), nullable=False),
    sa.Column('cover_asset_id', sa.Uuid(), nullable=True),
    sa.Column('created_by', sa.Uuid(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("(kind = 'tag') = (tag IS NOT NULL)", name=op.f('ck_collection_tag_matches_kind')),
    sa.CheckConstraint("kind IN ('manual', 'tag')", name=op.f('ck_collection_kind_valid')),
    sa.CheckConstraint('length(trim(title)) > 0', name=op.f('ck_collection_title_not_blank')),
    sa.CheckConstraint('tag IS NULL OR length(tag) BETWEEN 1 AND 30', name=op.f('ck_collection_tag_length')),
    sa.ForeignKeyConstraint(['cover_asset_id'], ['media_asset.id'], name=op.f('fk_collection_cover_asset_id_media_asset'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['created_by'], ['app_user.id'], name=op.f('fk_collection_created_by_app_user'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['event_id', 'org_id'], ['event.id', 'event.org_id'], name=op.f('fk_collection_event_id_event'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_collection')),
    sa.UniqueConstraint('id', 'event_id', name='uq_collection_id_event_id')
    )
    op.create_index('ix_collection_event_id_position', 'collection', ['event_id', 'position'], unique=False)
    op.create_table('collection_item',
    sa.Column('collection_id', sa.Uuid(), nullable=False),
    sa.Column('asset_id', sa.Uuid(), nullable=False),
    sa.Column('event_id', sa.Uuid(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['asset_id', 'event_id'], ['media_asset.id', 'media_asset.event_id'], name=op.f('fk_collection_item_asset_id_media_asset'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['collection_id', 'event_id'], ['collection.id', 'collection.event_id'], name=op.f('fk_collection_item_collection_id_collection'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('collection_id', 'asset_id', name=op.f('pk_collection_item'))
    )
    op.create_index('ix_collection_item_asset_id', 'collection_item', ['asset_id'], unique=False)
    op.add_column('access_grant', sa.Column('collection_id', sa.Uuid(), nullable=True))
    op.add_column('access_grant', sa.Column('preview_draft', sa.Boolean(), server_default=sa.text('false'), nullable=False))
    op.create_foreign_key(op.f('fk_access_grant_collection_id_collection'), 'access_grant', 'collection', ['collection_id', 'event_id'], ['id', 'event_id'], ondelete='CASCADE')
    op.add_column('event', sa.Column('kind', sa.Text(), server_default='event', nullable=False))
    # check constraints on existing tables are not detected by autogenerate
    op.create_check_constraint(op.f('ck_event_kind_valid'), 'event', "kind IN ('event', 'gallery')")
    op.create_check_constraint(op.f('ck_access_grant_one_scope'), 'access_grant', 'album_id IS NULL OR collection_id IS NULL')


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint(op.f('ck_access_grant_one_scope'), 'access_grant', type_='check')
    op.drop_constraint(op.f('ck_event_kind_valid'), 'event', type_='check')
    op.drop_column('event', 'kind')
    op.drop_constraint(op.f('fk_access_grant_collection_id_collection'), 'access_grant', type_='foreignkey')
    op.drop_column('access_grant', 'preview_draft')
    op.drop_column('access_grant', 'collection_id')
    op.drop_index('ix_collection_item_asset_id', table_name='collection_item')
    op.drop_table('collection_item')
    op.drop_index('ix_collection_event_id_position', table_name='collection')
    op.drop_table('collection')
    op.drop_table('gallery_design')
