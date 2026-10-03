"""Owned M11 application container; minimal source context, no .env/business files."""
import json
from pathlib import Path
import re
import shutil
import time
import urllib.request


class ContainerProbe:
    def __init__(self, run):
        self.run = run
        self.network = run.container.replace("_pg_", "_net_")
        self.network_id = None
        self.containers = []
        self.image = run.container.replace("_pg_", "_api_") + ":acceptance"

    def prepare(self):
        result = self.run.docker("api-network-create", "network", "create", self.network)
        self.network_id = result.stdout.strip()
        if not re.fullmatch(r"[0-9a-f]{64}", self.network_id):
            raise RuntimeError("owned network creation did not return an ID")

    def build(self):
        from mainline_pg_acceptance import BACKEND
        stage = self.run.root / "api-build-source"
        stage.mkdir()
        for name in ("app", "alembic"):
            shutil.copytree(BACKEND / name, stage / name, ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".env*"))
        for name in ("Dockerfile", "requirements.txt", "alembic.ini", "seed.py", "entrypoint.prod.sh"):
            shutil.copy2(BACKEND / name, stage / name)
        (stage / ".dockerignore").write_text(".env*\n*.db\n__pycache__/\n", encoding="utf-8")
        self.run.docker("api-image-build", "build", "--pull=false", "--tag", self.image, str(stage), timeout=1200)

    def check(self, *, restored=False):
        run = self.run
        name = run.container.replace("_pg_", "_api_") + ("_restored" if restored else "")
        uploads = run.root / ("restored-uploads" if restored else "uploads")
        database = run.database + ("_restored" if restored else "")
        env = dict(run.env)
        dsn = f"postgresql+asyncpg://{run.user}:{run.password}@{run.container}:5432/{database}"
        run.secrets.append(dsn)
        env.update(DATABASE_URL=dsn, UPLOAD_DIR="/app/uploads", DEBUG="false", SEED_DEMO_DATA="false",
                   SEED_TEST_ACCOUNTS="false", OUTBOX_DISPATCH_ENABLED="false", STORAGE_TYPE="local")
        argv = ["run", "--detach", "--pull=never", "--name", name, "--network", self.network,
                "--publish", "127.0.0.1::8000", "--mount", f"type=bind,source={uploads},target=/app/uploads"]
        for key in ("DATABASE_URL", "UPLOAD_DIR", "ZHIMOU_JWT_SECRET", "ZHIMOU_ENCRYPTION_KEY", "DEBUG",
                    "SEED_DEMO_DATA", "SEED_TEST_ACCOUNTS", "OUTBOX_DISPATCH_ENABLED", "STORAGE_TYPE"):
            argv.extend(["--env", key])
        argv.extend([self.image, "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"])
        result = run.docker("restored-api-create" if restored else "api-create", *argv, env=env)
        ident = result.stdout.strip()
        if not re.fullmatch(r"[0-9a-f]{64}", ident):
            raise RuntimeError("owned API creation did not return an ID")
        self.containers.append((ident, name))
        port = run.docker("api-port", "port", ident, "8000/tcp").stdout.strip()
        if not re.fullmatch(r"127\.0\.0\.1:\d+", port):
            raise RuntimeError("API must expose one loopback random port")
        base = "http://" + port
        deadline = time.monotonic() + 60
        while True:
            try:
                with urllib.request.urlopen(base + "/api/v1/health", timeout=2) as response:
                    if response.status == 200:
                        break
            except Exception:
                if time.monotonic() >= deadline:
                    run.docker("api-startup-log", "logs", "--tail", "60", ident, required=False)
                    raise RuntimeError("owned API health deadline exceeded")
                time.sleep(1)
        child_env = dict(run.env)
        child_env.update(ZHIMOU_HTTP_ACCEPTANCE_URL=base, ZHIMOU_HTTP_ACCEPTANCE_RESTORED="1" if restored else "0")
        run.child("restored-api-readback" if restored else "api-role-workflow", "http-check", env=child_env)
        result_path = run.root / ("http-restored.json" if restored else "http-workflow.json")
        run.summary["restored_api" if restored else "container_api"] = json.loads(result_path.read_text(encoding="utf-8"))
        if not restored:
            result = run.child("real-role-browser", "browser-check", env=child_env, timeout=600, required=False)
            browser_path = run.root / "real-role-browser.json"
            run.summary["role_browser"] = (json.loads(browser_path.read_text(encoding="utf-8"))
                if browser_path.exists() else {"status": "failed", "reason": "browser produced no result"})
            if result.returncode:
                run.summary["role_browser"]["status"] = "failed"

    def cleanup(self):
        run = self.run
        for ident, name in reversed(self.containers):
            result = run.docker("api-owned-identity", "container", "ls", "--all", "--no-trunc",
                                "--filter", f"id={ident}", "--format", "{{.ID}}|{{.Names}}")
            if result.stdout.strip() != f"{ident}|{name}":
                raise RuntimeError("refusing API cleanup: owned identity changed")
            run.docker("api-owned-remove", "rm", "--force", ident)

    def cleanup_network(self):
        if self.network_id:
            result = self.run.docker("api-network-identity", "network", "inspect", self.network, "--format", "{{.Id}}")
            if result.stdout.strip() != self.network_id:
                raise RuntimeError("refusing network cleanup: owned ID changed")
            self.run.docker("api-network-remove", "network", "rm", self.network_id)
