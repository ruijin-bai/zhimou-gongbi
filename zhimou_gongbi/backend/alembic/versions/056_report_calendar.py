"""Add project-specific reporting calendar; preserve old reports and planning dates."""
from alembic import op
import sqlalchemy as sa

revision = '056_report_calendar'
down_revision = '055_automatic_scans'
branch_labels = depends_on = None


def upgrade():
    with op.batch_alter_table('projects') as batch:
        batch.add_column(sa.Column('weekly_report_end_weekday', sa.Integer(), nullable=True))
        batch.create_check_constraint('ck_project_report_weekday', 'weekly_report_end_weekday BETWEEN 0 AND 6')


def downgrade():
    if op.get_bind().execute(sa.text('SELECT 1 FROM projects WHERE weekly_report_end_weekday IS NOT NULL LIMIT 1')).first():
        raise RuntimeError('Configured report calendars must be preserved; downgrade refused')
    with op.batch_alter_table('projects') as batch:
        batch.drop_constraint('ck_project_report_weekday', type_='check')
        batch.drop_column('weekly_report_end_weekday')
