"""Fixed synthetic regression gate. No existing database, live API or model calls."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import signal
import socket
import subprocess
import sys
import time
import urllib.request
import uuid
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[2]
MANIFEST = Path(__file__).with_name('suite.json')

def validate_mobile_manifest(suite, frontend):
    expected = {str(path.relative_to(frontend)).replace('\\', '/') for path in (frontend / 'tests').glob('mobile*.e2e.mjs')}
    actual = suite.get('browser', [])
    missing = sorted(expected - set(actual))
    if missing or len(actual) != len(set(actual)):
        raise RuntimeError(f'Mobile browser manifest incomplete or duplicated: {missing}')
    for script in actual + suite.get('production_browser', []):
        if not (frontend / script).is_file():
            raise RuntimeError(f'Mandatory browser script missing: {script}')

def stop(process):
    if process.poll() is not None:
        return
    if os.name == 'nt':
        subprocess.run(['taskkill', '/PID', str(process.pid), '/T', '/F'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    else:
        os.killpg(process.pid, signal.SIGTERM)
    process.wait(timeout=15)

def spawn(command, cwd, env, log):
    options = {'creationflags': subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW} if os.name == 'nt' else {'start_new_session': True}
    return subprocess.Popen(command, cwd=cwd, env=env, stdout=log, stderr=subprocess.STDOUT, **options)

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--scope', choices=['all', 'backend', 'frontend'], default='all')
    args = parser.parse_args()
    suite = json.loads(MANIFEST.read_text(encoding='utf-8'))
    run = ROOT / '.runtime' / 'regression-gate' / (datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '-' + uuid.uuid4().hex[:8])
    run.mkdir(parents=True)
    env = os.environ.copy()
    # Never inherit a caller's business database or live model credentials.
    for key in list(env):
        if any(word in key.upper() for word in ('API_KEY', 'TOKEN', 'PASSWORD', 'DATABASE_URL', 'PG_DSN')):
            env.pop(key)
    env.update(ZHIMOU_JWT_SECRET='synthetic-regression-gate-only-0123456789abcdef',
        ZHIMOU_ENCRYPTION_KEY='synthetic-regression-encryption-only-0123456789abcdef',
        DATABASE_URL='sqlite+aiosqlite:///' + (run / 'synthetic.sqlite').as_posix(),
        ZHIMOU_TEST_PG_DSN='', ZHIMOU_TEST_SYNTHETIC_FIXTURES='0', SEED_TEST_ACCOUNTS='false',
        ZHIMOU_TEST_RUNTIME_ROOT=str(run / 'pytest'), VITE_API_PROXY_TARGET='http://127.0.0.1:1')
    env.update(AI_API_KEY='', ZHIMOU_AI_API_KEY='', AI_API_BASE_URL='http://127.0.0.1:1', UPLOAD_DIR=str(run / 'synthetic-uploads'))
    results = []
    def check(name, command, cwd, timeout=300):
        print(f'RUN {name}', flush=True)
        started = time.monotonic()
        with (run / (name + '.log')).open('w', encoding='utf-8') as log:
            process = spawn(command, cwd, env, log)
            try:
                code = process.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                stop(process); code = 124
        results.append({'name': name, 'exit_code': code, 'seconds': round(time.monotonic()-started, 2), 'log': name + '.log'})
        print(f'{"PASS" if code == 0 else "FAIL"} {name} ({code})', flush=True)
        return code == 0
    backend = ROOT / 'zhimou_gongbi/backend'
    frontend = ROOT / 'zhimou_gongbi/frontend'
    try:
        if args.scope in ('all', 'backend'):
            junit = run / 'backend.xml'
            if check('backend', [sys.executable, '-m', 'pytest', *suite['backend'], '-p', 'no:cacheprovider', '-q', '--junitxml=' + str(junit)], backend):
                cases = ET.parse(junit).findall('.//testcase')
                skipped = sum(case.find('skipped') is not None for case in cases)
                failed = sum(case.find('failure') is not None or case.find('error') is not None for case in cases)
                per_file = {path: sum(case.get('classname', '').startswith(path.removesuffix('.py').replace('/', '.') + '.') or
                                     case.get('classname', '') == path.removesuffix('.py').replace('/', '.') for case in cases)
                            for path in suite['backend']}
                missing = [path for path, count in per_file.items() if not count]
                results.append({'name': 'mandatory-test-completeness', 'exit_code': int(bool(skipped or failed or not cases or missing)),
                                'skipped': skipped, 'failed': failed, 'collected': len(cases), 'per_file': per_file, 'missing': missing})
        if args.scope in ('all', 'frontend'):
            validate_mobile_manifest(suite, frontend)
            npm = shutil.which('npm.cmd' if os.name == 'nt' else 'npm')
            node = shutil.which('node')
            if not npm or not node:
                raise RuntimeError('Node/npm unavailable')
            if check('frontend-build', [npm, 'run', 'build'], frontend):
                with socket.socket() as candidate:
                    candidate.bind(('127.0.0.1', 0)); port = candidate.getsockname()[1]
                base = f'http://127.0.0.1:{port}'
                env.update(ZHIMOU_REGRESSION_BASE_URL=base, MOBILE_TEST_BASE=base, P2_URL=base + '/mobile/?mode=demo')
                with (run / 'preview.log').open('w', encoding='utf-8') as log:
                    preview = spawn([node, 'node_modules/vite/bin/vite.js', 'preview', '--host', '127.0.0.1', '--port', str(port), '--strictPort'], frontend, env, log)
                    try:
                        deadline = time.monotonic() + 30
                        while True:
                            if preview.poll() is not None:
                                raise RuntimeError('Owned preview exited before readiness')
                            try:
                                with urllib.request.urlopen(base, timeout=1) as response:
                                    if response.status == 200: break
                            except OSError:
                                pass
                            if time.monotonic() > deadline: raise RuntimeError('Owned preview readiness timed out')
                            time.sleep(.2)
                        for script in suite['browser']:
                            check(Path(script).stem, [node, script], frontend, timeout=150)
                        for script in suite.get('production_browser', []):
                            check(Path(script).stem, [node, script], frontend, timeout=150)
                    finally:
                        stop(preview)
        if args.scope == 'all':
            check('mobile-real-http', [sys.executable, str(ROOT / 'tools/mobile-p1/run.py')], ROOT, timeout=420)
    except Exception as exc:
        results.append({'name': 'gate-infrastructure', 'exit_code': 1, 'error': str(exc)})
    report = {'scope': args.scope, 'manifest_sha256': hashlib.sha256(MANIFEST.read_bytes()).hexdigest(),
        'passed': bool(results) and all(item['exit_code'] == 0 for item in results),
        'results': results, 'limits': ['Synthetic/intercepted regression; not production acceptance', 'PostgreSQL remains a separate CI job']}
    (run / 'result.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(f'{"PASS" if report["passed"] else "FAIL"} gate; Result: {run / "result.json"}', flush=True)
    return 0 if report['passed'] else 1

if __name__ == '__main__':
    sys.exit(main())
