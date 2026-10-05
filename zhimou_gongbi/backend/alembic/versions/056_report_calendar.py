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
    bind = op.get_bind()
    if bind.execute(sa.text('SELECT 1 FROM projects WHERE weekly_report_end_weekday IS NOT NULL LIMIT 1')).first():
        raise RuntimeError('Configured report calendars must be preserved; downgrade refused')
    reports = sa.table('weekly_reports', sa.column('ledger_snapshot', sa.JSON()))
    frozen_day = reports.c.ledger_snapshot['value_report']['report_context']['reporting_calendar']['weekly_report_end_weekday'].as_integer()
    if bind.execute(sa.select(sa.literal(1)).select_from(reports).where(frozen_day.is_not(None)).limit(1)).first():
        raise RuntimeError('Frozen business-week reports must be preserved; downgrade refused')
    batches = sa.table('historical_import_batches', sa.column('mapping', sa.JSON()))
    for (mapping,) in bind.execute(sa.select(batches.c.mapping)):
        if any(scope.get('business_week_end_weekday') is not None for scope in (mapping or {}).get('scopes', [])):
            raise RuntimeError('Historical business-calendar mappings must be preserved; downgrade refused')
    with op.batch_alter_table('projects') as batch:
        batch.drop_constraint('ck_project_report_weekday', type_='check')
        batch.drop_column('weekly_report_end_weekday')
