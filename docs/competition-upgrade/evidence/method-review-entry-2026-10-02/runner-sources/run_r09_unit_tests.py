"""Independent bounded method-inspect regression; no real configuration."""
from pathlib import Path
import os
import sys
import uuid

repo = Path(__file__).resolve().parents[1]
backend = repo / 'zhimou_gongbi/backend'
root = repo / '.runtime' / ('r09-independent-unit-' + uuid.uuid4().hex[:12])
root.mkdir()
from pydantic_settings.sources import DotEnvSettingsSource
DotEnvSettingsSource._read_env_files = lambda self: {}
DotEnvSettingsSource.__call__ = lambda self: {}
for key in list(os.environ):
    if 'API_KEY' in key or key in {'DATABASE_URL', 'ZHIMOU_TEST_PG_DSN', 'AI_API_BASE_URL'}:
        os.environ.pop(key)
os.environ.update(DATABASE_URL='sqlite+aiosqlite:///:memory:',
    ZHIMOU_JWT_SECRET='r09-independent-synthetic-only-jwt-secret-64-chars',
    SEED_DEMO_DATA='false', OUTBOX_DISPATCH_ENABLED='false',
    ZHIMOU_TEST_RUNTIME_ROOT=str(root), UPLOAD_DIR=str(root / 'uploads'),
    ZHIMOU_TEST_SYNTHETIC_FIXTURES='0')
sys.path.insert(0, str(backend))
os.chdir(backend)
import pytest
targets = [
    'tests/test_method_comparison_api.py',
    'tests/test_c05_findings_independent.py',
    'tests/test_c05_findings_evaluation.py',
    'tests/test_c05_eval_mainline.py',
    'tests/test_recognition_methods.py',
    'tests/test_recognition_joint_methods.py',
]
print('Independent synthetic method regression; artifact root: ' + str(root))
raise SystemExit(pytest.main(['-q', '--tb=short', '--junitxml=' + str(root / 'pytest-junit.xml'), *targets]))
