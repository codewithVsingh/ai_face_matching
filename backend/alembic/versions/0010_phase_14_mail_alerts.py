"""phase 14: e-mail outbox, guest photo-removal requests, event-local guest alerts

Additive only. Nothing existing is changed:
* outbound_message: e-mails waiting to be sent by the worker (the body is wiped once sent)
* photo_removal_request: a guest asking the photographer to remove one photo (anonymous)
* guest_subscription: a guest's optional "tell me when more photos are added" for ONE event

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-15
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = '0010'
down_revision: Union[str, Sequence[str], None] = '0009'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table('outbound_message',
    sa.Column('id', sa.Uuid(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('org_id', sa.Uuid(), nullable=True),
    sa.Column('event_id', sa.Uuid(), nullable=True),
    sa.Column('kind', sa.Text(), nullable=False),
    sa.Column('to_email', sa.Text(), nullable=False),
    sa.Column('subject', sa.Text(), nullable=False),
    sa.Column('body', sa.Text(), nullable=True),
    sa.Column('unsubscribe_url', sa.Text(), nullable=True),
    sa.Column('state', sa.Text(), server_default='queued', nullable=False),
    sa.Column('attempts', sa.Integer(), server_default=sa.text('0'), nullable=False),
    sa.Column('next_attempt_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('leased_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('failure_code', sa.Text(), nullable=True),
    sa.Column('dedupe_key', sa.Text(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('sent_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('finished_at', sa.DateTime(timezone=True), nullable=True),
    sa.CheckConstraint("state IN ('queued', 'sending', 'sent', 'failed')", name=op.f('ck_outbound_message_state_valid')),
    sa.ForeignKeyConstraint(['event_id'], ['event.id'], name=op.f('fk_outbound_message_event_id_event'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['org_id'], ['organization.id'], name=op.f('fk_outbound_message_org_id_organization'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_outbound_message'))
    )
    op.create_index('ix_outbound_message_org_id_kind_created_at', 'outbound_message', ['org_id', 'kind', 'created_at'], unique=False)
    op.create_index('ix_outbound_message_state_next_attempt_at', 'outbound_message', ['state', 'next_attempt_at'], unique=False)
    op.create_index('uq_outbound_message_dedupe_key_pending', 'outbound_message', ['dedupe_key'], unique=True, postgresql_where=sa.text("dedupe_key IS NOT NULL AND state IN ('queued', 'sending')"))
    op.create_table('guest_subscription',
    sa.Column('id', sa.Uuid(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('org_id', sa.Uuid(), nullable=False),
    sa.Column('event_id', sa.Uuid(), nullable=False),
    sa.Column('grant_id', sa.Uuid(), nullable=False),
    sa.Column('email', sa.Text(), nullable=False),
    sa.Column('state', sa.Text(), server_default='pending', nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('confirmed_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('notified_count', sa.Integer(), server_default=sa.text('0'), nullable=False),
    sa.Column('seen_count', sa.Integer(), server_default=sa.text('0'), nullable=False),
    sa.Column('seen_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('last_notified_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('alerts_sent', sa.Integer(), server_default=sa.text('0'), nullable=False),
    sa.CheckConstraint("state IN ('pending', 'active')", name=op.f('ck_guest_subscription_state_valid')),
    sa.ForeignKeyConstraint(['event_id', 'org_id'], ['event.id', 'event.org_id'], name=op.f('fk_guest_subscription_event_id_event'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['grant_id'], ['access_grant.id'], name=op.f('fk_guest_subscription_grant_id_access_grant'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_guest_subscription'))
    )
    op.create_index('ix_guest_subscription_grant_id', 'guest_subscription', ['grant_id'], unique=False)
    op.create_index('ix_guest_subscription_state_created_at', 'guest_subscription', ['state', 'created_at'], unique=False)
    op.create_index('uq_guest_subscription_event_id_email', 'guest_subscription', ['event_id', sa.literal_column('lower(email)')], unique=True)
    op.create_table('photo_removal_request',
    sa.Column('id', sa.Uuid(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('org_id', sa.Uuid(), nullable=False),
    sa.Column('event_id', sa.Uuid(), nullable=False),
    sa.Column('asset_id', sa.Uuid(), nullable=False),
    sa.Column('guest_session_id', sa.Uuid(), nullable=True),
    sa.Column('reason', sa.Text(), nullable=True),
    sa.Column('state', sa.Text(), server_default='open', nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('resolved_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('resolved_by', sa.Uuid(), nullable=True),
    sa.CheckConstraint("state IN ('open', 'hidden', 'trashed', 'dismissed')", name=op.f('ck_photo_removal_request_state_valid')),
    sa.CheckConstraint('reason IS NULL OR length(reason) <= 300', name=op.f('ck_photo_removal_request_reason_length')),
    sa.ForeignKeyConstraint(['asset_id', 'event_id'], ['media_asset.id', 'media_asset.event_id'], name=op.f('fk_photo_removal_request_asset_id_media_asset'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['event_id', 'org_id'], ['event.id', 'event.org_id'], name=op.f('fk_photo_removal_request_event_id_event'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['guest_session_id'], ['guest_session.id'], name=op.f('fk_photo_removal_request_guest_session_id_guest_session'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['resolved_by'], ['app_user.id'], name=op.f('fk_photo_removal_request_resolved_by_app_user'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_photo_removal_request'))
    )
    op.create_index('ix_photo_removal_request_event_id_state', 'photo_removal_request', ['event_id', 'state'], unique=False)
    op.create_index('uq_photo_removal_request_open_per_session', 'photo_removal_request', ['asset_id', 'guest_session_id'], unique=True, postgresql_where=sa.text("state = 'open'"))


def downgrade() -> None:
    op.drop_index('uq_photo_removal_request_open_per_session', table_name='photo_removal_request', postgresql_where=sa.text("state = 'open'"))
    op.drop_index('ix_photo_removal_request_event_id_state', table_name='photo_removal_request')
    op.drop_table('photo_removal_request')
    op.drop_index('uq_guest_subscription_event_id_email', table_name='guest_subscription')
    op.drop_index('ix_guest_subscription_state_created_at', table_name='guest_subscription')
    op.drop_index('ix_guest_subscription_grant_id', table_name='guest_subscription')
    op.drop_table('guest_subscription')
    op.drop_index('uq_outbound_message_dedupe_key_pending', table_name='outbound_message', postgresql_where=sa.text("dedupe_key IS NOT NULL AND state IN ('queued', 'sending')"))
    op.drop_index('ix_outbound_message_state_next_attempt_at', table_name='outbound_message')
    op.drop_index('ix_outbound_message_org_id_kind_created_at', table_name='outbound_message')
    op.drop_table('outbound_message')
