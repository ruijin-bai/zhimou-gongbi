"""固定研判→任务→账本来源；真实ASGI与合成内存SQLite，无种子或业务库。"""
import asyncio
import json
from decimal import Decimal
from datetime import date, datetime
from uuid import uuid4

import httpx
from fastapi import FastAPI
from app.api import fact_ledger, p6
from app.core.exceptions import AppException, app_exception_handler
from app.dependencies import get_current_user, get_db
from tests.test_p6_risk_explanations import risk_world


def run(check):
    async def scenario(w):
        application = FastAPI()
        application.include_router(fact_ledger.router, prefix='/api/v1/ledger')
        application.include_router(p6.router, prefix='/api/v1/p6')
        application.add_exception_handler(AppException, app_exception_handler)
        identity = {'user': w['reviewer']}
        async def user(): return identity['user']
        async def db(): yield w['db']
        application.dependency_overrides[get_current_user] = user
        application.dependency_overrides[get_db] = db
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=application), base_url='http://synthetic') as client:
            await check(w, client, identity)
    asyncio.run(risk_world(scenario, entries=[('10', date(2026, 10, 1), datetime(2026, 10, 1, 8)),
        ('-10', date(2026, 10, 1), datetime(2026, 10, 1, 12)),
        ('7', date(2026, 10, 2), datetime(2026, 10, 2, 8))]))


def scope(w, **extra):
    return {'project_id': str(w['project'].id), 'as_of': '2026-10-01', 'fact_cutoff': '2026-10-01T10:00:00Z', **extra}


def source_url(w): return f"/api/v1/ledger/tasks/{w['stable'].id}/entries"


def test_precise_handoff_has_same_quantity_and_source_rows_without_writes():
    async def check(w, client, _):
        w['statements'].clear()
        summary = await client.get('/api/v1/ledger/task-center', params=scope(w, work_task_id=str(w['stable'].id)))
        assert summary.status_code == 200, summary.text
        value = summary.json()['data']
        assert value['fact_cutoff'] == '2026-10-01T10:00:00'
        assert len(value['items']) == 1 and value['items'][0]['actual_total'] == 10
        sources = (await client.get(source_url(w), params=scope(w))).json()['data']
        assert len(sources['items']) == 1 and Decimal(sources['items'][0]['quantity']) == Decimal('10')
        assert sources['items'][0]['source_log_id'] is None and sources['items'][0]['evidence_image_ids'] == []
        assert sources['items'][0]['kind'] == 'original' and sources['has_more'] is False
        assert not [s for s in w['statements'] if s.lstrip().upper().startswith(('INSERT ', 'UPDATE ', 'DELETE '))]
    run(check)


def test_published_source_revision_and_image_ids_do_not_follow_current_log():
    async def check(w, client, _):
        from app.models.daily_log import DailyLog
        log = DailyLog(project_id=w['project'].id, workpoint_id=w['stable'].workpoint_id,
            created_by=w['owner'].id, date=date(2026, 10, 1), revision_number=4)
        w['db'].add(log); await w['db'].flush()
        row = w['entries'][0]
        row.source_log_id = log.id; row.source_revision = 3
        row.evidence_image_ids = json.dumps(['synthetic-frozen-image-reference'])
        await w['db'].commit()
        w['statements'].clear()
        response = await client.get(source_url(w), params=scope(w, fact_cutoff='2026-10-01T12:00:00+02:00'))
        value = response.json()['data']
        assert value['fact_cutoff'] == '2026-10-01T10:00:00'
        assert value['items'][0]['source_revision'] == 3 and value['items'][0]['source_log_id'] == str(log.id)
        assert value['items'][0]['evidence_image_ids'] == ['synthetic-frozen-image-reference']
        assert not [s for s in w['statements'] if s.lstrip().upper().startswith(('INSERT ', 'UPDATE ', 'DELETE '))]
    run(check)


def test_date_cutoff_retains_signed_correction_and_occurrence_excludes_future():
    async def check(w, client, _):
        response = await client.get(source_url(w), params=scope(w, fact_cutoff='2026-10-01'))
        value = response.json()['data']
        assert value['fact_cutoff'] == '2026-10-01T23:59:59.999999'
        assert [float(r['quantity']) for r in value['items']] == [10, -10]
        assert value['items'][1]['kind'] == 'reversal' and value['items'][1]['corrects_entry_id'] == value['items'][0]['id']
    run(check)


def test_source_pagination_is_stable_and_not_a_partial_sum():
    async def check(w, client, _):
        first = (await client.get(source_url(w), params=scope(w, fact_cutoff='2026-10-01', limit=1))).json()['data']
        second = (await client.get(source_url(w), params=scope(w, fact_cutoff='2026-10-01', limit=1, offset=1))).json()['data']
        assert first['has_more'] and not second['has_more'] and second['offset'] == 1
        assert first['items'][0]['id'] != second['items'][0]['id']
        assert 'net_quantity' not in first and 'actual_total' not in first
    run(check)


def test_missing_and_other_project_task_never_falls_back():
    async def check(w, client, identity):
        missing = await client.get('/api/v1/ledger/task-center', params=scope(w, work_task_id=str(uuid4())))
        assert missing.status_code == 200 and missing.json()['data']['items'] == []
        assert (await client.get(source_url(w), params=scope(w, project_id=str(w['other'].id)))).status_code == 403
        identity['user'] = w['admin']
        assert (await client.get(source_url(w), params=scope(w, project_id=str(w['other'].id)))).status_code == 404
    run(check)


def test_invalid_input_and_limits_are_rejected():
    async def check(w, client, _):
        for override in ({'fact_cutoff': 'not-a-date'}, {'as_of': '2026-02-30'}, {'limit': 101}, {'offset': -1}):
            assert (await client.get(source_url(w), params=scope(w, **override))).status_code == 422
        response = await client.get('/api/v1/ledger/task-center', params=[('project_id', str(w['project'].id))] + [('work_task_id', str(uuid4()))] * 201)
        assert response.status_code == 422
    run(check)


def test_returned_p6_variance_accepts_same_precise_fact_cutoff():
    async def check(w, client, _):
        response = await client.get('/api/v1/p6/variance', params=scope(w, import_id=str(w['plan'].id)))
        assert response.status_code == 200 and response.json()['code'] == 200, response.text
        value = response.json()['data']
        assert value['fact_cutoff'].startswith('2026-10-01T10:00:00')
        assert sum(float(i['actual_quantity'] or 0) for i in value['items']) == 10
    run(check)
