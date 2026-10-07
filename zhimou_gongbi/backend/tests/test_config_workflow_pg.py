"""Real two-connection PG races; only the owned M11 executor may run these.

Missing PG is a skip, never a successful concurrency acceptance.
"""
import asyncio
from decimal import Decimal
import importlib
import pytest
from sqlalchemy import select
from app.models.user import User
from tests.test_mainline_pg_transactions import pg_scenario, _transaction, _race


@pytest.mark.parametrize('kind', ['progress', 'approval', 'template'])
@pytest.mark.parametrize('competing_drafts', [False, True])
def test_project_configuration_pg_approval_race_has_one_winner(pg_scenario, kind, competing_drafts):
    from app.services import project_configuration as service
    from app.models.daily_log_template import DailyLogTemplate
    scenario = pg_scenario
    payload = {'progress': {'percent_gap_pp': 12}, 'approval': {},
               'template': {'name': 'Synthetic PG template', 'sections': [
                   {'key': 'content', 'label': 'Synthetic content'}]}}[kind]

    async def prepare(db):
        author = await db.get(User, scenario.reviewers[0])
        rows = []
        for _ in range(2 if competing_drafts else 1):
            row = await service.create(db, scenario.project, kind, payload, author, 'synthetic PG race')
            rows.append(await service.transition(db, row['id'], row['version'], 'submit', author))
        return rows

    async def run():
        rows = await _transaction(prepare)
        async def approve(db, row):
            reviewer = await db.get(User, scenario.reviewers[1])
            return await service.transition(db, row['id'], row['version'], 'approve', reviewer)
        results = await _race([lambda db: approve(db, rows[0]), lambda db: approve(db, rows[-1])])
        assert sum(result['ok'] for result in results) == 1
        assert next(result for result in results if not result['ok'])['code'] == 409
        winner = next(result['value'] for result in results if result['ok'])
        async def verify(db):
            applied = (await db.scalars(select(service.Rule).where(
                service.Rule.project_id == scenario.project, service.Rule.kind == kind,
                service.Rule.status == 'applied'))).all()
            assert len(applied) == 1 and str(applied[0].id) == winner['id']
            assert [event['action'] for event in applied[0].events] == ['create', 'submit', 'approve']
            assert (await service.reference(db, scenario.project, kind))['id'] == winner['id']
            if kind == 'template':
                templates = (await db.scalars(select(DailyLogTemplate).where(
                    DailyLogTemplate.project_id == scenario.project))).all()
                assert len(templates) == 1 and str(templates[0].id) == winner['id']
        await _transaction(verify)
    asyncio.run(run())


@pytest.mark.parametrize('module', ['collection_report_rules', 'ai_automation_policy'])
@pytest.mark.parametrize('competing_drafts', [False, True])
def test_project_policy_pg_approval_race_has_one_winner(pg_scenario, module, competing_drafts):
    service = importlib.import_module('app.services.' + module)
    scenario = pg_scenario

    async def prepare(db):
        author = await db.get(User, scenario.reviewers[0])
        ids = []
        for index in range(2 if competing_drafts else 1):
            row = await service.create(db, scenario.project, service.RulePayload(), author, 'synthetic concurrent approval')
            row = await service.transition(db, row['id'], row['version'], 'submit', author)
            ids.append(row)
        return ids

    async def run():
        rows = await _transaction(prepare)
        async def approve(db, row):
            reviewer = await db.get(User, scenario.reviewers[1])
            return await service.transition(db, row['id'], row['version'], 'approve', reviewer)
        results = await _race([lambda db: approve(db, rows[0]), lambda db: approve(db, rows[-1])])
        assert sum(result['ok'] for result in results) == 1
        winner = next(result['value'] for result in results if result['ok'])
        async def verify(db):
            model = service.Rule
            applied = (await db.scalars(select(model).where(model.project_id == scenario.project, model.status == 'applied'))).all()
            assert len(applied) == 1 and str(applied[0].id) == winner['id']
            assert len(applied[0].events) == 3
            assert [event['action'] for event in applied[0].events] == ['create', 'submit', 'approve']
            assert (await service.reference(db, scenario.project))['id'] == winner['id']
        await _transaction(verify)
    asyncio.run(run())


@pytest.mark.parametrize('competing_drafts', [False, True])
def test_task_quantity_pg_approval_race_has_one_winner(pg_scenario, competing_drafts):
    from app.services import task_config_workflow as service
    from app.models.task_config_change import TaskConfigChange
    from app.models.fact_ledger import WorkTask
    scenario = pg_scenario

    async def prepare(db):
        author = await db.get(User, scenario.reviewers[0])
        rows = []
        for target in ([300, 400] if competing_drafts else [300]):
            payload = service.ChangePayload(task={'target_quantity': target}, reason='synthetic concurrent quantity change')
            row = await service.create(db, scenario.task, payload, author)
            rows.append(await service.transition(db, row['id'], row['version'], 'submit', author))
        return rows

    async def run():
        rows = await _transaction(prepare)
        async def approve(db, row):
            reviewer = await db.get(User, scenario.reviewers[1])
            return await service.transition(db, row['id'], row['version'], 'approve', reviewer)
        results = await _race([lambda db: approve(db, rows[0]), lambda db: approve(db, rows[-1])])
        assert sum(result['ok'] for result in results) == 1
        winner = next(result['value'] for result in results if result['ok'])
        async def verify(db):
            task = await db.get(WorkTask, scenario.task)
            assert task.target_quantity == Decimal(str(winner['payload']['task']['target_quantity']))
            applied = (await db.scalars(select(TaskConfigChange).where(TaskConfigChange.task_id == scenario.task, TaskConfigChange.status == 'applied'))).all()
            assert len(applied) == 1 and str(applied[0].id) == winner['id']
            assert len(applied[0].events) == 3
        await _transaction(verify)
    asyncio.run(run())
