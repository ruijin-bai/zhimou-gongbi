"""Per-project personal membership and optional notification preferences."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
revision = '053_mobile_settings'
down_revision = '052_project_configurations'
branch_labels = None
depends_on = None

def upgrade():
    if op.get_bind().dialect.name == 'sqlite': return
    op.create_table('mobile_memberships',
        sa.Column('user_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('users.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('project_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('projects.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('unit', sa.String(100)), sa.Column('team', sa.String(100)),
        sa.Column('leader_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('users.id', ondelete='SET NULL')),
        sa.Column('contact_phone', sa.String(30)), sa.Column('contact_authorized', sa.Boolean(), nullable=False),
        sa.Column('assignments', sa.JSON(), nullable=False), sa.Column('version', sa.Integer(), nullable=False))
    op.create_table('mobile_preferences',
        sa.Column('user_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('users.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('project_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('projects.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('result', sa.Boolean(), nullable=False), sa.Column('comments', sa.Boolean(), nullable=False),
        sa.Column('likes', sa.Boolean(), nullable=False), sa.Column('version', sa.Integer(), nullable=False))

def downgrade():
    if op.get_bind().dialect.name != 'sqlite':
        op.drop_table('mobile_preferences'); op.drop_table('mobile_memberships')
