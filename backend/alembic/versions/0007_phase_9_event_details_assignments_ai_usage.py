"""phase 9 event details, per-event assignments, AI usage ledger

Additive only. Existing events, photos, albums and links are untouched:
* event gets optional descriptive columns (type, end date, location, description, client details,
  internal notes) and an optional cover photo. No lifecycle column is added: "published" is derived
  from having a live guest link, so no existing private event can become public.
* event_assignment: which workspace members are assigned to which event (collaborators and
  organisers reach only events they are assigned to).
* ai_usage: request ledger for the optional AI text tools (counts and token totals, no text).

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-15
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = '0007'
down_revision: Union[str, Sequence[str], None] = '0006'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    for name in ('event_type', 'location', 'description', 'client_name', 'client_email',
                 'client_phone', 'internal_notes'):
        op.add_column('event', sa.Column(name, sa.Text(), nullable=True))
    op.add_column('event', sa.Column('end_date', sa.Date(), nullable=True))
    op.add_column('event', sa.Column('cover_asset_id', sa.Uuid(), nullable=True))
    op.create_foreign_key('fk_event_cover_asset', 'event', 'media_asset', ['cover_asset_id'], ['id'],
                          ondelete='SET NULL')

    op.create_table('event_assignment',
        sa.Column('id', sa.Uuid(), server_default=sa.text('gen_random_uuid()'), nullable=False),
        sa.Column('org_id', sa.Uuid(), nullable=False),
        sa.Column('event_id', sa.Uuid(), nullable=False),
        sa.Column('user_id', sa.Uuid(), nullable=False),
        sa.Column('assigned_by', sa.Uuid(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['event_id', 'org_id'], ['event.id', 'event.org_id'], name=op.f('fk_event_assignment_event_id_event'), ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['user_id'], ['app_user.id'], name=op.f('fk_event_assignment_user_id_app_user'), ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['assigned_by'], ['app_user.id'], name=op.f('fk_event_assignment_assigned_by_app_user'), ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_event_assignment')),
        sa.UniqueConstraint('event_id', 'user_id', name='uq_event_assignment_event_user'),
    )
    op.create_index('ix_event_assignment_user_id', 'event_assignment', ['user_id'])

    op.create_table('ai_usage',
        sa.Column('id', sa.BigInteger(), sa.Identity(), nullable=False),
        sa.Column('org_id', sa.Uuid(), nullable=False),
        sa.Column('user_id', sa.Uuid(), nullable=True),
        sa.Column('tool', sa.Text(), nullable=False),
        sa.Column('model', sa.Text(), nullable=False),
        sa.Column('status', sa.Text(), nullable=False),
        sa.Column('prompt_tokens', sa.Integer(), server_default=sa.text('0'), nullable=False),
        sa.Column('completion_tokens', sa.Integer(), server_default=sa.text('0'), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['org_id'], ['organization.id'], name=op.f('fk_ai_usage_org_id_organization'), ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['user_id'], ['app_user.id'], name=op.f('fk_ai_usage_user_id_app_user'), ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_ai_usage')),
    )
    op.create_index('ix_ai_usage_created_at', 'ai_usage', ['created_at'])
    op.create_index('ix_ai_usage_org_id_created_at', 'ai_usage', ['org_id', 'created_at'])


def downgrade() -> None:
    op.drop_table('ai_usage')
    op.drop_table('event_assignment')
    op.drop_constraint('fk_event_cover_asset', 'event', type_='foreignkey')
    for name in ('cover_asset_id', 'end_date', 'internal_notes', 'client_phone', 'client_email',
                 'client_name', 'description', 'location', 'event_type'):
        op.drop_column('event', name)
