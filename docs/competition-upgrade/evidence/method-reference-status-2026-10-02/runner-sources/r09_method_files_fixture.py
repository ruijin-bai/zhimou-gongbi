"""Owned synthetic external-declaration files for real inspect HTTP/UI, no model."""
from pathlib import Path
import copy
import asyncio
import hashlib
import json
import os
import sys

repo = Path(__file__).resolve().parents[1]
backend = repo / 'zhimou_gongbi/backend'
sys.path.insert(0, str(backend))
from tools.eval_protocol import FORMAL_METHODS, canonical_sha256, freeze_formal
from tools.eval_compare import compare
from tools.eval_findings import OUTPUT_CONTRACT, output_envelope

root = Path(os.environ['ZHIMOU_TEST_RUNTIME_ROOT']).resolve()
assert root.parent == repo / '.runtime' and root.name.startswith('mainline-pg-')
assert os.environ.get('ZHIMOU_TEST_SYNTHETIC_FIXTURES') == '1'
fixture = json.loads((root / 'integration-fixture.json').read_text(encoding='utf-8'))
assert fixture['owned'] is True and fixture['synthetic'] is True
assert Path(fixture['owned_root']).resolve() == root
pid, tid = fixture['project']['id'], fixture['work_task']['id']
directory = root / 'r09-inputs'
directory.mkdir()
day, cutoff = '2026-10-01', '2026-10-02T12:00:00Z'
images = [{'image_id': fixture['evidence'][kind]['id'], 'sha256': fixture['evidence'][kind]['sha256'],
    'project_id': pid, 'work_task_id': tid, 'capture_time': '2026-10-01T10:00:00Z',
    'recorded_at': '2026-10-01T11:00:00Z', 'metadata': {'part_name': '合成方法文件输入，不是现场记录'}}
    for kind in ['discovery', 'rectification']]

def source(kind, identity, authority, data, event='2026-10-01'):
    return {'source_kind': kind, 'source_id': identity, 'source_version': 1,
        'project_id': pid, 'work_task_id': tid, 'event_date': event,
        'known_at': '2026-10-01T11:00:00Z', 'authority': authority,
        'data': data, 'content_sha256': canonical_sha256(data)}

current = source('daily_log', 'r09-synthetic-current', 'saved_claim', {'personnel_count': None, 'quantity_done': None, 'status': 'draft'})
history = source('daily_log', 'r09-synthetic-history', 'approved_actual', {'status': 'submitted', 'personnel_count': 3}, '2026-09-30')
mapping = source('task_plan_mapping', fixture['mapping_id'], 'confirmed_mapping', {'p6_task_id': fixture['p6_task']['id'], 'import_id': fixture['import_id']})
plan = source('p6_task', fixture['p6_task']['id'], 'plan_reference', {'import_id': fixture['import_id'], 'planned_end': '2026-10-30', 'is_critical': True})
contexts = {method: {'project_id': pid, 'work_task_id': tid, 'as_of': day, 'fact_cutoff': cutoff,
    'image_ids': [images[0]['image_id']] if method == 'single_image' else [row['image_id'] for row in images],
    'current_evidence': [] if method == 'single_image' else [current],
    'approved_history': [history] if method == 'cross_record' else [],
    'p6_reference': [mapping, plan] if method == 'cross_record' else []} for method in FORMAL_METHODS}
samples = [{'sample_id': identity, 'split': 'test', 'images': copy.deepcopy(images), 'contexts': copy.deepcopy(contexts),
    'labels': {'personnel': label}, 'provenance': {'source_kind': 'synthetic_test', 'label_kind': 'synthetic_counterexample'}}
    for identity, label in [('r09-case-a', '3人'), ('r09-case-b', '无法判断'), ('r09-case-c', '3人')]]
first = freeze_formal(samples)
context_hash = next(row['input_context_sha256'] for row in first['queue'] if row['sample_id'] == 'r09-case-a' and row['method_id'] == 'cross_record')
ref = {key: current[key] for key in ['source_kind', 'source_id', 'source_version', 'content_sha256']}
ref.update(field_path='personnel_count', value=None)
label = {'finding_code': 'evidence_missing', 'citations': [ref]}
samples[0]['finding_labels'] = {'protocol': 'finding_labels_v1', 'label_kind': 'independent_adjudicated',
    'labeler_id': 'synthetic-labeler', 'reviewer_id': 'synthetic-other-reviewer', 'evidence_ref': 'synthetic-control-only-not-real-labels',
    'methods': {'cross_record': {'input_context_sha256': context_hash, 'findings': [label]}}}
manifest = freeze_formal(samples)
records = []
for row in manifest['queue']:
    item = {**row, 'status': 'not_run', 'prediction': None, 'execution': None}
    identity, method = row['sample_id'], row['method_id']
    if identity == 'r09-case-c' or (identity == 'r09-case-b' and method == 'cross_record'):
        records.append(item); continue
    elapsed = None if method == 'cross_record' else 0 if identity == 'r09-case-a' else 12
    item['execution'] = {'execution_id': 'declared-' + identity + '-' + method, 'run_id': 'synthetic-external-declaration',
        'adapter': 'synthetic-declared-not-actual-model', 'method_id': method, 'input_context_sha256': row['input_context_sha256'],
        'started_at': '2026-10-02T12:00:00Z', 'elapsed_ms': elapsed, 'cost_amount': None, 'currency': None,
        'output_contract': OUTPUT_CONTRACT}
    if identity == 'r09-case-a' and method == 'evidence_check':
        item.update(status='failed', error_code='controlled_provider_unavailable')
    else:
        fields = {key: '无法判断' for key in ['construction_part', 'process', 'personnel', 'machinery', 'materials', 'completion_status', 'issues']}
        fields['personnel'] = '12人' if method == 'single_image' and identity == 'r09-case-a' else '3人' if method == 'cross_record' or method == 'evidence_check' else '无法判断'
        item.update(status='completed', prediction=fields, field_citations={}, findings=[])
        if method == 'cross_record':
            finding = {**label, 'title': '合成缺项定位', 'detail': '仅检查外部文件引用和重复疑点评分，不作现场结论。', 'severity': 'warning'}
            item['findings'] = [copy.deepcopy(finding), copy.deepcopy(finding)]
            item['execution'].update(cost_amount='2', currency='NGN')
        elif identity == 'r09-case-b' and method == 'evidence_check':
            item['execution'].update(cost_amount='0', currency='USD')
        item['execution']['output_sha256'] = canonical_sha256(output_envelope(item))
    records.append(item)
results = {'protocol': 'formal_v2', 'manifest_sha256': manifest['manifest_sha256'], 'records': records}
expected = compare(samples, manifest, results)
assert len(expected['queue']) == 9 and not expected['can_claim_real_accuracy']
cross = next(row for row in expected['methods'] if row['method_id'] == 'cross_record')
assert cross['findings']['true_positive'] == 1 and cross['findings']['false_positive'] == 1

files = {}
for name, value in [('set.json', samples), ('manifest.json', manifest), ('results.json', results), ('expected-comparison.json', expected)]:
    target = directory / name
    with target.open('x', encoding='utf-8') as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2, allow_nan=False)
    files[name] = {'path': str(target), 'sha256': hashlib.sha256(target.read_bytes()).hexdigest()}
tampered = copy.deepcopy(manifest); tampered['manifest_sha256'] = '0' * 64
with (directory / 'tampered-manifest.json').open('x', encoding='utf-8') as handle:
    json.dump(tampered, handle, ensure_ascii=False)
fixture['methods'] = {'synthetic': True, 'external_declarations_only': True, 'model_invocations': 0,
    'files': files, 'expected_queue': 9, 'sample_count': 3,
    'limitations': ['所有样本、独立标签身份和结果仅合成声明，不是实际模型/真人标注/现场数据', '接口须重新严格校验，不能直接接收本预期comparison摘要']}

async def add_owned_participants():
    from sqlalchemy.engine import make_url
    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
    from sqlalchemy.pool import NullPool
    url = make_url(os.environ['DATABASE_URL'])
    token = root.name.rsplit('-', 1)[1]
    assert url.drivername == 'postgresql+asyncpg' and url.host == '127.0.0.1'
    assert url.username == url.database == 'm11_' + token and not url.query
    assert make_url(os.environ['ZHIMOU_TEST_PG_DSN']) == url
    assert os.environ['SEED_DEMO_DATA'] == os.environ['OUTBOX_DISPATCH_ENABLED'] == 'false'
    from pydantic_settings.sources import DotEnvSettingsSource
    DotEnvSettingsSource._read_env_files = lambda self: {}
    DotEnvSettingsSource.__call__ = lambda self: {}
    from app.core.security import hash_password
    from app.models.project import Project
    from app.models.user import User, UserRole
    from app.models.user_project_link import UserProjectLink
    engine = create_async_engine(url, poolclass=NullPool)
    try:
        async with engine.begin() as connection:
            assert tuple((await connection.execute(text('SELECT current_database(),current_user'))).one()) == (url.database, url.username)
            assert (await connection.execute(text('SELECT version_num FROM alembic_version'))).scalar() == '046_measure_decisions'
            assert (await connection.execute(text('SELECT count(*) FROM users'))).scalar() == 3
            assert (await connection.execute(text('SELECT count(*) FROM projects'))).scalar() == 1
            async with AsyncSession(bind=connection, expire_on_commit=False) as db:
                other = Project(name='R09 第二合成项目', code='R09-SECOND-' + token, description='仅验证会话项目隔离，无真实项目资料', is_active=True)
                db.add(other); await db.flush()
                password = 'R09-Synthetic-Doc-Only!'
                doc = User(username='r09_doc_' + token, password_hash=hash_password(password),
                    full_name='合成资料员', role=UserRole.documenter, project_id=pid, is_active=True)
                db.add(doc); await db.flush()
                db.add(UserProjectLink(user_id=doc.id, project_id=pid))
                for user_id in [row['id'] for row in fixture['accounts'].values()] + [str(doc.id)]:
                    db.add(UserProjectLink(user_id=user_id, project_id=other.id))
                await db.flush()
                fixture['accounts']['documenter'] = {'id': str(doc.id), 'username': doc.username, 'password': password, 'role': 'documenter'}
                fixture['second_project'] = {'id': str(other.id), 'name': other.name, 'code': other.code}
    finally:
        await engine.dispose()

asyncio.run(add_owned_participants())
with (root / 'r09-fixture.json').open('x', encoding='utf-8') as handle:
    json.dump(fixture, handle, ensure_ascii=False, indent=2)
print('Owned synthetic R09 declarations and two synthetic participants created; no model or original business write')
