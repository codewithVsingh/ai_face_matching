"""phase 20: desktop uploader device pairing

Additive only: two new tables, nothing existing changes.
* desktop_pairing: a one-time code (hashed) a photographer reads in the portal to link a computer
* desktop_device: a linked computer (bearer token hashed), bound to one workspace member

Both reference the membership row, so removing someone from a workspace removes their computers.

Revision ID: 0020
Revises: 0019
Create Date: 2026-12-17
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = '0020'
down_revision: str | Sequence[str] | None = '0019'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('desktop_device',
    sa.Column('id', sa.Uuid(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('org_id', sa.Uuid(), nullable=False),
    sa.Column('user_id', sa.Uuid(), nullable=False),
    sa.Column('label', sa.Text(), nullable=False),
    sa.Column('token_hash', sa.Text(), nullable=False),
    sa.Column('client_version', sa.Text(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('last_seen_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('revoked_at', sa.DateTime(timezone=True), nullable=True),
    sa.CheckConstraint('length(trim(label)) BETWEEN 1 AND 60', name=op.f('ck_desktop_device_label_length')),
    sa.ForeignKeyConstraint(['org_id', 'user_id'], ['membership.org_id', 'membership.user_id'], name=op.f('fk_desktop_device_org_id_membership'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_desktop_device')),
    sa.UniqueConstraint('token_hash', name='uq_desktop_device_token_hash')
    )
    op.create_index('ix_desktop_device_org_id_user_id', 'desktop_device', ['org_id', 'user_id'], unique=False)
    op.create_table('desktop_pairing',
    sa.Column('id', sa.Uuid(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('org_id', sa.Uuid(), nullable=False),
    sa.Column('user_id', sa.Uuid(), nullable=False),
    sa.Column('code_hash', sa.Text(), nullable=False),
    sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('used_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['org_id', 'user_id'], ['membership.org_id', 'membership.user_id'], name=op.f('fk_desktop_pairing_org_id_membership'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_desktop_pairing')),
    sa.UniqueConstraint('code_hash', name='uq_desktop_pairing_code_hash')
    )
    op.create_index('ix_desktop_pairing_expires_at', 'desktop_pairing', ['expires_at'], unique=False)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index('ix_desktop_pairing_expires_at', table_name='desktop_pairing')
    op.drop_table('desktop_pairing')
    op.drop_index('ix_desktop_device_org_id_user_id', table_name='desktop_device')
    op.drop_table('desktop_device')
