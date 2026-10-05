"""Optional human clue disposition; no original input or business data rewrite."""
from alembic import op
import sqlalchemy as sa
revision='053_clue_disposition'
down_revision='052_ai_runs'
branch_labels=depends_on=None

def upgrade():
    op.add_column('capture_items',sa.Column('clue_disposition',sa.JSON(),nullable=True))

def downgrade():
    if op.get_bind().execute(sa.text('SELECT count(*) FROM capture_items WHERE clue_disposition IS NOT NULL')).scalar():
        raise RuntimeError('线索办理出处已使用，禁止删除审计记录；关闭新办理入口即可回退')
    op.drop_column('capture_items','clue_disposition')
