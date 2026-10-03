"""Recheck historical dictionary guards using synthetic in-memory data only."""
from pathlib import Path
import os
import sys


def main():
    proof = Path(__file__).resolve().parent
    repo = proof.parents[3]
    backend = repo / "zhimou_gongbi/backend"
    runtime = repo / ".runtime/software-goal-dictionary-audit"
    runtime.mkdir(exist_ok=False)
    keep = {k: v for k, v in os.environ.items() if k.upper() in {
        "SYSTEMROOT", "WINDIR", "PATH", "TEMP", "TMP", "USERNAME",
    }}
    os.environ.clear()
    os.environ.update(keep)
    os.environ.update(
        DATABASE_URL="sqlite+aiosqlite:///:memory:",
        ZHIMOU_JWT_SECRET="synthetic-goal-audit-key-not-a-business-secret-20261002",
        ZHIMOU_ENCRYPTION_KEY="synthetic-goal-audit-encryption-not-a-business-secret",
        SEED_DEMO_DATA="false", SEED_TEST_ACCOUNTS="false", DEBUG="false",
        PYTEST_DISABLE_PLUGIN_AUTOLOAD="1", ZHIMOU_TEST_RUNTIME_ROOT=str(runtime),
    )
    os.chdir(runtime)
    sys.path.insert(0, str(backend))
    from pydantic_settings.sources import DotEnvSettingsSource
    DotEnvSettingsSource._read_env_files = lambda self: {}
    import pytest
    return pytest.main([
        "-q", "-p", "no:cacheprovider", "--override-ini", "addopts=",
        "--junitxml=" + str(proof / "dictionary-guard-junit.xml"),
        str(backend / "tests/test_dictionary_mainline_governance.py"),
    ])


if __name__ == "__main__":
    raise SystemExit(main())
