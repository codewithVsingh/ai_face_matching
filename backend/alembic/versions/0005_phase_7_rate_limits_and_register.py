"""phase 7 rate limits and deletion-register progress

Additive only: two new tables, nothing renamed, dropped or rewritten. Existing data is untouched.
A downgrade drops just these two tables (rate-limit counters are disposable; dropping
register_applied only makes the application re-run the idempotent reconciliation, and keeps guests
out until it has).

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-15
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = '0005'
down_revision: Union[str, Sequence[str], None] = '0004'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table('rate_limit_counter',
    sa.Column('bucket', sa.Text(), nullable=False),
    sa.Column('window_idx', sa.BigInteger(), nullable=False),
    sa.Column('hits', sa.Integer(), server_default=sa.text('0'), nullable=False),
    sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint('bucket', 'window_idx', name=op.f('pk_rate_limit_counter'))
    )
    op.create_index(op.f('ix_rate_limit_counter_expires_at'), 'rate_limit_counter', ['expires_at'], unique=False)
    op.create_table('register_applied',
    sa.Column('record_id', sa.Text(), nullable=False),
    sa.Column('applied_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.PrimaryKeyConstraint('record_id', name=op.f('pk_register_applied'))
    )


def downgrade() -> None:
    op.drop_table('register_applied')
    op.drop_index(op.f('ix_rate_limit_counter_expires_at'), table_name='rate_limit_counter')
    op.drop_table('rate_limit_counter')
