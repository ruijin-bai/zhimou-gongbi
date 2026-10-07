"""Project AI policy approval history and recognition rule snapshots."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = '049_ai_automation_policies'
down_revision = '048_collection_report_rules'
branch_labels = None
depends_on = None

def upgrade():
    if op.get_bind().dialect.name == 'sqlite':
        return
    op.create_table('ai_automation_policies',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column('project_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('projects.id', ondelete='RESTRICT'), nullable=False),
        sa.Column('author_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('users.id', ondelete='RESTRICT'), nullable=False),
        sa.Column('base_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('ai_automation_policies.id', ondelete='RESTRICT')),
        sa.Column('status', sa.String(20), nullable=False),
        sa.Column('version', sa.Integer(), nullable=False),
        sa.Column('payload', sa.JSON(), nullable=False),
        sa.Column('events', sa.JSON(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('applied_at', sa.DateTime()))
    op.create_index('ix_ai_automation_policies_project_id', 'ai_automation_policies', ['project_id'])
    op.add_column('recognition_jobs', sa.Column('automation_reference', sa.JSON(), nullable=True))

def downgrade():
    if op.get_bind().dialect.name != 'sqlite':
        op.drop_column('recognition_jobs', 'automation_reference')
        op.drop_table('ai_automation_policies')
