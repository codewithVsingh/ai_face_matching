"""grant revocation and replacement attribution

Additive only:
* access_grant.revoked_by (nullable FK app_user.id)
* access_grant.revoke_reason (nullable text)
* access_grant.replaced_by_id (nullable FK access_grant.id)

Revision ID: 0016
Revises: 0015
Create Date: 2026-12-16
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = '0016'
down_revision: str | Sequence[str] | None = '0015'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        'access_grant',
        sa.Column(
            'revoked_by',
            sa.Uuid(),
            sa.ForeignKey('app_user.id', ondelete='SET NULL'),
            nullable=True,
        ),
    )
    op.add_column('access_grant', sa.Column('revoke_reason', sa.Text(), nullable=True))
    op.add_column(
        'access_grant',
        sa.Column(
            'replaced_by_id',
            sa.Uuid(),
            sa.ForeignKey('access_grant.id', ondelete='SET NULL'),
            nullable=True,
        ),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column('access_grant', 'replaced_by_id')
    op.drop_column('access_grant', 'revoke_reason')
    op.drop_column('access_grant', 'revoked_by')
