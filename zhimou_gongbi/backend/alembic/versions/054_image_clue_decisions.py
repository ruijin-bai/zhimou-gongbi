"""Append-only human image-clue dispositions; no old-row rewriting."""
from alembic import op
import sqlalchemy as sa
revision='054_image_clues'
down_revision='053_clue_disposition'
branch_labels=depends_on=None

def upgrade():
    op.create_table('image_clue_decisions',
        sa.Column('id',sa.UUID(),primary_key=True),
        sa.Column('run_id',sa.UUID(),sa.ForeignKey('ai_runs.id',ondelete='RESTRICT'),nullable=False),
        sa.Column('project_id',sa.UUID(),sa.ForeignKey('projects.id',ondelete='RESTRICT'),nullable=False),
        sa.Column('clue_index',sa.Integer(),nullable=False),
        sa.Column('decision',sa.String(20),nullable=False),
        sa.Column('request_id',sa.String(100),nullable=False),
        sa.Column('request_sha256',sa.String(64),nullable=False),
        sa.Column('reason',sa.Text(),nullable=True),
        sa.Column('actor_id',sa.UUID(),sa.ForeignKey('users.id',ondelete='RESTRICT'),nullable=False),
        sa.Column('issue_id',sa.UUID(),sa.ForeignKey('issues.id',ondelete='RESTRICT'),nullable=True,unique=True),
        sa.Column('created_at',sa.DateTime(),nullable=False),
        sa.UniqueConstraint('run_id','clue_index',name='uq_image_clue_decision'))
    op.create_index('ix_image_clue_decisions_run_id','image_clue_decisions',['run_id'])

def downgrade():
    if op.get_bind().execute(sa.text('SELECT count(*) FROM image_clue_decisions')).scalar():
        raise RuntimeError('图像线索办理已使用，禁止删除审计记录；关闭新入口即可回退')
    op.drop_table('image_clue_decisions')
