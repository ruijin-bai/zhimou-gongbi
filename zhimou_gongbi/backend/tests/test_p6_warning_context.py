"""Node explanations reach real warning/outbox records; synthetic independent DB only."""
import asyncio
import json
from datetime import datetime

from sqlalchemy import func, select

from app.models.warning import OutboxDelivery, Warning, WarningStatus
from app.services.p6_service import compute_variance
from app.services.p6_warning_context_service import enrich_scan
from app.services.warning_service import WarningService
from tests.test_p6_risk_explanations import AS_OF, CUTOFF, OLD, risk_world


def test_node_context_survives_scan_and_live_refresh_preserves_lifecycle():
    async def scenario(w):
        db = w['db']
        variance = await compute_variance(db, w['project'].id, str(w['plan'].id), AS_OF, fact_cutoff=CUTOFF)
        enriched = await enrich_scan(db, project_id=w['project'].id, variance=variance, cutoff=CUTOFF)
        first = await WarningService.scan_from_variance(db, project_id=str(w['project'].id), variance=enriched,
            plan_version=str(w['plan'].id), fact_cutoff=CUTOFF, live_scan=True,
            owner_map={str(w['a'].id): {'id': str(w['reviewer'].id)}})
        await db.commit()
        warnings = (await db.execute(select(Warning).where(Warning.project_id == w['project'].id))).scalars().all()
        assert first['created'] >= 1
        warning = next(row for row in warnings if row.subject_id == str(w['a'].id))
        refs = json.loads(warning.evidence_refs)
        assert refs['risk_context']['import_id'] == str(w['plan'].id)
        assert refs['risk_context']['successors'][0]['p6_task_id'] == str(w['b'].id)
        assert refs['risk_context']['successors'][0]['is_milestone'] is True
        assert refs['risk_context']['authority']['impact_days'] is None
        assert refs['risk_context']['evidence_refs']['entry_ids'] == [str(w['entries'][0].id)]
        assert '需核对后继交接' in warning.detail
        assert await db.scalar(select(func.count()).select_from(OutboxDelivery)) > 0
        count, identity = len(warnings), warning.id
        warning.status = WarningStatus.closed
        await db.commit()
        later = datetime(2026, 10, 2)
        fresh = await compute_variance(db, w['project'].id, str(w['plan'].id), AS_OF, fact_cutoff=later)
        fresh = await enrich_scan(db, project_id=w['project'].id, variance=fresh, cutoff=later)
        second = await WarningService.scan_from_variance(db, project_id=str(w['project'].id), variance=fresh,
            plan_version=str(w['plan'].id), fact_cutoff=later, live_scan=True)
        await db.commit(); await db.refresh(warning)
        assert second['created'] == 0
        assert warning.id == identity and warning.status == WarningStatus.closed and warning.round == 1
        assert warning.fact_cutoff == later
        assert await db.scalar(select(func.count()).select_from(Warning).where(Warning.project_id == w['project'].id)) == count
    asyncio.run(risk_world(scenario, entries=[('30', AS_OF, OLD)]))


def test_future_fixed_plan_cannot_create_float_or_progress_warning():
    async def scenario(w):
        w['plan'].imported_at = datetime(2026, 10, 5)
        await w['db'].commit()
        variance = await compute_variance(w['db'], w['project'].id, str(w['plan'].id), AS_OF, fact_cutoff=CUTOFF)
        out = await enrich_scan(w['db'], project_id=w['project'].id, variance=variance, cutoff=CUTOFF)
        assert all(item['risk_scan_blocked'] for item in out['items'])
        result = await WarningService.scan_from_variance(w['db'], project_id=str(w['project'].id), variance=out,
            plan_version=str(w['plan'].id), fact_cutoff=CUTOFF)
        assert result['created'] == 0
    asyncio.run(risk_world(scenario, entries=[('30', AS_OF, OLD)]))


def test_include_late_does_not_gain_historical_fixed_risk_label():
    async def scenario(w):
        variance = await compute_variance(w['db'], w['project'].id, str(w['plan'].id), AS_OF, fact_cutoff=CUTOFF, cutoff_mode='include_late')
        out = await enrich_scan(w['db'], project_id=w['project'].id, variance=variance, cutoff=CUTOFF)
        assert all('risk_context' not in item for item in out['items'])
    asyncio.run(risk_world(scenario))
