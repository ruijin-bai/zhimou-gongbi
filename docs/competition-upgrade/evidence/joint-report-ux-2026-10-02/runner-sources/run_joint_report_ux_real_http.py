"""R08 visible UX and preserved full-App HTTP proof, controlled model protocol only."""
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
core.CHILD_SOURCE = core.CHILD_SOURCE.replace(marker, '''elif mode == "r07-fixture":
    runpy.run_path(str(backend.parents[1] / ".runtime/r07_joint_report_fixture.py"), run_name="__main__")
''' + marker)
args = argparse.Namespace(pytest_targets=[], restore_check=False, container_check=False, python=sys.executable,
    ready_timeout=60, step_timeout=180, pytest_timeout=180)
run = core.AcceptanceRun(args)
run.summary['scope'] = 'R08 visible review/report UX and preserved gates; owned synthetic 046 PG + actual full-App HTTP/UI and controlled loopback success/failure; no business API mocks'
run.summary['real_model_verified'] = False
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
            raise RuntimeError('Owned helper exited before readiness: ' + url)
        try:
            with urllib.request.urlopen(url, timeout=2) as response:
                if response.status == 200:
                    return json.loads(response.read())
        except (OSError, ValueError):
            time.sleep(.25)
    raise RuntimeError('Owned HTTP readiness expired: ' + url)

def owned_path(raw):
    path = Path(raw)
    assert path.is_absolute()
    for value in (path, *path.parents):
        assert not value.is_symlink() and not getattr(value, 'is_junction', lambda: False)()
    resolved = path.resolve()
    assert resolved.is_relative_to(run.root) and resolved != run.root
    return resolved

def complete_control(request_path, fixture):
    request_path = owned_path(request_path)
    assert request_path.parent.parent == run.root
    assert request_path.parent.name.startswith('joint-report-ux-real-ui-')
    requested = json.loads(request_path.read_text(encoding='utf-8'))
    trusted = fixture['invalidation']
    assert requested['kind'] == 'replace_owned_synthetic_original'
    for field in ('image_id', 'path', 'original_sha256', 'replacement_path', 'replacement_sha256'):
        assert requested[field] == trusted[field], 'control must exactly match trusted fixture'
    original, replacement = owned_path(trusted['path']), owned_path(trusted['replacement_path'])
    assert original.parent == replacement.parent == run.root / 'uploads'
    assert original != replacement and original.is_file() and replacement.is_file()
    before, after = original.read_bytes(), replacement.read_bytes()
    assert hashlib.sha256(before).hexdigest() == trusted['original_sha256']
    assert hashlib.sha256(after).hexdigest() == trusted['replacement_sha256']
    assert before != after and after.startswith(b'\x89PNG\r\n\x1a\n')
    temporary = original.with_name(original.name + '.root-controlled.tmp')
    with temporary.open('xb') as handle:
        handle.write(after)
    temporary.replace(original)
    done = {'kind': 'owned_synthetic_original_replaced', 'image_id': trusted['image_id'],
            'sha256': trusted['replacement_sha256'], 'controlled_by_root': True,
            'scope': 'own synthetic bytes only; no original business upload'}
    with (request_path.parent / 'control-done.json').open('x', encoding='utf-8') as handle:
        json.dump(done, handle, ensure_ascii=False, indent=2)
    run.summary['controlled_original_change'] = done
    run.save_summary()

def complete_provider_control(request_path, fixture, expected_mode):
    request_path = owned_path(request_path)
    assert request_path.parent.parent == run.root
    assert request_path.parent.name.startswith('joint-report-ux-real-ui-')
    requested = json.loads(request_path.read_text(encoding='utf-8'))
    assert requested == {'kind': 'switch_owned_synthetic_provider',
                         'port': fixture['provider']['port'], 'mode': expected_mode}
    control_port = fixture['provider']['port']
    assert control_port == provider_port
    control = urllib.request.Request(f'http://127.0.0.1:{control_port}/__control',
        data=json.dumps({'mode': expected_mode}).encode('utf-8'),
        headers={'Content-Type': 'application/json', 'Authorization': 'Bearer ' + key},
        method='POST')
    with urllib.request.urlopen(control, timeout=10) as response:
        assert response.status == 200
        assert json.loads(response.read()) == {'mode': expected_mode, 'synthetic': True}
    done = {'kind': 'owned_synthetic_provider_switched', 'mode': expected_mode}
    done_path = request_path.with_name(request_path.name.replace('request', 'done'))
    with done_path.open('x', encoding='utf-8') as handle:
        json.dump(done, handle, ensure_ascii=False, indent=2)
    run.summary.setdefault('controlled_provider_modes', []).append(expected_mode)
    run.save_summary()

try:
    for name in ['r07_joint_report_fixture.py', 'r07_provider_protocol.py', 'r07_real_backend_boot.py', 'c04_real_vite.mjs']:
        assert (repo / '.runtime' / name).is_file(), name
    ui_source = repo / 'zhimou_gongbi/frontend/tools/e2e/joint-report-ux-real-http.mjs'
    assert ui_source.is_file()
    frozen_sources = [ui_source, Path(__file__).resolve(),
        repo / 'zhimou_gongbi/frontend/src/components/dailyLog/EvidenceReviewPanel.tsx',
        repo / 'zhimou_gongbi/frontend/src/components/report/NarrativeClaimSources.tsx'] + [repo / '.runtime' / name for name in [
        'r07_joint_report_fixture.py', 'r07_provider_protocol.py', 'r07_real_backend_boot.py',
        'c04_real_vite.mjs', 'c04_integrated_fixture.py']]
    run.summary['source_hashes'] = {str(source.relative_to(repo)): hashlib.sha256(source.read_bytes()).hexdigest()
        for source in frozen_sources}
    run.save_summary()
    provider_port, http_port, vite_port = port(), port(), port()
    while len({provider_port, http_port, vite_port}) != 3:
        provider_port, http_port, vite_port = port(), port(), port()
    key = f'r07-synthetic-only-key-{provider_port}'
    run.secrets.append(key)
    run.env.update(ZHIMOU_R07_PROVIDER_PORT=str(provider_port), AI_PROVIDER='gpt-4o',
        AI_API_BASE_URL=f'http://127.0.0.1:{provider_port}/v1', AI_API_KEY=key, ZHIMOU_AI_API_KEY='',
        ZHIMOU_DECISION_HTTP_PORT=str(http_port), ZHIMOU_DECISION_VITE_PORT=str(vite_port))
    created = run.docker('container-create', 'run', '--detach', '--pull=never', '--name', run.container,
        '--publish', '127.0.0.1::5432', '--env', 'POSTGRES_USER', '--env', 'POSTGRES_PASSWORD', '--env', 'POSTGRES_DB',
        '--tmpfs', '/var/lib/postgresql/data:rw', core.IMAGE)
    run.container_id = created.stdout.strip()
    assert re.fullmatch(r'[0-9a-f]{64}', run.container_id)
    bound = run.docker('container-port', 'port', run.container_id, '5432/tcp').stdout.strip()
    matched = re.fullmatch(r'127\.0\.0\.1:(\d+)', bound)
    assert matched
    pg_port = int(matched.group(1))
    assert pg_port not in {provider_port, http_port, vite_port, 3000, 8000, 8001}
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
    run.child('r07-synthetic-fixture', 'r07-fixture')
    fixture_path = run.root / 'r07-fixture.json'
    fixture = json.loads(fixture_path.read_text(encoding='utf-8'))
    assert fixture['owned'] is True and fixture['synthetic'] is True and fixture['owned_root'] == str(run.root)
    assert fixture['expected']['ai_outputs_preseeded'] is False
    env = dict(run.env)
    env.update(ZHIMOU_R07_FIXTURE=str(fixture_path))
    provider = start('controlled-model-protocol', [sys.executable, '-X', 'utf8', str(repo / '.runtime/r07_provider_protocol.py')], env, backend)
    assert ready(f'http://127.0.0.1:{provider_port}/__health', provider)['synthetic'] is True
    http = start('owned-full-app', [sys.executable, '-X', 'utf8', str(repo / '.runtime/r07_real_backend_boot.py')], env, backend)
    ready(f'http://127.0.0.1:{http_port}/api/v1/health/readiness', http)
    with urllib.request.urlopen(f'http://127.0.0.1:{http_port}/openapi.json', timeout=30) as response:
        paths = json.loads(response.read())['paths']
    assert '/api/v1/daily-logs/{log_id}/evidence-reviews' in paths
    assert '/api/v1/reports/weekly/{report_id}/ai-narrative' in paths
    run.summary['full_app'] = {'health_ready': True, 'paths': len(paths), 'joint_report_endpoints_registered': True,
        'lifespan_enabled': True, 'http_port': http_port, 'provider_port': provider_port}
    run.save_summary()
    node = shutil.which('node', path=env.get('PATH'))
    assert node
    vite = start('owned-vite', [node, str(repo / '.runtime/c04_real_vite.mjs')], env, repo)
    until = time.monotonic() + 60
    while not (run.root / 'vite-ready.json').is_file():
        if vite.poll() is not None or time.monotonic() >= until:
            raise RuntimeError('Owned Vite readiness failed')
        time.sleep(.25)
    env.update(ZHIMOU_R07_UI_BASE=f'http://127.0.0.1:{vite_port}', ZHIMOU_R07_INVALIDATE_ORIGINAL='true')
    browser = start('joint-report-real-browser', [node, str(ui_source)], env, repo)
    until, controlled = time.monotonic() + 420, False
    provider_controls = []
    while browser.poll() is None:
        for number, mode in [(1, 'http_error'), (2, 'valid')]:
            control_requests = list(run.root.glob(f'joint-report-ux-real-ui-*/provider-control-request-{number}.json'))
            assert len(control_requests) <= 1
            if control_requests and number not in provider_controls:
                assert provider_controls == list(range(1, number))
                complete_provider_control(control_requests[0], fixture, mode)
                provider_controls.append(number)
        requests = list(run.root.glob('joint-report-ux-real-ui-*/control-request.json'))
        assert len(requests) <= 1
        if requests and not controlled:
            assert provider_controls == [1, 2]
            complete_control(requests[0], fixture)
            controlled = True
        if time.monotonic() >= until:
            raise RuntimeError('Actual joint/report browser expired')
        time.sleep(.25)
    assert browser.returncode == 0, 'Actual joint/report browser failed; preserve log and screenshot'
    assert controlled, 'Original-byte freshness must be exercised in this run'
    assert provider_controls == [1, 2], 'Actual adapter failure and recovery must both be exercised'
    results = list(run.root.glob('joint-report-ux-real-ui-*/result.json'))
    assert len(results) == 1
    result = json.loads(results[0].read_text(encoding='utf-8'))
    assert result['status'] == 'passed'
    assert len(result['cases']) == 12, 'All original and new UX/failure gates required'
    receiver = json.loads((run.root / 'provider-result.json').read_text(encoding='utf-8'))
    assert receiver['real_model_verified'] is False
    assert receiver['mode'] == 'valid'
    assert [e['mode'] for e in receiver['events'] if e['event'] == 'control'] == ['http_error', 'valid']
    assert any(e['event'] == 'completion' and e['kind'] == 'joint_images' and e['mode'] == 'http_error' for e in receiver['events'])
    assert not any(e['event'] == 'protocol_rejected' for e in receiver['events'])
    completed = [e for e in receiver['events'] if e['event'] == 'completion']
    assert {'joint_images', 'report_narrative'}.issubset({e['kind'] for e in completed})
    run.summary['browser_result'] = str(results[0])
    run.summary['provider_completion_counts'] = {kind: sum(e['kind'] == kind for e in completed)
        for kind in ['joint_images', 'report_narrative']}
    run.summary['provider_mode_counts'] = {mode: sum(e['mode'] == mode for e in completed)
        for mode in ['valid', 'http_error']}
    assert run.summary['source_hashes'] == {str(source.relative_to(repo)): hashlib.sha256(source.read_bytes()).hexdigest()
        for source in frozen_sources}, 'Running source changed after freeze'
    run.summary['status'] = 'passed'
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
                child.kill(); child.wait(timeout=5)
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
    print(json.dumps({key: value for key, value in run.summary.items() if key != 'steps'}, ensure_ascii=False, indent=2))
raise SystemExit(0 if run.summary['status'] == 'passed' else 1)
