"""实际路由、逐请求事务：合成上传/审批/台账/打包/撤回；不访问业务库。"""
import asyncio
import hashlib
import io
import json
import zipfile
from datetime import date

from tests.test_archive_http_roundtrip import _run_http, DAY


def test_approval_and_correction_keep_ledger_and_export_in_sync(monkeypatch, tmp_path):
    async def scenario(request, photo, create_log, submit, approve, observed, factory):
        image = await photo()
        log = await create_log(image_ids=[image['id']])
        detail = await request('pm', 'GET', f"/daily-logs/{log['id']}")
        filters = {'project_id': detail['project_id'], 'workpoint_id': detail['workpoint_id'],
                   'date_from': DAY.isoformat(), 'date_to': DAY.isoformat()}

        async def check(expected_ids, *, cutoff=None):
            params = dict(filters)
            if cutoff:
                params['fact_cutoff'] = cutoff
            ledger = await request('manager', 'GET', '/data-assets/overview', params=params)
            response = await request('manager', 'GET', '/export/evidence-package', raw=True,
                                     params={**params, 'record_scope': 'approved_records'})
            assert response.headers['content-type'] == 'application/zip'
            assert {r['id'] for r in ledger['records']} == expected_ids
            with zipfile.ZipFile(io.BytesIO(response.content)) as package:
                manifest = json.loads(package.read('manifest.json'))
                assert {r['id'] for r in manifest['daily_logs']} == expected_ids
                assert manifest['frozen'] is False and not manifest['missing']
                for mapping in manifest['file_mapping']:
                    assert mapping['packaged']
                    assert hashlib.sha256(package.read(mapping['archive_path'])).hexdigest() == mapping['sha256']
                if expected_ids:
                    assert len([n for n in package.namelist() if n.startswith('images/')]) == 1
                    assert ledger['records'][0]['quantity_done'] == 10
                    assert ledger['records'][0]['daily_output_value'] == 25
            return ledger

        await check(set())  # 草稿不计入。
        await submit(log)
        await check(set())  # 待复核也不计入。
        await request('pm', 'POST', f"/daily-logs/{log['id']}/approve", json={'expected_version': log['version']})
        await check({log['id']})
        approved = await request('pm', 'GET', f"/daily-logs/{log['id']}")
        published = date.fromisoformat(approved['output_value_published_at'][:10])
        await check({log['id']}, cutoff=published.isoformat())
        await check(set(), cutoff=date.fromordinal(published.toordinal() - 1).isoformat())
        verified = await request('pm', 'GET', f"/daily-logs/{log['id']}/verification")
        assert verified['status'] == 'intact'
        await request('pm', 'POST', f"/daily-logs/{log['id']}/correct-approval", json={'reason': '合成闭环撤回验证'})
        await check(set())
        corrected = await request('pm', 'GET', f"/daily-logs/{log['id']}")
        assert corrected['status'] == 'returned'
        await request('manager', 'GET', '/export/evidence-package', expected=422, raw=True,
                      params={**filters, 'record_scope': 'approved_records', 'date_from': '2026-10-03', 'date_to': '2026-10-01'})
        await request('manager', 'GET', '/export/evidence-package', expected=422, raw=True,
                      params={**filters, 'fact_cutoff': published.isoformat()})
        await request('manager', 'GET', '/export/evidence-package', expected=422, raw=True,
                      params={**filters, 'record_scope': 'unknown'})
        await request('manager', 'GET', '/export/evidence-package', expected=403, raw=True,
                      params={**filters, 'project_id': 'a0000000-0000-4000-8000-000000000099'})
    asyncio.run(_run_http(monkeypatch, tmp_path, scenario))
