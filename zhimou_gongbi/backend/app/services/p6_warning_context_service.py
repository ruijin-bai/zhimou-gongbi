"""Attach readable fixed-source node implications to a P6 warning scan in one load."""
from datetime import date, datetime, timezone

from sqlalchemy import select

from app.core.ids import normalize_uuid
from app.models.p6 import P6Import, P6SourceCalendar, P6SourceRelation, P6Task
from app.services.p6_risk_service import explain


async def enrich_scan(db, *, project_id, variance, cutoff, limit=100):
    """Enrich only strict scans; the caller freezes the fact cutoff before reading variance."""
    if variance.get('cutoff_mode') != 'strict':
        return variance
    if cutoff.tzinfo is not None:
        cutoff = cutoff.astimezone(timezone.utc).replace(tzinfo=None)
    import_id = (variance.get('import') or {}).get('id')
    if not import_id:
        return variance
    with db.no_autoflush:
        plan = await db.scalar(select(P6Import).where(P6Import.project_id == project_id, P6Import.id == import_id))
        if plan is None:
            return variance
        tasks = (await db.execute(select(P6Task).where(P6Task.project_id == project_id, P6Task.import_id == plan.id))).scalars().all()
        relations = (await db.execute(select(P6SourceRelation).where(P6SourceRelation.project_id == project_id, P6SourceRelation.import_id == plan.id).order_by(P6SourceRelation.source_row_number))).scalars().all()
        calendars = (await db.execute(select(P6SourceCalendar).where(P6SourceCalendar.project_id == project_id, P6SourceCalendar.import_id == plan.id))).scalars().all()
    by_id = {normalize_uuid(task.id): task for task in tasks}
    result = {**variance, 'items': []}
    as_of = date.fromisoformat(variance['as_of'])
    known_at = plan.imported_at or plan.created_at
    from app.services.warning_service import WarningService
    for original in variance.get('items', []):
        item = dict(original)
        task = by_id.get(normalize_uuid(item.get('p6_task_id')))
        if known_at is not None and known_at <= cutoff and not WarningService._rules_for_item(item, as_of=as_of):
            result['items'].append(item)
            continue
        if task is not None:
            assessment = explain(project_id=project_id, plan=plan, task=task, item=item, tasks=tasks,
                relations=relations, calendars=calendars, as_of=as_of, cutoff=cutoff, limit=limit)
            item['risk_context'] = assessment.model_dump(mode='json')
            item['risk_scan_blocked'] = not assessment.authority.plan_known_at_cutoff
        result['items'].append(item)
    return result
