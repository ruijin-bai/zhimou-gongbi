"""T16：日志脱敏 与 站内通知积压可见性 的验收测试。

两件事都属于"看不到就会出事"的运维面：
- 日志：一旦开 INFO/DEBUG，口令与 token 很容易被顺手打进日志；
- 通知：预警写进 outbox 但没人投递时，界面上看不出来，现场只会以为"系统没提醒"。

因此这里既测纯函数，也测**装上了没有**、**接口能不能看见积压**——
避免"定义了脱敏类但没人用"这种假绿。
"""
import asyncio
import logging
import uuid

import pytest
from fastapi.testclient import TestClient

from app.core.log_redaction import RedactingFilter, install_log_redaction, is_redaction_installed, redact
from app.main import app
from app.models.warning import OutboxDelivery, OutboxStatus
from tests.test_workpoint_tree import create_project, login

pytestmark = pytest.mark.filterwarnings("ignore::DeprecationWarning")


# --------------------------------------------------------------------------- #
# 一、日志脱敏
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize(
    "raw,leaked",
    [
        ('password=Zhimou@2026', 'Zhimou@2026'),
        ('{"username":"admin","password":"admin123"}', 'admin123'),
        ("api_key: sk-live-abcdefghijklmn", 'sk-live-abcdefghijklmn'),
        ('Authorization: Bearer eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJ1MSJ9.abcdefghij', 'eyJhbGciOiJIUzI1NiJ9'),
        ('DATABASE_URL=postgresql+asyncpg://zhimou:s3cretpw@127.0.0.1:5432/zhimou', 's3cretpw'),
        ('口令=ABCdef123456', 'ABCdef123456'),
        ('jwt_secret=deadbeefdeadbeef', 'deadbeefdeadbeef'),
    ],
)
def test_redact_removes_secret_value(raw, leaked):
    out = redact(raw)
    assert leaked not in out, f"未脱敏：{out}"
    assert "***" in out


def test_redact_keeps_non_secret_text_intact():
    """脱敏不能把正常日志打死：普通内容原样保留。"""
    msg = "日报 6d197905 提交复核，影像 1 张，状态 pending_review"
    assert redact(msg) == msg
    assert redact("") == ""


def test_filter_rewrites_record_and_args():
    f = RedactingFilter()
    record = logging.LogRecord(
        name="t", level=logging.INFO, pathname=__file__, lineno=1,
        msg="登录请求 payload=%s", args=('{"password":"admin123"}',), exc_info=None,
    )
    assert f.filter(record) is True
    rendered = record.getMessage()
    assert "admin123" not in rendered
    assert "***" in rendered


def test_redaction_is_actually_installed_on_handlers():
    """装配自检：root 的处理器必须真的挂了过滤器（否则等于没做）。"""
    install_log_redaction()
    assert is_redaction_installed(), "root handler 未挂载脱敏过滤器"
    root = logging.getLogger()
    handlers = root.handlers
    assert handlers, "root 没有 handler，脱敏无从生效"
    for h in handlers:
        assert any(isinstance(x, RedactingFilter) for x in h.filters)


def test_filter_never_swallows_a_log_record():
    """脱敏失败也不能丢日志：filter 永远返回 True。"""
    f = RedactingFilter()
    record = logging.LogRecord(
        name="t", level=logging.ERROR, pathname=__file__, lineno=1,
        msg="异常", args=None, exc_info=None,
    )
    record.args = 12345  # 故意给个非法 args，制造内部异常
    assert f.filter(record) is True


# --------------------------------------------------------------------------- #
# 二、站内通知积压与失败可见性
# --------------------------------------------------------------------------- #

@pytest.fixture(scope="module")
def client():
    # 隔离执行器提供最小合成账号，不启动 lifespan / 产品 seed。
    yield TestClient(app)


def _seed_pending_delivery(project_id: str, recipient_id: str) -> str:
    """直接写一条待发通知（不依赖预警链路，专注测可见性）。"""
    from app.database import async_session_factory
    from app.models.warning import OutboxDelivery, OutboxStatus
    from app.core.time_utils import utcnow_naive

    async def run():
        async with async_session_factory() as db:
            row = OutboxDelivery(
                project_id=project_id,
                warning_id=None,
                event_key=f"t16-ops-{utcnow_naive().isoformat()}",
                channel="in_app",
                recipient_ref=recipient_id,
                payload="{}",
                status=OutboxStatus.pending,
                attempt=0,
                next_attempt_at=utcnow_naive(),
            )
            db.add(row)
            await db.commit()
            return str(row.id)

    return asyncio.run(run())


def test_ops_outbox_requires_permission(client):
    """运维面只对管理员开放：技术员必须 403。"""
    tech = login(client, "technician", "tech123")
    res = client.get("/api/v1/ops/outbox", headers={"Authorization": f"Bearer {tech}"})
    assert res.status_code == 403, res.text


def test_ops_outbox_shows_backlog_and_dispatch_clears_it(client):
    admin = login(client, "admin", "admin123")
    headers = {"Authorization": f"Bearer {admin}"}

    project_id = create_project(client, admin, f"T16OPS-{uuid.uuid4().hex[:8].upper()}")
    recipient_id = client.get("/api/v1/auth/me", headers=headers).json()["data"]["id"]
    delivery_id = _seed_pending_delivery(project_id, recipient_id)

    before = client.get(f"/api/v1/ops/outbox?project_id={project_id}", headers=headers)
    assert before.status_code == 200, before.text
    data = before.json()["data"]
    assert data["pending"] >= 1, f"积压没被看见：{data}"
    assert data["oldest_pending_created_at"], "最老待发时间缺失，无法判断积压多久"
    assert data["scheduler"]["enabled"] is False, "默认不应开启定时投递（部署侧行为）"
    assert data["limits"], "必须如实说明统计边界"

    dispatched = client.post(f"/api/v1/ops/outbox/dispatch?limit=50", headers=headers)
    assert dispatched.status_code == 200, dispatched.text
    assert dispatched.json()["data"]["delivered"] >= 1

    after = client.get(f"/api/v1/ops/outbox?project_id={project_id}", headers=headers).json()["data"]
    assert after["pending"] == 0, f"手动补投后仍有积压：{after}"
    assert after["delivered"] >= 1
    assert after["scheduler"]["last_dispatch"]["delivered"] >= 1, "最近一次调度结果必须可见"
    inbox = client.get(f"/api/v1/warnings/inbox/messages?project_id={project_id}", headers=headers)
    assert inbox.status_code == 200, inbox.text
    message = next(item for item in inbox.json()["data"]["items"] if item["id"] == delivery_id)
    assert message["read_at"] is None, "成功投递必须形成本人可读且尚未读的站内消息"


def test_failed_delivery_is_visible_with_error_sample(client):
    """投递失败必须能看见错误摘要与尝试次数，而不是静默消失在库里。"""
    from app.core.time_utils import utcnow_naive
    from app.database import async_session_factory

    admin = login(client, "admin", "admin123")
    headers = {"Authorization": f"Bearer {admin}"}
    project_id = create_project(client, admin, f"T16FAIL-{uuid.uuid4().hex[:8].upper()}")

    async def run():
        async with async_session_factory() as db:
            db.add(OutboxDelivery(
                project_id=project_id, warning_id=None,
                event_key=f"t16-ops-failed-{utcnow_naive().isoformat()}",
                channel="sms", recipient_ref="+2340000000000", payload="{}",
                status=OutboxStatus.failed, attempt=3, next_attempt_at=None,
                last_error="provider timeout after 3 attempts",
            ))
            await db.commit()

    asyncio.run(run())

    data = client.get(f"/api/v1/ops/outbox?project_id={project_id}", headers=headers).json()["data"]
    assert data["failed"] >= 1
    sample = data["failed_samples"][0]
    assert sample["attempt"] == 3
    assert "timeout" in sample["last_error"]
    # 通知正文不应出现在运维响应里（避免运维面变成新的读取面）
    assert "payload" not in sample
