"""Add automatic scans without rewriting old warning or business rows."""
from alembic import op
import sqlalchemy as sa
revision = '055_automatic_scans'
down_revision = '054_image_clues'
branch_labels = depends_on = None


def uid(name, parent=None, **kwargs):
    args = [name, sa.UUID()]
    if parent: args.append(sa.ForeignKey(parent, ondelete='RESTRICT'))
    return sa.Column(*args, **kwargs)


def upgrade():
    op.create_table('scan_policies', uid('project_id', 'projects.id', primary_key=True),
        sa.Column('enabled', sa.Boolean(), nullable=False), sa.Column('version', sa.Integer(), nullable=False),
        uid('import_id', 'p6_imports.id'), sa.Column('plan_valid_until', sa.Date()), uid('owner_id', 'users.id'),
        sa.Column('last_daily_date', sa.Date()), uid('changed_by', 'users.id', nullable=False),
        sa.Column('changed_at', sa.DateTime(), nullable=False))
    op.create_table('scan_runs', uid('id', primary_key=True), uid('project_id', 'projects.id', nullable=False),
        sa.Column('rule_version', sa.String(64), nullable=False), sa.Column('trigger_event_id', sa.String(150), nullable=False),
        sa.Column('policy_snapshot', sa.JSON(), nullable=False), sa.Column('as_of', sa.Date()),
        sa.Column('fact_cutoff', sa.DateTime()), sa.Column('plan_version', sa.String(64)), sa.Column('input_snapshot', sa.JSON()),
        sa.Column('state', sa.String(24), nullable=False), sa.Column('attempts', sa.Integer(), nullable=False),
        sa.Column('next_attempt_at', sa.DateTime(), nullable=False), sa.Column('started_at', sa.DateTime()), sa.Column('finished_at', sa.DateTime()),
        sa.Column('error_code', sa.String(80)), sa.Column('result', sa.JSON()), sa.Column('retry_audit', sa.JSON(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.UniqueConstraint('project_id', 'rule_version', 'trigger_event_id', name='uq_scan_run_trigger'))
    op.create_index('ix_scan_runs_project_id', 'scan_runs', ['project_id'])
    op.create_index('ix_scan_runs_state', 'scan_runs', ['state'])
    op.create_table('scan_triggers', uid('id', primary_key=True), uid('project_id', 'projects.id', nullable=False),
        sa.Column('rule_version', sa.String(64), nullable=False), uid('run_id', 'scan_runs.id', nullable=False),
        sa.Column('event_id', sa.String(150), nullable=False), sa.Column('kind', sa.String(30), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.UniqueConstraint('project_id', 'rule_version', 'event_id', name='uq_scan_source_event'))
    op.create_index('ix_scan_triggers_run_id', 'scan_triggers', ['run_id'])
    op.create_table('scan_episodes', uid('id', primary_key=True), uid('project_id', 'projects.id', nullable=False),
        sa.Column('rule_code', sa.String(48), nullable=False), sa.Column('rule_version', sa.String(24), nullable=False),
        sa.Column('plan_version', sa.String(64), nullable=False), sa.Column('subject_id', sa.String(64), nullable=False),
        uid('warning_id', 'warnings.id'), sa.Column('last_state', sa.String(20), nullable=False),
        sa.Column('recovered_since_warning', sa.Boolean(), nullable=False), sa.Column('occurrence', sa.Integer(), nullable=False),
        uid('last_run_id', 'scan_runs.id'),
        sa.UniqueConstraint('project_id', 'rule_code', 'rule_version', 'plan_version', 'subject_id', name='uq_scan_episode_basis'))


def downgrade():
    bind = op.get_bind()
    for table in ('scan_policies', 'scan_runs', 'scan_triggers', 'scan_episodes'):
        if bind.execute(sa.text(f'SELECT count(*) FROM {table}')).scalar():
            raise RuntimeError('自动扫描记录已使用，禁止删除出处；关闭独立调度和项目开关即可回退')
    for table in ('scan_episodes', 'scan_triggers', 'scan_runs', 'scan_policies'): op.drop_table(table)
