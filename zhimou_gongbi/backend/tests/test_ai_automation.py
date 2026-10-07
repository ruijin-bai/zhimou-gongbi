import asyncio
from tests.test_archive_http_roundtrip import _run_http
from app.ai.factory import AIServiceFactory, AIServiceUnavailable

def test_policy_approval_and_execution_guards(monkeypatch, tmp_path):
    calls = []
    class Unavailable:
        def get_provider_name(self): return 'synthetic'
        model = 'synthetic-model'
        async def recognize(self, path, metadata):
            calls.append(path)
            raise AIServiceUnavailable('合成服务不可用')
    monkeypatch.setattr(AIServiceFactory, 'get_active_provider', classmethod(lambda cls: Unavailable()))
    async def scenario(request, photo, create_log, submit, approve, observed, factory):
        image = await photo()
        log = await create_log(image_ids=[image['id']])
        detail = await request('manager', 'GET', f"/daily-logs/{log['id']}")
        pid = detail['project_id']
        path = '/ai-automation/' + pid
        payload = {'recognition_enabled': False, 'daily_draft_enabled': False, 'report_ai_enabled': False, 'max_attempts': 1, 'batch_limit': 1}
        draft = await request('manager', 'POST', path, json={'payload': payload, 'note': '合成暂停'})
        assert (await request('manager', 'GET', path))['active']['id'] is None
        async def act(role, row, action, expected=200, **extra):
            return await request(role, 'POST', f"/ai-automation/changes/{row['id']}/transition",
                expected=expected, raw=expected!=200, json={'expected_version': row['version'], 'action': action, **extra})
        submitted = await act('manager', draft, 'submit')
        await act('manager', submitted, 'approve', expected=403)
        rejected = await act('pm', submitted, 'reject', note='补充说明')
        edited = await act('manager', rejected, 'edit', payload=payload, note='修订说明')
        submitted = await act('manager', edited, 'submit')
        applied = await act('pm', submitted, 'approve')
        await act('pm', submitted, 'approve', expected=409)
        await request('manager', 'POST', '/recognition/recognize', expected=409, raw=True, json={'image_id': image['id']})
        await request('manager', 'POST', '/daily-logs/from-recognition', expected=409, raw=True,
            json={'image_ids': [image['id']], 'workpoint_id': detail['workpoint_id'], 'date': '2026-10-01', 'work_task_id': detail['work_task_id']})
        await approve(log)
        report = await request('manager', 'POST', '/reports/monthly/generate', json={'project_id': pid, 'month': '2026-10'})
        await request('manager', 'POST', f"/reports/monthly/{report['id']}/ai-narrative", expected=409, raw=True)
        assert not calls
        enabled = await request('manager', 'POST', path, json={'payload': {**payload, 'recognition_enabled': True}, 'note': '合成启用'})
        enabled = await act('manager', enabled, 'submit')
        enabled = await act('pm', enabled, 'approve')
        second = await photo()
        await request('manager', 'POST', '/recognition/recognize-batch', expected=422, raw=True, json={'image_ids': [image['id'], second['id']]})
        assert not calls
        failed_response = await request('manager', 'POST', '/recognition/recognize', expected=500, raw=True, json={'image_id': image['id']})
        assert failed_response.json()['code'] == 503  # existing handler maps all server errors to HTTP500
        state = await request('manager', 'GET', path)
        assert len(calls) == 1
        job = state['jobs'][0]
        assert job['status'] == 'failed' and job['cost_cents'] is None
        assert job['automation_reference']['id'] == enabled['id']
        await request('manager', 'POST', f"/recognition/jobs/{job['id']}/retry", expected=422, raw=True)
        assert len(calls) == 1
        assert state['connection_tested'] is False
        await request('tech', 'POST', path, expected=403, raw=True, json={'payload': payload, 'note': '无权限'})
        await request('manager', 'POST', path, expected=422, raw=True,
            json={'payload': {'auto_approve': True}, 'note': '不得自动审批'})
        from app.models.user import User
        from app.models.user_project_link import UserProjectLink
        from sqlalchemy import select, delete
        async with factory() as db:
            reviewer = await db.scalar(select(User).where(User.username == 'synthetic-pm'))
            reviewer_id = reviewer.id
            await db.execute(delete(UserProjectLink).where(UserProjectLink.user_id == reviewer_id))
            await db.commit()
        await request('pm', 'GET', path, expected=403, raw=True)
        async with factory() as db:
            db.add(UserProjectLink(user_id=reviewer_id, project_id=pid)); await db.commit()
        revised_payload = {**payload, 'recognition_enabled': True, 'daily_draft_enabled': True, 'max_attempts': 2}
        revised = await request('manager', 'POST', path, json={'payload': revised_payload, 'note': '人工核查后允许重试'})
        competing = await request('manager', 'POST', path, json={'payload': payload, 'note': '并行草稿'})
        competing = await act('manager', competing, 'submit')
        revised = await act('manager', revised, 'submit')
        revised = await act('pm', revised, 'approve')
        await act('pm', competing, 'approve', expected=409)
        from app.ai.base_provider import RecognitionElements
        class Success(Unavailable):
            async def recognize(self, path, metadata):
                calls.append(path)
                return RecognitionElements(process='合成填筑观察', ai_provider='synthetic', rationale='合成测试结果')
        monkeypatch.setattr(AIServiceFactory, 'get_active_provider', classmethod(lambda cls: Success()))
        await request('manager', 'POST', f"/recognition/jobs/{job['id']}/retry")
        state = await request('manager', 'GET', path)
        assert len(calls) == 2 and len(state['jobs']) == 2
        assert state['jobs'][0]['status'] == 'succeeded'
        assert state['jobs'][0]['automation_reference']['id'] == revised['id']
        assert state['jobs'][1]['status'] == 'failed'
        assert state['jobs'][1]['automation_reference']['id'] == enabled['id']
        await request('manager', 'POST', f"/recognition/jobs/{job['id']}/retry", expected=409, raw=True)
        assert len(calls) == 2
        generated = await request('manager', 'POST', '/daily-logs/from-recognition',
            json={'image_ids': [image['id']], 'workpoint_id': detail['workpoint_id'], 'date': '2026-10-01', 'work_task_id': detail['work_task_id']})
        generated = await request('manager', 'GET', f"/daily-logs/{generated['id']}")
        assert generated['status'] == 'draft' and generated['quantity_done'] is None
        assert generated['ai_draft_snapshot']['automation_refs'][0]['id'] == revised['id']
    asyncio.run(_run_http(monkeypatch, tmp_path, scenario, authenticated=True))
