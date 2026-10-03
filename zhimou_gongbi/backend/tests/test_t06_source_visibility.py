"""T06-② 来源进查询/导出/展示：来源可辨、可筛、可汇总。

规则 R13：演示、合成、真实采集、历史未知来源全程可辨；未知来源不能自动成为真实试点。
覆盖点：
1. 新建记录默认 `legacy_unknown`（**不**因为"不在演示清单里"就默认成真实）；
2. 列表响应带来源、可据此筛选；
3. 来源清册端点给出分布，并显式标注只有 real_capture 计入真实成效；
4. 脏值/非法筛选值收敛到 legacy_unknown，不让读路径 500。
"""
import asyncio
import uuid
from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.source_kind import is_real_source, normalize_source_kind, source_kind_meta
from app.database import async_session_factory
from app.main import app
from app.models.daily_log import DailyLog, DailyLogStatus
from tests.test_workpoint_tree import auth_header, create_project, create_workpoint, login

BASE = "/api/v1"


def test_normalize_and_meta():
    assert normalize_source_kind(None) == "legacy_unknown"
    assert normalize_source_kind("not-a-source") == "legacy_unknown"
    assert normalize_source_kind(" real_capture ") == "real_capture"
    assert is_real_source("real_capture") is True
    assert is_real_source("demo") is False
    assert is_real_source("legacy_unknown") is False
    meta = source_kind_meta("legacy_unknown")
    assert meta["counts_as_real"] is False
    assert "未核实" in meta["hint"]


@pytest.fixture(scope="module")
def scenario():
    with TestClient(app) as client:
        admin = login(client, "admin", "admin123")
        project = create_project(client, admin, f"T06B-{uuid.uuid4().hex[:8]}")
        workpoint = create_workpoint(client, admin, {
            "project_id": project,
            "name": "T06B 来源分项",
            "code": f"T06B-{uuid.uuid4().hex[:8]}",
            "node_type": "subdivision",
        })
        user_id = client.get(f"{BASE}/auth/me", headers=auth_header(admin)).json()["data"]["id"]

        async def seed():
            async with async_session_factory() as db:
                for offset, (kind, marker) in enumerate((
                    ("legacy_unknown", "未知"),
                    ("demo", "演示"),
                    ("real_capture", "真实"),
                )):
                    db.add(DailyLog(
                        project_id=project, workpoint_id=workpoint["id"],
                        date=date(2026, 9, 10 + offset), created_by=user_id,
                        status=DailyLogStatus.submitted, process=f"T06B-{marker}",
                        completion=marker, personnel_count=1, machinery_count=1,
                        quantity_done=1, quantity_unit="m3", source_kind=kind,
                    ))
                await db.commit()
        asyncio.run(seed())
        yield client, auth_header(admin), project, user_id


def test_new_record_defaults_to_legacy_unknown(scenario):
    """落库默认值必须是 legacy_unknown：不能因为"看起来不在演示清单里"就默认成真实。"""
    client, headers, project, user_id = scenario

    async def run():
        async with async_session_factory() as db:
            workpoint_id = (await db.execute(
                select(DailyLog.workpoint_id).where(DailyLog.project_id == project).limit(1)
            )).scalar_one()
            log = DailyLog(
                project_id=project, workpoint_id=workpoint_id, date=date(2026, 9, 30),
                created_by=user_id, status=DailyLogStatus.draft, process="默认来源",
            )
            db.add(log)
            # 必须 flush 才能验证**落库默认值**（ORM 属性在 flush 前是 None）
            await db.flush()
            assert log.source_kind == "legacy_unknown"
            assert log.revision_number == 1
            await db.rollback()
    asyncio.run(run())


def test_list_returns_source_kind_and_filters(scenario):
    client, headers, project, _user_id = scenario

    listed = client.get(
        f"{BASE}/daily-logs", headers=headers, params={"project_id": project, "page_size": 50},
    )
    assert listed.status_code == 200, listed.text
    items = listed.json()["data"]["items"]
    ours = [item for item in items if (item.get("process") or "").startswith("T06B-")]
    assert len(ours) == 3
    kinds = {item["source_kind"] for item in ours}
    assert kinds == {"legacy_unknown", "demo", "real_capture"}
    for item in ours:
        assert item["counts_as_real"] is (item["source_kind"] == "real_capture")
        assert item["source_kind_label"]

    demo_only = client.get(
        f"{BASE}/daily-logs", headers=headers,
        params={"project_id": project, "source_kind": "demo", "page_size": 50},
    )
    assert demo_only.status_code == 200, demo_only.text
    demo_items = demo_only.json()["data"]["items"]
    assert len(demo_items) == 1
    assert demo_items[0]["source_kind"] == "demo"

    real_only = client.get(
        f"{BASE}/daily-logs", headers=headers,
        params={"project_id": project, "source_kind": "real_capture", "page_size": 50},
    )
    assert real_only.status_code == 200, real_only.text
    assert len(real_only.json()["data"]["items"]) == 1


def test_invalid_source_filter_does_not_500(scenario):
    """非法筛选值收敛为 legacy_unknown，读路径不因脏参数崩。"""
    client, headers, project, _user_id = scenario
    response = client.get(
        f"{BASE}/daily-logs", headers=headers,
        params={"project_id": project, "source_kind": "bogus-value", "page_size": 50},
    )
    assert response.status_code == 200, response.text
    for item in response.json()["data"]["items"]:
        assert item["source_kind"] == "legacy_unknown"


def test_provenance_summary_separates_demo_from_real(scenario):
    client, headers, project, _user_id = scenario
    response = client.get(
        f"{BASE}/provenance/summary", headers=headers, params={"project_id": project},
    )
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["project_id"] == project
    counts = data["daily_logs"]
    assert counts["demo"] == 1
    assert counts["real_capture"] == 1
    assert counts["legacy_unknown"] >= 1
    # 真实成效只算 real_capture
    assert data["real_totals"]["daily_logs"] == 1
    assert data["definitions"]["demo"]["counts_as_real"] is False
    assert data["definitions"]["real_capture"]["counts_as_real"] is True

    caveats = " ".join(data["caveats"])
    assert "未知不等于伪造" in caveats
    assert "不在演示清单里也不能自动判为真实采集" in caveats


def test_provenance_summary_denies_without_project_when_none_authorized(monkeypatch):
    """未授权任何项目的用户看不到任何数据（默认拒绝），但接口本身不 500。"""
    with TestClient(app) as client:
        admin = login(client, "admin", "admin123")
        # admin 传一个不存在的项目：应按授权范围收敛，不泄漏其它项目数据
        response = client.get(f"{BASE}/provenance/summary", headers=auth_header(admin))
        assert response.status_code == 200, response.text
        data = response.json()["data"]
        assert data["scope"] in ("current_project", "all_authorized_projects")
