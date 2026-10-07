"""M11 isolated PostgreSQL acceptance; --help has no application/Docker calls.

Execution is opt-in. Only a newly named, ID-checked container is removed. All
artifacts belong to a fresh repository .runtime directory; credentials stay in
process environments and are redacted before any subprocess output is saved.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys
import time
from datetime import datetime, timezone
import uuid
import xml.etree.ElementTree as ET


BACKEND = Path(__file__).resolve().parents[1]
REPOSITORY = BACKEND.parents[1]
RUNTIME = REPOSITORY / ".runtime"
IMAGE = "postgres:15-alpine"

# Written only inside the unique runtime directory when --execute is supplied.
# Block file reading before constructing Settings, not merely its returned data.
CHILD_SOURCE = r'''
import asyncio
import hashlib
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tarfile

from pydantic_settings.sources import DotEnvSettingsSource
DotEnvSettingsSource._read_env_files = lambda self: {}
DotEnvSettingsSource.__call__ = lambda self: {}

backend = Path(os.environ["ZHIMOU_ACCEPTANCE_BACKEND"]).resolve()
root = Path(os.environ["ZHIMOU_TEST_RUNTIME_ROOT"]).resolve()
sys.path.insert(0, str(backend))

# Windows owner-only mkdir can immediately lock out this process (existing
# conftest documents the local ACL failure). Backup subprocesses need the same
# directory compatibility before tempfile.TemporaryDirectory is constructed.
if os.name == "nt":
    original_mkdir = os.mkdir
    def mkdir_accessible(path, mode=0o777, *args, **kwargs):
        if isinstance(mode, int) and (mode & 0o077) == 0:
            mode = 0o755
        return original_mkdir(path, mode, *args, **kwargs)
    os.mkdir = mkdir_accessible

def local_path(value):
    path = Path(value).resolve()
    path.relative_to(root)
    if path == root:
        raise RuntimeError("artifact must be below this run directory")
    return path

async def snapshot():
    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import create_async_engine
    from sqlalchemy.pool import NullPool
    engine = create_async_engine(os.environ["DATABASE_URL"], poolclass=NullPool)
    result = {}
    try:
        async with engine.connect() as conn:
            tables = (await conn.execute(text(
                "SELECT table_name FROM information_schema.tables "
                "WHERE table_schema='public' AND table_type='BASE TABLE' "
                "ORDER BY table_name"
            ))).scalars().all()
            quote = engine.dialect.identifier_preparer.quote
            for table in tables:
                rows = await conn.stream(text(
                    "SELECT to_jsonb(t)::text FROM public." + quote(table) +
                    " AS t ORDER BY to_jsonb(t)::text"
                ))
                digest, count = hashlib.sha256(), 0
                async for row in rows:
                    digest.update(row[0].encode("utf-8") + b"\n")
                    count += 1
                result[table] = {"rows": count, "sha256": digest.hexdigest()}
    finally:
        await engine.dispose()
    local_path(os.environ["ZHIMOU_SNAPSHOT_PATH"]).write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"snapshot_tables": len(result)}, sort_keys=True))

mode = sys.argv[1]
if mode == "migrate":
    from alembic import command
    from alembic.config import Config
    cfg = Config(str(backend / "alembic.ini"))
    cfg.set_main_option("script_location", str(backend / "alembic"))
    command.upgrade(cfg, "head")
elif mode == "target":
    runpy.run_path(str(backend / "tools/check_pg_target.py"), run_name="__main__")
elif mode == "upgrade-preservation":
    runpy.run_path(str(backend / "tools/mainline_upgrade_preservation.py"), run_name="__main__")
elif mode == "http-check":
    runpy.run_path(str(backend / "tools/mainline_http_acceptance.py"), run_name="__main__")
elif mode == "browser-check":
    frontend = backend.parent / "frontend"
    raise SystemExit(subprocess.run(["node", "tools/e2e/mainline-real-roles.mjs"],
        cwd=frontend, env=os.environ.copy(), check=False).returncode)
elif mode == "schema":
    sys.argv = ["pg_schema_diff", "--pg-dsn",
                os.environ["DATABASE_URL"].replace("+asyncpg", "")]
    runpy.run_path(str(backend / "tools/pg_schema_diff.py"), run_name="__main__")
elif mode == "pytest":
    import pytest
    report = local_path(os.environ["ZHIMOU_JUNIT_PATH"])
    class IsolationGuard:
        def pytest_sessionstart(self, session):
            from app import database
            from app.config import settings
            from sqlalchemy.engine import make_url
            from sqlalchemy.pool import NullPool
            if database.engine.dialect.name != "postgresql":
                raise RuntimeError("global test engine is not PostgreSQL")
            if not isinstance(database.engine.pool, NullPool):
                raise RuntimeError("PG tests require conftest NullPool across TestClient loops")
            if database.engine.url != make_url(os.environ["DATABASE_URL"]):
                raise RuntimeError("global test engine escaped the owned PG target")
            local_path(settings.UPLOAD_DIR)
            local_path(os.environ["PYTEST_DEBUG_TEMPROOT"])
            if settings.SEED_DEMO_DATA:
                raise RuntimeError("demo seeding must remain disabled")
            import seed
            async def reject_product_seed(*args, **kwargs):
                raise RuntimeError("M11 requires test-only fixtures; product seed() is forbidden")
            seed.seed = reject_product_seed
    raise SystemExit(pytest.main([
        *json.loads(os.environ["ZHIMOU_PYTEST_TARGETS"]), "-m", "not live_api and not live", "-q", "-rs", "--tb=line",
        "-p", "no:cacheprovider", "--junitxml", str(report),
    ], plugins=[IsolationGuard()]))
elif mode in {"backup", "verify"}:
    archive = local_path(os.environ["ZHIMOU_BUNDLE_PATH"])
    uploads = local_path(os.environ["UPLOAD_DIR"])
    if mode == "backup":
        sys.argv = ["backup_bundle", "create", "--out", str(archive),
                    "--uploads-dir", str(uploads), "--docker-container",
                    os.environ["ZHIMOU_ACCEPTANCE_CONTAINER"]]
    else:
        sys.argv = ["backup_bundle", "verify", "--archive", str(archive)]
    runpy.run_path(str(backend / "tools/backup_bundle.py"), run_name="__main__")
elif mode == "snapshot":
    asyncio.run(snapshot())
elif mode == "restore":
    # The orchestrator has already created a second database in its own container.
    # Strict pg_restore avoids backup_bundle's historical acceptance of exit code 1.
    archive = local_path(os.environ["ZHIMOU_BUNDLE_PATH"])
    uploads = local_path(os.environ["UPLOAD_DIR"])
    work = local_path(str(root / "restore-extracted"))
    work.mkdir(exist_ok=False)
    with tarfile.open(archive, "r:gz") as tar:
        tar.extractall(work, filter="data")
    manifest = json.loads((work / "backup-manifest.json").read_text(encoding="utf-8"))
    dump = work / "database.dump"
    if hashlib.sha256(dump.read_bytes()).hexdigest() != manifest["database_dump"]["sha256"]:
        raise RuntimeError("restore dump checksum mismatch")
    container = os.environ["ZHIMOU_ACCEPTANCE_CONTAINER"]
    subprocess.run(["docker", "cp", str(dump), container + ":/tmp/m11-restore.dump"], check=True)
    subprocess.run(["docker", "exec", container, "pg_restore", "--exit-on-error",
                    "--clean", "--if-exists", "-U", os.environ["DB_USER"],
                    "-d", os.environ["DB_NAME"], "/tmp/m11-restore.dump"], check=True)
    uploads.mkdir(exist_ok=False)
    for entry in manifest["files"]:
        relative = Path(entry["path"])
        src = (work / "uploads" / relative).resolve()
        src.relative_to((work / "uploads").resolve())
        dest = local_path(str(uploads / relative))
        dest.relative_to(uploads)
        data = src.read_bytes()
        if hashlib.sha256(data).hexdigest() != entry["sha256"]:
            raise RuntimeError("restore upload checksum mismatch")
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
    print(json.dumps({"restored_uploads": len(manifest["files"])}))
else:
    raise SystemExit("unknown isolated acceptance mode")
'''


class AcceptanceFailure(RuntimeError):
    pass


def checked_junit(path: Path, targets: list[str]) -> dict:
    """An owned PG gate must execute every selected module without skips."""
    report = ET.parse(path).getroot()
    cases = report.findall('.//testcase')
    modules = [Path(target).stem for target in targets if target.endswith('.py')]
    missing = [module for module in modules if not any(
        module in case.get('classname', '').split('.') for case in cases)]
    result = {'cases': len(cases), 'failures': len(report.findall('.//failure')),
              'errors': len(report.findall('.//error')), 'skipped': len(report.findall('.//skipped')),
              'missing_modules': missing}
    if not cases or result['failures'] or result['errors'] or result['skipped'] or missing:
        raise AcceptanceFailure('PG JUnit incomplete or unsuccessful: ' + json.dumps(result))
    return result


def _below_runtime(path: Path) -> Path:
    resolved = path.resolve()
    resolved.relative_to(RUNTIME.resolve())
    if resolved == RUNTIME.resolve():
        raise ValueError("run path must be below repository .runtime")
    return resolved


def _clean_environment() -> dict[str, str]:
    # Do not forward AI credentials, live URLs, inherited DSNs, or Docker auth.
    allowed = {
        "PATH", "SYSTEMROOT", "WINDIR", "PATHEXT", "COMSPEC", "USERPROFILE",
        "APPDATA", "LOCALAPPDATA", "PROGRAMFILES", "PROGRAMFILES(X86)",
        "USERNAME", "USER", "LANG", "LC_ALL",
    }
    return {key: value for key, value in os.environ.items() if key.upper() in allowed}


class AcceptanceRun:
    def __init__(self, args: argparse.Namespace):
        self.args = args
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        token = uuid.uuid4().hex
        self.root = _below_runtime(RUNTIME / f"mainline-pg-{stamp}-{token[:12]}")
        self.root.mkdir(parents=True, exist_ok=False)
        for name in ("docker-config", "tmp", "uploads", "logs", "pytest-tmp"):
            _below_runtime(self.root / name).mkdir()
        self.container = f"zhimou_m11_pg_{token}"
        self.container_id: str | None = None
        self.container_probe = None
        self.user = f"m11_{token[:12]}"
        self.database = f"m11_{token[:12]}"
        self.password = secrets.token_hex(32)
        self.jwt = secrets.token_hex(32)
        self.encryption = base64.urlsafe_b64encode(secrets.token_bytes(32)).decode("ascii")
        self.secrets = [self.password, self.jwt, self.encryption]
        self.env = _clean_environment()
        self.env.update({
            "DOCKER_CONFIG": str(self.root / "docker-config"),
            "TEMP": str(self.root / "tmp"), "TMP": str(self.root / "tmp"),
            "TMPDIR": str(self.root / "tmp"), "PYTHONIOENCODING": "utf-8",
            "PYTHONDONTWRITEBYTECODE": "1", "PYTHONPATH": str(BACKEND),
            "ZHIMOU_JWT_SECRET": self.jwt, "ZHIMOU_ENCRYPTION_KEY": self.encryption,
            "DB_USER": self.user, "DB_NAME": self.database, "DB_PASSWORD": self.password,
            "POSTGRES_USER": self.user, "POSTGRES_DB": self.database,
            "POSTGRES_PASSWORD": self.password,
            "SEED_DEMO_DATA": "false", "SEED_TEST_ACCOUNTS": "true",
            "OUTBOX_DISPATCH_ENABLED": "false", "AI_API_KEY": "",
            "ZHIMOU_AI_API_KEY": "", "AI_API_BASE_URL": "",
            "UPLOAD_DIR": str(self.root / "uploads"), "DEBUG": "false",
            "ZHIMOU_TEST_RUNTIME_ROOT": str(self.root),
            "ZHIMOU_TEST_SYNTHETIC_FIXTURES": "1",
            "PYTEST_DEBUG_TEMPROOT": str(self.root / "pytest-tmp"),
            "ZHIMOU_ACCEPTANCE_BACKEND": str(BACKEND),
            "ZHIMOU_ACCEPTANCE_CONTAINER": self.container,
            "ZHIMOU_JUNIT_PATH": str(self.root / "pytest-junit.xml"),
            "ZHIMOU_BUNDLE_PATH": str(self.root / "backup-bundle.tar.gz"),
            "ZHIMOU_PYTEST_TARGETS": json.dumps([str(BACKEND / t) for t in args.pytest_targets]),
        })
        self.runner = _below_runtime(self.root / "isolated_runner.py")
        self.runner.write_text(CHILD_SOURCE, encoding="utf-8")
        self.summary = {
            "status": "running", "run_root": str(self.root), "image": IMAGE,
            "container": self.container, "started_at": datetime.now(timezone.utc).isoformat(),
            "steps": [], "restore_requested": args.restore_check,
            "scope": "isolated PG integration plus independent SQLite cases; non-live tests",
            "pytest_targets": args.pytest_targets,
        }

    def redact(self, value: str) -> str:
        for secret in self.secrets:
            value = value.replace(secret, "[REDACTED]")
        value = re.sub(r"postgres(?:ql)?(?:\+[\w]+)?://[^\s\"'<>]+", "[REDACTED_DSN]", value)
        value = re.sub(r"(?i)Bearer\s+[A-Za-z0-9._~+/=-]+", "Bearer [REDACTED]", value)
        value = re.sub(r"\beyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\b", "[REDACTED_JWT]", value)
        return value

    def save_summary(self) -> None:
        path = _below_runtime(self.root / "summary.json")
        path.write_text(self.redact(json.dumps(self.summary, ensure_ascii=False, indent=2)), encoding="utf-8")

    def command(self, step: str, argv: list[str], *, timeout: int | None = None,
                env: dict[str, str] | None = None, required: bool = True) -> subprocess.CompletedProcess:
        started = time.monotonic()
        try:
            result = subprocess.run(argv, cwd=str(BACKEND), env=env or self.env,
                                    capture_output=True, text=True, encoding="utf-8",
                                    errors="replace", timeout=timeout or self.args.step_timeout,
                                    check=False)
        except subprocess.TimeoutExpired as exc:
            parts = (exc.stdout or b"", exc.stderr or b"")
            output = "".join(part.decode("utf-8", "replace") if isinstance(part, bytes) else part
                             for part in parts)
            result = subprocess.CompletedProcess(argv, 124, output, "step timeout")
        if step == "pytest-non-live":
            report = _below_runtime(self.root / "pytest-junit.xml")
            if report.is_file():
                report.write_text(self.redact(report.read_text(encoding="utf-8")), encoding="utf-8")
        output = self.redact(result.stdout + "\n" + result.stderr)
        logfile = _below_runtime(self.root / "logs" / f"{len(self.summary['steps']):02d}-{step}.log")
        logfile.write_text(output, encoding="utf-8")
        item = {"step": step, "exit_code": result.returncode, "log": str(logfile),
                "seconds": round(time.monotonic() - started, 3)}
        self.summary["steps"].append(item)
        self.save_summary()
        print(json.dumps(item, ensure_ascii=False), flush=True)
        if required and result.returncode:
            raise AcceptanceFailure(f"{step} failed; see sanitized log {logfile}")
        return result

    def docker(self, step: str, *argv: str, **kwargs) -> subprocess.CompletedProcess:
        return self.command(step, ["docker", "--config", self.env["DOCKER_CONFIG"], *argv], **kwargs)

    def child(self, step: str, mode: str, *, env: dict[str, str] | None = None,
              timeout: int | None = None, required: bool = True) -> subprocess.CompletedProcess:
        return self.command(step, [self.args.python, str(self.runner), mode], env=env,
                            timeout=timeout, required=required)

    def execute(self) -> None:
        # Docker picks a free loopback host port; no production or legacy compose port is used.
        network_args = []
        if self.args.container_check:
            from mainline_container_acceptance import ContainerProbe
            self.container_probe = ContainerProbe(self)
            self.container_probe.prepare()
            network_args = ["--network", self.container_probe.network]
        result = self.docker("container-create", "run", "--detach", "--pull=never", *network_args,
            "--name", self.container, "--publish", "127.0.0.1::5432",
            "--env", "POSTGRES_USER", "--env", "POSTGRES_PASSWORD", "--env", "POSTGRES_DB",
            "--tmpfs", "/var/lib/postgresql/data:rw", IMAGE)
        container_id = result.stdout.strip()
        if not re.fullmatch(r"[0-9a-f]{64}", container_id):
            raise AcceptanceFailure("Docker did not return one valid owned container ID")
        self.container_id = container_id
        port_text = self.docker("container-port", "port", self.container_id, "5432/tcp").stdout.strip()
        matched = re.fullmatch(r"127\.0\.0\.1:(\d+)", port_text)
        if not matched or not 1 <= int(matched[1]) <= 65535:
            raise AcceptanceFailure("Docker binding is not one loopback random port")
        port = int(matched[1])
        self.summary["host_port"] = port
        dsn = f"postgresql+asyncpg://{self.user}:{self.password}@127.0.0.1:{port}/{self.database}"
        self.secrets.extend([dsn, dsn.replace("+asyncpg", "")])
        self.env.update({"DATABASE_URL": dsn, "ZHIMOU_TEST_PG_DSN": dsn,
                         "ZHIMOU_ACCEPTANCE_PORT": str(port)})
        ready_by = time.monotonic() + self.args.ready_timeout
        while True:
            ready = self.docker("postgres-ready", "exec", self.container_id, "pg_isready",
                                "-U", self.user, "-d", self.database, timeout=10, required=False)
            if ready.returncode == 0:
                break
            if time.monotonic() >= ready_by:
                raise AcceptanceFailure("isolated PostgreSQL readiness deadline exceeded")
            time.sleep(1)
        self.child("migration-head", "migrate")
        self.child("postgres-target", "target")
        self.child("schema-diff", "schema")
        legacy = self.database + "_legacy036"
        self.docker("legacy-database-create", "exec", self.container_id, "createdb", "-U", self.user, legacy)
        legacy_env = dict(self.env)
        legacy_dsn = f"postgresql+asyncpg://{self.user}:{self.password}@127.0.0.1:{port}/{legacy}"
        self.secrets.extend([legacy_dsn, legacy_dsn.replace("+asyncpg", "")])
        legacy_env.update(DATABASE_URL=legacy_dsn, ZHIMOU_TEST_PG_DSN=legacy_dsn, DB_NAME=legacy)
        self.child("legacy-upgrade-preservation", "upgrade-preservation", env=legacy_env)
        self.summary["upgrade_preservation"] = json.loads((self.root / "upgrade-preservation.json").read_text(encoding="utf-8"))
        self.child("pytest-non-live", "pytest", timeout=self.args.pytest_timeout)
        self.summary["pytest"] = checked_junit(self.root / "pytest-junit.xml", self.args.pytest_targets)
        if self.container_probe:
            self.container_probe.build()
            self.container_probe.check()
        self.env["ZHIMOU_SNAPSHOT_PATH"] = str(self.root / "database-before-backup.json")
        self.child("snapshot-before-backup", "snapshot")
        self.child("backup-bundle", "backup")
        self.child("backup-verify", "verify")
        bundle = _below_runtime(self.root / "backup-bundle.tar.gz")
        self.summary["backup"] = {"path": str(bundle), "bytes": bundle.stat().st_size,
                                  "sha256": hashlib.sha256(bundle.read_bytes()).hexdigest()}
        self.summary["restore"] = {"status": "prepared", "target": "second database in owned container",
                                   "uploads": str(self.root / "restored-uploads")}
        if self.args.restore_check:
            self.restore_check(port)
            if self.container_probe:
                self.container_probe.check(restored=True)
        # UI and recovery are independent gates. Preserve a UI failure while
        # still checking restoration; a failed UI gate can never yield pass.
        if self.container_probe and self.summary.get("role_browser", {}).get("status") != "passed":
            raise AcceptanceFailure("real-role-browser failed; recovery evidence retained, see its sanitized log/result")

    def restore_check(self, port: int) -> None:
        restored = self.database + "_restored"
        self.docker("restore-database-create", "exec", self.container_id or self.container,
                    "createdb", "-U", self.user, restored)
        env = dict(self.env)
        dsn = f"postgresql+asyncpg://{self.user}:{self.password}@127.0.0.1:{port}/{restored}"
        self.secrets.extend([dsn, dsn.replace("+asyncpg", "")])
        env.update({"DATABASE_URL": dsn, "ZHIMOU_TEST_PG_DSN": dsn, "DB_NAME": restored,
                    "UPLOAD_DIR": str(self.root / "restored-uploads"),
                    "ZHIMOU_SNAPSHOT_PATH": str(self.root / "database-after-restore.json")})
        self.child("restore-bundle-strict", "restore", env=env)
        self.child("restored-postgres-target", "target", env=env)
        self.child("snapshot-after-restore", "snapshot", env=env)
        before = json.loads((self.root / "database-before-backup.json").read_text(encoding="utf-8"))
        after = json.loads((self.root / "database-after-restore.json").read_text(encoding="utf-8"))
        if before != after:
            raise AcceptanceFailure("restored public table row counts/content hashes differ")
        self.summary["restore"].update({"status": "verified", "public_tables": len(after),
                                        "database_content_equal": True, "upload_hashes_equal": True})

    def cleanup(self) -> None:
        # Never resolve targets from a user-supplied container name or inspect its Env.
        if self.container_probe:
            self.container_probe.cleanup()
        if self.container_id is None:
            # docker run can time out after creation. Recover only this unique exact name.
            result = self.docker("owned-container-lookup", "container", "ls", "--all", "--no-trunc",
                "--filter", f"name=^/{self.container}$", "--format", "{{.ID}}|{{.Names}}", required=False)
            lines = [line.strip() for line in result.stdout.splitlines() if line.strip()]
            if result.returncode or not lines:
                self.summary["cleanup"] = "no owned container found" if not result.returncode else "lookup failed"
                if result.returncode:
                    raise AcceptanceFailure("cannot confirm owned container cleanup")
                if self.container_probe:
                    self.container_probe.cleanup_network()
                return
            if len(lines) != 1 or not re.fullmatch(r"[0-9a-f]{64}\|" + re.escape(self.container), lines[0]):
                raise AcceptanceFailure("owned container name/ID lookup did not match")
            self.container_id = lines[0].split("|", 1)[0]
        result = self.docker("owned-container-identity", "container", "ls", "--all", "--no-trunc",
            "--filter", f"id={self.container_id}", "--format", "{{.ID}}|{{.Names}}")
        if result.stdout.strip() != f"{self.container_id}|{self.container}":
            raise AcceptanceFailure("refusing cleanup: container ID/name changed")
        self.docker("owned-container-remove", "rm", "--force", self.container_id)
        if self.container_probe:
            self.container_probe.cleanup_network()
        self.summary["cleanup"] = "owned container removed; runtime evidence retained"


def main() -> int:
    # Windows' default GBK cannot represent units such as m³ in UI evidence.
    # Keep the console JSON consistent with the UTF-8 evidence files.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--execute", action="store_true", help="create a fresh isolated PG container and run gates")
    parser.add_argument("--restore-check", action="store_true", help="also restore to a second isolated DB and compare hashes")
    parser.add_argument("--container-check", action="store_true", help="build fresh-source API container, run role HTTP workflow and restored readback")
    parser.add_argument("--python", default=sys.executable, help="Python with backend test dependencies (default: current interpreter)")
    parser.add_argument("--step-timeout", type=int, default=300, help="each non-pytest step timeout in seconds")
    parser.add_argument("--pytest-timeout", type=int, default=1800, help="non-live pytest timeout in seconds")
    parser.add_argument("--ready-timeout", type=int, default=60, help="isolated PG readiness deadline in seconds")
    parser.add_argument("--pytest-targets", nargs="+", default=["tests"], help="test paths below backend/tests; omitted runs full suite")
    args = parser.parse_args()
    if not args.execute:
        parser.error("execution is opt-in; supply --execute after independent review (or use --help)")
    if min(args.step_timeout, args.pytest_timeout, args.ready_timeout) < 1:
        parser.error("timeouts must be positive")
    for target in args.pytest_targets:
        try:
            (BACKEND / target).resolve().relative_to((BACKEND / "tests").resolve())
        except ValueError:
            parser.error("pytest targets must remain below backend/tests")
    run = AcceptanceRun(args)
    failed = False
    try:
        run.execute()
        run.summary["status"] = "passed"
    except Exception as exc:
        failed = True
        run.summary.update({"status": "failed", "error": run.redact(str(exc))})
    finally:
        try:
            run.cleanup()
        except Exception as exc:
            failed = True
            run.summary.update({"status": "failed", "cleanup_error": run.redact(str(exc))})
        run.summary["finished_at"] = datetime.now(timezone.utc).isoformat()
        run.save_summary()
    print(run.redact(json.dumps(run.summary, ensure_ascii=False, indent=2)), flush=True)
    return 2 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
