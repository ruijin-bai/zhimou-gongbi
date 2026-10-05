"""Bounded explicit AI proposal requests; no old fact, provider config or report backfill."""
from alembic import op
import sqlalchemy as sa
revision='052_ai_runs'
down_revision='051_progress_basis'
branch_labels=depends_on=None

def uid(name,target=None,nullable=False,**kwargs):
    return sa.Column(name,sa.Uuid(),*([sa.ForeignKey(target,ondelete='RESTRICT')] if target else []),nullable=nullable,**kwargs)

def upgrade():
    op.create_table('ai_runs',uid('id',primary_key=True),uid('project_id','projects.id'),uid('actor_id','users.id'),
        sa.Column('capability',sa.String(40),nullable=False),sa.Column('request_id',sa.String(100),nullable=False),
        sa.Column('request_sha256',sa.String(64),nullable=False),sa.Column('input_sha256',sa.String(64),nullable=False),
        sa.Column('input_snapshot',sa.JSON(),nullable=False),sa.Column('provider',sa.String(100)),sa.Column('model',sa.String(150)),
        sa.Column('prompt_version',sa.String(100),nullable=False),sa.Column('prompt_sha256',sa.String(64),nullable=False),
        sa.Column('schema_version',sa.String(40),nullable=False),sa.Column('state',sa.String(30),nullable=False),
        sa.Column('error_code',sa.String(40)),sa.Column('attempts',sa.Integer(),nullable=False),sa.Column('elapsed_ms',sa.Integer()),
        sa.Column('usage',sa.JSON()),sa.Column('output',sa.JSON()),uid('reused_run_id','ai_runs.id',nullable=True),sa.Column('calls_reserved',sa.Integer(),nullable=False),
        sa.Column('tokens_reserved',sa.Integer(),nullable=False),sa.Column('created_at',sa.DateTime(),nullable=False),
        sa.Column('started_at',sa.DateTime()),sa.Column('finished_at',sa.DateTime()),
        sa.UniqueConstraint('project_id','actor_id','capability','request_id',name='uq_ai_run_request'))
    for column in ('project_id','actor_id','input_sha256','state'):
        op.create_index('ix_ai_runs_'+column,'ai_runs',[column])
    op.create_table('ai_project_budgets',uid('project_id','projects.id',primary_key=True),sa.Column('enabled',sa.Boolean(),nullable=False),
        sa.Column('daily_calls',sa.Integer(),nullable=False),sa.Column('daily_reserved_tokens',sa.Integer(),nullable=False),
        sa.Column('version',sa.Integer(),nullable=False),uid('changed_by','users.id'),sa.Column('changed_at',sa.DateTime(),nullable=False))

def downgrade():
    if op.get_bind().execute(sa.text('SELECT count(*) FROM ai_runs')).scalar() or op.get_bind().execute(sa.text('SELECT count(*) FROM ai_project_budgets')).scalar():
        raise RuntimeError('AI运行记录或预算已使用，保留出处；禁止破坏性降级')
    op.drop_table('ai_project_budgets');op.drop_table('ai_runs')
