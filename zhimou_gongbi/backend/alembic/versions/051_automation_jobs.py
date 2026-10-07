"""Durable, opt-in automation queue; no historical backfill."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = '051_automation_jobs'
down_revision = '050_image_social'
branch_labels = depends_on = None

def upgrade():
    if op.get_bind().dialect.name == 'sqlite':
        return
    op.create_table('automation_jobs',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column('project_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('projects.id', ondelete='RESTRICT'), nullable=False),
        sa.Column('actor_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('users.id', ondelete='RESTRICT'), nullable=False),
        sa.Column('dedupe_key', sa.String(200), nullable=False, unique=True),
        sa.Column('kind', sa.String(30), nullable=False),
        sa.Column('status', sa.String(20), nullable=False),
        sa.Column('payload', sa.JSON(), nullable=False),
        sa.Column('result', sa.JSON()),
        sa.Column('failure_code', sa.String(60)),
        sa.Column('attempts', sa.Integer(), nullable=False),
        sa.Column('due_at', sa.DateTime(), nullable=False),
        sa.Column('started_at', sa.DateTime()),
        sa.Column('created_at', sa.DateTime(), nullable=False))
    op.create_index('ix_automation_jobs_project_id', 'automation_jobs', ['project_id'])
    op.create_index('ix_automation_jobs_status', 'automation_jobs', ['status'])

def downgrade():
    if op.get_bind().dialect.name != 'sqlite':
        op.drop_table('automation_jobs')
