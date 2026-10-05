"""Real API in a dedicated isolated DB; optional explicitly labelled local protocol fixture."""
import asyncio
import json
import os
from pathlib import Path
import sys
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
resume = '--resume' in sys.argv
if resume:
    import re
    saved = json.loads(Path('../../.runtime/upgrade-ui.json').read_text(encoding='utf-8'))
    name = saved['database']
    if saved.get('db_port') != 55439 or not re.fullmatch(r'upgrade_ui_[a-f0-9]{32}', name):
        raise RuntimeError('Resume is restricted to the dedicated upgrade_ui test database')
else:
    name = "upgrade_ui_" + uuid.uuid4().hex
url = "postgresql+asyncpg://postgres@127.0.0.1:55439/" + name
os.environ.update(DATABASE_URL=url, ZHIMOU_JWT_SECRET=uuid.uuid4().hex + uuid.uuid4().hex,
    ZHIMOU_ENCRYPTION_KEY=uuid.uuid4().hex + uuid.uuid4().hex, SEED_DEMO_DATA="false", SEED_TEST_ACCOUNTS="false",
    AI_API_KEY="", ZHIMOU_AI_API_KEY="", AI_PROVIDER="unconfigured", OUTBOX_DISPATCH_ENABLED="false",
    HISTORICAL_IMPORT_APPLY_ENABLED="true" if '--historical-import' in sys.argv else "false",
    UPLOAD_DIR=str(Path('../../.runtime/upgrade-ui-uploads').resolve()))
Path(os.environ['UPLOAD_DIR']).mkdir(parents=True, exist_ok=True)
text_fixture = '--text-conformance' in sys.argv
if text_fixture:
    from upgrade_text_conformance import MODEL,start
    text_server=start()
    os.environ.update(AI_PROVIDER='jiaorong',AI_MODEL=MODEL,AI_API_KEY='isolated-nonsecret-conformance',
        AI_API_BASE_URL='http://127.0.0.1:8161/v1')
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
from alembic import command
from alembic.config import Config
from app.models import Project, User, Workpoint, WorkTask, UserProjectLink
from app.core.security import hash_password


async def create_database():
    engine = create_async_engine('postgresql+asyncpg://postgres@127.0.0.1:55439/postgres', isolation_level='AUTOCOMMIT')
    async with engine.connect() as conn:
        await conn.execute(text(f'CREATE DATABASE "{name}"'))
    await engine.dispose()


async def fixture():
    engine = create_async_engine(url)
    session = async_sessionmaker(engine, expire_on_commit=False)
    async with session() as db:
        project = Project(name='隔离软件验收项目（合成输入）', code='UPGRADE-ISOLATED', timezone='Africa/Lagos', data_environment='legacy_unknown')
        users = [User(username='upgrade-' + role, full_name='Isolated ' + role,
            password_hash=hash_password('isolated-test-only'), role=role) for role in ('technician', 'manager', 'viewer')]
        db.add_all([project, *users]); await db.flush()
        for user in users:
            db.add(UserProjectLink(user_id=user.id, project_id=project.id))
        point = Workpoint(project_id=project.id, name='隔离填筑部位', location='K1+200', quantity_unit='m3')
        db.add(point); await db.flush()
        task = WorkTask(project_id=project.id, workpoint_id=point.id, process_code='FILL', process_name='隔离填筑任务',
            owner_id=users[0].id, unit='m3', unit_price=10, currency='USD', target_quantity=100, source_kind='synthetic')
        db.add(task); await db.commit()
        result = {'database': name, 'db_port': 55439, 'api_port': 8160, 'project_id': str(project.id),
            'task_id': str(task.id), 'users': {user.role.value if hasattr(user.role, 'value') else user.role: str(user.id) for user in users},
            'business_database_modified': False, 'fixture': 'synthetic test records; no historical or business inputs'}
        result['text_conformance_fixture']=text_fixture
    await engine.dispose()
    output = Path('../../.runtime/upgrade-ui.json')
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(result, ensure_ascii=False), flush=True)


if __name__ == '__main__':
    if not resume:
        asyncio.run(create_database())
        command.upgrade(Config('alembic.ini'), 'head')
        asyncio.run(fixture())
    else:
        print(json.dumps({'resume_isolated_database':name, 'port':55439, 'migration_or_seed_run':False}), flush=True)
    import uvicorn
    uvicorn.run('app.main:app', host='127.0.0.1', port=8160, log_level='warning')
