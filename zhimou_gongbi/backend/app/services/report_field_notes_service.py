"""Frozen accepted text and image proposals, never quantities or Issue approvals."""
from sqlalchemy import select, func
from app.models.capture_record import CaptureRecord, CaptureRevision
from app.models.ai_run import AIRun
from app.models.image_clue import ImageClueDecision
from app.models.project import Project
from app.models.fact_ledger import WorkTask
from app.core.time_utils import project_day_bounds, project_date
from app.services.task_configuration_service import task_config_at

GROUPS = ('activity_notes', 'pending_text_clues', 'registered_text_clues', 'not_registered_text_clues',
          'pending_image_clues', 'registered_image_clues', 'not_registered_image_clues')


async def capture_field_notes(db, *, project_id, start_date, as_of, fact_cutoff, workpoint_id=None):
    project = await db.get(Project, str(project_id))
    notes = {'version': 'report-field-notes-v1', **{group: [] for group in GROUPS}, 'data_gaps': [],
        'basis': '人员申报发生日与截点前已受理修订；图像按AI检查受理的项目本地日期，不冒称拍摄发生日。数量/产值仍只使用其各自批准及历史期初口径。'}
    records = []; task_scopes = {}
    notes['excluded_test_sources'] = {'text_records': 0, 'image_runs': 0}
    ranked = (select(CaptureRevision.id.label('id'), func.row_number().over(
        partition_by=CaptureRevision.record_id, order_by=CaptureRevision.version.desc()).label('rank'))
        .join(CaptureRecord, CaptureRecord.id == CaptureRevision.record_id)
        .where(CaptureRecord.project_id == str(project_id), CaptureRevision.created_at <= fact_cutoff)).subquery()
    revisions = (await db.execute(select(CaptureRevision).join(ranked, ranked.c.id == CaptureRevision.id)
        .where(ranked.c.rank == 1).order_by(CaptureRevision.record_id))).scalars().all()
    for revision in revisions:
        snapshot = revision.snapshot
        day = snapshot.get('occurrence_date')
        if not day or not start_date.isoformat() <= day <= as_of.isoformat(): continue
        if project.data_environment == 'production' and snapshot.get('source_kind') in ('demo', 'synthetic'):
            notes['excluded_test_sources']['text_records'] += 1
            continue
        consumed = False
        for item in snapshot.get('items', []):
            state = item.get('state')
            group = 'activity_notes' if state == 'submitted_note' or (state == 'pending_review' and item.get('kind') == 'activity_note') else {
                'pending_clue': 'pending_text_clues', 'linked': 'registered_text_clues', 'rejected_clue': 'not_registered_text_clues'}.get(state)
            if not group: continue
            if workpoint_id:
                point = item.get('workpoint_id')
                task_id = item.get('work_task_id')
                if point is None and task_id:
                    if task_id not in task_scopes:
                        task = await db.get(WorkTask, task_id)
                        config = await task_config_at(db, task, fact_cutoff) if task and str(task.project_id) == str(project_id) else None
                        task_scopes[task_id] = (config or {}).get('workpoint_id')
                    point = task_scopes[task_id]
                if str(point) != str(workpoint_id): continue
            notes[group].append({'record_id': str(revision.record_id), 'capture_revision_id': str(revision.id),
                'capture_version': revision.version, 'item_id': item['id'], 'occurrence_date': day,
                'text': item.get('description') or '', 'state': state, 'author_id': snapshot.get('created_by'),
                'source_kind': snapshot.get('source_kind'),
                'captured_at': revision.created_at.isoformat() + 'Z', 'work_task_id': item.get('work_task_id'),
                'issue_id': item.get('issue_id'), 'disposition': item.get('clue_disposition')})
            consumed = True
        if consumed: records.append(revision)
    ai_ids = {r.snapshot['parse_run_id'] for r in records if r.snapshot.get('parse_run_id')}
    if ai_ids:
        ai = (await db.execute(select(AIRun).where(AIRun.id.in_(ai_ids), AIRun.project_id == str(project_id),
            AIRun.state == 'succeeded', AIRun.finished_at <= fact_cutoff))).scalars().all()
        if {str(row.id) for row in ai} != ai_ids:
            from app.core.exceptions import ValidationException
            raise ValidationException('已受理文字引用的AI出处缺失或超出截点')
        records.extend(ai)
    try: start, _ = project_day_bounds(start_date, project.timezone); _, end = project_day_bounds(as_of, project.timezone)
    except (ValueError, TypeError, KeyError):
        notes['data_gaps'].append('image_clue_period_timezone_unknown'); return notes, records
    runs = (await db.execute(select(AIRun).where(AIRun.project_id == str(project_id), AIRun.capability == 'image_clues',
        AIRun.reused_run_id.is_(None), AIRun.state == 'succeeded', AIRun.created_at >= start, AIRun.created_at < end,
        AIRun.finished_at <= fact_cutoff).order_by(AIRun.created_at, AIRun.id))).scalars().all()
    for run in runs:
        image = run.input_snapshot.get('image') or {}
        if project.data_environment == 'production' and image.get('source_kind') in ('demo', 'synthetic'):
            notes['excluded_test_sources']['image_runs'] += 1
            continue
        if workpoint_id and str(image.get('workpoint_id')) != str(workpoint_id): continue
        decisions = (await db.execute(select(ImageClueDecision).where(ImageClueDecision.run_id == run.id,
            ImageClueDecision.project_id == str(project_id), ImageClueDecision.created_at <= fact_cutoff))).scalars().all()
        by_index = {d.clue_index: d for d in decisions}; consumed = False
        for index, clue in enumerate((run.output or {}).get('clues', [])):
            decision = by_index.get(index)
            group = 'pending_image_clues' if decision is None else 'registered_image_clues' if decision.decision == 'confirm' else 'not_registered_image_clues'
            notes[group].append({'run_id': str(run.id), 'clue_index': index, 'image_id': image.get('id'),
                'image_sha256': image.get('sha256'), 'text': clue.get('description') or '',
                'source_kind': image.get('source_kind'),
                'evidence_text': clue.get('evidence_text'), 'limitations': clue.get('limitations'),
                'suggested_check': clue.get('suggested_check'), 'received_date': project_date(run.created_at, project.timezone).isoformat(),
                'received_at': run.created_at.isoformat() + 'Z', 'time_verified': False, 'location_verified': False,
                'decision_id': str(decision.id) if decision else None, 'decision': decision.decision if decision else None,
                'issue_id': str(decision.issue_id) if decision and decision.issue_id else None,
                'reason': decision.reason if decision else None, 'actor_id': str(decision.actor_id) if decision else None,
                'decided_at': decision.created_at.isoformat() + 'Z' if decision else None})
            consumed = True
        if consumed: records.extend([run, *decisions])
    return notes, records
