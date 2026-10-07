"""Mobile browser -> owned HTTP backend, fresh SQLite/uploads, no demo seeding."""
import json
import os
from pathlib import Path
import secrets
import shutil
import socket
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parents[2]


def port():
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


def ready(url, process):
    for _ in range(150):
        if process.poll() is not None:
            raise RuntimeError('Owned server exited; inspect its isolated log')
        try:
            with urllib.request.urlopen(url, timeout=1) as r:
                if r.status == 200:
                    return
        except OSError:
            pass
        time.sleep(.2)
    raise RuntimeError('Owned server readiness timeout')


def main():
    runtime = ROOT / '.runtime' / ('mobile-p1-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '-' + secrets.token_hex(4))
    runtime.mkdir(parents=True)
    backend = ROOT / 'zhimou_gongbi/backend'
    frontend = ROOT / 'zhimou_gongbi/frontend'
    env = {key: value for key, value in os.environ.items() if not any(word in key.upper() for word in
        ('TOKEN', 'SECRET', 'PASSWORD', 'API_KEY', 'DATABASE', 'PG_DSN', 'UPLOAD', 'AI_', 'JWT', 'ENCRYPTION'))}
    env.update(PYTHONPATH=str(backend), DATABASE_URL='sqlite+aiosqlite:///' + (runtime / 'test.sqlite').as_posix(),
        ZHIMOU_JWT_SECRET=secrets.token_hex(32), ZHIMOU_ENCRYPTION_KEY=secrets.token_hex(32),
        SEED_DEMO_DATA='false', SEED_TEST_ACCOUNTS='false', OUTBOX_DISPATCH_ENABLED='false',
        UPLOAD_DIR=str(runtime / 'uploads'), AI_API_KEY='', ZHIMOU_AI_API_KEY='',
        AI_API_BASE_URL='http://127.0.0.1:1', MOBILE_P1_ROOT=str(runtime), DEBUG='false')
    env['ZHIMOU_TEST_RUNTIME_ROOT'] = str(runtime / 'pytest')
    (runtime / 'uploads').mkdir()
    with (runtime / 'schema-tests.log').open('w', encoding='utf-8') as log:
        subprocess.run([sys.executable, '-m', 'pytest', str(backend / 'tests/test_daily_log_update_date.py'), str(backend / 'tests/test_stage1b_guards.py'), str(backend / 'tests/test_stage2a_guards.py'), str(backend / 'tests/test_migration_fk_type_consistency.py'),
            '-q', '-p', 'no:cacheprovider'], cwd=runtime, env=env, stdout=log, stderr=subprocess.STDOUT, check=True)
    subprocess.run([sys.executable, str(ROOT / 'tools/mobile-p1/fixture.py')], cwd=runtime, env=env, check=True)
    subprocess.run([sys.executable, str(ROOT / 'tools/mobile-high/fixture.py')], cwd=runtime, env=env, check=True)
    api_port, ui_port = port(), port()
    base = f'http://127.0.0.1:{ui_port}'
    env.update(VITE_API_PROXY_TARGET=f'http://127.0.0.1:{api_port}', MOBILE_P1_BASE=base)
    with (runtime / 'build.log').open('w', encoding='utf-8') as log:
        subprocess.run([shutil.which('npm.cmd' if os.name == 'nt' else 'npm'), 'run', 'build'],
            cwd=frontend, env=env, stdout=log, stderr=subprocess.STDOUT, check=True)
    processes = []
    logs = []
    try:
        for name, command, cwd in [
            ('backend', [sys.executable, '-m', 'uvicorn', 'app.main:app', '--lifespan', 'off', '--host', '127.0.0.1', '--port', str(api_port)], runtime),
            ('frontend', [shutil.which('node'), 'node_modules/vite/bin/vite.js', 'preview', '--host', '127.0.0.1', '--port', str(ui_port), '--strictPort'], frontend),
        ]:
            log = (runtime / (name + '.log')).open('w', encoding='utf-8'); logs.append(log)
            processes.append(subprocess.Popen(command, cwd=cwd, env=env, stdout=log, stderr=subprocess.STDOUT,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0))
        ready(f'http://127.0.0.1:{api_port}/api/v1/health', processes[0])
        ready(base + '/mobile/', processes[1])
        with (runtime / 'browser.log').open('w', encoding='utf-8') as log:
            result = subprocess.run([shutil.which('node'), 'tests/mobileRealHttp.p1.mjs'], cwd=frontend,
                env=env, stdout=log, stderr=subprocess.STDOUT, timeout=240)
            if result.returncode == 0:
                result = subprocess.run([shutil.which('node'), 'tests/mobileHigh.real.mjs'], cwd=frontend,
                    env=env, stdout=log, stderr=subprocess.STDOUT, timeout=240)
        print(json.dumps({'exit_code': result.returncode, 'evidence': str(runtime)}, ensure_ascii=False))
        return result.returncode
    finally:
        for process in reversed(processes):
            if process.poll() is None:
                process.terminate()
                try: process.wait(timeout=10)
                except subprocess.TimeoutExpired: process.kill(); process.wait()
        for log in logs: log.close()


if __name__ == '__main__':
    sys.exit(main())
