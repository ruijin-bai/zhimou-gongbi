"""Actual capture→diary→independent approval→ledger, with isolated persisted state."""
import asyncio
from contextlib import asynccontextmanager
from datetime import date, datetime
from decimal import Decimal
import uuid

import pytest
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
from app.models import Base, Project, User, UserRole, Workpoint, WorkTask, ActualEntry, DailyLog, SiteImage
from app.models.capture_record import CaptureRecord, CaptureItem, CaptureRevision, CaptureRequestReceipt
from app.models.user_project_link import UserProjectLink
from app.core.exceptions import ConflictException, ForbiddenException, ValidationException
from app.schemas.capture_record import CaptureCreate, CaptureAction, CapturePatch, CaptureMap
from app.services.capture_service import CaptureService
from app.services.daily_log_service import DailyLogService
from app.services.ledger_statistics_service import LedgerStatisticsService


@asynccontextmanager
async def scenario():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    session = async_sessionmaker(engine, expire_on_commit=False)
    async with session() as db:
        project = Project(name="Isolated capture", code=uuid.uuid4().hex, timezone="Africa/Lagos", data_environment="production")
        other = Project(name="Other", code=uuid.uuid4().hex)
        author = User(username=uuid.uuid4().hex, full_name="Author", password_hash="test", role=UserRole.technician)
        manager = User(username=uuid.uuid4().hex, full_name="Reviewer", password_hash="test", role=UserRole.project_manager)
        viewer = User(username=uuid.uuid4().hex, full_name="Viewer", password_hash="test", role=UserRole.viewer)
        db.add_all([project, other, author, manager, viewer])
        await db.flush()
        for user in (author, manager, viewer):
            db.add(UserProjectLink(user_id=user.id, project_id=project.id))
        point = Workpoint(project_id=project.id, name="Fill")
        foreign = Workpoint(project_id=other.id, name="Foreign")
        db.add_all([point, foreign]); await db.flush()
        task = WorkTask(project_id=project.id, workpoint_id=point.id, process_code="FILL", unit="m3", unit_price=10, currency="USD")
        wrong = WorkTask(project_id=other.id, workpoint_id=foreign.id, process_code="FOREIGN", unit="m3")
        db.add_all([task, wrong]); await db.flush()
        yield db, project, author, manager, viewer, task, wrong
    await engine.dispose()


def input_for(project, items, **extra):
    return CaptureCreate(project_id=project.id, client_record_id=uuid.uuid4().hex,
        occurrence_date=date(2026, 10, 1), items=items, **extra)


def action(record, indices=None, **extra):
    return CaptureAction(expected_version=record["version"], request_id=uuid.uuid4().hex,
        selected_item_ids=[record["items"][i]["id"] for i in indices or range(len(record["items"]))], **extra)


def test_single_submit_without_photo_goes_through_original_independent_review():
    async def run():
        async with scenario() as (db, project, author, manager, viewer, task, _):
            data = input_for(project, [{"kind": "quantity_report", "description": "Fill completed", "quantity": "80", "unit": "m3", "work_task_id": task.id}])
            record = await CaptureService.create(db, data, author)
            assert record["source_kind"] == "real_capture" and record["image_ids"] == []
            assert (await CaptureService.create(db, data, author))["id"] == record["id"]
            request = action(record)
            result = await CaptureService.act(db, record["id"], request, author)
            assert result["items"][0]["state"] == "pending_review"
            assert await CaptureService.act(db, record["id"], request, author) == result  # response lost
            assert (await db.execute(select(func.count()).select_from(DailyLog))).scalar() == 1
            assert (await db.execute(select(func.count()).select_from(ActualEntry))).scalar() == 0
            log_id = result["items"][0]["daily_log_id"]
            with pytest.raises(ForbiddenException, match="自己"):
                await DailyLogService.approve_daily_log(log_id, str(author.id), db)
            approved = await DailyLogService.approve_daily_log(log_id, str(manager.id), db)
            assert approved["actual_state"] == "published"
            snap = await LedgerStatisticsService.snapshot(db, project_id=str(project.id))
            assert snap["total_amount"] == Decimal("800.00")
            assert snap["actuals"][0]["net_quantity"] == Decimal("80.000")
            assert snap["image_ids"] == []
            log = await db.get(DailyLog, log_id)
            assert log.created_by == author.id and log.approved_by == manager.id
            assert log.capture_item_id is not None and log.capture_policy_version == "low-burden-v1"
            assert log.personnel_count is None and log.machinery_count is None
            summary = await CaptureService.view(db, await CaptureService.load(db, record["id"], viewer), summary=True)
            assert "raw_text" not in summary and "confirmation_snapshot" not in summary["items"][0]
    asyncio.run(run())


def test_unmatched_quantity_and_note_accepted_without_fake_tasks_then_backend_association():
    async def run():
        async with scenario() as (db, project, author, manager, viewer, task, _):
            record = await CaptureService.create(db, input_for(project, [
                {"kind": "quantity_report", "description": "Completed 0", "quantity": "0", "unit": "m3"},
                {"kind": "activity_note", "description": "Work paused by rain"},
                {"kind": "safety_clue", "description": "Slope crack; review needed"}]), author)
            result = await CaptureService.act(db, record["id"], action(record), author)
            assert [item["state"] for item in result["items"]] == ["pending_mapping", "submitted_note", "pending_clue"]
            assert result["items"][0]["quantity"] == "0.000" and result["items"][1]["quantity"] is None
            assert (await db.execute(select(func.count()).select_from(DailyLog))).scalar() == 0
            mapping = CaptureMap(expected_record_version=result["version"], request_id=uuid.uuid4().hex, work_task_id=task.id)
            with pytest.raises(ForbiddenException):
                await CaptureService.map_item(db, result["items"][0]["id"], mapping, author)
            mapped = await CaptureService.map_item(db, result["items"][0]["id"], mapping, manager)
            assert mapped["items"][0]["state"] == "pending_review"
            assert await CaptureService.map_item(db, result["items"][0]["id"], mapping, manager) == mapped
            approved = await DailyLogService.approve_daily_log(mapped["items"][0]["daily_log_id"], str(manager.id), db)
            assert approved["actual_entry_id"] is not None
            snap = await LedgerStatisticsService.snapshot(db, project_id=str(project.id))
            assert snap["actuals"][0]["net_quantity"] == Decimal("0.000")
    asyncio.run(run())


def test_partial_submit_preserves_drafts_and_revision_conflicts_and_receipt_content():
    async def run():
        async with scenario() as (db, project, author, manager, viewer, task, _):
            data = input_for(project, [{"kind": "activity_note", "description": "One"}, {"kind": "activity_note", "description": "Two"}])
            record = await CaptureService.create(db, data, author)
            changed = data.model_copy(update={"raw_text": "different"})
            with pytest.raises(ConflictException):
                await CaptureService.create(db, changed, author)
            request = action(record, [0])
            result = await CaptureService.act(db, record["id"], request, author)
            assert result["status"] == "partially_committed" and result["items"][1]["state"] == "draft"
            with pytest.raises(ConflictException):
                await CaptureService.act(db, record["id"], request.model_copy(update={"selected_item_ids": [uuid.UUID(result['items'][1]['id'])]}), author)
            with pytest.raises(ConflictException):
                await CaptureService.patch(db, record["id"], CapturePatch(expected_version=1, raw_text="stale"), author)
            patch = CapturePatch(expected_version=result["version"], items=[{"id": result["items"][1]["id"], "kind": "activity_note", "description": "Changed by human"}])
            revised = await CaptureService.patch(db, record["id"], patch, author)
            final = await CaptureService.act(db, record["id"], action(revised, [1]), author)
            assert final["status"] == "committed"
            revisions = list((await db.execute(select(CaptureRevision).where(CaptureRevision.record_id == record['id']).order_by(CaptureRevision.version))).scalars())
            assert [row.action for row in revisions] == ["create", "submit", "edit", "submit"]
            assert revisions[0].snapshot["items"][1]["description"] == "Two"
    asyncio.run(run())


def test_cross_project_item_batch_is_atomic_and_mismatched_units_await_mapping():
    async def run():
        async with scenario() as (db, project, author, manager, viewer, task, wrong):
            record = await CaptureService.create(db, input_for(project, [
                {"kind": "quantity_report", "description": "First", "quantity": "80", "unit": "m3", "work_task_id": task.id},
                {"kind": "quantity_report", "description": "Second", "quantity": "10", "unit": "t", "work_task_id": task.id}]), author)
            request = action(record, items=[{"id": record['items'][1]['id'], "kind": "quantity_report", "description": "Bad scope", "quantity": "10", "unit": "m3", "work_task_id": wrong.id}])
            with pytest.raises(ForbiddenException):
                await CaptureService.act(db, record["id"], request, author)
            current = await CaptureService.view(db, await CaptureService.load(db, record["id"], author))
            assert current["version"] == 1 and all(item['state'] == 'draft' for item in current['items'])
            assert (await db.execute(select(func.count()).select_from(DailyLog))).scalar() == 0
            assert (await db.execute(select(func.count()).select_from(CaptureRequestReceipt))).scalar() == 0
            result = await CaptureService.act(db, record["id"], action(current), author)
            assert result['items'][1]['state'] == 'pending_mapping'
            assert result['items'][1]['quantity'] == '10.000' and result['items'][1]['unit'] == 't'
    asyncio.run(run())


def test_optional_attachment_project_and_local_day_and_viewer_privacy():
    async def run():
        async with scenario() as (db, project, author, manager, viewer, task, wrong):
            image = SiteImage(project_id=project.id, file_path="isolated", uploaded_by=author.id,
                capture_time=datetime(2026, 9, 30, 23, 30))  # Oct 1 in Lagos
            foreign = SiteImage(project_id=wrong.project_id, file_path="foreign", uploaded_by=author.id,
                capture_time=datetime(2026, 10, 1, 8))
            db.add_all([image, foreign]); await db.flush()
            with pytest.raises(ForbiddenException):
                await CaptureService.create(db, input_for(project, [{"kind": "activity_note", "description": "Note"}], image_ids=[foreign.id]), author)
            record = await CaptureService.create(db, input_for(project, [{"kind": "quantity_report", "description": "Fill", "quantity": "80", "unit": "m3", "work_task_id": task.id}], image_ids=[image.id]), author)
            result = await CaptureService.act(db, record['id'], action(record), author)
            assert result['items'][0]['daily_log_id']
            summary = await CaptureService.view(db, await CaptureService.load(db, record['id'], viewer), summary=True)
            assert summary['items'] == [] and 'raw_text' not in summary and 'image_ids' not in summary
            with pytest.raises(ForbiddenException):
                await CaptureService.act(db, record['id'], action(result), viewer)
    asyncio.run(run())


def test_commit_then_submit_updates_same_diary_and_missing_quantity_stays_note():
    async def run():
        async with scenario() as (db, project, author, manager, viewer, task, _):
            record = await CaptureService.create(db, input_for(project, [
                {"kind": "quantity_report", "description": "Unknown quantity", "work_task_id": task.id}]), author)
            committed = await CaptureService.act(db, record['id'], action(record), author, submit=False)
            log_id = committed['items'][0]['daily_log_id']
            assert committed['items'][0]['state'] == 'confirmed'
            request = action(committed, items=[{"id": committed['items'][0]['id'], "kind": "activity_note", "description": "Site inspection completed", "work_task_id": task.id}])
            submitted = await CaptureService.act(db, record['id'], request, author)
            assert submitted['items'][0]['daily_log_id'] == log_id
            assert (await db.execute(select(func.count()).select_from(DailyLog))).scalar() == 1
            approved = await DailyLogService.approve_daily_log(log_id, str(manager.id), db)
            assert approved['actual_state'] == 'not_applicable'
            assert (await LedgerStatisticsService.snapshot(db, project_id=str(project.id)))['approved_logs_without_ledger'] == []
    asyncio.run(run())


def test_later_item_transfer_failure_rolls_back_earlier_diary_and_image_assignment():
    async def run():
        async with scenario() as (db, project, author, manager, viewer, task, _):
            point = Workpoint(project_id=project.id, name='Second point')
            db.add(point); await db.flush()
            second = WorkTask(project_id=project.id, workpoint_id=point.id, process_code='SECOND', unit='m3')
            image = SiteImage(project_id=project.id, file_path='optional', uploaded_by=author.id, capture_time=datetime(2026, 10, 1, 8))
            db.add_all([second, image]); await db.flush()
            image_id = image.id
            record = await CaptureService.create(db, input_for(project, [
                {'kind': 'quantity_report', 'description': 'First', 'quantity': '80', 'unit': 'm3', 'work_task_id': task.id},
                {'kind': 'quantity_report', 'description': 'Second', 'quantity': '10', 'unit': 'm3', 'work_task_id': second.id}], image_ids=[image_id]), author)
            with pytest.raises(ValidationException, match='当前分项'):
                await CaptureService.act(db, record['id'], action(record), author)
            current = await CaptureService.view(db, await CaptureService.load(db, record['id'], author))
            assert current['version'] == 1 and all(i['state'] == 'draft' for i in current['items'])
            assert (await db.execute(select(func.count()).select_from(DailyLog))).scalar() == 0
            assert (await db.execute(select(func.count()).select_from(CaptureRequestReceipt))).scalar() == 0
            assert (await db.get(SiteImage, image_id)).workpoint_id is None
    asyncio.run(run())


def test_api_viewer_denial_and_schema_cannot_claim_source_or_author():
    from fastapi.testclient import TestClient
    from pydantic import ValidationError as SchemaValidationError
    from types import SimpleNamespace
    from app.main import app
    from app.dependencies import get_current_user
    for field in ('source_kind', 'created_by', 'human_attestation'):
        with pytest.raises(SchemaValidationError):
            CaptureCreate(project_id=uuid.uuid4(), client_record_id='x', occurrence_date='2026-10-01',
                raw_text='Note', **{field: 'real_capture'})
    user = SimpleNamespace(id=uuid.uuid4(), role=UserRole.viewer, is_active=True)
    app.dependency_overrides[get_current_user] = lambda: user
    try:
        with TestClient(app) as client:
            base = '/api/v1/capture-records'
            key = str(uuid.uuid4())
            for method, url, body in [
                ('post', base, {'project_id': key, 'client_record_id': 'x', 'occurrence_date': '2026-10-01', 'raw_text': 'note'}),
                ('patch', f'{base}/{key}', {'expected_version': 1, 'raw_text': 'edit'}),
                ('post', f'{base}/{key}/submit', {'expected_version': 1, 'request_id': 'x', 'selected_item_ids': [key]}),
                ('post', f'/api/v1/capture-items/{key}/associate', {'expected_record_version': 1, 'request_id': 'x', 'work_task_id': key})]:
                assert getattr(client, method)(url, json=body).status_code == 403
            assert client.get(f'{base}/task-candidates', params={'project_id': key}).status_code == 403
    finally:
        app.dependency_overrides.pop(get_current_user, None)


def test_candidates_are_bounded_prioritize_assigned_and_refuse_foreign_workpoint():
    async def run():
        from app.api.capture_records import task_candidates
        async with scenario() as (db, project, author, manager, viewer, task, wrong):
            task.owner_id = author.id
            for index in range(5):
                db.add(WorkTask(project_id=project.id, workpoint_id=task.workpoint_id,
                    process_code=f'OTHER-{index}', unit='m3'))
            await db.flush()
            result = await task_candidates(project.id, None, db, author)
            assert len(result.data) == 3 and result.data[0]['id'] == str(task.id)
            assert result.data[0]['assigned'] is True
            with pytest.raises(ForbiddenException):
                await task_candidates(project.id, wrong.workpoint_id, db, author)
            with pytest.raises(ForbiddenException):
                await task_candidates(wrong.project_id, None, db, author)
    asyncio.run(run())
