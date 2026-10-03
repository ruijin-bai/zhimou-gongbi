from pathlib import Path
import os
import sys

repo = Path(__file__).resolve().parents[1]
backend = repo / 'zhimou_gongbi/backend'
runtime = repo / '.runtime/r14-evidence-tests'
runtime.mkdir(exist_ok=True)
keep = {k: v for k, v in os.environ.items() if k.upper() in {'SYSTEMROOT', 'WINDIR', 'PATH', 'TEMP', 'TMP', 'USERNAME'}}
os.environ.clear(); os.environ.update(keep)
os.environ.update(DATABASE_URL='sqlite+aiosqlite:///:memory:', SEED_DEMO_DATA='false', SEED_TEST_ACCOUNTS='false', DEBUG='false',
    ZHIMOU_JWT_SECRET='synthetic-r14-not-business-key', ZHIMOU_ENCRYPTION_KEY='synthetic-r14-not-business-encryption',
    ZHIMOU_TEST_RUNTIME_ROOT=str(runtime), PYTEST_DISABLE_PLUGIN_AUTOLOAD='1')
os.chdir(runtime); sys.path.insert(0, str(backend))
from pydantic_settings.sources import DotEnvSettingsSource
DotEnvSettingsSource._read_env_files = lambda self: {}
import pytest
raise SystemExit(pytest.main(['-q', '-p', 'no:cacheprovider', '--override-ini', 'addopts=', '--junitxml=' + str(runtime / 'junit.xml')]
    + [str(backend / 'tests' / name) for name in ['test_task_evidence_handoff.py', 'test_p6_risk_api.py', 'test_p6_risk_explanations.py', 'test_mainline_configuration_statistics.py']]))
