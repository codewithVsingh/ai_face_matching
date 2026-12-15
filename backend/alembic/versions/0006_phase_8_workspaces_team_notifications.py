"""phase 8 workspace profile, roles, invitations, notifications

Additive. Existing rows keep working untouched:
* organization gets profile/brand/settings columns; existing workspaces are marked onboarding
  'completed' (the server default) so nobody is pushed through onboarding; new workspaces are
  created 'pending' by the application.
* membership.role_valid is WIDENED (owner, admin, photographer, collaborator, organizer).
* app_user gets account_type + preferences, user_session gets a coarse label.
* new tables workspace_invitation and notification.
A downgrade refuses to run while members hold the new roles (it would have to change their access).

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-15
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = '0006'
down_revision: Union[str, Sequence[str], None] = '0005'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

NEW_ROLES = ('owner', 'admin', 'photographer', 'collaborator', 'organizer')


def _in(col, values):
    return f"{col} IN ({', '.join(repr(v) for v in values)})"


def upgrade() -> None:
    # --- organization: studio profile ---------------------------------------------------------
    for name in ('business_type', 'description', 'contact_email', 'contact_phone', 'website',
                 'location', 'brand_color', 'logo_content_type', 'logo_sha256'):
        op.add_column('organization', sa.Column(name, sa.Text(), nullable=True))
    op.add_column('organization', sa.Column('social_links', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False))
    op.add_column('organization', sa.Column('settings', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False))
    op.add_column('organization', sa.Column('interests', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'[]'::jsonb"), nullable=False))
    op.add_column('organization', sa.Column('preferred_modules', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'[]'::jsonb"), nullable=False))
    op.add_column('organization', sa.Column('onboarding_status', sa.Text(), server_default='completed', nullable=False))
    op.add_column('organization', sa.Column('logo_data', sa.LargeBinary(), nullable=True))
    op.add_column('organization', sa.Column('logo_updated_at', sa.DateTime(timezone=True), nullable=True))
    op.create_check_constraint(op.f('ck_organization_onboarding_valid'), 'organization',
                               _in('onboarding_status', ('pending', 'completed', 'skipped')))
    # --- membership roles: widen the allowed set -----------------------------------------------
    op.drop_constraint(op.f('ck_membership_role_valid'), 'membership', type_='check')
    op.create_check_constraint(op.f('ck_membership_role_valid'), 'membership', _in('role', NEW_ROLES))
    # --- users and sessions ----------------------------------------------------------------------
    op.add_column('app_user', sa.Column('account_type', sa.Text(), nullable=True))
    op.add_column('app_user', sa.Column('preferences', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False))
    op.add_column('user_session', sa.Column('label', sa.Text(), nullable=True))
    # --- invitations ---------------------------------------------------------------------------
    op.create_table('workspace_invitation',
        sa.Column('id', sa.Uuid(), server_default=sa.text('gen_random_uuid()'), nullable=False),
        sa.Column('org_id', sa.Uuid(), nullable=False),
        sa.Column('email', sa.Text(), nullable=False),
        sa.Column('role', sa.Text(), nullable=False),
        sa.Column('token_hash', sa.Text(), nullable=False),
        sa.Column('invited_by', sa.Uuid(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('accepted_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('accepted_by', sa.Uuid(), nullable=True),
        sa.Column('revoked_at', sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(_in('role', NEW_ROLES), name=op.f('ck_workspace_invitation_role_valid')),
        sa.CheckConstraint('email = lower(email)', name=op.f('ck_workspace_invitation_email_lowercase')),
        sa.ForeignKeyConstraint(['accepted_by'], ['app_user.id'], name=op.f('fk_workspace_invitation_accepted_by_app_user'), ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['invited_by'], ['app_user.id'], name=op.f('fk_workspace_invitation_invited_by_app_user'), ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['org_id'], ['organization.id'], name=op.f('fk_workspace_invitation_org_id_organization'), ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_workspace_invitation')),
        sa.UniqueConstraint('token_hash', name=op.f('uq_workspace_invitation_token_hash')),
    )
    op.create_index(op.f('ix_workspace_invitation_org_id'), 'workspace_invitation', ['org_id'], unique=False)
    op.create_index('uq_workspace_invitation_pending', 'workspace_invitation', ['org_id', 'email'], unique=True,
                    postgresql_where=sa.text('accepted_at IS NULL AND revoked_at IS NULL'))
    # --- notifications ---------------------------------------------------------------------------
    op.create_table('notification',
        sa.Column('id', sa.Uuid(), server_default=sa.text('gen_random_uuid()'), nullable=False),
        sa.Column('org_id', sa.Uuid(), nullable=False),
        sa.Column('user_id', sa.Uuid(), nullable=False),
        sa.Column('kind', sa.Text(), nullable=False),
        sa.Column('title', sa.Text(), nullable=False),
        sa.Column('body', sa.Text(), nullable=True),
        sa.Column('link', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('read_at', sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(['org_id'], ['organization.id'], name=op.f('fk_notification_org_id_organization'), ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['user_id'], ['app_user.id'], name=op.f('fk_notification_user_id_app_user'), ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_notification')),
    )
    op.create_index('ix_notification_user_id_org_id_created_at', 'notification', ['user_id', 'org_id', 'created_at'], unique=False)


def downgrade() -> None:
    conn = op.get_bind()
    n = conn.execute(sa.text("SELECT count(*) FROM membership WHERE role NOT IN ('owner','photographer')")).scalar()
    if n:
        raise RuntimeError(
            f"refusing to downgrade: {n} membership(s) use roles that 0005 does not know "
            "(admin/collaborator/organizer). Change or remove those members first."
        )
    op.drop_index('ix_notification_user_id_org_id_created_at', table_name='notification')
    op.drop_table('notification')
    op.drop_index('uq_workspace_invitation_pending', table_name='workspace_invitation')
    op.drop_index(op.f('ix_workspace_invitation_org_id'), table_name='workspace_invitation')
    op.drop_table('workspace_invitation')
    op.drop_column('user_session', 'label')
    op.drop_column('app_user', 'preferences')
    op.drop_column('app_user', 'account_type')
    op.drop_constraint(op.f('ck_membership_role_valid'), 'membership', type_='check')
    op.create_check_constraint(op.f('ck_membership_role_valid'), 'membership', _in('role', ('owner', 'photographer')))
    op.drop_constraint(op.f('ck_organization_onboarding_valid'), 'organization', type_='check')
    for name in ('logo_updated_at', 'logo_data', 'onboarding_status', 'preferred_modules', 'interests', 'settings', 'social_links',
                 'logo_sha256', 'logo_content_type', 'brand_color', 'location', 'website',
                 'contact_phone', 'contact_email', 'description', 'business_type'):
        op.drop_column('organization', name)
