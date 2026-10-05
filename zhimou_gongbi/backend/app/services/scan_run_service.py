"""Project-local scans, frozen inputs, three-valued conditions and episode history."""
import json
import math
from decimal import Decimal
from datetime import datetime, date, time, timedelta
from dataclasses import asdict
from sqlalchemy import select
from app.models import Project, UserRole
from app.models.p6 import P6Import
from app.models.scan_run import ScanPolicy, ScanRun, ScanTrigger, ScanEpisode
from app.models.warning import Warning, WarningEvent, WarningStatus, WarningSeverity
from app.core.time_utils import utcnow_naive, project_date, project_day_bounds
from app.core.exceptions import ValidationException, ConflictException, ForbiddenException, NotFoundException
from app.core.permissions import assert_project_access, check_permission
from app.core.permission_codes import Permissions
from app.services.capture_service import digest
from app.services.notification_service import project_user, enqueue
from app.services.warning_rules import RULES, EVIDENCE_OK
from app.services.warning_service import WarningService


def catalogue():
    # Correct authoritative description for this consumer; legacy date references stay separate.
    rules = [asdict(rule) for rule in RULES.values()]
    for rule in rules:
        if rule['code'] == 'P6_PROGRESS_BEHIND':
            rule['description'] = '仅同日已确认数量计划点与批准事实可比；日期插值不判偏差。'
    return rules


def rule_version():
    return digest({'engine': 'automatic-scan-v1', 'rules': catalogue()})


def policy_view(policy):
    return {'enabled': bool(policy and policy.enabled), 'version': policy.version if policy else 0,
        'import_id': str(policy.import_id) if policy and policy.import_id else None,
        'plan_valid_until': policy.plan_valid_until.isoformat() if policy and policy.plan_valid_until else None,
        'owner_id': str(policy.owner_id) if policy and policy.owner_id else None,
        'rule_version': rule_version(), 'rules': catalogue(), 'daily_time': '00:05', 'event_coalesce_seconds': 60,
        'cutoff_mode': 'strict', 'owner_queue': not bool(policy and policy.owner_id)}


def finite(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def apply_quantity_basis(variance, opening):
    """The opening replaces already-included history; no historical daily approvals invented."""
    from app.services.standard_vocabulary_service import normalize_unit
    quantities = {}
    for row in opening['quantity_totals']:
        if row['metric_code'] == 'quantity':
            value = row.get('cumulative_quantity') if opening['basis'] == 'opening_plus_net_actual' else row.get('net_quantity')
            quantities[(str(row['work_task_id']), normalize_unit(row['unit']))] = Decimal(str(value)) if value is not None else None
    excluded = set(opening.get('excluded_demo_synthetic_ids', [])) | {r['id'] for r in opening.get('overlap_entries', [])}
    for item in variance['items']:
        mappings = item.get('mappings', [])
        target = Decimal(0); quantity = Decimal(0); known = bool(mappings); presence_known = bool(mappings)
        units = {normalize_unit(m.get('unit')) for m in mappings}
        if len(units) != 1 or None in units: known = False
        for mapping in mappings:
            raw = quantities.get((mapping['work_task_id'], normalize_unit(mapping.get('unit'))))
            if raw is None: presence_known = False
            target_value = mapping.get('target_quantity')
            if raw is None or raw < 0 or target_value is None: known = False
            else:
                ratio = Decimal(str(mapping['allocation_ratio']))
                quantity += raw * ratio; target += Decimal(str(target_value)) * ratio
        item['actual_percent'] = float(quantity / target * 100) if known and target > 0 else None
        item['actual_quantity'] = float(quantity) if known else None
        item['entry_ids'] = [entry for entry in item.get('entry_ids', []) if entry not in excluded]
        item['fact_presence_known'] = presence_known
        item['fact_presence_unknown'] = bool(opening.get('opening_ids')) and not presence_known
        item['opening_ids'] = opening.get('opening_ids', [])
        item['quantity_basis'] = opening['basis']
        item['percent_gap'] = None  # P6 date-linear reference never becomes a formal deviation.
    variance['scan_quantity_basis'] = opening['basis']


def condition_state(code, item, as_of):
    """Absent hits do NOT mean normal: unknown can never reset a closed episode."""
    if item.get('risk_scan_blocked') or item.get('source_expired'):
        return 'unknown'
    def day(value):
        try: return date.fromisoformat(str(value)[:10]) if value else None
        except (ValueError, TypeError): return None
    actual = item.get('actual_percent')
    if code == 'P6_TASK_OVERDUE':
        finish = day(item.get('baseline_finish') or item.get('target_finish') or item.get('planned_finish'))
        if finish is None or not finite(actual): return 'unknown'
        return 'violating' if as_of > finish and actual < 100 else 'normal'
    if code == 'P6_FLOAT_EXHAUSTED':
        value = item.get('total_float_hours')
        if not finite(value): return 'unknown'
        return 'violating' if value <= RULES[code].params['total_float_hours_max'] else 'normal'
    if code == 'P6_PROGRESS_BEHIND':
        value = item.get('percent_gap')
        if not finite(value) or item.get('comparison_as_of') != as_of.isoformat(): return 'unknown'
        return 'violating' if value < -RULES[code].params['percent_gap_pp'] else 'normal'
    if code == 'FACT_NOT_REPORTED':
        start = day(item.get('baseline_start') or item.get('target_start') or item.get('planned_start'))
        if not item.get('mappings') or start is None: return 'unknown'
        if item.get('fact_presence_unknown'): return 'unknown'
        if as_of < start: return 'normal'
        return 'normal' if item.get('entry_ids') or item.get('fact_presence_known') else 'violating'
    if code == 'FACT_UNIT_INCOMPARABLE':
        unit = item.get('quantity_unit')
        groups = item.get('actual_groups') or []
        if not unit or not groups or not item.get('mappings'): return 'unknown'
        return 'violating' if any(g.get('unit') != unit for g in groups) else 'normal'
    return 'unknown'


class ScanRunService:
    @staticmethod
    async def update_policy(db, project_id, data, user):
        if not check_permission(user.role, Permissions.COCKPIT_MANAGE): raise ForbiddenException('没有扫描配置权限')
        await assert_project_access(user, str(project_id), db)
        project = await db.scalar(select(Project).where(Project.id == str(project_id)).with_for_update())
        if not project: raise NotFoundException('项目不存在')
        policy = await db.get(ScanPolicy, project.id)
        if data.expected_version != (policy.version if policy else 0): raise ConflictException('扫描配置已更新，请刷新')
        if data.enabled:
            try: project_date(utcnow_naive(), project.timezone)
            except (ValueError, TypeError, KeyError): raise ValidationException('有效项目时区是启用扫描的前提') from None
            if not data.import_id or not data.plan_valid_until: raise ValidationException('启用前须选定P6版本及其适用截止日')
        if data.import_id:
            imp = await db.get(P6Import, str(data.import_id))
            if not imp or str(imp.project_id) != str(project.id): raise ValidationException('所选P6版本不属于当前项目')
        if data.owner_id: await project_user(db, project.id, data.owner_id)
        if not policy:
            policy = ScanPolicy(project_id=project.id, version=0, changed_by=user.id); db.add(policy)
        policy.enabled = data.enabled; policy.import_id = str(data.import_id) if data.import_id else None
        policy.plan_valid_until = data.plan_valid_until; policy.owner_id = str(data.owner_id) if data.owner_id else None
        policy.version += 1; policy.changed_by = user.id; policy.changed_at = utcnow_naive()
        await db.flush()
        return policy_view(policy)

    @staticmethod
    async def event(db, project_id, event_id, kind, now=None, as_of=None):
        """Called in the publishing/confirmation transaction. Disabled means no background work."""
        now = now or utcnow_naive()
        project = await db.scalar(select(Project).where(Project.id == str(project_id)).with_for_update())
        policy = await db.get(ScanPolicy, str(project_id))
        if not project or not project.is_active or not policy or not policy.enabled: return None
        version = rule_version()
        old = await db.scalar(select(ScanTrigger).where(ScanTrigger.project_id == project.id,
            ScanTrigger.rule_version == version, ScanTrigger.event_id == event_id))
        if old: return await db.get(ScanRun, old.run_id)
        try: day = as_of or project_date(now, project.timezone)
        except (ValueError, TypeError, KeyError): day = None
        # Fixed first-event window; later events never postpone it indefinitely.
        run = None
        if kind != 'daily':
            run = await db.scalar(select(ScanRun).where(ScanRun.project_id == project.id,
                ScanRun.rule_version == version, ScanRun.state == 'queued', ScanRun.as_of == day,
                ScanRun.created_at >= now - timedelta(seconds=60), ScanRun.trigger_event_id.like('event:%'))
                .order_by(ScanRun.created_at).limit(1))
            if run and run.policy_snapshot['version'] != policy.version: run = None
        if run is None:
            run = ScanRun(project_id=project.id, rule_version=version,
                trigger_event_id=('daily:' if kind == 'daily' else 'event:') + event_id,
                policy_snapshot=policy_view(policy), as_of=day,
                next_attempt_at=now if kind == 'daily' else now + timedelta(seconds=60), created_at=now)
            db.add(run); await db.flush()
        db.add(ScanTrigger(project_id=project.id, rule_version=version, run_id=run.id,
            event_id=event_id, kind=kind, created_at=now)); await db.flush()
        return run

    @staticmethod
    async def daily(db, now=None):
        now = now or utcnow_naive(); made = 0
        policies = (await db.execute(select(ScanPolicy).where(ScanPolicy.enabled.is_(True)))).scalars().all()
        for policy in policies:
            project = await db.scalar(select(Project).where(Project.id == policy.project_id).with_for_update())
            if not project or not project.is_active: continue
            await db.refresh(policy)
            if not policy.enabled: continue
            try:
                today = project_date(now, project.timezone)
                start, _ = project_day_bounds(today, project.timezone)
            except (ValueError, TypeError, KeyError): continue
            if now < start + timedelta(minutes=5): continue
            end = today - timedelta(days=1)
            day = policy.last_daily_date + timedelta(days=1) if policy.last_daily_date else end
            for _ in range(31):
                if day > end: break
                await ScanRunService.event(db, project.id, day.isoformat(), 'daily', now, as_of=day)
                policy.last_daily_date = day; made += 1; day += timedelta(days=1)
        await db.flush(); return made

    @staticmethod
    async def freeze(db, run):
        if run.input_snapshot is not None: return run.input_snapshot
        if run.as_of is None: raise ValidationException('as_of_unknown_project_timezone')
        if run.rule_version != rule_version(): raise ValidationException('rule_version_unavailable')
        from app.services.p6_service import compute_variance
        from app.services.p6_warning_context_service import enrich_scan
        from app.services.progress_metrics_service import ProgressMetricsService
        from app.services.opening_statistics_service import OpeningStatisticsService
        selected = run.policy_snapshot.get('import_id')
        if not selected: raise ValidationException('selected_plan_missing')
        variance = await compute_variance(db, str(run.project_id), import_id=selected, as_of=run.as_of,
            fact_cutoff=run.fact_cutoff, cutoff_mode='strict')
        opening = await OpeningStatisticsService.snapshot(db, project_id=str(run.project_id), as_of=run.as_of, fact_cutoff=run.fact_cutoff)
        apply_quantity_basis(variance, opening)
        variance = await enrich_scan(db, variance=variance, project_id=str(run.project_id), cutoff=run.fact_cutoff)
        physical = await ProgressMetricsService.compute(db, project_id=str(run.project_id), as_of=run.as_of, fact_cutoff=run.fact_cutoff)
        basis = physical.get('basis')
        # Mapping revisions alter allocation/targets; retained independently from the P6 batch id.
        mappings = sorted((m for item in variance['items'] for m in item.get('mappings', [])), key=lambda m: m['id'])
        run.plan_version = digest({'import_id': selected, 'sha256': (variance.get('import') or {}).get('sha256'),
            'physical_basis_id': basis.get('id') if basis else None, 'mappings': mappings,
            'valid_until': run.policy_snapshot.get('plan_valid_until')})
        expired = not run.policy_snapshot.get('plan_valid_until') or run.as_of > date.fromisoformat(run.policy_snapshot['plan_valid_until'])
        for item in variance['items']: item['source_expired'] = expired
        # Confirmed physical comparison is separate from date-linear P6 references.
        variance['items'].append({'p6_task_id': 'project-physical', 'subject_type': 'project', 'task_name': '项目物理进度',
            'percent_gap': float(physical['gap_pp']) if physical.get('gap_pp') is not None else None,
            'comparison_as_of': physical.get('comparison_as_of'),
            'actual_percent': float(physical['comparison_actual_percent']) if physical.get('comparison_actual_percent') is not None else None,
            'planned_percent': float(physical['planned_percent']) if physical.get('planned_percent') is not None else None,
            'source_expired': expired, 'physical': physical})
        triggers = (await db.execute(select(ScanTrigger).where(ScanTrigger.run_id == run.id).order_by(ScanTrigger.created_at, ScanTrigger.event_id))).scalars().all()
        run.input_snapshot = {'engine': 'automatic-scan-v1', 'as_of': run.as_of.isoformat(), 'fact_cutoff': run.fact_cutoff.isoformat(),
            'cutoff_mode': 'strict', 'rule_version': run.rule_version, 'rules': run.policy_snapshot['rules'],
            'plan_version': run.plan_version, 'selected_import_id': selected, 'trigger_ids': [t.event_id for t in triggers],
            'variance': variance, 'data_gaps': ['plan_source_expired'] if expired else []}
        await db.flush(); return run.input_snapshot

    @staticmethod
    async def apply(db, run):
        snapshot = run.input_snapshot
        if not snapshot or snapshot['cutoff_mode'] != 'strict': raise ValidationException('扫描冻结输入缺失')
        if run.rule_version != rule_version(): raise ValidationException('rule_version_unavailable')
        await db.scalar(select(Project).where(Project.id == run.project_id).with_for_update())
        created = 0; continued = 0; unknown = 0; queue = []; conditions = []
        for item in snapshot['variance']['items']:
            subject = item.get('p6_task_id')
            if not subject: continue
            for code, rule in RULES.items():
                state = condition_state(code, item, run.as_of)
                conditions.append({'subject_id': subject, 'rule_code': code, 'rule_version': rule.version, 'state': state})
                episode = await db.scalar(select(ScanEpisode).where(ScanEpisode.project_id == run.project_id,
                    ScanEpisode.rule_code == code, ScanEpisode.rule_version == rule.version,
                    ScanEpisode.plan_version == run.plan_version, ScanEpisode.subject_id == subject).with_for_update())
                if not episode:
                    episode = ScanEpisode(project_id=run.project_id, rule_code=code, rule_version=rule.version,
                        plan_version=run.plan_version, subject_id=subject); db.add(episode); await db.flush()
                if str(episode.last_run_id) == str(run.id): continue
                warning = await db.get(Warning, episode.warning_id) if episode.warning_id else None
                prior_warning_id = str(warning.id) if warning else None
                if state == 'normal' and warning: episode.recovered_since_warning = True
                if state == 'unknown': unknown += 1
                if state == 'violating':
                    terminal = warning and warning.status in (WarningStatus.closed, WarningStatus.dismissed)
                    if not warning or (terminal and episode.recovered_since_warning):
                        if not warning:
                            previous = await db.scalar(select(ScanEpisode).join(Warning, Warning.id == ScanEpisode.warning_id).where(ScanEpisode.project_id == run.project_id,
                                ScanEpisode.rule_code == code, ScanEpisode.subject_id == subject,
                                ScanEpisode.warning_id.isnot(None), ScanEpisode.id != episode.id).order_by(Warning.created_at.desc(), Warning.id).limit(1))
                            prior_warning_id = str(previous.warning_id) if previous else None
                        hits = {hit[0]: hit for hit in WarningService._rules_for_item(item, as_of=run.as_of)}
                        hit = hits.get(code)
                        title = hit[2] if hit else rule.title
                        detail = hit[3] if hit else '依据冻结输入命中；原始数值及缺口见扫描出处。'
                        sufficient = (hit[4] == EVIDENCE_OK) if hit else code not in ('FACT_NOT_REPORTED', 'FACT_UNIT_INCOMPARABLE')
                        episode.occurrence += 1
                        refs = {'scan_run_id': str(run.id), 'plan_version': run.plan_version,
                            'p6_task_id': subject if item.get('subject_type') != 'project' else None,
                            'import_id': snapshot.get('selected_import_id'), 'source_sha': item.get('source_sha256'),
                            'source_task_id': item.get('task_id'), 'task_code': item.get('task_code'),
                            'workpoint_id': item.get('workpoint_id'), 'entry_ids': item.get('entry_ids', []),
                            'opening_ids': item.get('opening_ids', []), 'risk_context': item.get('risk_context'),
                            'scan_mode': 'automatic_fixed_cutoff',
                            'prior_warning_id': prior_warning_id, 'input': {k: v for k, v in snapshot.items() if k != 'variance'}, 'subject': item}
                        owner = None; owner_id = run.policy_snapshot.get('owner_id')
                        if owner_id:
                            try: owner = await project_user(db, run.project_id, owner_id)
                            except (ValidationException, ForbiddenException): owner = None
                        warning = Warning(project_id=run.project_id, rule_code=code, rule_version=rule.version,
                            rule_params=json.dumps(rule.params), plan_version=run.plan_version,
                            as_of=datetime.combine(run.as_of, time.min), fact_cutoff=run.fact_cutoff,
                            subject_type=item.get('subject_type', 'p6_task'), subject_id=subject,
                            subject_label=item.get('task_name') or item.get('task_code'), severity=WarningSeverity(rule.severity),
                            title=title, detail=detail, evidence_refs=json.dumps(refs, ensure_ascii=False), evidence_sufficient=sufficient,
                            dedup_key='auto:' + digest({'episode': str(episode.id), 'occurrence': episode.occurrence}),
                            owner_id=owner.id if owner else None, owner_name=owner.full_name if owner else None,
                            round=(warning.round + 1) if warning else 1)
                        db.add(warning); await db.flush(); episode.warning_id = warning.id
                        episode.recovered_since_warning = False; created += 1
                        if owner:
                            await enqueue(db, project_id=run.project_id, warning_id=warning.id,
                                event_key=f'{warning.id}:create:{warning.round}', recipient_ref=str(owner.id),
                                payload={'warning_id': str(warning.id), 'title': title, 'route': '/warnings', 'action': 'create'}, deliver_in_app=False)
                        else: queue.append(str(warning.id))
                    else: continued += 1
                    episode.recovered_since_warning = False
                if warning:
                    db.add(WarningEvent(warning_id=warning.id, round=warning.round, action='scan_' + state,
                        from_status=warning.status.value, to_status=warning.status.value,
                        note=json.dumps({'scan_run_id': str(run.id), 'state': state,
                            'input': {k: v for k, v in snapshot.items() if k != 'variance'}, 'subject': item}, ensure_ascii=False)))
                    if warning.owner_id is None: queue.append(str(warning.id))
                episode.last_state = state; episode.last_run_id = run.id
        await db.flush()
        return {'created': created, 'continued': continued, 'unknown_conditions': unknown,
            'evaluation_schema': 'scan-conditions-v1', 'conditions': conditions,
            'owner_configuration_queue': sorted(set(queue)), 'data_gaps': snapshot['data_gaps']}

    @staticmethod
    async def retry(db, run_id, user):
        if user.role != UserRole.admin: raise ForbiddenException('仅管理员可重排失败扫描')
        run = await db.scalar(select(ScanRun).where(ScanRun.id == str(run_id)).with_for_update())
        if not run: raise NotFoundException('扫描不存在')
        await assert_project_access(user, str(run.project_id), db)
        if run.state != 'failed': raise ConflictException('只可重排已耗尽重试的失败扫描')
        run.retry_audit = [*run.retry_audit, {'actor_id': str(user.id), 'at': utcnow_naive().isoformat(), 'attempts': run.attempts, 'error_code': run.error_code}]
        run.state = 'queued'; run.attempts = 0; run.next_attempt_at = utcnow_naive(); run.error_code = None
        await db.flush(); return run
