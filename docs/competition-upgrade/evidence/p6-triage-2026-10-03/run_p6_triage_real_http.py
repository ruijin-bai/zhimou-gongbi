"""R17 new owned PostgreSQL + full App + accepted built UI; no original runtime."""
from pathlib import Path
import argparse
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import time
import urllib.request

repo = Path(__file__).resolve().parents[1]
backend = repo / 'zhimou_gongbi/backend'
sys.path.insert(0, str(backend))
from tools import mainline_pg_acceptance as core

marker = 'elif mode == "http-check":'
assert core.CHILD_SOURCE.count(marker) == 1
core.CHILD_SOURCE = core.CHILD_SOURCE.replace(marker, '''elif mode == "decision-fixture":
    runpy.run_path(str(backend.parents[1] / ".runtime/c04_integrated_fixture.py"), run_name="__main__")
    runpy.run_path(str(backend.parents[1] / ".runtime/r17_closure_fixture.py"), run_name="__main__")
    runpy.run_path(str(backend.parents[1] / ".runtime/r18_task_fixture.py"), run_name="__main__")
    runpy.run_path(str(backend.parents[1] / ".runtime/r20_triage_fixture.py"), run_name="__main__")
''' + marker)
args = argparse.Namespace(pytest_targets=[], restore_check=False, container_check=False, python=sys.executable,
    ready_timeout=60, step_timeout=180, pytest_timeout=180)
run = core.AcceptanceRun(args)
run.summary['scope'] = 'R20 P6 triage queue from current actual variance fields; owned046 + accepted built App, actual role UI/HTTP, no business mocks'
run.summary['frozen_source_manifest'] = json.loads((repo / '.runtime/r20-source-frozen.json').read_text(encoding='utf-8'))
(run.root / 'source-frozen.json').write_text(json.dumps(run.summary['frozen_source_manifest'],ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
processes, logs = [], []

def port():
    with socket.socket() as server:
        server.bind(('127.0.0.1', 0))
        value = server.getsockname()[1]
    assert value not in {3000, 8000, 8001}
    return value

def start(label, argv, env, cwd):
    logfile = run.root / 'logs' / (label + '.log')
    stream = logfile.open('w', encoding='utf-8')
    logs.append((stream, logfile))
    child = subprocess.Popen(argv, cwd=cwd, env=env, stdout=stream, stderr=subprocess.STDOUT,
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
    processes.append((label, child))
    return child

def ready(url, child):
    until = time.monotonic() + 60
    while time.monotonic() < until:
        if child.poll() is not None:
            raise RuntimeError('Owned helper exited before readiness')
        try:
            with urllib.request.urlopen(url, timeout=2) as response:
                if response.status == 200:
                    return json.loads(response.read())
        except (OSError, ValueError):
            time.sleep(.25)
    raise RuntimeError('Owned HTTP readiness expired')

try:
    for name in ['c04_integrated_fixture.py', 'c04_real_backend_boot.py', 'r20_real_preview.mjs']:
        assert (repo / '.runtime' / name).is_file(), name
    assert (repo / 'zhimou_gongbi/frontend/tools/e2e/p6-triage-real-http.mjs').is_file()
    created = run.docker('container-create', 'run', '--detach', '--pull=never', '--name', run.container,
        '--publish', '127.0.0.1::5432', '--env', 'POSTGRES_USER', '--env', 'POSTGRES_PASSWORD', '--env', 'POSTGRES_DB',
        '--tmpfs', '/var/lib/postgresql/data:rw', core.IMAGE)
    run.container_id = created.stdout.strip()
    assert re.fullmatch(r'[0-9a-f]{64}', run.container_id)
    bound = run.docker('container-port', 'port', run.container_id, '5432/tcp').stdout.strip()
    matched = re.fullmatch(r'127\.0\.0\.1:(\d+)', bound)
    assert matched
    pg_port = int(matched.group(1))
    dsn = f'postgresql+asyncpg://{run.user}:{run.password}@127.0.0.1:{pg_port}/{run.database}'
    run.secrets.extend([dsn, dsn.replace('+asyncpg', '')])
    run.env.update(DATABASE_URL=dsn, ZHIMOU_TEST_PG_DSN=dsn, ZHIMOU_ACCEPTANCE_PORT=str(pg_port))
    until = time.monotonic() + 60
    while True:
        result = run.docker('postgres-ready', 'exec', run.container_id, 'pg_isready', '-U', run.user, '-d', run.database, required=False, timeout=10)
        if result.returncode == 0:
            break
        if time.monotonic() >= until:
            raise RuntimeError('Owned PG readiness expired')
        time.sleep(.5)
    run.child('migration-head', 'migrate')
    run.child('postgres-target', 'target')
    run.child('schema-diff', 'schema')
    run.child('decision-fixture', 'decision-fixture')
    http_port, vite_port = port(), port()
    while vite_port == http_port:
        vite_port = port()
    env = dict(run.env)
    env.update(ZHIMOU_DECISION_HTTP_PORT=str(http_port), ZHIMOU_DECISION_VITE_PORT=str(vite_port),
        ZHIMOU_DECISION_UPLOAD_IMAGES='true')
    http = start('owned-full-app', [sys.executable, '-X', 'utf8', str(repo / '.runtime/c04_real_backend_boot.py')], env, backend)
    health = ready(f'http://127.0.0.1:{http_port}/api/v1/health/readiness', http)
    with urllib.request.urlopen(f'http://127.0.0.1:{http_port}/openapi.json', timeout=5) as response:
        paths = json.loads(response.read())['paths']
    assert '/api/v1/measure-decisions/context' in paths
    assert '/api/v1/measure-decisions/{decision_id}/reviews' in paths
    run.summary['full_app'] = {'health_ready': True, 'paths': len(paths), 'decision_endpoints_registered': True, 'lifespan_enabled': True, 'http_port': http_port}
    run.save_summary()
    node = shutil.which('node', path=env.get('PATH'))
    assert node
    vite = start('owned-vite', [node, str(repo / '.runtime/r20_real_preview.mjs')], env, repo)
    until = time.monotonic() + 60
    while not (run.root / 'vite-ready.json').is_file():
        if vite.poll() is not None or time.monotonic() >= until:
            raise RuntimeError('Owned Vite readiness failed')
        time.sleep(.25)
    env.update(ZHIMOU_DECISION_UI_BASE=f'http://127.0.0.1:{vite_port}', ZHIMOU_DECISION_FIXTURE=str(run.root / 'r20-fixture.json'))
    run.command('three-role-real-browser', [node, str(repo / 'zhimou_gongbi/frontend/tools/e2e/p6-triage-real-http.mjs')], env=env, timeout=600)
    result_paths = list(run.root.glob('p6-triage-real-ui-*/result.json'))
    assert len(result_paths) == 1
    result = json.loads(result_paths[0].read_text(encoding='utf-8'))
    assert result['status'] == 'passed' and len(result['cases']) == 3
    assert not any(result[k] for k in ['api_errors','browser_errors','external_requests','unexpected_mutations'])
    run.summary.update(status='passed', browser_result=str(result_paths[0]), model_invocations=0, browser_cases=3)
except Exception as error:
    run.summary['status'] = 'failed'
    run.summary['error'] = run.redact(str(error))
finally:
    cleanup = []
    for label, child in reversed(processes):
        if child.poll() is None:
            child.terminate()
            try:
                child.wait(timeout=5)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait(timeout=5)
        cleanup.append({'name': label, 'pid': child.pid, 'terminal': child.poll() is not None})
    for stream, filename in logs:
        stream.close()
        filename.write_text(run.redact(filename.read_text(encoding='utf-8')), encoding='utf-8')
    run.summary['owned_helpers'] = cleanup
    try:
        run.cleanup()
    except Exception as error:
        run.summary['status'] = 'failed'
        run.summary['cleanup_error'] = run.redact(str(error))
    run.save_summary()
    print(json.dumps({key: val for key, val in run.summary.items() if key != 'steps'}, ensure_ascii=False, indent=2))
raise SystemExit(0 if run.summary['status'] == 'passed' else 1)
