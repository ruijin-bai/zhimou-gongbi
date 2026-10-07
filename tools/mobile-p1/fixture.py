"""Owned synthetic fixtures only; called from the isolated runner directory."""
import asyncio
import json
import os
from pathlib import Path

from app.database import Base, engine, async_session_factory
import app.models  # noqa: F401
from app.models.user import User, UserRole
from app.models.project import Project
from app.models.workpoint import Workpoint
from app.models.user_project_link import UserProjectLink
from app.models.fact_ledger import WorkTask
from app.core.security import hash_password


async def main():
    root = Path(os.environ['MOBILE_P1_ROOT']).resolve()
    assert root == Path.cwd().resolve() and root.name.startswith('mobile-p1-')
    assert not (root / '.env').exists()
    assert str(root / 'test.sqlite').replace('\\', '/') in os.environ['DATABASE_URL']
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with async_session_factory() as db:
        project = Project(name='手机P1隔离测试项目', code='MOBILE-P1')
        other = Project(name='无授权测试项目', code='MOBILE-P1-OTHER')
        actors = {}
        for name, role in [('worker', UserRole.technician), ('peer', UserRole.technician), ('reviewer', UserRole.project_manager)]:
            actors[name] = User(username='mobile-p1-' + name, full_name='合成测试-' + name,
                password_hash=hash_password('Synthetic-P1-Only-2026'), role=role)
        db.add_all([project, other, *actors.values()]); await db.flush()
        wp = Workpoint(project_id=project.id, name='隔离测试桥墩', code='P1-WP',
            node_type='inspection_batch', hierarchy_level=4, quantity_unit='m³')
        db.add(wp); await db.flush()
        task = WorkTask(project_id=project.id, workpoint_id=wp.id,
            process_code='P1', process_name='隔离测试施工任务', unit='m³', owner_id=actors['worker'].id)
        alternate = WorkTask(project_id=project.id, workpoint_id=wp.id,
            process_code='P1-OTHER', process_name='另一未完成施工任务', unit='m³', owner_id=actors['worker'].id)
        db.add_all([task, alternate])
        db.add_all([UserProjectLink(user_id=user.id, project_id=project.id) for user in actors.values()])
        from app.models.mobile_membership import MobileMembership
        db.add(MobileMembership(user_id=actors['worker'].id, project_id=project.id, unit='合成测试单位', team='合成测试班组', leader_id=actors['reviewer'].id, assignments=[{'id':str(wp.id),'duty':'合成留证职责'}]))
        from app.services.notification_service import enqueue
        await db.flush()
        for name in ['worker', 'reviewer']:
            await enqueue(db, project_id=str(project.id), event_key='synthetic-personal-' + name,
                recipient_ref=str(actors[name].id), payload={'title': '合成本人站内通知'}, deliver_in_app=True)
        await db.commit()
        (root / 'fixture.json').write_text(json.dumps({
            'project': str(project.id), 'other_project': str(other.id), 'workpoint': str(wp.id),
            'task': str(task.id), 'alternate_task': str(alternate.id), 'accounts': {name: {'id': str(user.id), 'username': user.username,
            'password': 'Synthetic-P1-Only-2026'} for name, user in actors.items()}}, ensure_ascii=False), encoding='utf-8')
    await engine.dispose()


asyncio.run(main())
