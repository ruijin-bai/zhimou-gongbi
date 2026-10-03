"""Read-only deployment metadata. No app startup, migrations, business rows or file payload export."""
import asyncio
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from urllib.request import urlopen

REPO = Path(__file__).resolve().parents[1]
BACKEND = REPO / 'zhimou_gongbi/backend'
assert Path.cwd().resolve() == BACKEND.resolve()
sys.path.insert(0, str(BACKEND))
OUT = REPO / '.runtime/r21-readonly-preflight.json'
assert not OUT.exists(), 'Preserve earlier observations'

def http_metadata(path):
    try:
        with urlopen('http://127.0.0.1:8001' + path, timeout=8) as response:
            payload = response.read(4 * 1024 * 1024)
            value = json.loads(payload)
            if path == '/openapi.json':
                paths = value.get('paths', {})
                return {'status': response.status, 'path_count': len(paths),
                        'spatial_paths': sum('/spatial' in p for p in paths),
                        'effect_paths': sum('/effects' in p for p in paths),
                        'decision_paths': sum('/decisions' in p for p in paths),
                        'schema_sha256': hashlib.sha256(payload).hexdigest()}
            return {'status': response.status, 'json_object': isinstance(value, dict)}
    except Exception as error:
        return {'error_type': type(error).__name__}

def root_metadata(raw):
    root = Path(raw).absolute()
    assert root != Path(root.anchor)
    info = {'exists': root.exists(), 'files': 0, 'bytes': 0, 'links': 0}
    if not root.exists():
        return info
    pending = [root]
    while pending:
        path = pending.pop()
        if path.is_symlink() or getattr(path, 'is_junction', lambda: False)():
            info['links'] += 1
        elif path.is_dir():
            pending.extend(path.iterdir())
        elif path.is_file():
            info['files'] += 1
            info['bytes'] += path.stat().st_size
        else:
            raise RuntimeError('Nonregular storage entry')
    return info

async def main():
    from app.config import settings
    from sqlalchemy import text
    from sqlalchemy.engine import make_url
    from sqlalchemy.ext.asyncio import create_async_engine
    from sqlalchemy.pool import NullPool
    url = make_url(settings.DATABASE_URL)
    assert url.get_backend_name() == 'postgresql' and url.host in {'127.0.0.1', 'localhost'}
    result = {'checked_at': datetime.now(timezone.utc).isoformat(),
              'scope': 'Current configured schema metadata, storage stats, old HTTP schema, archive hash only',
              'configured_target_equals_running_process_target': 'not proven',
              'original_business_rows_read': False, 'original_file_payloads_exported': False,
              'business_writes': False, 'migration_run': False, 'runtime_restarted': False,
              'loaded_old_git_revision': 'unknown', 'required_revision': '046_measure_decisions'}
    engine = create_async_engine(url, poolclass=NullPool, echo=False)
    try:
        async with engine.connect() as conn:
            await conn.execute(text('SET TRANSACTION READ ONLY'))
            result['configured_revision'] = (await conn.execute(text('SELECT version_num FROM alembic_version'))).scalar_one()
            result['configured_table_count'] = (await conn.execute(text("SELECT count(*) FROM information_schema.tables WHERE table_schema='public' AND table_type='BASE TABLE'"))).scalar_one()
            await conn.rollback()
    finally:
        await engine.dispose()
    result['uploads'] = root_metadata(settings.UPLOAD_DIR)
    result['private_effect_root'] = root_metadata(settings.EFFECT_ATTACHMENT_DIR)
    result['configured_outbox_dispatch_enabled'] = settings.OUTBOX_DISPATCH_ENABLED
    result['configured_seed_demo_data'] = settings.SEED_DEMO_DATA
    result['old_api'] = http_metadata('/openapi.json')
    result['old_ready'] = http_metadata('/api/health/ready')
    result['checkpoint_head'] = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=REPO, text=True).strip()
    archive = REPO / '.runtime/original-backup-20261002T102356Z-2f943492b84f/business-db-and-uploads.tar.gz'
    if archive.is_file():
        digest = hashlib.sha256()
        with archive.open('rb') as stream:
            for block in iter(lambda: stream.read(1024 * 1024), b''):
                digest.update(block)
        result['previous_backup'] = {'exists': True, 'bytes': archive.stat().st_size,
                                    'sha256': digest.hexdigest(), 'fresh_at_current_cutover': False}
    else:
        result['previous_backup'] = {'exists': False, 'fresh_at_current_cutover': False}
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(result, ensure_ascii=False))

try:
    asyncio.run(main())
except Exception as error:
    print(json.dumps({'preflight': 'failed', 'error_type': type(error).__name__, 'business_writes': False}))
    raise SystemExit(2)
