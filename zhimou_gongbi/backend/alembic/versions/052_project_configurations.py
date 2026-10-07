"""Remaining project configuration drafts and independent approval history."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = '052_project_configurations'
down_revision = '051_automation_jobs'
branch_labels = None
depends_on = None

def upgrade():
    if op.get_bind().dialect.name == 'sqlite':
        return
    op.create_table('project_configurations',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column('project_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('projects.id', ondelete='RESTRICT'), nullable=False),
        sa.Column('author_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('users.id', ondelete='RESTRICT'), nullable=False),
        sa.Column('base_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('project_configurations.id', ondelete='RESTRICT')),
        sa.Column('kind', sa.String(30), nullable=False),
        sa.Column('status', sa.String(20), nullable=False),
        sa.Column('version', sa.Integer(), nullable=False),
        sa.Column('payload', sa.JSON(), nullable=False),
        sa.Column('events', sa.JSON(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('applied_at', sa.DateTime()))
    op.create_index('ix_project_configurations_project_id', 'project_configurations', ['project_id'])
    op.create_index('ix_project_configurations_kind', 'project_configurations', ['kind'])

def downgrade():
    if op.get_bind().dialect.name != 'sqlite':
        op.drop_table('project_configurations')
