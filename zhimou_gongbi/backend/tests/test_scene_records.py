"""Synthetic authenticated HTTP: sync retry, scoped files, immutable links."""
import asyncio
import hashlib
import json
import uuid
from sqlalchemy import select
from app.models.workpoint import Workpoint
from app.models.project import Project
from tests.test_archive_http_roundtrip import _run_http

def test_scene_sync_replay_documents_diary_links_and_freeze(monkeypatch, tmp_path):
    async def scenario(request, photo, create_log, submit, approve, observed, factory):
        image = await photo()
        record_id = str(uuid.uuid4())
        data = {'project_id': image['project_id'], 'workpoint_id': image['workpoint_id'],
                'title': '合成现场记录', 'note': '仅合成资料，不是实绩', 'recorded_at': '2026-10-01T10:00:00Z',
                'record_date': '2026-10-01', 'image_ids': [image['id']]}
        content = b'%PDF-1.4\nsynthetic document\n%%EOF'
        async def sync(role='tech', rid=record_id, payload=None, expected=200):
            return await request(role,'PUT',f'/scene-records/{rid}', expected=expected, raw=expected!=200,
                data={'record':json.dumps(payload or data)},files={'files':('synthetic.pdf',content,'application/pdf')})
        first = await sync()
        assert first['images'][0]['id'] == image['id']
        assert first['documents'][0]['sha256'] == hashlib.sha256(content).hexdigest()
        assert 'path' not in first['documents'][0]
        assert (await sync())['content_sha256'] == first['content_sha256']
        await sync(payload={**data,'note':'changed'},expected=409)
        await sync('pm',expected=403)
        detail = await request('pm','GET',f'/scene-records/{record_id}')
        assert detail['id']==record_id
        original = await request('pm','GET',f'/scene-records/{record_id}/files/0',raw=True)
        assert original.content == content
        listed = await request('tech','GET','/scene-records',params={'project_id':image['project_id']})
        assert listed['total']==1
        await request('tech','DELETE',f"/images/{image['id']}",expected=403,raw=True)
        log = await create_log(image_ids=[image['id']])
        link = {'kind':'daily','target_id':log['id']}
        assert (await request('tech','POST',f'/scene-records/{record_id}/links',json=link))['links'][0]['target_id']==log['id']
        await request('tech','POST',f'/scene-records/{record_id}/links',json=link)
        lookup = await request('pm','GET','/scene-records',params={'project_id':image['project_id'],'daily_log_id':log['id']})
        assert lookup['total']==1
        await approve(log)
        # Exact retries remain readable after approval, but new references cannot enter it.
        await request('tech','POST',f'/scene-records/{record_id}/links',json=link)
        second_id=str(uuid.uuid4()); await sync(rid=second_id)
        await request('tech','POST',f'/scene-records/{second_id}/links',json=link,expected=409,raw=True)
        async with factory() as db:
            other=Project(name='合成未授权',code='SYN-SCENE-OTHER');db.add(other);await db.flush()
            wp=Workpoint(project_id=other.id,name='合成其他部位',code='SYN-OTHER-WP',node_type='subdivision');db.add(wp);await db.commit()
            pid,wid=str(other.id),str(wp.id)
        await request('tech','GET','/scene-records',params={'project_id':pid},expected=403,raw=True)
        await sync(rid=str(uuid.uuid4()),payload={**data,'project_id':pid,'workpoint_id':wid},expected=403)
        await request('tech','PUT',f'/scene-records/{uuid.uuid4()}',expected=422,raw=True,
            data={'record':json.dumps(data)},files={'files':('fake.pdf',b'not pdf','application/pdf')})
    asyncio.run(_run_http(monkeypatch,tmp_path,scenario,authenticated=True))
