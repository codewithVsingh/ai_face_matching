"""phase 11 guest portal: curated highlights, guest-preview grants, "selected" download scope

Additive only. Existing events, photos, links, sessions and downloads are untouched:
* event_highlight: the photographer's ordered Highlights list (nothing is added automatically)
* access_grant.preview / preview_of_kind: short-lived grants made by "preview as a guest"
  (default false, so every existing link stays a normal link)
* the export_job scope check also allows 'selected' (a guest downloading the photos they ticked)

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-15
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = '0009'
down_revision: Union[str, Sequence[str], None] = '0008'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'event_highlight',
        sa.Column('id', sa.Uuid(), server_default=sa.text('gen_random_uuid()'), nullable=False),
        sa.Column('org_id', sa.Uuid(), nullable=False),
        sa.Column('event_id', sa.Uuid(), nullable=False),
        sa.Column('asset_id', sa.Uuid(), nullable=False),
        sa.Column('position', sa.Integer(), nullable=False),
        sa.Column('created_by', sa.Uuid(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['asset_id', 'event_id'], ['media_asset.id', 'media_asset.event_id'], name=op.f('fk_event_highlight_asset_id_media_asset'), ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['created_by'], ['app_user.id'], name=op.f('fk_event_highlight_created_by_app_user'), ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['event_id', 'org_id'], ['event.id', 'event.org_id'], name=op.f('fk_event_highlight_event_id_event'), ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_event_highlight')),
        sa.UniqueConstraint('event_id', 'asset_id', name=op.f('uq_event_highlight_event_id')),
    )
    op.create_index('ix_event_highlight_event_position', 'event_highlight', ['event_id', 'position'])
    op.add_column('access_grant', sa.Column('preview', sa.Boolean(), server_default=sa.text('false'), nullable=False))
    op.add_column('access_grant', sa.Column('preview_of_kind', sa.Text(), nullable=True))
    op.drop_constraint(op.f('ck_export_job_scope_valid'), 'export_job', type_='check')
    op.create_check_constraint(
        op.f('ck_export_job_scope_valid'), 'export_job',
        "scope IN ('all', 'matches', 'favorites', 'event', 'selected')",
    )


def downgrade() -> None:
    op.execute("DELETE FROM export_job WHERE scope = 'selected'")
    op.drop_constraint(op.f('ck_export_job_scope_valid'), 'export_job', type_='check')
    op.create_check_constraint(
        op.f('ck_export_job_scope_valid'), 'export_job',
        "scope IN ('all', 'matches', 'favorites', 'event')",
    )
    op.drop_column('access_grant', 'preview_of_kind')
    op.drop_column('access_grant', 'preview')
    op.drop_index('ix_event_highlight_event_position', table_name='event_highlight')
    op.drop_table('event_highlight')
