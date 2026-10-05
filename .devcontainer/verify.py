"""Verify configuration and lifecycle behavior without Docker or a real database.

External dependencies are explicit test doubles. This checks orchestration, not
the application, PostgreSQL, container build, or GitHub's port forwarding.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest

HERE = Path(__file__).resolve().parent

# Test-only executable: no dependencies are installed and no business DB is used.
DOUBLE = r'''#!/usr/bin/env python3
import http.server, json, os, pathlib, signal, sys
name = pathlib.Path(sys.argv[0]).name
args = sys.argv[1:]
state = pathlib.Path(os.environ['CS_TEST_STATE'])
def event(value):
    with (state / 'events').open('a') as f: f.write(value + '\n')
if name == 'python3':
    if args[:2] == ['-m', 'venv']:
        path = pathlib.Path(args[2]) / 'bin' / 'python'
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(pathlib.Path(sys.argv[0]).read_text())
        path.chmod(0o755)
        sys.exit(0)
    if args[:1] == ['-c'] and 'sys.version_info' in args[1]: sys.exit(0)
    os.execv(os.environ['CS_TEST_PYTHON'], [os.environ['CS_TEST_PYTHON'], *args])
if name == 'python':
    if args[:2] == ['-m', 'pip']: event('pip'); sys.exit(0)
    if args[:2] == ['-m', 'alembic']: event('migration'); sys.exit(0)
    if args[:1] == ['-c'] and 'from seed import seed' in args[1]: event('bootstrap'); sys.exit(0)
    if args[:2] == ['-m', 'tools.siteloop_sim.lekki_sim']:
        event('simulation')
        if os.environ.get('CS_TEST_FAIL_SIM'):
            (state / 'projects').write_text('1'); sys.exit(7)
        (state / 'projects').write_text('2'); sys.exit(0)
    if args[:2] != ['-m', 'uvicorn']:
        os.execv(os.environ['CS_TEST_PYTHON'], [os.environ['CS_TEST_PYTHON'], *args])
    port = int(args[args.index('--port') + 1])
elif name == 'node':
    if args[:1] == ['-p']: print('24'); sys.exit(0)
    port = 3000
elif name == 'npm': event('npm'); sys.exit(0)
elif name == 'initdb':
    path = pathlib.Path(args[args.index('-D') + 1]); path.mkdir(parents=True, exist_ok=True)
    (path / 'PG_VERSION').write_text('15'); event('initdb'); sys.exit(0)
elif name == 'pg_ctl':
    flag = state / 'pg-running'
    if 'status' in args: sys.exit(0 if flag.exists() else 3)
    if 'start' in args: flag.touch(); event('pg-start')
    if 'stop' in args: flag.unlink(missing_ok=True); event('pg-stop')
    sys.exit(0)
elif name == 'createdb': event('createdb'); (state / 'db-exists').touch(); sys.exit(0)
elif name == 'psql':
    query = args[-1]
    if 'pg_database' in query: print('1' if (state / 'db-exists').exists() else '')
    elif 'COUNT(*) FROM projects' in query: print((state / 'projects').read_text() if (state / 'projects').exists() else '0')
    else: print('1')
    sys.exit(0)
else: raise SystemExit('unexpected double ' + name)
class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200); self.end_headers()
        self.wfile.write(b'{"code":200}' if '/api/' in self.path else b'<html>test double</html>')
    def log_message(self, *args): pass
http.server.HTTPServer.allow_reuse_address = True
http.server.HTTPServer(('127.0.0.1', port), Handler).serve_forever()
'''


class CodespacesTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='siteloop-cs-check-')
        self.root = Path(self.temp.name)
        shutil.copytree(HERE, self.root / '.devcontainer')
        (self.root / 'zhimou_gongbi/backend').mkdir(parents=True)
        (self.root / 'zhimou_gongbi/backend/requirements.txt').touch()
        (self.root / 'zhimou_gongbi/frontend').mkdir(parents=True)
        self.state = self.root / '.runtime/codespaces'
        self.state.mkdir(parents=True)
        bindir = self.root / 'test-bin'
        bindir.mkdir()
        # Use the real interpreter for the shebang, avoiding fake-python recursion.
        double = DOUBLE.replace('#!/usr/bin/env python3', '#!' + sys.executable, 1)
        for name in ('python3', 'node', 'npm', 'initdb', 'pg_ctl', 'createdb', 'psql'):
            path = bindir / name
            path.write_text(double)
            path.chmod(0o755)
        self.env = {
            **os.environ, 'PATH': str(bindir) + ':' + os.environ['PATH'],
            'CS_TEST_STATE': str(self.state), 'CS_TEST_PYTHON': sys.executable,
        }
        # common.sh prepends real PG binaries in a devcontainer; the fixtures
        # remove that prepend so explicit doubles win even on machines with PG.
        common = self.root / '.devcontainer/common.sh'
        common.write_text(common.read_text().replace('export PATH="/usr/lib/postgresql/15/bin:$PATH"', ':'))
        setup = self.root / '.devcontainer/setup.sh'
        setup.write_text(setup.read_text().replace('if [[ "$(id -u)" == 0 ]]; then', 'if false; then'))

    def tearDown(self):
        # Stop only PIDs in this temporary fixture; no unknown process is killed.
        if (self.state / 'backend.env').exists():
            self.run_script('stop.sh', check=False)
        self.temp.cleanup()

    def run_script(self, name, *, check=True, env=None):
        result = subprocess.run(
            ['bash', str(self.root / '.devcontainer' / name)], cwd=self.root,
            env=env or self.env, text=True, capture_output=True, timeout=45,
        )
        if check and result.returncode:
            logs = '\n'.join(path.read_text() for path in self.state.glob('*.log'))
            self.fail(f'{name}: {result.stdout}\n{result.stderr}\n{logs}')
        return result

    def events(self):
        return (self.state / 'events').read_text().splitlines()

    def test_configuration_and_shell_syntax(self):
        config = json.loads((HERE / 'devcontainer.json').read_text())
        self.assertEqual(config['forwardPorts'], [3000])
        self.assertEqual(config['remoteUser'], 'vscode')
        self.assertEqual(config['waitFor'], 'postStartCommand')
        self.assertNotIn('public', json.dumps(config))
        for name in ('common.sh', 'setup.sh', 'start.sh', 'stop.sh'):
            subprocess.run(['bash', '-n', str(HERE / name)], check=True)

    def test_repeat_setup_preserves_credentials_and_never_reseeds(self):
        self.run_script('setup.sh')
        before = (self.state / 'backend.env').read_bytes()
        login = (self.state / 'login.txt').read_bytes()
        self.run_script('setup.sh')
        self.assertEqual(before, (self.state / 'backend.env').read_bytes())
        self.assertEqual(login, (self.state / 'login.txt').read_bytes())
        self.assertEqual(self.events().count('simulation'), 1)
        self.assertEqual(self.events().count('initdb'), 1)
        self.assertEqual((self.state / 'backend.env').stat().st_mode & 0o777, 0o600)

    def test_partial_simulation_is_preserved_and_not_retried(self):
        result = self.run_script('setup.sh', check=False, env={**self.env, 'CS_TEST_FAIL_SIM': '1'})
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse((self.state / 'simulation-ready').exists())
        result = self.run_script('setup.sh', check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual((self.state / 'projects').read_text(), '1')
        self.assertEqual(self.events().count('simulation'), 1)

    def test_external_database_is_rejected_before_writes(self):
        self.run_script('setup.sh')
        env = self.state / 'backend.env'
        env.write_text(env.read_text().replace('127.0.0.1:55435', 'example.com:5432'))
        before = self.events()
        result = self.run_script('start.sh', check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(before, self.events())
        self.assertIn('拒绝连接', result.stderr)

    def test_start_stop_resume_and_owned_pids(self):
        reported_pid = int(Path('/proc/self/status').read_text().split('Pid:', 1)[1].splitlines()[0].strip())
        if reported_pid != os.getpid():
            self.skipTest('sandbox virtualizes PIDs; /proc ownership requires a normal Linux runner')
        for port in (3000, 8121):
            with socket.socket() as sock:
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                try:
                    sock.bind(('127.0.0.1', port))
                except OSError:
                    self.skipTest(f'port {port} already in use')
        self.run_script('setup.sh')
        self.run_script('start.sh')
        before = [(self.state / f'{name}.pid').read_text() for name in ('backend', 'frontend')]
        # Repeating start keeps the existing services, and does not hold the lock.
        self.run_script('start.sh')
        self.assertEqual(before, [(self.state / f'{name}.pid').read_text() for name in ('backend', 'frontend')])
        self.run_script('stop.sh')
        self.assertFalse((self.state / 'backend.pid').exists())
        self.run_script('start.sh')
        self.assertEqual(self.events().count('simulation'), 1)
        self.assertEqual(self.events().count('pg-start'), 2)
        self.run_script('stop.sh')


if __name__ == '__main__':
    unittest.main(verbosity=2)
