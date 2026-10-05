"""Role-scoped live work queues and confirmed numeric summaries; photos never gate work."""
from datetime import timedelta
from decimal import Decimal
from sqlalchemy import select, func, case
from app.core.exceptions import ForbiddenException
from app.core.permissions import check_permission
from app.core.permission_codes import Permissions
from app.core.time_utils import utcnow_naive
from app.models.task_pricing import TaskPricingVersion
from app.models.fact_ledger import TaskPlanMapping
from app.models.user import User, UserRole
from app.models.capture_record import CaptureRecord, CaptureItem
from app.models.daily_log import DailyLog, DailyLogStatus
from app.models.fact_ledger import WorkTask, WorkTaskStatus
from app.models.issue import Issue, IssueStatus
from app.models.report import WeeklyReport, MonthlyReport
from app.services.opening_statistics_service import OpeningStatisticsService
from app.services.ledger_statistics_service import LedgerStatisticsService
from app.services.progress_metrics_service import ProgressMetricsService
from app.services.value_workbook_parser import money


def value_totals(stats):
    missing = stats.get('entries_without_price', 0)
    return [{'currency': r['currency'], 'amount': money(Decimal(str(r['amount']))) if r.get('amount') is not None and not missing else None,
        'known_subtotal': money(Decimal(str(r.get('known_subtotal', r.get('amount'))))) if r.get('known_subtotal', r.get('amount')) is not None else None,
        'missing_amount_records': r.get('missing_amount_records', missing)} for r in stats.get('amounts', [])]


class WorkbenchService:
    @staticmethod
    async def summary(db, project, user, as_of, fact_cutoff):
        values = await OpeningStatisticsService.snapshot(db, project_id=str(project.id), as_of=as_of, fact_cutoff=fact_cutoff)
        from app.utils.date_utils import get_report_week_range
        week_start = get_report_week_range(as_of, project.weekly_report_end_weekday)[0]
        # This card is explicitly post-opening approved increments, never a fake full historic week.
        real_rows = await LedgerStatisticsService.read_entries(db, project_id=str(project.id), start_date=week_start, as_of=as_of, fact_cutoff=fact_cutoff)
        if values.get('cutoff_date'):
            real_rows = [r for r in real_rows if r['occurrence_date'].isoformat() > values['cutoff_date']]
        real_rows = [r for r in real_rows if r['source_kind'] not in ('demo', 'synthetic')]
        period = LedgerStatisticsService.summarize_rows(real_rows)
        return {'basis': values['basis'], 'as_of': as_of.isoformat(), 'fact_cutoff': fact_cutoff.isoformat() + 'Z' if fact_cutoff else None,
            'cumulative_value': value_totals(values.get('cumulative') or {}), 'annual_value': value_totals(values.get('annual') or {}),
            'annual_year': values.get('year', as_of.year), 'week_start': week_start.isoformat(),
            'approved_week_increment': value_totals(period), 'week_increment_state': 'known_entries' if real_rows else 'no_entries',
            'week_entries_without_price': period['entries_without_price'],
            'quantities': [{**q, 'net_quantity': str(q['net_quantity'])} for q in period['actuals']],
            'opening_ids': values.get('opening_ids', []), 'opening_cutoff': values.get('cutoff_date'),
            'overlap_entries': values.get('overlap_entries', []), 'source_kind_note': '演示与合成记录排除；历史来源未知与真实采集不混称真实试点',
            'value_basis': 'approved_internal_value', 'physical_progress_blocks_value': False,
            'period_label': '本周截点后批准新增产值' if values.get('cutoff_date') else '本周批准内部产值'}

    @staticmethod
    async def attention(db, project, user, as_of, fact_cutoff):
        conditions = [Issue.project_id == project.id, Issue.status.notin_([IssueStatus.closed, IssueStatus.voided])]
        if user.role == UserRole.technician:
            conditions.append((Issue.owner_id == user.id) | (Issue.created_by == user.id))
        issues = (await db.execute(select(Issue).where(*conditions).order_by(
            case((Issue.risk_level == 'critical', 0), (Issue.risk_level == 'high', 1), else_=2),
            case((Issue.deadline < as_of, 0), else_=1), Issue.deadline, Issue.created_at).limit(20))).scalars().all()
        owners = {row.id: row.full_name for row in (await db.execute(select(User).where(User.id.in_([i.owner_id for i in issues if i.owner_id])))).scalars()}
        items = []
        for issue in issues:
            state = issue.status.value if hasattr(issue.status, 'value') else issue.status
            reason = '高风险事项' if issue.risk_level in ('critical', 'high') else '已逾办理期限' if issue.deadline and issue.deadline < as_of else '当前待办事项'
            items.append({'kind': 'issue', 'id': str(issue.id), 'title': issue.title, 'state': state, 'risk_level': issue.risk_level,
                'owner_id': str(issue.owner_id) if issue.owner_id else None, 'owner_name': owners.get(issue.owner_id), 'deadline': issue.deadline.isoformat() if issue.deadline else None,
                'reason': reason, 'next_action': '查看办理记录' if user.role in (UserRole.viewer, UserRole.documenter) else '按当前状态办理',
                'href': f'/issues?focus={issue.id}', 'updated_at': issue.updated_at.isoformat() + 'Z', 'state_basis': 'current_live_state'})
        count = await db.scalar(select(func.count()).select_from(Issue).where(*conditions))
        return {'items': items[:5] if user.role == UserRole.viewer else items, 'total': count,
            'state_basis': '当前办理状态；不冒充历史冻结结论', 'no_items_mean': '当前队列无事项，不等同于现场安全'}

    @staticmethod
    async def todos(db, project, user, as_of, fact_cutoff):
        if user.role == UserRole.viewer:
            return {'items': [], 'read_only': True}
        items = []
        approve = check_permission(user.role, Permissions.DAILY_LOGS_APPROVE)
        conditions = [DailyLog.project_id == project.id]
        if approve:
            conditions += [DailyLog.status == DailyLogStatus.pending_review, DailyLog.created_by != user.id]
        else:
            conditions += [DailyLog.created_by == user.id, DailyLog.status.in_([DailyLogStatus.draft, DailyLogStatus.returned])]
        rows = (await db.execute(select(DailyLog).where(*conditions).order_by(DailyLog.created_at).limit(20))).scalars().all()
        for row in rows:
            items.append({'kind': 'review' if approve else 'my_diary', 'id': str(row.id), 'title': row.completion or row.process or '施工记录',
                'occurrence_date': row.date.isoformat(), 'state': row.status.value, 'next_action': '现有独立复核' if approve else '继续修改或提交',
                'href': f'/review?focus={row.id}' if approve else f'/daily-logs/{row.id}', 'created_at': row.created_at.isoformat() + 'Z'})
        capture_conditions = [CaptureRecord.project_id == project.id, CaptureItem.state.in_(['pending_mapping', 'pending_clue'])]
        if not approve:
            capture_conditions.append(CaptureRecord.created_by == user.id)
        pending = (await db.execute(select(CaptureItem, CaptureRecord).join(CaptureRecord, CaptureRecord.id == CaptureItem.record_id)
            .where(*capture_conditions).order_by(CaptureRecord.created_at).limit(20))).all()
        for item, record in pending:
            items.append({'kind': item.state, 'id': str(item.id), 'record_id': str(record.id), 'title': item.description[:200],
                'occurrence_date': record.occurrence_date.isoformat(), 'state': item.state,
                'next_action': '后台关联任务' if item.state == 'pending_mapping' and approve else '线索待岗位处理' if item.state == 'pending_clue' else '后台待关联，现场可继续上报',
                'href': f'/dashboard?queue={"clues" if item.state == "pending_clue" else "association"}&record_id={record.id}' if approve else f'/dashboard?queue=my-records&record_id={record.id}',
                'created_at': record.created_at.isoformat() + 'Z'})
        return {'items': items, 'review_does_not_need_photo': True, 'scope': 'project_review' if approve else 'own_records'}

    @staticmethod
    async def association(db, project, user, as_of, fact_cutoff):
        if not check_permission(user.role, Permissions.DAILY_LOGS_APPROVE):
            raise ForbiddenException('后台任务关联仅供现有复核岗位办理')
        pairs = (await db.execute(select(CaptureItem, CaptureRecord).join(CaptureRecord, CaptureRecord.id == CaptureItem.record_id)
            .where(CaptureRecord.project_id == project.id, CaptureItem.state == 'pending_mapping')
            .order_by(CaptureRecord.created_at).limit(100))).all()
        return {'items': [{'item_id': str(item.id), 'record_id': str(record.id), 'record_version': record.version,
            'description': item.description, 'location_text': item.location_text, 'process': item.process,
            'quantity': str(item.quantity) if item.quantity is not None else None, 'unit': item.unit,
            'author_id': str(record.created_by), 'occurrence_date': record.occurrence_date.isoformat(),
            'created_at': record.created_at.isoformat() + 'Z'} for item, record in pairs],
            'total': await db.scalar(select(func.count()).select_from(CaptureItem).join(CaptureRecord, CaptureRecord.id == CaptureItem.record_id).where(CaptureRecord.project_id == project.id, CaptureItem.state == 'pending_mapping')),
            'continues_existing_review': True, 'no_field_BOQ_selection': True}

    @staticmethod
    async def configuration(db, project, user, as_of, fact_cutoff):
        if not check_permission(user.role, Permissions.P6_MANAGE):
            return {'items': [], 'read_only': True, 'available': False}
        tasks = (await db.execute(select(WorkTask).where(WorkTask.project_id == project.id,
            WorkTask.status == WorkTaskStatus.open).order_by(WorkTask.updated_at).limit(1000))).scalars().all()
        total = await db.scalar(select(func.count()).select_from(WorkTask).where(WorkTask.project_id == project.id, WorkTask.status == WorkTaskStatus.open))
        cutoff = fact_cutoff or utcnow_naive()
        price_versions = (await db.execute(select(TaskPricingVersion).where(TaskPricingVersion.project_id == project.id,
            TaskPricingVersion.confirmed_at <= cutoff))).scalars().all()
        versions_by_task = {}
        for version in price_versions:
            versions_by_task.setdefault(version.work_task_id, []).append(version)
        plans = set((await db.execute(select(TaskPlanMapping.work_task_id).where(TaskPlanMapping.project_id == project.id,
            TaskPlanMapping.is_active.is_(True)))).scalars().all())
        items = []
        for task in tasks:
            gaps = []
            if not task.unit: gaps.append('计量单位待配置')
            versions = versions_by_task.get(task.id, [])
            applicable = [v for v in versions if v.effective_from <= as_of and (v.effective_to is None or v.effective_to >= as_of)
                and (v.superseded_at is None or v.superseded_at > cutoff)]
            if versions:
                if len(applicable) != 1 or applicable[0].effective_unit_price is None or applicable[0].gaps:
                    gaps.append('当前量价版本缺依据或未覆盖发生日期')
            elif task.unit_price is None or not task.currency:
                gaps.append('价格或币种待配置')
            if task.target_quantity is None: gaps.append('目标量待配置，产值仍可处理')
            if task.id not in plans: gaps.append('P6计划任务待关联，产值仍可处理')
            if gaps:
                items.append({'task_id': str(task.id), 'title': task.process_name or task.process_code, 'gaps': gaps,
                    'owner_id': str(task.owner_id) if task.owner_id else None, 'href': f'/project-control/ledger?view=tasks&focus_task_id={task.id}',
                    'next_action': '核对任务与量价依据'})
        return {'items': items[:100], 'active_task_count': total, 'gap_task_count': len(items) if total <= 1000 else None,
            'known_gap_task_count': len(items), 'coverage_state': 'complete_scan' if total <= 1000 else 'partial_scan',
            'limited_to': 1000, 'denominator_basis': '当前开放任务；日期内确认量价版本优先，P6未关联不阻断产值'}

    @staticmethod
    async def reports(db, project, user, as_of, fact_cutoff):
        items = []
        for model, kind in ((WeeklyReport, 'weekly'), (MonthlyReport, 'monthly')):
            conditions = [model.project_id == project.id]
            if user.role in (UserRole.viewer, UserRole.documenter):
                conditions.append(model.status == 'submitted')
            rows = (await db.execute(select(model).where(*conditions).order_by(model.created_at.desc()).limit(5))).scalars().all()
            for row in rows:
                items.append({'id': str(row.id), 'kind': kind, 'status': row.status.value if hasattr(row.status, 'value') else row.status,
                    'revision': row.revision_number, 'created_at': row.created_at.isoformat() + 'Z',
                    'href': f'/project-control/reports?period={kind}&date={row.week_start if kind == "weekly" else row.month + "-01"}&focus={row.id}' + (f'&workpoint_id={row.workpoint_id}' if row.workpoint_id else ''), 'next_action': '查看冻结报告' if row.status == 'submitted' else '继续编制'})
        return {'items': sorted(items, key=lambda i: i['created_at'], reverse=True)[:5],
            'can_generate': check_permission(user.role, Permissions.REPORTS_GENERATE)}

    @staticmethod
    async def progress(db, project, user, as_of, fact_cutoff):
        return await ProgressMetricsService.compute(db, project_id=str(project.id), as_of=as_of, fact_cutoff=fact_cutoff)
