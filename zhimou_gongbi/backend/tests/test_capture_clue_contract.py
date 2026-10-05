"""Accepted text clue -> single Issue, original author preserved and no quantity/diary fabricated."""
import asyncio
import uuid
import pytest
from sqlalchemy import func, select
from app.models import DailyLog, ActualEntry
from app.models.issue import Issue
from app.models.capture_record import CaptureRevision
from app.core.time_utils import utcnow_naive
from app.core.exceptions import ForbiddenException, ConflictException
from app.schemas.capture_record import CaptureClueConfirm
from app.services.capture_clue_service import CaptureClueService
from app.services.capture_service import CaptureService
from tests.test_capture_contract import scenario, input_for, action


def test_clue_confirmation_preserves_source_and_replays_after_lost_result():
    async def run():
        async with scenario() as (db, project, author, manager, viewer, task, foreign):
            original = await CaptureService.create(db, input_for(project, [{'kind':'safety_clue', 'description':'human slope crack report'}], raw_text='original spoken text'), author)
            accepted = await CaptureService.act(db, original['id'], action(original), author)
            item = accepted['items'][0]
            request = CaptureClueConfirm(expected_record_version=accepted['version'], request_id=uuid.uuid4().hex, title='human slope crack report', risk_level='high')
            for denied in (viewer,):
                with pytest.raises(ForbiddenException):
                    await CaptureClueService.confirm(db, item['id'], request, denied)
            linked = await CaptureClueService.confirm(db, item['id'], request, manager)
            assert linked['items'][0]['state'] == 'linked' and linked['items'][0]['issue_id']
            assert linked['created_by'] == str(author.id) and linked['raw_text'] == accepted['raw_text']
            assert linked['occurrence_date'] == accepted['occurrence_date']
            assert linked['items'][0]['confirmation_snapshot'] == item['confirmation_snapshot']
            assert await CaptureClueService.confirm(db, item['id'], request, manager) == linked
            with pytest.raises(ConflictException):
                await CaptureClueService.confirm(db, item['id'], request.model_copy(update={'title':'different request body'}), manager)
            issue = await db.get(Issue, linked['items'][0]['issue_id'])
            assert issue.created_by == manager.id and issue.category == '安全' and issue.risk_level == 'high'
            assert issue.owner_id is issue.work_task_id is issue.discovery_image_id is None
            for model in (DailyLog, ActualEntry): assert await db.scalar(select(func.count()).select_from(model)) == 0
            assert await db.scalar(select(func.count()).select_from(Issue)) == 1
            versions = (await db.execute(select(CaptureRevision).order_by(CaptureRevision.version))).scalars().all()
            assert [v.action for v in versions] == ['create','submit','link_issue']
            assert versions[-1].actor_id == manager.id and versions[0].actor_id == author.id
            from app.services.report_upgrade_sources_service import capture_upgrade_sources
            sources = await capture_upgrade_sources(db, project_id=project.id, as_of=utcnow_naive().date(),
                fact_cutoff=utcnow_naive(), value_snapshot={'opening_ids':[]}, physical_snapshot={},
                source_logs=[], source_issue_ids=[issue.id])
            assert len(sources) == 1 and sources[0]['source_kind'] == 'capture_revision'
            assert sources[0]['data']['action'] == 'link_issue'
            assert sources[0]['data']['actor_id'] == str(manager.id)
            with pytest.raises(ConflictException):
                await CaptureClueService.confirm(db,item['id'],request.model_copy(update={'request_id':uuid.uuid4().hex}),manager)
    asyncio.run(run())


def test_foreign_context_rejected_atomically_and_quality_clue_can_be_confirmed_afterward():
    async def run():
        async with scenario() as (db, project, author, manager, viewer, task, foreign):
            original = await CaptureService.create(db, input_for(project, [{'kind':'quality_clue','description':'human concrete crack report'}]), author)
            accepted = await CaptureService.act(db, original['id'], action(original), author)
            item = accepted['items'][0]
            request = CaptureClueConfirm(expected_record_version=accepted['version'], request_id=uuid.uuid4().hex, title='quality crack', risk_level='medium', work_task_id=foreign.id)
            with pytest.raises(ForbiddenException): await CaptureClueService.confirm(db,item['id'],request,manager)
            assert await db.scalar(select(func.count()).select_from(Issue)) == 0
            current = await CaptureService.view(db, await CaptureService.load(db,original['id'],manager))
            assert current['version'] == accepted['version'] and current['items'][0]['state'] == 'pending_clue'
            linked = await CaptureClueService.confirm(db,item['id'],request.model_copy(update={'work_task_id':task.id}),author)
            issue = await db.get(Issue,linked['items'][0]['issue_id'])
            assert issue.category == '质量' and issue.work_task_id == task.id
            assert issue.created_by == author.id
    asyncio.run(run())
