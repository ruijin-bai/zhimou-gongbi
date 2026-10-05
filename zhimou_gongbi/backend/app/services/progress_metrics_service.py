"""Deterministic physical progress with explicit scope, dates and unknown coverage."""
from decimal import Decimal
from sqlalchemy import select
from app.models.fact_ledger import WorkTask
from app.models.progress_basis import TaskProgressWeight, PlanQuantityPoint
from app.services.progress_basis_service import ProgressBasisService, basis_dict
from app.services.opening_statistics_service import OpeningStatisticsService
from app.services.task_configuration_service import task_config_at
from app.services.standard_vocabulary_service import normalize_unit


def number(value):
    return str(value) if value is not None else None


def task_progress(quantity, target):
    if quantity is None or target is None or target <= 0:
        return {'raw_fraction': None, 'aggregate_fraction': None, 'anomalies': [], 'valid': False}
    raw = quantity / target
    anomalies = [{'code': 'negative_net_quantity', 'quantity': number(quantity)}] if raw < 0 else []
    if raw > 1:
        anomalies.append({'code': 'above_target', 'excess_quantity': number(quantity - target)})
    return {'raw_fraction': raw, 'aggregate_fraction': max(Decimal(0), min(Decimal(1), raw)),
        'anomalies': anomalies, 'valid': raw >= 0}


def weighted(rows):
    total = sum((r['weight'] for r in rows), Decimal(0))
    known = [r for r in rows if r['progress']['valid']]
    coverage = sum((r['weight'] for r in known), Decimal(0))
    partial = sum((r['weight'] * r['progress']['aggregate_fraction'] for r in known), Decimal(0)) / coverage if coverage else None
    return {'actual_fraction': partial if total and coverage == total else None, 'known_subscope_fraction': partial,
        'known_weight': coverage, 'total_weight': total, 'coverage_fraction': coverage / total if total else None}


class ProgressMetricsService:
    @staticmethod
    async def compute(db, *, project_id, as_of, scope_key='project', fact_cutoff=None):
        basis = await ProgressBasisService.active(db, project_id=project_id, scope_key=scope_key, as_of=as_of, fact_cutoff=fact_cutoff)
        tasks = (await db.execute(select(WorkTask).where(WorkTask.project_id == project_id).order_by(WorkTask.id))).scalars().all()
        async def quantities(day):
            snapshot = await OpeningStatisticsService.snapshot(db, project_id=project_id, as_of=day, fact_cutoff=fact_cutoff)
            result = {}
            for q in snapshot['quantity_totals']:
                if q.get('metric_code') != 'quantity':
                    continue
                key = (q['work_task_id'], normalize_unit(q['unit']))
                value = q.get('cumulative_quantity') if snapshot['basis'] == 'opening_plus_net_actual' else q.get('net_quantity')
                if value is None:
                    result[key] = None
                elif key not in result or result[key] is not None:
                    result[key] = result.get(key, Decimal(0)) + Decimal(str(value))
            return result, snapshot
        current_quantities, facts = await quantities(as_of)
        result = {'project_id': str(project_id), 'scope_key': scope_key, 'as_of': as_of.isoformat(),
            'fact_cutoff': fact_cutoff.isoformat() + 'Z' if fact_cutoff else None, 'basis': basis_dict(basis) if basis else None,
            'level': 'L0', 'actual_percent': None, 'planned_percent': None, 'gap_pp': None,
            'comparison_as_of': None, 'comparison_actual_percent': None, 'known_subscope_percent': None,
            'coverage_percent': None, 'tasks': [], 'data_gaps': [], 'opening_ids': facts.get('opening_ids', []),
            'excluded_demo_synthetic_ids': facts.get('excluded_demo_synthetic_ids', []), 'basis_kind': 'physical_work',
            'value_report_blocked': False, 'rules_version': 'physical-progress-v1'}
        if not basis:
            result['data_gaps'].append('physical_weight_basis_missing')
            for task in tasks:
                config = await task_config_at(db, task, fact_cutoff, exact_numbers=True)
                if config is None:
                    result['data_gaps'].append(f'task_configuration_at_cutoff_unknown:{task.id}')
                    continue
                target = Decimal(str(config['target_quantity'])) if config.get('target_quantity') is not None else None
                quantity = current_quantities.get((str(task.id), normalize_unit(config['unit'])))
                progress = task_progress(quantity, target)
                if progress['valid']:
                    result['level'] = 'L1'
                result['tasks'].append({'work_task_id': str(task.id), 'unit': config['unit'], 'target_quantity': number(target),
                    'quantity': number(quantity), 'raw_percent': number(progress['raw_fraction'] * 100) if progress['raw_fraction'] is not None else None,
                    'anomalies': progress['anomalies'], 'weight': None})
            return result
        weights = (await db.execute(select(TaskProgressWeight).where(TaskProgressWeight.basis_id == basis.id).order_by(TaskProgressWeight.work_task_id))).scalars().all()
        points = (await db.execute(select(PlanQuantityPoint).where(PlanQuantityPoint.basis_id == basis.id,
            PlanQuantityPoint.point_date <= as_of))).scalars().all()
        weighted_rows = []
        for weight in weights:
            quantity = current_quantities.get((str(weight.work_task_id), weight.unit))
            target = Decimal(weight.target_quantity) if weight.target_quantity is not None else None
            progress = task_progress(quantity, target)
            weighted_rows.append({'weight': Decimal(weight.weight), 'progress': progress})
            result['tasks'].append({'work_task_id': str(weight.work_task_id), 'unit': weight.unit, 'target_quantity': number(target),
                'quantity': number(quantity), 'weight': weight.weight, 'source_ref': weight.source_ref,
                'raw_percent': number(progress['raw_fraction'] * 100) if progress['raw_fraction'] is not None else None,
                'aggregate_percent': number(progress['aggregate_fraction'] * 100) if progress['aggregate_fraction'] is not None else None,
                'anomalies': progress['anomalies']})
            if quantity is None or target is None:
                result['data_gaps'].append(f'task_quantity_or_target_unknown:{weight.work_task_id}')
            if not progress['valid'] and quantity is not None and quantity < 0:
                result['data_gaps'].append(f'negative_net_quantity:{weight.work_task_id}')
        aggregate = weighted(weighted_rows)
        actual = aggregate['actual_fraction']
        if basis.scope_kind == 'project':
            weighted_ids = {str(w.work_task_id) for w in weights}
            unweighted = [str(t.id) for t in tasks if str(t.id) not in weighted_ids and (not fact_cutoff or not t.created_at or t.created_at <= fact_cutoff)]
            if unweighted:
                actual = None
                result['data_gaps'].append('project_scope_has_unweighted_tasks')
                result['unweighted_task_ids'] = unweighted
        result.update(level='L2', actual_percent=number(actual * 100) if actual is not None else None,
            known_subscope_percent=number(aggregate['known_subscope_fraction'] * 100) if aggregate['known_subscope_fraction'] is not None else None,
            coverage_percent=number(aggregate['coverage_fraction'] * 100) if aggregate['coverage_fraction'] is not None else None,
            known_weight=number(aggregate['known_weight']), total_weight=number(aggregate['total_weight']))
        by_task = {str(w.work_task_id): {p.point_date: p for p in points if p.work_task_id == w.work_task_id} for w in weights}
        common_dates = set.intersection(*(set(v) for v in by_task.values())) if by_task else set()
        if not common_dates or any(w.target_quantity is None for w in weights):
            result['level'] = 'L1'
            result['weighted_scope_available'] = True
            result['data_gaps'].append('authoritative_common_plan_point_missing')
            return result
        comparison = max(common_dates)
        compared, _ = (current_quantities, facts) if comparison == as_of else await quantities(comparison)
        comparison_rows, planned = [], Decimal(0)
        for w in weights:
            target = Decimal(w.target_quantity); amount = Decimal(w.weight)
            point = by_task[str(w.work_task_id)][comparison]
            planned += amount * Decimal(point.cumulative_planned_quantity) / target
            comparison_rows.append({'weight': amount, 'progress': task_progress(compared.get((str(w.work_task_id), w.unit)), target)})
        comparison_actual = weighted(comparison_rows)['actual_fraction']
        result['comparison_as_of'] = comparison.isoformat()
        result['planned_percent'] = number(planned / aggregate['total_weight'] * 100)
        result['comparison_actual_percent'] = number(comparison_actual * 100) if comparison_actual is not None else None
        if comparison_actual is not None and 'project_scope_has_unweighted_tasks' not in result['data_gaps']:
            result['gap_pp'] = number(comparison_actual * 100 - planned / aggregate['total_weight'] * 100)
        result['comparison_basis'] = 'exact_confirmed_plan_date' if comparison == as_of else 'latest_complete_confirmed_plan_date_with_same_date_actuals'
        result['plan_source_refs'] = [by_task[str(w.work_task_id)][comparison].source_ref for w in weights]
        return result
