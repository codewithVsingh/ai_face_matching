"""member granular permissions

Additive only:
* membership.permissions (JSONB array of permission keys, default '[]')
* workspace_invitation.permissions (JSONB array of permission keys, default '[]')

Revision ID: 0018
Revises: 0017
Create Date: 2026-12-16
"""
from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = '0018'
down_revision: str | Sequence[str] | None = '0017'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        'membership',
        sa.Column(
            'permissions',
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
    )
    op.add_column(
        'workspace_invitation',
        sa.Column(
            'permissions',
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column('workspace_invitation', 'permissions')
    op.drop_column('membership', 'permissions')
