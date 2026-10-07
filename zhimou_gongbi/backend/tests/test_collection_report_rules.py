import asyncio
from tests.test_archive_http_roundtrip import _run_http

def test_rules_approval_consumers_history(monkeypatch, tmp_path):
    async def scenario(request, photo, create_log, submit, approve, observed, factory):
        old = await create_log(image_ids=[(await photo())['id']])
        detail = await request('manager', 'GET', f"/daily-logs/{old['id']}")
        pid = detail['project_id']
        path = '/collection-report-rules/' + pid
        payload = {'require_capture_time': True, 'required_daily_fields': ['images']}
        draft = await request('manager', 'POST', path, json={'payload': payload, 'note': '合成规则'})
        await request('tech', 'POST', path, expected=403, raw=True, json={'payload': payload, 'note': '无权限'})
        assert (await request('manager', 'GET', path))['active']['id'] is None
        async def act(role, row, action, expected=200, **extra):
            return await request(role, 'POST', f"/collection-report-rules/changes/{row['id']}/transition",
                expected=expected, raw=expected!=200,
                json={'expected_version': row['version'], 'action': action, **extra})
        submitted = await act('manager', draft, 'submit')
        await act('manager', submitted, 'approve', expected=403)
        rejected = await act('pm', submitted, 'reject', note='补充说明')
        edited = await act('manager', rejected, 'edit', payload=payload, note='修订说明')
        submitted = await act('manager', edited, 'submit')
        competing = await request('manager', 'POST', path, json={'payload': payload, 'note': '过期基线'})
        competing = await act('manager', competing, 'submit')
        applied = await act('pm', submitted, 'approve')
        await act('pm', submitted, 'approve', expected=409)
        await act('pm', competing, 'approve', expected=409)
        assert (await request('manager', 'GET', path))['active']['id'] == applied['id']
        import io
        from PIL import Image
        buffer = io.BytesIO()
        Image.new('RGB', (16, 16), 'blue').save(buffer, format='PNG')
        await request('tech', 'POST', '/images/upload', expected=422, raw=True,
            data={'project_id': pid, 'capture_method': 'upload'},
            files=[('files', ('synthetic.png', buffer.getvalue(), 'image/png'))])
        old_ready = await request('tech', 'GET', f"/daily-logs/{old['id']}/readiness")
        assert old_ready['rule_reference']['id'] is None
        new = await create_log()
        ready = await request('tech', 'GET', f"/daily-logs/{new['id']}/readiness")
        assert ready['rule_reference']['id'] == applied['id']
        assert '项目规则要求附现场影像' in ready['missing']
        await request('tech', 'POST', f"/daily-logs/{new['id']}/submit", expected=422, raw=True)
        await approve(old)
        report = await request('manager', 'POST', '/reports/monthly/generate', json={'project_id': pid, 'month': '2026-10'})
        assert report['ledger_snapshot']['collection_report_rules']['id'] == applied['id']
        frozen = await request('manager', 'POST', f"/reports/monthly/{report['id']}/submit")
        another = await request('manager', 'POST', path, json={'payload': {}, 'note': '后续规则'})
        another = await act('manager', another, 'submit')
        await act('pm', another, 'approve')
        historical = await request('manager', 'GET', f"/reports/monthly/{report['id']}")
        assert historical['ledger_snapshot'] == frozen['ledger_snapshot']
    asyncio.run(_run_http(monkeypatch, tmp_path, scenario))
