"""Physical weight/quantity plan versions; no existing fact or report mutation."""
from alembic import op
import sqlalchemy as sa
revision = '051_progress_basis'
down_revision = '050_historical_opening'
branch_labels = depends_on = None


def uid(name, target=None, nullable=False, **kwargs):
    return sa.Column(name, sa.Uuid(), *([sa.ForeignKey(target, ondelete='RESTRICT')] if target else []), nullable=nullable, **kwargs)


def upgrade():
    op.create_table('progress_basis_versions', uid('id', primary_key=True), uid('project_id', 'projects.id'),
        sa.Column('request_id', sa.String(100), nullable=False), sa.Column('input_sha256', sa.String(64), nullable=False),
        sa.Column('scope_key', sa.String(100), nullable=False), sa.Column('scope_name', sa.String(200), nullable=False),
        sa.Column('scope_kind', sa.String(20), nullable=False), sa.Column('version_number', sa.Integer(), nullable=False),
        sa.Column('effective_from', sa.Date(), nullable=False), sa.Column('data_date', sa.Date(), nullable=False),
        sa.Column('baseline_ref', sa.String(300), nullable=False), uid('plan_import_id', 'p6_imports.id', nullable=True),
        sa.Column('weight_method', sa.String(30), nullable=False), sa.Column('source_ref', sa.Text(), nullable=False),
        uid('confirmed_by', 'users.id'), sa.Column('confirmed_at', sa.DateTime(), nullable=False),
        uid('supersedes_id', 'progress_basis_versions.id', nullable=True), sa.Column('superseded_at', sa.DateTime()),
        sa.UniqueConstraint('project_id', 'request_id', name='uq_progress_request'),
        sa.UniqueConstraint('project_id', 'scope_key', 'version_number', name='uq_progress_scope_version'))
    op.create_table('task_progress_weights', uid('id', primary_key=True), uid('basis_id', 'progress_basis_versions.id'),
        uid('work_task_id', 'work_tasks.id'), sa.Column('unit', sa.String(30), nullable=False),
        sa.Column('target_quantity', sa.Text()), sa.Column('weight', sa.Text(), nullable=False), sa.Column('source_ref', sa.Text(), nullable=False),
        sa.UniqueConstraint('basis_id', 'work_task_id', name='uq_progress_basis_task'))
    op.create_table('plan_quantity_points', uid('id', primary_key=True), uid('basis_id', 'progress_basis_versions.id'),
        uid('work_task_id', 'work_tasks.id'), sa.Column('point_date', sa.Date(), nullable=False),
        sa.Column('cumulative_planned_quantity', sa.Text(), nullable=False), sa.Column('source_ref', sa.Text(), nullable=False),
        sa.UniqueConstraint('basis_id', 'work_task_id', 'point_date', name='uq_progress_plan_point'))


def downgrade():
    if op.get_bind().execute(sa.text('SELECT count(*) FROM progress_basis_versions')).scalar():
        raise RuntimeError('物理进度基准已使用，保留版本和报告出处，禁止破坏性降级')
    for table in ('plan_quantity_points', 'task_progress_weights', 'progress_basis_versions'):
        op.drop_table(table)
