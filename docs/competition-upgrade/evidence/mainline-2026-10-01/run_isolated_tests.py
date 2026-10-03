"""Run repository tests without reading .env or connecting to business data."""
import os
import secrets
import sys
from pathlib import Path

from pydantic_settings.sources import DotEnvSettingsSource

# This changes only this test process, before app.config is imported.
DotEnvSettingsSource.__call__ = lambda self: {}
DotEnvSettingsSource._read_env_files = lambda self: {}
os.environ["ZHIMOU_JWT_SECRET"] = secrets.token_hex(32)
os.environ["ZHIMOU_ENCRYPTION_KEY"] = secrets.token_hex(32)
os.environ["DATABASE_URL"] = "sqlite+aiosqlite:///:memory:"
os.environ["DEBUG"] = "false"
os.environ["SEED_TEST_ACCOUNTS"] = "true"
os.environ["SEED_DEMO_DATA"] = "false"
os.environ["ZHIMOU_TEST_SYNTHETIC_FIXTURES"] = "1"
os.environ["OUTBOX_DISPATCH_ENABLED"] = "false"
os.environ.pop("ZHIMOU_TEST_PG_DSN", None)
backend = Path.cwd()
upload_root = backend / ".pytest_tmp" / ("mainline_uploads_" + str(os.getpid()))
upload_root.mkdir(parents=True, exist_ok=True)
os.environ["UPLOAD_DIR"] = str(upload_root)
sys.path.insert(0, str(backend))
import pytest

class IsolationGuard:
    def pytest_sessionstart(self, session):
        import seed
        async def reject_seed(*args, **kwargs):
            raise RuntimeError("isolated tests require minimal synthetic fixtures; product seed() is forbidden")
        seed.seed = reject_seed

raise SystemExit(pytest.main(sys.argv[1:], plugins=[IsolationGuard()]))
