"""T04 复核对象绑定：审批必须绑定"复核人看到的那一版"。

设计规则 R05：审批绑定对象 ID 和已展示 revision；过期版本返回冲突。
本文件只覆盖版本绑定这一条，队列切换/快捷键/草稿恢复在
frontend/tests/reviewQueue.test.ts 与 frontend/tests/dailyLogDraft.test.ts。

反例来源：独立构造"复核期间该条被合法修订"的场景，证明旧实现会照旧批准，
新实现返回 409。
"""
import asyncio
import uuid
from datetime import date, datetime

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.database import async_session_factory
from app.models.daily_log import DailyLog, DailyLogImage, DailyLogStatus
from app.models.image import SiteImage
from tests.test_workpoint_tree import auth_header, create_project, create_workpoint, login

BASE = "/api/v1"


async def _make_pending_log(project_id, workpoint_id, user_id, version: int):
    """造一条"证据齐备、可被批准"的待复核日报（含 1 张绑定影像）。

    审批端会重新跑现场证据门禁，所以必须挂影像，否则测的是门禁而不是版本绑定。
    """
    async with async_session_factory() as db:
        log = DailyLog(
            project_id=project_id,
            workpoint_id=workpoint_id,
            date=date(2026, 9, 24),
            created_by=user_id,
            status=DailyLogStatus.pending_review,
            version=version,
            process="摊铺",
            completion="T04 版本绑定用例",
            personnel_count=8,
            machinery_count=2,
            quantity_done=100,
            quantity_unit="m3",
        )
        db.add(log)
        await db.flush()
        image = SiteImage(
            project_id=uuid.UUID(project_id) if isinstance(project_id, str) else project_id,
            workpoint_id=uuid.UUID(workpoint_id) if isinstance(workpoint_id, str) else workpoint_id,
            file_path="t04-evidence.jpg",
            original_filename="t04-evidence.jpg",
            uploaded_by=uuid.UUID(user_id) if isinstance(user_id, str) else user_id,
            capture_time=datetime.now(),
        )
        db.add(image)
        await db.flush()
        db.add(DailyLogImage(daily_log_id=log.id, image_id=image.id))
        await db.commit()
        return str(log.id)


@pytest.fixture(scope="module")
def scenario():
    with TestClient(app) as client:
        admin = login(client, "admin", "admin123")
        project = create_project(client, admin, f"T04-{uuid.uuid4().hex[:8]}")
        workpoint = create_workpoint(client, admin, {
            "project_id": project,
            "name": "T04 版本绑定分项",
            "code": f"T04-{uuid.uuid4().hex[:8]}",
            "node_type": "subdivision",
        })
        technician = login(client, "technician", "tech123")
        user_id = client.get(f"{BASE}/auth/me", headers=auth_header(technician)).json()["data"]["id"]
        yield client, auth_header(admin), project, workpoint["id"], user_id


@pytest.mark.parametrize("action,payload_key", [("approve", None), ("return", "reason")])
def test_stale_expected_version_is_rejected(scenario, action, payload_key):
    client, headers, project, workpoint_id, user_id = scenario
    log_id = asyncio.run(_make_pending_log(project, workpoint_id, user_id, version=3))

    payload = {"expected_version": 2}
    if payload_key:
        payload[payload_key] = "版本已过期，不应写入"

    response = client.post(f"{BASE}/daily-logs/{log_id}/{action}", headers=headers, json=payload)
    assert response.status_code == 409, response.text

    # 关键：冲突时不能有任何写入
    detail = client.get(f"{BASE}/daily-logs/{log_id}", headers=headers).json()["data"]
    assert detail["status"] == "pending_review"
    assert detail["version"] == 3


@pytest.mark.parametrize("action,payload_key", [("approve", None), ("return", "reason")])
def test_matching_expected_version_succeeds(scenario, action, payload_key):
    client, headers, project, workpoint_id, user_id = scenario
    log_id = asyncio.run(_make_pending_log(project, workpoint_id, user_id, version=1))

    payload = {"expected_version": 1}
    if payload_key:
        payload[payload_key] = "复核台看到的就是这一版"

    response = client.post(f"{BASE}/daily-logs/{log_id}/{action}", headers=headers, json=payload)
    assert response.status_code == 200, response.text


@pytest.mark.parametrize("action,payload_key", [("approve", None), ("return", "reason")])
def test_callers_without_version_stay_compatible(scenario, action, payload_key):
    """既有调用方（批量复核、脚本、旧前端）不带版本时行为不变。"""
    client, headers, project, workpoint_id, user_id = scenario
    log_id = asyncio.run(_make_pending_log(project, workpoint_id, user_id, version=5))

    payload = {}
    if payload_key:
        payload[payload_key] = "不带版本的老调用"

    if payload_key:
        response = client.post(f"{BASE}/daily-logs/{log_id}/{action}", headers=headers, json=payload)
    else:
        response = client.post(f"{BASE}/daily-logs/{log_id}/{action}", headers=headers)
    assert response.status_code == 200, response.text


def test_invalid_expected_version_is_rejected_at_schema_layer(scenario):
    """版本号必须是正整数：0 或负数属参数错误，不应进入业务判断。"""
    client, headers, project, workpoint_id, user_id = scenario
    log_id = asyncio.run(_make_pending_log(project, workpoint_id, user_id, version=1))
    for bad in (0, -1):
        response = client.post(
            f"{BASE}/daily-logs/{log_id}/approve", headers=headers, json={"expected_version": bad},
        )
        assert response.status_code == 422, response.text
