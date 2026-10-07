"""Project collection/report rule approval history."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = '048_collection_report_rules'
down_revision = '047_task_config_changes'
branch_labels = None
depends_on = None

def upgrade():
    if op.get_bind().dialect.name == 'sqlite':
        return
    op.create_table('collection_report_rules',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column('project_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('projects.id', ondelete='RESTRICT'), nullable=False),
        sa.Column('author_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('users.id', ondelete='RESTRICT'), nullable=False),
        sa.Column('base_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('collection_report_rules.id', ondelete='RESTRICT')),
        sa.Column('status', sa.String(20), nullable=False),
        sa.Column('version', sa.Integer(), nullable=False),
        sa.Column('payload', sa.JSON(), nullable=False),
        sa.Column('events', sa.JSON(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('applied_at', sa.DateTime()))
    op.create_index('ix_collection_report_rules_project_id', 'collection_report_rules', ['project_id'])

def downgrade():
    if op.get_bind().dialect.name != 'sqlite':
        op.drop_table('collection_report_rules')
