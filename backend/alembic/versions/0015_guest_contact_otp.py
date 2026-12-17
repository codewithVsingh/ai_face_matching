"""guest contact & OTP verification

Additive only:
* access_grant.require_otp (boolean, default false)
* guest_session.contact_channel / contact_value / otp_verified_at (nullable)

Revision ID: 0015
Revises: 0014
Create Date: 2026-12-16
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = '0015'
down_revision: str | Sequence[str] | None = '0014'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        'access_grant',
        sa.Column('require_otp', sa.Boolean(), server_default=sa.text('false'), nullable=False),
    )
    op.add_column('guest_session', sa.Column('contact_channel', sa.Text(), nullable=True))
    op.add_column('guest_session', sa.Column('contact_value', sa.Text(), nullable=True))
    op.add_column(
        'guest_session',
        sa.Column('otp_verified_at', sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column('guest_session', 'otp_verified_at')
    op.drop_column('guest_session', 'contact_value')
    op.drop_column('guest_session', 'contact_channel')
    op.drop_column('access_grant', 'require_otp')
