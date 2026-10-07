"""合成隔离HTTP：草稿不生效，独立审批、版本冲突和历史价格保留。"""
import asyncio
from sqlalchemy import select
from app.models.user import User, UserRole
from app.models.fact_ledger import ActualEntry
from tests.test_archive_http_roundtrip import _run_http


def test_configuration_approval_and_history(monkeypatch, tmp_path):
    async def scenario(request, photo, create_log, submit, approve, observed, factory):
        log = await create_log(image_ids=[(await photo())['id']])
        await approve(log)
        detail = await request('manager', 'GET', f"/daily-logs/{log['id']}")
        task_id = detail['work_task_id']
        report = await request('manager', 'POST', '/reports/monthly/generate',
            json={'project_id': detail['project_id'], 'month': '2026-10'})
        frozen_report = await request('manager', 'POST', f"/reports/monthly/{report['id']}/submit")
        path = f'/tasks/{task_id}/configuration-changes'
        payload = {'task': {'unit_price': '3.50', 'reason': '合成价格修订'}, 'reason': '合成价格修订'}
        async with factory() as db:
            reviewer = await db.scalar(select(User).where(User.username == 'synthetic-pm'))
            reviewer.role = UserRole.manager
            await db.commit()
        draft = await request('manager', 'POST', '/ledger' + path, json=payload)
        await request('tech', 'POST', '/ledger' + path, expected=403, raw=True, json=payload)
        async def act(role, row, action, **extra):
            return await request(role, 'POST', f"/ledger/configuration-changes/{row['id']}/transition",
                json={'expected_version': row['version'], 'action': action, **extra})
        tasks = await request('manager', 'GET', '/ledger/tasks', params={'project_id': detail['project_id']})
        assert tasks['items'][0]['unit_price'] == 2.5
        submitted = await act('manager', draft, 'submit')
        from app.models.user_project_link import UserProjectLink
        from sqlalchemy import delete
        async with factory() as db:
            reviewer = await db.scalar(select(User).where(User.username == 'synthetic-pm'))
            reviewer_id = reviewer.id
            await db.execute(delete(UserProjectLink).where(UserProjectLink.user_id == reviewer_id))
            await db.commit()
        await request('pm', 'POST', f"/ledger/configuration-changes/{draft['id']}/transition",
            expected=403, raw=True, json={'expected_version': submitted['version'], 'action': 'approve'})
        async with factory() as db:
            db.add(UserProjectLink(user_id=reviewer_id, project_id=detail['project_id']))
            await db.commit()
        await request('manager', 'POST', f"/ledger/configuration-changes/{draft['id']}/transition",
            expected=403, raw=True, json={'expected_version': submitted['version'], 'action': 'approve'})
        rejected = await act('pm', submitted, 'reject', note='请复核单价')
        assert rejected['status'] == 'rejected'
        edited = await act('manager', rejected, 'edit', payload=payload)
        submitted = await act('manager', edited, 'submit')
        from app.core.time_utils import utcnow_naive
        historical_cutoff = utcnow_naive()
        applied = await act('pm', submitted, 'approve')
        assert applied['status'] == 'applied'
        await request('pm', 'POST', f"/ledger/configuration-changes/{draft['id']}/transition",
            expected=409, raw=True, json={'expected_version': submitted['version'], 'action': 'approve'})
        tasks = await request('manager', 'GET', '/ledger/tasks', params={'project_id': detail['project_id']})
        assert tasks['items'][0]['unit_price'] == 3.5
        await request('manager', 'PATCH', f'/ledger/tasks/{task_id}', expected=409, raw=True,
            json={'unit_price': 9, 'reason': '不能绕过审批'})
        async with factory() as db:
            entry = await db.scalar(select(ActualEntry).where(ActualEntry.source_log_id == log['id']))
            assert float(entry.unit_price) == 2.5
            from app.services.task_configuration_service import task_config_at
            from app.models.fact_ledger import WorkTask
            historical = await task_config_at(db, await db.get(WorkTask, task_id), historical_cutoff)
            assert historical['unit_price'] == 2.5
        after_report = await request('manager', 'GET', f"/reports/monthly/{report['id']}")
        assert after_report['ledger_snapshot'] == frozen_report['ledger_snapshot']
        history = await request('manager', 'GET', '/ledger' + path)
        assert [e['action'] for e in history[0]['events']] == ['create', 'submit', 'reject', 'edit', 'submit', 'approve']
        # 两份基于同一生效版本的草稿，第二份不能覆盖第一份生效结果。
        first = await request('manager', 'POST', '/ledger' + path, json=payload)
        second = await request('manager', 'POST', '/ledger' + path, json=payload)
        first = await act('manager', first, 'submit')
        second = await act('manager', second, 'submit')
        await act('pm', first, 'approve')
        await request('pm', 'POST', f"/ledger/configuration-changes/{second['id']}/transition",
            expected=409, raw=True, json={'expected_version': second['version'], 'action': 'approve'})
    asyncio.run(_run_http(monkeypatch, tmp_path, scenario))


def test_mapping_drafts_validate_and_preserve_replaced_versions(monkeypatch, tmp_path):
    from pathlib import Path
    import uuid
    async def scenario(request, photo, create_log, submit, approve, observed, factory):
        log = await create_log(image_ids=[(await photo())['id']])
        await approve(log)
        detail = await request('manager', 'GET', f"/daily-logs/{log['id']}")
        task_id = detail['work_task_id']
        params = {'project_id': detail['project_id']}
        async with factory() as db:
            reviewer = await db.scalar(select(User).where(User.username == 'synthetic-pm'))
            reviewer.role = UserRole.manager
            await db.commit()
        await request('manager', 'POST', '/p6/imports', expected=201, data=params,
            files={'file': ('synthetic.xer', (Path(__file__).parent / 'fixtures/leki_sample.xer').read_bytes(), 'application/octet-stream')})
        plans = await request('manager', 'GET', '/p6/tasks', params=params)
        path = f'/ledger/tasks/{task_id}/configuration-changes'
        async def publish(payload):
            row = await request('manager', 'POST', path, json=payload)
            url = f"/ledger/configuration-changes/{row['id']}/transition"
            row = await request('manager', 'POST', url, json={'action': 'submit', 'expected_version': row['version']})
            return await request('pm', 'POST', url, json={'action': 'approve', 'expected_version': row['version']})
        await publish({'mapping': {'p6_task_id': plans[0]['id'], 'allocation_ratio': '0.6'}, 'reason': '合成映射'})
        before = await request('manager', 'GET', '/ledger/tasks', params=params)
        old = before['items'][0]['plans'][0]['mapping_id']
        # 超分配以及未知作业不得部分保存量价。
        await request('manager', 'POST', path, expected=409, raw=True, json={
            'task': {'unit_price': 9, 'reason': '事务失败不生效'},
            'mapping': {'p6_task_id': plans[1]['id'], 'allocation_ratio': '0.6'}, 'reason': '超分配'})
        await request('manager', 'POST', path, expected=409, raw=True,
            json={'task': {'unit': 't', 'reason': '已有实绩不能换单位'}, 'reason': '错误单位'})
        await request('manager', 'POST', path, expected=404, raw=True,
            json={'mapping': {'p6_task_id': str(uuid.uuid4()), 'allocation_ratio': 1}, 'reason': '未知作业'})
        after = await request('manager', 'GET', '/ledger/tasks', params=params)
        assert after['items'][0]['unit_price'] == 2.5
        await publish({'remove_mapping_id': old,
            'mapping': {'p6_task_id': plans[1]['id'], 'allocation_ratio': 1}, 'reason': '替换关联保留历史'})
        from app.models.fact_ledger import TaskPlanMapping
        async with factory() as db:
            previous = await db.get(TaskPlanMapping, old)
            assert previous.is_active is False and previous.superseded_at is not None
        versions = await request('manager', 'GET', path)
        assert len(versions) == 2
        assert all(row['status'] == 'applied' for row in versions)
    asyncio.run(_run_http(monkeypatch, tmp_path, scenario))
