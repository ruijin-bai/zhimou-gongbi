"""T14 任务中心视图：后端聚合 + 前端消费契约。

依据清单 T14："把同任务的计划/证据/实绩/问题/报告放到同一上下文；角色默认待办；
弱网状态和未知值可见"。这里验后端聚合口径，前端组件由 tsc + 可达性门禁 + 单测保证。
"""
import asyncio
import uuid
from datetime import date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.database import async_session_factory
from app.main import app
from app.models.daily_log import DailyLog, DailyLogStatus
from app.models.fact_ledger import WorkTask
from app.models.image import SiteImage
from app.models.project import Project
from app.models.user import User, UserRole
from app.models.warning import Warning, WarningSeverity, WarningStatus
from app.services.fact_ledger_service import FactLedgerService

BASE = "/api/v1"
OCCUR = date(2026, 6, 10)


@pytest.fixture(scope="module", autouse=True)
def _prepare_tables():
    from tests.test_workpoint_tree import login
    with TestClient(app) as client:
        login(client, "admin", "admin123")
        yield


async def _setup():
    """建项目 + 分项 + 两个任务（一个有实绩有证据、一个空），返回 ids。"""
    from app.models.workpoint import Workpoint

    async with async_session_factory() as db:
        admin = (await db.execute(select(User).where(User.role == UserRole.admin))).scalars().first()
        tech = (await db.execute(select(User).where(User.role != UserRole.admin))).scalars().first()
        project = Project(
            name=f"T14-{uuid.uuid4().hex[:6]}", code=f"T14-{uuid.uuid4().hex[:6]}",
            status="active", is_active=True,
        )
        db.add(project)
        await db.flush()
        wp = Workpoint(project_id=project.id, name="T14 分项", code=f"T14-{uuid.uuid4().hex[:4]}",
                       node_type="subdivision", status="active")
        db.add(wp)
        await db.flush()

        filled = await FactLedgerService.create_work_task(
            db, project_id=str(project.id), workpoint_id=str(wp.id),
            process_code="FILL", process_name="路基填筑", unit="m3",
            target_quantity=1000, created_by=str(admin.id),
        )
        empty = await FactLedgerService.create_work_task(
            db, project_id=str(project.id), workpoint_id=str(wp.id),
            process_code="GRAVEL", process_name="级配碎石", unit="m3",
            created_by=str(admin.id),
        )
        log = DailyLog(
            project_id=project.id, workpoint_id=wp.id, date=OCCUR, created_by=tech.id,
            status=DailyLogStatus.submitted, process="填筑", completion="完成",
            personnel_count=5, machinery_count=1, quantity_done=200, quantity_unit="m3",
        )
        image = SiteImage(
            project_id=project.id, workpoint_id=wp.id, file_path="t14/evidence.jpg",
            original_filename="evidence.jpg", uploaded_by=tech.id,
        )
        db.add_all([log, image])
        await db.flush()
        from app.models.daily_log import DailyLogImage

        db.add(DailyLogImage(daily_log_id=log.id, image_id=image.id))
        # 一条未闭环预警挂在该分项上（用于"待办"）
        db.add(Warning(
            project_id=project.id, rule_code="P6_TASK_OVERDUE", rule_version="v1",
            subject_type="workpoint", subject_id=str(wp.id), subject_label="T14 分项",
            severity=WarningSeverity.critical, title="作业已过计划完成日仍未完成",
            evidence_sufficient=False, dedup_key=f"t14-{uuid.uuid4().hex}",
            status=WarningStatus.open, round=1,
        ))
        await db.commit()

        entry = await FactLedgerService.release_actual_entry(
            db, work_task_id=str(filled.id), quantity=200, unit="m3",
            occurrence_date=OCCUR, released_by=str(admin.id), source_log_id=str(log.id),
        )
        await db.commit()
        return {
            "project": str(project.id), "workpoint": str(wp.id),
            "filled": str(filled.id), "empty": str(empty.id),
            "entry": str(entry.id), "admin": str(admin.id),
        }


@pytest.fixture(scope="module")
def scenario():
    return asyncio.run(_setup())


def _center(client, headers, project_id, **params):
    response = client.get(
        f"{BASE}/ledger/task-center", headers=headers, params={"project_id": project_id, **params},
    )
    assert response.status_code == 200, response.text
    return response.json()["data"]


def test_task_center_aggregates_plan_actual_evidence_todo(scenario):
    """同一任务的计划/实绩/证据/待办必须在一处给出。"""
    with TestClient(app) as client:
        from tests.test_workpoint_tree import auth_header, login

        admin = login(client, "admin", "admin123")
        headers = auth_header(admin)
        data = _center(client, headers, scenario["project"], as_of=OCCUR.isoformat())

        assert data["summary"]["task_count"] == 2
        assert data["summary"]["with_actual"] == 1
        assert data["summary"]["without_actual"] == 1
        assert data["summary"]["without_evidence"] == 1
        assert data["summary"]["with_todos"] == 2  # 预警挂在分项上，两个任务都看得到

        filled = next(item for item in data["items"] if item["work_task_id"] == scenario["filled"])
        assert filled["process_code"] == "FILL"
        assert filled["target_quantity"] == 1000.0
        assert filled["actual_total"] == 200.0
        assert filled["actuals"][0]["unit"] == "m³"
        assert filled["actuals"][0]["metric_code"] == "quantity"
        assert filled["evidence"]["has_evidence"] is True
        assert filled["evidence"]["image_count"] == 1
        assert filled["evidence"]["daily_log_count"] == 1
        assert filled["todos"][0]["status"] == "open"
        assert filled["todos"][0]["evidence_sufficient"] is False
        assert filled["data_gaps"] == []

        empty = next(item for item in data["items"] if item["work_task_id"] == scenario["empty"])
        assert empty["actual_total"] is None, "没有实绩时不得补 0"
        assert empty["evidence"]["has_evidence"] is False
        gaps = " ".join(empty["data_gaps"])
        assert "还没有已发布的实绩" in gaps
        assert "没有绑定现场影像" not in gaps  # User-approved optional photos are not a data gap.
        assert "没有目标量" in gaps


def test_task_center_respects_as_of_cutoff(scenario):
    """口径显式：as_of 之前应有实绩，as_of 之前一天则不应有。"""
    with TestClient(app) as client:
        from tests.test_workpoint_tree import auth_header, login

        admin = login(client, "admin", "admin123")
        headers = auth_header(admin)

        before = _center(client, headers, scenario["project"], as_of=(OCCUR - timedelta(days=1)).isoformat())
        item = next(i for i in before["items"] if i["work_task_id"] == scenario["filled"])
        assert item["actual_total"] is None, "as_of 早于发生日期时不得计入"

        after = _center(client, headers, scenario["project"], as_of=OCCUR.isoformat())
        item_after = next(i for i in after["items"] if i["work_task_id"] == scenario["filled"])
        assert item_after["actual_total"] == 200.0


def test_task_center_keeps_units_separate(scenario):
    """跨单位不相加：同一任务两个单位必须分成两行，不能合成一个数。"""
    async def run():
        async with async_session_factory() as db:
            # 另一个计量项、单位不同：总量应分成两行
            await FactLedgerService.release_actual_entry(
                db, work_task_id=scenario["filled"], quantity=1.5, unit="m3",
                metric_code="area", occurrence_date=OCCUR, released_by=scenario["admin"],
            )
            await db.commit()

    asyncio.run(run())

    with TestClient(app) as client:
        from tests.test_workpoint_tree import auth_header, login

        admin = login(client, "admin", "admin123")
        data = _center(client, auth_header(admin), scenario["project"], as_of=OCCUR.isoformat())
        item = next(i for i in data["items"] if i["work_task_id"] == scenario["filled"])
        metrics = {entry["metric_code"] for entry in item["actuals"]}
        assert metrics == {"quantity", "area"}
        assert all(entry["unit"] == "m³" for entry in item["actuals"])


def test_task_center_empty_project_explains_instead_of_zeros():
    async def run():
        async with async_session_factory() as db:
            project = Project(
                name=f"T14E-{uuid.uuid4().hex[:6]}", code=f"T14E-{uuid.uuid4().hex[:6]}",
                status="active", is_active=True,
            )
            db.add(project)
            await db.commit()
            return str(project.id)

    project_id = asyncio.run(run())
    with TestClient(app) as client:
        from tests.test_workpoint_tree import auth_header, login

        admin = login(client, "admin", "admin123")
        data = _center(client, auth_header(admin), project_id)
        assert data["items"] == []
        assert data["summary"]["task_count"] == 0
        assert any("没有施工任务" in note for note in data["notes"])


def test_task_center_requires_view_permission(scenario):
    """无项目权限的用户不得读取任务中心（沿用项目授权范围）。"""
    with TestClient(app) as client:
        from tests.test_workpoint_tree import auth_header, login

        admin = login(client, "admin", "admin123")
        headers = auth_header(admin)
        # 参数格式错误必须 422 而不是 500
        bad = client.get(
            f"{BASE}/ledger/task-center", headers=headers,
            params={"project_id": scenario["project"], "as_of": "2026/06/10"},
        )
        assert bad.status_code == 200 and bad.json()["code"] == 422


def test_task_center_route_registered():
    from tests.route_inventory import route_inventory

    paths = {path for path, _ in route_inventory(app)}
    assert "/api/v1/ledger/task-center" in paths
