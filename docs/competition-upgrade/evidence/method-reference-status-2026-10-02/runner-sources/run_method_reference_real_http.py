"""R09/R10 independent full-App inspection; owned PG, synthetic declarations."""
from pathlib import Path
import argparse
import hashlib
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
core.CHILD_SOURCE = core.CHILD_SOURCE.replace(marker, '''elif mode == "r09-fixture":
    runpy.run_path(str(backend.parents[1] / ".runtime/c04_integrated_fixture.py"), run_name="__main__")
    runpy.run_path(str(backend.parents[1] / ".runtime/r09_method_files_fixture.py"), run_name="__main__")
    runpy.run_path(str(backend.parents[1] / ".runtime/r11_reference_files_fixture.py"), run_name="__main__")
''' + marker)
args = argparse.Namespace(pytest_targets=[], restore_check=False, container_check=False,
    python=sys.executable, ready_timeout=60, step_timeout=180, pytest_timeout=180)
baseline = sys.argv[1:] == ['--baseline-counterexample']
assert not sys.argv[1:] or baseline
run = core.AcceptanceRun(args)
run.summary.update(scope='R11 exact source status; retain R09/R10 owned046 full-App real HTTP/UI; imported synthetic declarations, no model or original business activity', real_model_verified=False)
processes, streams = [], []

def port():
    with socket.socket() as server:
        server.bind(('127.0.0.1', 0)); value = server.getsockname()[1]
    assert value not in {3000, 8000, 8001}
    return value

def start(label, argv, env, cwd):
    logfile = run.root / 'logs' / (label + '.log')
    stream = logfile.open('w', encoding='utf-8'); streams.append((stream, logfile))
    child = subprocess.Popen(argv, cwd=cwd, env=env, stdout=stream, stderr=subprocess.STDOUT,
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
    processes.append((label, child)); return child

def ready(url, child):
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        if child.poll() is not None: raise RuntimeError('Owned helper exited: ' + url)
        try:
            with urllib.request.urlopen(url, timeout=2) as response:
                if response.status == 200: return json.loads(response.read())
        except (OSError, ValueError): pass
        time.sleep(.25)
    raise RuntimeError('Owned readiness expired: ' + url)

try:
    ui_source = repo / 'zhimou_gongbi/frontend/tools/e2e/method-reference-real-http.mjs'
    relative_sources = [
        'backend/app/services/method_comparison_service.py', 'backend/app/api/method_comparisons.py',
        'backend/app/api/router.py', 'backend/tests/test_method_comparison_api.py',
        'backend/tools/eval_compare.py', 'backend/tools/eval_protocol.py', 'backend/tools/eval_findings.py', 'backend/tools/eval_scoring.py',
        'frontend/src/api/methodComparisons.ts', 'frontend/src/components/effects/MethodComparisonPanel.tsx',
        'frontend/src/pages/project-control/ProjectControlPages.tsx', 'frontend/src/App.tsx',
        'frontend/src/components/decision/MeasureDecisionDetail.tsx',
        'frontend/src/components/issue-warning/IssueClosureDialog.tsx',
        'frontend/src/components/common/ReturnToContext.tsx']
    sources = [repo / 'zhimou_gongbi' / name for name in relative_sources] + [ui_source, Path(__file__).resolve()] + [
        repo / '.runtime' / name for name in ['c04_integrated_fixture.py', 'r09_method_files_fixture.py', 'r11_reference_files_fixture.py', 'c04_real_backend_boot.py', 'r11_real_vite.mjs']]
    def hashes(): return {str(p.relative_to(repo)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sources}
    run.summary['source_hashes'] = hashes(); run.save_summary()
    http_port, vite_port = port(), port()
    while http_port == vite_port: vite_port = port()
    run.env.update(ZHIMOU_DECISION_HTTP_PORT=str(http_port), ZHIMOU_DECISION_VITE_PORT=str(vite_port))
    created = run.docker('container-create', 'run', '--detach', '--pull=never', '--name', run.container,
        '--publish', '127.0.0.1::5432', '--env', 'POSTGRES_USER', '--env', 'POSTGRES_PASSWORD', '--env', 'POSTGRES_DB',
        '--tmpfs', '/var/lib/postgresql/data:rw', core.IMAGE)
    run.container_id = created.stdout.strip(); assert re.fullmatch(r'[0-9a-f]{64}', run.container_id)
    match = re.fullmatch(r'127\.0\.0\.1:(\d+)', run.docker('container-port', 'port', run.container_id, '5432/tcp').stdout.strip())
    assert match; pg_port = int(match.group(1)); assert pg_port not in {http_port, vite_port, 3000, 8000, 8001}
    dsn = f'postgresql+asyncpg://{run.user}:{run.password}@127.0.0.1:{pg_port}/{run.database}'
    run.secrets.extend([dsn, dsn.replace('+asyncpg', '')])
    run.env.update(DATABASE_URL=dsn, ZHIMOU_TEST_PG_DSN=dsn, ZHIMOU_ACCEPTANCE_PORT=str(pg_port))
    deadline = time.monotonic() + 60
    while run.docker('postgres-ready', 'exec', run.container_id, 'pg_isready', '-U', run.user, '-d', run.database, required=False, timeout=10).returncode:
        if time.monotonic() > deadline: raise RuntimeError('Owned PG readiness expired')
        time.sleep(.5)
    run.child('migration-head', 'migrate'); run.child('postgres-target', 'target'); run.child('schema-diff', 'schema')
    run.child('r09-synthetic-fixture', 'r09-fixture')
    fixture_path = run.root / 'r09-fixture.json'
    fixture = json.loads(fixture_path.read_text(encoding='utf-8'))
    assert fixture['owned'] and fixture['synthetic'] and fixture['owned_root'] == str(run.root)
    assert len(fixture['accounts']) == 4 and fixture['methods']['model_invocations'] == 0
    if baseline:
        old = subprocess.run(['git','show','65046bc7aaaec5de0eb08070945cfba9eaf4b6e1:zhimou_gongbi/frontend/src/components/effects/MethodComparisonPanel.tsx'], cwd=repo, check=True, capture_output=True).stdout
        target = run.root / 'R09-accepted-baseline-panel.tsx'
        target.write_bytes(old)
        run.env.update(ZHIMOU_R11_BASELINE_COMPONENT=str(target), ZHIMOU_R11_BASELINE_PROBE='true')
        run.summary['baseline_component_sha256'] = hashlib.sha256(old).hexdigest()
    env = dict(run.env)
    http = start('owned-full-app', [sys.executable, '-X', 'utf8', str(repo / '.runtime/c04_real_backend_boot.py')], env, backend)
    ready(f'http://127.0.0.1:{http_port}/api/v1/health/readiness', http)
    with urllib.request.urlopen(f'http://127.0.0.1:{http_port}/openapi.json', timeout=30) as response:
        paths = json.loads(response.read())['paths']
    assert '/api/v1/method-comparisons/inspect' in paths
    assert '/api/v1/measure-decisions' in paths, 'Measure decision route missing from full App'
    assert '/api/v1/effects/studies' in paths, 'Effect study route missing from full App'
    run.summary['full_app'] = dict(health_ready=True, paths=len(paths), lifespan_enabled=True, http_port=http_port)
    run.save_summary()
    node = shutil.which('node', path=env.get('PATH')); assert node
    vite = start('owned-vite', [node, str(repo / '.runtime/r11_real_vite.mjs')], env, repo)
    deadline = time.monotonic() + 60
    while not (run.root / 'vite-ready.json').is_file():
        if vite.poll() is not None or time.monotonic() > deadline: raise RuntimeError('Owned Vite readiness failed')
        time.sleep(.25)
    env.update(ZHIMOU_DECISION_FIXTURE=str(fixture_path), ZHIMOU_DECISION_UI_BASE=f'http://127.0.0.1:{vite_port}', ZHIMOU_DECISION_UPLOAD_IMAGES='true')
    browser = start('method-review-real-browser', [node, str(ui_source)], env, repo)
    deadline = time.monotonic() + 600
    while browser.poll() is None:
        if time.monotonic() > deadline: raise RuntimeError('Actual method/review browser expired')
        time.sleep(.25)
    results = list(run.root.glob('method-review-real-ui-*/result.json')); assert len(results) == 1
    result = json.loads(results[0].read_text(encoding='utf-8'))
    if baseline:
        assert browser.returncode != 0 and result['status'] == 'failed' and len(result['cases']) == 1
        assert result['cases'][0]['name'] == 'baseline wrong-version lacks explicit mismatch status'
        assert 'Explicit version status must be shown' in result['cases'][0]['error']
        assert not any(result[key] for key in ['api_errors','browser_errors','external_requests','unexpected_mutations'])
        run.summary['expected_baseline_counterexample'] = True
    else:
        assert browser.returncode == 0 and result['status'] == 'passed' and len(result['cases']) == 23
        assert len(result['reference_variant_checks']) == 5
    assert run.summary['source_hashes'] == hashes(), 'Frozen source changed during actual run'
    run.summary.update(status='passed', browser_result=str(results[0]), model_invocations=0)
except Exception as error:
    run.summary.update(status='failed', error=run.redact(str(error)))
finally:
    cleanup, cleanup_errors = [], []
    for label, child in reversed(processes):
        try:
            if child.poll() is None:
                child.terminate()
                try: child.wait(timeout=5)
                except subprocess.TimeoutExpired: child.kill(); child.wait(timeout=5)
            cleanup.append(dict(name=label, pid=child.pid, terminal=child.poll() is not None))
        except Exception as error:
            cleanup_errors.append(dict(name=label, error=run.redact(str(error))))
    for stream, logfile in streams:
        try:
            stream.close(); logfile.write_text(run.redact(logfile.read_text(encoding='utf-8')), encoding='utf-8')
        except Exception as error:
            cleanup_errors.append(dict(name=logfile.name, error=run.redact(str(error))))
    run.summary['owned_helpers'] = cleanup
    try: run.cleanup()
    except Exception as error: run.summary.update(status='failed', cleanup_error=run.redact(str(error)))
    if cleanup_errors: run.summary.update(status='failed', helper_cleanup_errors=cleanup_errors)
    run.save_summary()
    print(json.dumps({key: value for key, value in run.summary.items() if key != 'steps'}, ensure_ascii=False, indent=2))
raise SystemExit(0 if run.summary['status'] == 'passed' else 1)
