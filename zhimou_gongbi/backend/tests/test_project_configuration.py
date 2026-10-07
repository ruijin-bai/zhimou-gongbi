"""Real authenticated HTTP, isolated project configuration and consumer checks."""
import asyncio
from uuid import uuid4
import pytest
from sqlalchemy import select
from app.models.user import User, UserRole
from app.models.project import Project
from app.models.user_project_link import UserProjectLink
from app.models.project_configuration import ProjectConfiguration
from app.services.project_configuration import reference
from tests.test_archive_http_roundtrip import _run_http


def test_historical_baseline_diff_survives_new_active_versions(monkeypatch, tmp_path):
    async def scenario(request, photo, create_log, submit, approve, observed, factory):
        image = await photo(); pid = image['project_id']
        path = f'/project-configuration/{pid}/progress'
        async def apply(value):
            row = await request('manager', 'POST', path, json={'payload': {'percent_gap_pp': value}, 'note': '合成历史差异'})
            for role, action in [('manager', 'submit'), ('pm', 'approve')]:
                row = await request(role, 'POST', f"/project-configuration/changes/{row['id']}/transition",
                    json={'expected_version': row['version'], 'action': action})
            return row
        first = await apply(5)
        first_read = next(row for row in (await request('manager', 'GET', path))['changes'] if row['id'] == first['id'])
        assert first_read['baseline']['status'] == 'initial'
        assert first_read['diff']['percent_gap_pp'] == {'before': None, 'after': 5}
        assert first_read['current_diff'] == {}
        second = await apply(7)
        second_read = next(row for row in (await request('manager', 'GET', path))['changes'] if row['id'] == second['id'])
        assert second_read['baseline']['id'] == first['id']
        assert second_read['diff'] == {'percent_gap_pp': {'before': 5, 'after': 7}}
        assert second_read['current_diff'] == {}
        await apply(9)
        rows = {row['id']: row for row in (await request('manager', 'GET', path))['changes']}
        assert rows[first['id']]['diff'] == first_read['diff']
        assert rows[second['id']]['diff'] == second_read['diff']
        assert rows[second['id']]['current_diff'] == {'percent_gap_pp': {'before': 9, 'after': 7}}
        assert rows[second['id']]['events'] == second_read['events']
        # A legacy/corrupt cross-kind reference is unknown, not a fabricated empty diff.
        foreign_kind = await request('manager', 'POST', f'/project-configuration/{pid}/approval',
            json={'payload': {}, 'note': '合成不可用基线'})
        async with factory() as db:
            item = await db.get(ProjectConfiguration, second['id'])
            item.base_id = __import__('uuid').UUID(foreign_kind['id'])
            await db.commit()
        unavailable = next(row for row in (await request('manager', 'GET', path))['changes'] if row['id'] == second['id'])
        assert unavailable['baseline']['status'] == 'unavailable'
        assert unavailable['diff'] is None
        assert unavailable['current_diff'] == rows[second['id']]['current_diff']
    asyncio.run(_run_http(monkeypatch, tmp_path, scenario, authenticated=True))


@pytest.mark.parametrize('kind,payload', [
    ('progress', {'percent_gap_pp': 5}),
    ('approval', {'daily_approver_ids': []}),
    ('template', {'name': '合成配置模板', 'sections': [{'key': 'process', 'label': '施工内容'}]}),
])
def test_configuration_http_independent_approval_reject_stale_and_consumers(monkeypatch, tmp_path, kind, payload):
    async def scenario(request, photo, create_log, submit, approve, observed, factory):
        image = await photo()
        pid = image['project_id']
        path = f'/project-configuration/{pid}/{kind}'
        original = await request('manager', 'GET', path)
        assert original['active']['id'] is None
        await request('tech', 'POST', path, json={'payload': payload, 'note': '合成越权'}, expected=403)
        await request('manager', 'POST', path, json={'payload': {**payload, 'api_key': 'synthetic-forbidden'}, 'note': '不允许密钥'}, expected=422)
        row = await request('manager', 'POST', path, json={'payload': payload, 'note': '合成配置变更'})
        assert (await request('manager', 'GET', path))['active']['id'] is None
        async def action(role, action, item, expected=200, **extra):
            return await request(role, 'POST', f"/project-configuration/changes/{item['id']}/transition",
                json={'expected_version': item['version'], 'action': action, **extra}, expected=expected)
        row = await action('manager', 'submit', row)
        await action('manager', 'approve', row, expected=403)
        await action('pm', 'reject', row, expected=422)
        rejected = await action('pm', 'reject', row, note='合成退回原因')
        await action('manager', 'edit', row, expected=409, payload=payload, note='旧版本不得修改')
        revised = await action('manager', 'edit', rejected, payload=payload, note='合成修订')
        revised = await action('manager', 'submit', revised)
        stale = await request('manager', 'POST', path, json={'payload': payload, 'note': '合成竞争草稿'})
        stale = await action('manager', 'submit', stale)
        applied = await action('pm', 'approve', revised)
        await action('pm', 'approve', stale, expected=409)
        state = await request('manager', 'GET', path)
        assert state['active']['id'] == applied['id']
        assert [e['action'] for e in applied['events']] == ['create', 'submit', 'reject', 'edit', 'submit', 'approve']
        async with factory() as db:
            historic = await reference(db, pid, kind, cutoff=__import__('datetime').datetime(2000, 1, 1))
            assert historic['id'] is None
            if kind == 'template':
                from app.services.template_service import TemplateService
                active = await TemplateService.get_active_for_project(pid, db)
                assert active['id'] == applied['id'] and active['name'] == payload['name']
                from app.schemas.daily_log_template import DailyLogTemplateUpdate
                from app.core.exceptions import ConflictException
                with pytest.raises(ConflictException):
                    await TemplateService.update_template(applied['id'], DailyLogTemplateUpdate(name='不得原地改'), db)
                with pytest.raises(ConflictException):
                    await TemplateService.delete_template(applied['id'], db)
            elif kind == 'progress':
                from app.services.warning_service import WarningService
                item = {'planned_percent': 50, 'actual_percent': 43, 'percent_gap': -7}
                date = __import__('datetime').date(2026, 10, 7)
                assert not WarningService._rules_for_item(item, as_of=date)
                assert WarningService._rules_for_item(item, as_of=date, percent_gap_pp=state['active']['payload']['percent_gap_pp'])[0][0] == 'P6_PROGRESS_BEHIND'
            # A target outside the caller's projects cannot be read or written.
            other = Project(name='合成隔离目标', code='CFG-' + uuid4().hex[:12])
            db.add(other); await db.commit(); target = str(other.id)
        await request('manager', 'GET', f'/project-configuration/{target}/{kind}', expected=403)
        if kind == 'template':
            await request('manager', 'POST', f"/project-configuration/templates/{applied['id']}/copy",
                json={'target_project_id': target, 'note': '合成复制'}, expected=403)
            async with factory() as db:
                manager = await db.scalar(select(User).where(User.role == UserRole.manager))
                db.add(UserProjectLink(user_id=manager.id, project_id=target)); await db.commit()
            copied = await request('manager', 'POST', f"/project-configuration/templates/{applied['id']}/copy",
                json={'target_project_id': target, 'note': '合成复制'})
            assert copied['status'] == 'draft' and copied['payload'] == applied['payload']
            assert copied['events'][-1]['source_id'] == applied['id']
            assert (await request('manager', 'GET', f'/project-configuration/{target}/template'))['active']['id'] is None
    asyncio.run(_run_http(monkeypatch, tmp_path, scenario, authenticated=True))


def test_approved_person_scope_is_used_by_future_diary_approval(monkeypatch, tmp_path):
    async def scenario(request, photo, create_log, submit, approve, observed, factory):
        image = await photo()
        pid = image['project_id']
        async with factory() as db:
            pm = await db.scalar(select(User).where(User.role == UserRole.project_manager))
            tech = await db.scalar(select(User).where(User.role == UserRole.technician))
            pm_id, tech_id = str(pm.id), str(tech.id)
        path = f'/project-configuration/{pid}/approval'
        await request('manager', 'POST', path, json={'payload': {'daily_approver_ids': [tech_id]}, 'note': '不得授予新权限'}, expected=422)
        row = await request('manager', 'POST', path, json={'payload': {'daily_approver_ids': [pm_id]}, 'note': '指定独立审批人'})
        for role, action in [('manager', 'submit'), ('pm', 'approve')]:
            row = await request(role, 'POST', f"/project-configuration/changes/{row['id']}/transition", json={'expected_version': row['version'], 'action': action})
        log = await create_log(image_ids=[image['id']])
        await submit(log)
        await request('manager', 'POST', f"/daily-logs/{log['id']}/approve", json={'expected_version': log['version']}, expected=403)
        approved = await request('pm', 'POST', f"/daily-logs/{log['id']}/approve", json={'expected_version': log['version']})
        assert approved['actual_entry_id'] and approved['signature']['sha256']
    asyncio.run(_run_http(monkeypatch, tmp_path, scenario, authenticated=True))
