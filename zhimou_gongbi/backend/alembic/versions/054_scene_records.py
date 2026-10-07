"""Immutable synced field records and explicit attachment references."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
revision = '054_scene_records'
down_revision = '053_mobile_settings'
branch_labels = None
depends_on = None

def upgrade():
    if op.get_bind().dialect.name == 'sqlite': return
    op.create_table('scene_records',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column('project_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('projects.id', ondelete='CASCADE'), nullable=False),
        sa.Column('owner_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('users.id'), nullable=False),
        sa.Column('workpoint_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('workpoints.id'), nullable=False),
        sa.Column('title', sa.String(100), nullable=False), sa.Column('note', sa.Text(), nullable=False),
        sa.Column('recorded_at', sa.DateTime(), nullable=False), sa.Column('record_date', sa.String(10), nullable=False),
        sa.Column('content_sha256', sa.String(64), nullable=False), sa.Column('documents', sa.JSON(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False))
    op.create_index('ix_scene_records_project_id', 'scene_records', ['project_id'])
    op.create_index('ix_scene_records_owner_id', 'scene_records', ['owner_id'])
    op.create_table('scene_record_images',
        sa.Column('record_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('scene_records.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('image_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('site_images.id', ondelete='RESTRICT'), primary_key=True))
    op.create_table('scene_record_links',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column('record_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('scene_records.id', ondelete='CASCADE'), nullable=False),
        sa.Column('daily_log_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('daily_logs.id', ondelete='RESTRICT')),
        sa.Column('issue_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('issues.id', ondelete='RESTRICT')),
        sa.Column('actor_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('users.id'), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.UniqueConstraint('record_id','daily_log_id'), sa.UniqueConstraint('record_id','issue_id'))

def downgrade():
    if op.get_bind().dialect.name != 'sqlite':
        op.drop_table('scene_record_links'); op.drop_table('scene_record_images'); op.drop_table('scene_records')
