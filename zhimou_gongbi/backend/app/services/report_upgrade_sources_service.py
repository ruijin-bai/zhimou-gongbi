"""Freeze upgrade inputs by their immutable identities, with parent project guards."""
from sqlalchemy import select, or_
from app.models.historical_value import HistoricalImportBatch, HistoricalPeriodValue, OpeningBalance, OpeningTaskQuantity
from app.models.progress_basis import ProgressBasisVersion, TaskProgressWeight, PlanQuantityPoint
from app.models.capture_record import CaptureItem, CaptureRecord, CaptureRevision
from app.models.ai_run import AIRun
from app.models.image_clue import ImageClueDecision
from app.core.exceptions import ValidationException

UPGRADE_MODELS = {"historical_batch": HistoricalImportBatch, "historical_period": HistoricalPeriodValue,
    "opening_balance": OpeningBalance, "opening_quantity": OpeningTaskQuantity,
    "progress_basis": ProgressBasisVersion, "progress_weight": TaskProgressWeight,
    "plan_quantity": PlanQuantityPoint, "capture_revision": CaptureRevision, "ai_run": AIRun,
    "image_clue_decision": ImageClueDecision}

# These fields record later lifecycle transitions, not the numeric/source basis
# that the report consumed. Removing them does not hide edits to source facts.
IGNORED_FIELDS = {"historical_import_batches": {"state", "activated_at", "activated_by", "preview"},
    "opening_balances": {"superseded_at"}, "progress_basis_versions": {"superseded_at"}}


async def source_project_id(db, kind, data):
    if data.get("project_id"):
        return data["project_id"]
    if kind == "opening_quantity":
        return await db.scalar(select(OpeningBalance.project_id).where(OpeningBalance.id == data.get("opening_id")))
    if kind in ("progress_weight", "plan_quantity"):
        return await db.scalar(select(ProgressBasisVersion.project_id).where(ProgressBasisVersion.id == data.get("basis_id")))
    if kind == "capture_revision":
        return await db.scalar(select(CaptureRecord.project_id).where(CaptureRecord.id == data.get("record_id")))
    return None


async def capture_upgrade_sources(db, *, project_id, as_of, fact_cutoff, value_snapshot, physical_snapshot, source_logs, source_issue_ids=()):
    from app.services.report_ledger_service import frozen_record
    records = []
    openings = list((await db.execute(select(OpeningBalance).where(OpeningBalance.project_id == project_id,
        OpeningBalance.id.in_(value_snapshot["opening_ids"])))).scalars())
    if openings:
        batch_ids = {o.batch_id for o in openings}
        batches = list((await db.execute(select(HistoricalImportBatch).where(HistoricalImportBatch.project_id == project_id,
            HistoricalImportBatch.id.in_(batch_ids)))).scalars())
        periods = list((await db.execute(select(HistoricalPeriodValue).where(HistoricalPeriodValue.project_id == project_id,
            HistoricalPeriodValue.batch_id.in_(batch_ids), HistoricalPeriodValue.kind == "value_summary",
            HistoricalPeriodValue.period_start <= as_of))).scalars())
        scope_pairs = {(o.batch_id, o.scope_key) for o in openings}
        periods = [p for p in periods if (p.batch_id, p.scope_key) in scope_pairs]
        quantities = list((await db.execute(select(OpeningTaskQuantity).where(
            OpeningTaskQuantity.opening_id.in_([o.id for o in openings])))).scalars())
        records.extend([*openings, *batches, *periods, *quantities])
    basis = (physical_snapshot or {}).get("basis")
    if basis:
        version = (await db.execute(select(ProgressBasisVersion).where(ProgressBasisVersion.id == basis["id"],
            ProgressBasisVersion.project_id == project_id))).scalar_one()
        weights = list((await db.execute(select(TaskProgressWeight).where(TaskProgressWeight.basis_id == version.id))).scalars())
        points = list((await db.execute(select(PlanQuantityPoint).where(PlanQuantityPoint.basis_id == version.id,
            PlanQuantityPoint.point_date <= as_of))).scalars())
        records.extend([version, *weights, *points])
    item_ids = [log.capture_item_id for log in source_logs if log.capture_item_id]
    if item_ids or source_issue_ids:
        record_ids = list((await db.execute(select(CaptureItem.record_id).join(CaptureRecord, CaptureRecord.id == CaptureItem.record_id)
            .where(or_(CaptureItem.id.in_(item_ids), CaptureItem.issue_id.in_(source_issue_ids)), CaptureRecord.project_id == project_id).distinct())).scalars())
        revisions = list((await db.execute(select(CaptureRevision).where(CaptureRevision.record_id.in_(record_ids),
            CaptureRevision.created_at <= fact_cutoff).order_by(CaptureRevision.record_id, CaptureRevision.version.desc()))).scalars())
        latest = {}
        for revision in revisions:
            latest.setdefault(str(revision.record_id), revision)
        records.extend(latest.values())
        ai_ids = {revision.snapshot.get('parse_run_id') for revision in latest.values() if revision.snapshot.get('parse_run_id')}
        if ai_ids:
            runs = list((await db.execute(select(AIRun).where(AIRun.id.in_(ai_ids),AIRun.project_id==project_id,
                AIRun.state=='succeeded',AIRun.finished_at<=fact_cutoff))).scalars())
            if {str(run.id) for run in runs} != ai_ids:
                raise ValidationException('已引用AI运行缺失、跨项目或超出截点，不能伪造出处')
            records.extend(runs)
    return [frozen_record(record) for record in records]
