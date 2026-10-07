"""合成隔离项目，实际HTTP路由，逐请求独立事务；不启动真实模型。"""
import asyncio
import io
import zipfile
from pathlib import Path
import pytest
from tests.test_archive_http_roundtrip import _run_http


@pytest.mark.parametrize('kind', ['weekly', 'monthly'])
def test_uploaded_approved_actual_flows_to_frozen_report_and_export(monkeypatch, tmp_path, kind):
    async def scenario(request, photo, create_log, submit, approve, observed, factory):
        image = await photo()
        log = await create_log(image_ids=[image['id']])
        # 编制人不能自行批准；复核前不能发布实绩。
        await submit(log)
        await request('tech', 'POST', f"/daily-logs/{log['id']}/approve", expected=403,
                      json={'expected_version': log['version']}, raw=True)
        await request('pm', 'POST', f"/daily-logs/{log['id']}/approve",
                      json={'expected_version': log['version']})
        detail = await request('manager', 'GET', f"/daily-logs/{log['id']}")
        payload = {'project_id': detail['project_id']}
        payload.update({'week_start': '2026-09-28'} if kind == 'weekly' else {'month': '2026-10'})
        report = await request('manager', 'POST', f'/reports/{kind}/generate', json=payload)
        assert report['total_quantity'] == 10
        assert report['total_output_value'] == 25
        assert report['metric_version'] == 'report-ledger-v2'
        await request('manager', 'POST', f'/reports/{kind}/generate', json=payload, expected=422, raw=True)
        repeat = await request('manager', 'GET', f"/reports/{kind}/{report['id']}")
        assert repeat['id'] == report['id']
        frozen = await request('manager', 'POST', f"/reports/{kind}/{report['id']}/submit")
        assert frozen['status'] == 'submitted'
        response = await request('manager', 'GET', '/export/report-package',
                                 params={'report_id': report['id'], 'kind': kind}, raw=True)
        with zipfile.ZipFile(io.BytesIO(response.content)) as package:
            assert any(name.endswith('manifest.json') for name in package.namelist())
            assert any(name.startswith('images/') for name in package.namelist())
        # 新影像不得追加入已批准日报或改变已交付版本。
        later = await photo()
        assert later['bound_daily_log_id'] is None
        after = await request('manager', 'GET', f"/reports/{kind}/{report['id']}")
        assert after['ledger_snapshot'] == frozen['ledger_snapshot']
        assert after['total_quantity'] == 10
        # 同一实绩继续进入计划偏差、预警和独立复查，不手工插入实绩或预警。
        plan = await request('manager', 'POST', '/p6/imports', expected=201,
            data={'project_id': detail['project_id']},
            files={'file': ('synthetic.xer', (Path(__file__).parent / 'fixtures/leki_sample.xer').read_bytes(), 'application/octet-stream')})
        params = {'project_id': detail['project_id']}
        tasks = await request('manager', 'GET', '/p6/tasks', params=params)
        task = next(row for row in tasks if row['task_code'] == 'A1010')
        await request('manager', 'POST', '/ledger/plan-mappings', json={
            'work_task_id': detail['work_task_id'], 'p6_task_id': task['id'],
            'allocation_ratio': 1, 'note': '合成HTTP明确关联'})
        variance = await request('manager', 'GET', '/p6/variance',
            params={**params, 'as_of': '2026-10-01'})
        item = next(row for row in variance['items'] if row['task_code'] == 'A1010')
        assert item['actual_quantity'] == 10
        assert item['daily_log_ids'] == [log['id']]
        assert item['import_id'] == plan['id']
        assert item['status'] == 'lagging'
        scan_payload = {**params, 'as_of': '2026-10-01'}
        scan = await request('manager', 'POST', '/warnings/scan', json=scan_payload)
        assert scan['created'] > 0
        repeated = await request('manager', 'POST', '/warnings/scan', json=scan_payload)
        assert repeated['created'] == 0
        warning_list = await request('manager', 'GET', '/warnings', params=params)
        warning = next(row for row in warning_list['items'] if row['subject_id'] == task['id'])
        linked = await request('manager', 'POST', f"/warnings/{warning['id']}/issue", params=params,
            json={'expected_version': warning['version'], 'create_issue': {
                **params, 'title': '合成计划偏差核查', 'work_task_id': detail['work_task_id'],
                'workpoint_id': detail['workpoint_id'], 'daily_log_id': log['id'],
                'owner_id': detail['created_by'], 'discovery_image_id': image['id']}})
        issue = linked['issue']
        async def action(role, current, name, **values):
            return await request(role, 'POST', f"/issues/{current['id']}/transition",
                json={'action': name, 'expected_version': current['version'], **values})
        dispatched = await action('manager', issue, 'dispatch')
        await request('tech', 'POST', f"/issues/{issue['id']}/transition", expected=409, raw=True,
            json={'action': 'start', 'expected_version': issue['version']})
        started = await action('tech', dispatched, 'start')
        rectification = await photo()
        pending = await action('tech', started, 'submit_review', rectification_note='合成整改记录',
            rectification_image_id=rectification['id'])
        review = await photo('pm')
        await request('tech', 'POST', f"/issues/{issue['id']}/transition", expected=403, raw=True,
            json={'action': 'close', 'expected_version': pending['version'],
                  'review_note': '不允许自复查', 'review_image_id': review['id']})
        closed = await action('pm', pending, 'close', review_note='合成独立复查', review_image_id=review['id'])
        assert closed['status'] == 'closed'
        final_warning = await request('manager', 'GET', f"/warnings/{warning['id']}", params=params)
        assert final_warning['status'] == 'closed'
        assert final_warning['linked_issue']['id'] == issue['id']
        history = await request('manager', 'GET', f"/issues/{issue['id']}/history")
        assert any(row['action'] == 'close' for row in history)
    asyncio.run(_run_http(monkeypatch, tmp_path, scenario, authenticated=True))
