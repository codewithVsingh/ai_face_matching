"""phase 16: client proofing and album selection

Additive only: four new tables, nothing existing changes.
* proofing: a selection round for one event (or one album / collection of it) with min / max / deadline
* proof_client: one invited client; owns the selection and survives a replaced link (grant_id is repointed)
* proof_selection: a client's choice / favourite / note per photo, keyed by the photo's id (never its file name)
* proof_submission: the frozen snapshot of each submitted selection

Revision ID: 0012
Revises: 0011
Create Date: 2026-12-16
"""
from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

# revision identifiers, used by Alembic.
revision: str = '0012'
down_revision: str | Sequence[str] | None = '0011'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('proofing',
    sa.Column('id', sa.Uuid(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('org_id', sa.Uuid(), nullable=False),
    sa.Column('event_id', sa.Uuid(), nullable=False),
    sa.Column('title', sa.Text(), nullable=False),
    sa.Column('instructions', sa.Text(), nullable=True),
    sa.Column('album_id', sa.Uuid(), nullable=True),
    sa.Column('collection_id', sa.Uuid(), nullable=True),
    sa.Column('min_select', sa.Integer(), nullable=True),
    sa.Column('max_select', sa.Integer(), nullable=True),
    sa.Column('deadline_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('can_download', sa.Boolean(), server_default=sa.text('false'), nullable=False),
    sa.Column('download_quality', sa.Text(), server_default='web', nullable=False),
    sa.Column('link_expires_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_by', sa.Uuid(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("download_quality IN ('web', 'original')", name=op.f('ck_proofing_download_quality_valid')),
    sa.CheckConstraint('album_id IS NULL OR collection_id IS NULL', name=op.f('ck_proofing_one_scope')),
    sa.CheckConstraint('length(trim(title)) > 0', name=op.f('ck_proofing_title_not_blank')),
    sa.CheckConstraint('max_select IS NULL OR max_select >= 1', name=op.f('ck_proofing_max_positive')),
    sa.CheckConstraint('min_select IS NULL OR max_select IS NULL OR min_select <= max_select', name=op.f('ck_proofing_min_le_max')),
    sa.CheckConstraint('min_select IS NULL OR min_select >= 1', name=op.f('ck_proofing_min_positive')),
    sa.ForeignKeyConstraint(['album_id', 'event_id'], ['album.id', 'album.event_id'], name=op.f('fk_proofing_album_id_album')),
    sa.ForeignKeyConstraint(['collection_id', 'event_id'], ['collection.id', 'collection.event_id'], name=op.f('fk_proofing_collection_id_collection')),
    sa.ForeignKeyConstraint(['created_by'], ['app_user.id'], name=op.f('fk_proofing_created_by_app_user'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['event_id', 'org_id'], ['event.id', 'event.org_id'], name=op.f('fk_proofing_event_id_event'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_proofing')),
    sa.UniqueConstraint('id', 'event_id', name='uq_proofing_id_event_id')
    )
    op.create_index('ix_proofing_event_id', 'proofing', ['event_id'], unique=False)
    op.create_table('proof_client',
    sa.Column('id', sa.Uuid(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('org_id', sa.Uuid(), nullable=False),
    sa.Column('event_id', sa.Uuid(), nullable=False),
    sa.Column('proofing_id', sa.Uuid(), nullable=False),
    sa.Column('name', sa.Text(), nullable=False),
    sa.Column('email', sa.Text(), nullable=True),
    sa.Column('grant_id', sa.Uuid(), nullable=True),
    sa.Column('state', sa.Text(), server_default='open', nullable=False),
    sa.Column('round', sa.Integer(), server_default=sa.text('1'), nullable=False),
    sa.Column('opened_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('last_activity_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('submitted_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('approved_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('reopened_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('reopen_note', sa.Text(), nullable=True),
    sa.Column('client_note', sa.Text(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("state IN ('open', 'submitted', 'approved')", name=op.f('ck_proof_client_state_valid')),
    sa.CheckConstraint('length(trim(name)) > 0', name=op.f('ck_proof_client_name_not_blank')),
    sa.CheckConstraint('round >= 1', name=op.f('ck_proof_client_round_positive')),
    sa.ForeignKeyConstraint(['event_id', 'org_id'], ['event.id', 'event.org_id'], name=op.f('fk_proof_client_event_id_event'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['grant_id'], ['access_grant.id'], name=op.f('fk_proof_client_grant_id_access_grant'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['proofing_id', 'event_id'], ['proofing.id', 'proofing.event_id'], name=op.f('fk_proof_client_proofing_id_proofing'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_proof_client')),
    sa.UniqueConstraint('grant_id', name=op.f('uq_proof_client_grant_id')),
    sa.UniqueConstraint('id', 'event_id', name='uq_proof_client_id_event_id')
    )
    op.create_index('ix_proof_client_proofing_id', 'proof_client', ['proofing_id'], unique=False)
    op.create_table('proof_selection',
    sa.Column('client_id', sa.Uuid(), nullable=False),
    sa.Column('asset_id', sa.Uuid(), nullable=False),
    sa.Column('event_id', sa.Uuid(), nullable=False),
    sa.Column('choice', sa.Text(), nullable=True),
    sa.Column('favorite', sa.Boolean(), server_default=sa.text('false'), nullable=False),
    sa.Column('note', sa.Text(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("choice IS NULL OR choice IN ('selected', 'maybe', 'rejected')", name=op.f('ck_proof_selection_choice_valid')),
    sa.CheckConstraint('choice IS NOT NULL OR favorite OR note IS NOT NULL', name=op.f('ck_proof_selection_carries_something')),
    sa.CheckConstraint('note IS NULL OR length(note) BETWEEN 1 AND 500', name=op.f('ck_proof_selection_note_length')),
    sa.ForeignKeyConstraint(['asset_id', 'event_id'], ['media_asset.id', 'media_asset.event_id'], name=op.f('fk_proof_selection_asset_id_media_asset'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['client_id', 'event_id'], ['proof_client.id', 'proof_client.event_id'], name=op.f('fk_proof_selection_client_id_proof_client'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('client_id', 'asset_id', name=op.f('pk_proof_selection'))
    )
    op.create_index('ix_proof_selection_asset_id', 'proof_selection', ['asset_id'], unique=False)
    op.create_index('ix_proof_selection_client_choice', 'proof_selection', ['client_id', 'choice'], unique=False)
    op.create_table('proof_submission',
    sa.Column('id', sa.Uuid(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('client_id', sa.Uuid(), nullable=False),
    sa.Column('event_id', sa.Uuid(), nullable=False),
    sa.Column('round', sa.Integer(), nullable=False),
    sa.Column('submitted_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('selected_count', sa.Integer(), nullable=False),
    sa.Column('snapshot', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'[]'::jsonb"), nullable=False),
    sa.Column('client_note', sa.Text(), nullable=True),
    sa.Column('resolution', sa.Text(), nullable=True),
    sa.Column('resolved_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('resolved_by', sa.Uuid(), nullable=True),
    sa.CheckConstraint("resolution IS NULL OR resolution IN ('approved', 'reopened')", name=op.f('ck_proof_submission_resolution_valid')),
    sa.ForeignKeyConstraint(['client_id', 'event_id'], ['proof_client.id', 'proof_client.event_id'], name=op.f('fk_proof_submission_client_id_proof_client'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['resolved_by'], ['app_user.id'], name=op.f('fk_proof_submission_resolved_by_app_user'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_proof_submission')),
    sa.UniqueConstraint('client_id', 'round', name='uq_proof_submission_client_id_round')
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table('proof_submission')
    op.drop_index('ix_proof_selection_client_choice', table_name='proof_selection')
    op.drop_index('ix_proof_selection_asset_id', table_name='proof_selection')
    op.drop_table('proof_selection')
    op.drop_index('ix_proof_client_proofing_id', table_name='proof_client')
    op.drop_table('proof_client')
    op.drop_index('ix_proofing_event_id', table_name='proofing')
    op.drop_table('proofing')
