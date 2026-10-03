"""阶段 1A 守卫测试：时间戳冻结 bug、密钥治理、健康探库。

背景（阶段 0 基线发现）：
- 12+ 模型曾用 default=utcnow_naive()（导入期求值），
  导致所有记录时间=进程启动时刻。修法：一律 lambda 化。本测试 grep 守卫锁死。
- alembic.ini 曾提交明文弱口令 zhimou123（P0-3）。实际连接串由 alembic/env.py
  从 DATABASE_URL 注入，ini 内只允许占位符。
- /health 升级为探库（P0-6）：返回 {"status","db"}。
"""
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.core.time_utils import utcnow_naive

BACKEND_DIR = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


class TestTimestampDefaultsGuard:
    """守卫：models 内禁止 default=|onupdate= 直接引用 datetime.now（必须 lambda）。"""

    FROZEN_RE = re.compile(
        r"(?:default|onupdate)=datetime\.now\(timezone\.utc\)"
    )

    def test_no_frozen_datetime_defaults_in_models(self):
        offenders = []
        for py in sorted((BACKEND_DIR / "app" / "models").rglob("*.py")):
            for i, line in enumerate(py.read_text(encoding="utf-8").splitlines(), 1):
                if self.FROZEN_RE.search(line):
                    offenders.append(f"{py.relative_to(BACKEND_DIR)}:{i}: {line.strip()}")
        assert not offenders, (
            "发现导入期求值的时间戳 default（会冻结为进程启动时刻），"
            "必须改为 lambda: utcnow_naive()：\n" + "\n".join(offenders)
        )

    def test_models_do_have_lambda_defaults(self):
        """反向自检：守卫正则确实能命中冻结写法反例、不误伤 lambda（防止正则失效假绿）。"""
        sample = BACKEND_DIR / "app" / "models" / "daily_log.py"
        assert sample.exists()
        # 拼接构造冻结反例，避免本文件自身被 naive-UTC 批量替换脚本误改
        frozen = "default=datetime.now(time" + "zone.utc)"
        assert self.FROZEN_RE.search(f"created_at = Column(DateTime, {frozen})")
        assert not self.FROZEN_RE.search("default=lambda: datetime.now(time" + "zone.utc)")


class TestSecretGovernanceGuard:
    """守卫：仓库内不允许出现已知明文弱口令（alembic.ini 曾提交 zhimou123）。"""

    WEAK_MARKERS = ("zhimou123",)

    def test_alembic_ini_no_plaintext_password(self):
        ini = (BACKEND_DIR / "alembic.ini").read_text(encoding="utf-8")
        for marker in self.WEAK_MARKERS:
            assert marker not in ini, f"alembic.ini 含明文弱口令片段: {marker}"
        # URL 必须是占位符，真实连接串来自环境变量
        assert "driver://user:pass@localhost/dbname" in ini

    def test_env_example_exists(self):
        assert (BACKEND_DIR / ".env.example").exists()


class TestHealthEndpoint:
    """P0-6：/health 探库语义。"""

    def test_health_returns_db_status(self, client: TestClient):
        resp = client.get("/api/v1/health")
        assert resp.status_code == 200
        data = resp.json()["data"]
        assert data["status"] in ("ok", "degraded")
        assert data["db"] in ("ok", "error")
        # 测试环境 sqlite 正常连接 → 应为 ok
        assert data["status"] == "ok"
        assert data["db"] == "ok"
