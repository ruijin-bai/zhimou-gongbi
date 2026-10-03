"""普通周/月报修订保留原来源，并保证来源复制失败时原子回滚。"""
import asyncio
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.core.exceptions import ValidationException
from app.database import async_session_factory
from app.main import app
from app.models.daily_log import DailyLog
from app.models.report import MonthlyReport, WeeklyReport
from app.services.report_source_service import ReportSourceService
from tests.test_t03_report_freeze import _generate, _seed_source_log
from tests.test_workpoint_tree import auth_header, create_project, create_workpoint, login


@pytest.fixture
def report_context():
    with TestClient(app) as client:
        token = login(client, "admin", "admin123")
        pid = create_project(client, token, f"SOURCE-{uuid.uuid4().hex[:8]}")
        wp = create_workpoint(client, token, {
            "project_id": pid, "name": "source fixture", "code": uuid.uuid4().hex,
            "node_type": "subdivision",
        })
        headers = auth_header(token)
        user_id = client.get("/api/v1/auth/me", headers=headers).json()["data"]["id"]
        log_id = asyncio.run(_seed_source_log(pid, wp["id"], user_id))
        yield client, headers, pid, log_id


@pytest.mark.parametrize("kind", ["weekly", "monthly"])
def test_revision_copies_frozen_sources_after_source_changes(report_context, kind):
    client, headers, pid, log_id = report_context
    base = _generate(client, headers, kind, pid).json()["data"]
    prefix = f"/api/v1/reports/{kind}"
    assert client.post(f"{prefix}/{base['id']}/submit", headers=headers).status_code == 200
    original_sources = client.get(f"{prefix}/{base['id']}/sources", headers=headers).json()["data"]
    assert original_sources["items"]

    async def change_source():
        async with async_session_factory() as db:
            log = (await db.execute(select(DailyLog).where(DailyLog.id == log_id))).scalar_one()
            log.completion = "source changed after report submission"
            log.version += 1
            await db.commit()
    asyncio.run(change_source())

    revised = client.post(f"{prefix}/{base['id']}/revisions", headers=headers,
                          json={"reason": "Keep original evidence in revision"})
    assert revised.status_code == 200, revised.text
    revision = revised.json()["data"]
    copied = client.get(f"{prefix}/{revision['id']}/sources", headers=headers).json()["data"]
    assert copied["items"] == original_sources["items"]
    assert copied["report_id"] == revision["id"]
    integrity = client.get(f"{prefix}/{revision['id']}/integrity", headers=headers)
    assert integrity.status_code == 200, integrity.text
    assert integrity.json()["data"]["verdict"] == "changed"
    assert client.get(f"{prefix}/{base['id']}/sources", headers=headers).json()["data"] == original_sources


@pytest.mark.parametrize("kind", ["weekly", "monthly"])
def test_copy_failure_leaves_no_revision(report_context, monkeypatch, kind):
    client, headers, pid, _log_id = report_context
    base = _generate(client, headers, kind, pid).json()["data"]
    prefix = f"/api/v1/reports/{kind}"
    assert client.post(f"{prefix}/{base['id']}/submit", headers=headers).status_code == 200

    async def fail(_db, **_kwargs):
        raise ValidationException("isolated source-copy failure")
    monkeypatch.setattr(ReportSourceService, "copy_sources", fail)
    response = client.post(f"{prefix}/{base['id']}/revisions", headers=headers,
                           json={"reason": "Fail atomically with source copy"})
    assert response.status_code == 422, response.text

    async def count():
        model = WeeklyReport if kind == "weekly" else MonthlyReport
        async with async_session_factory() as db:
            return await db.scalar(select(func.count()).select_from(model).where(model.project_id == pid))
    assert asyncio.run(count()) == 1
    assert client.get(f"{prefix}/{base['id']}", headers=headers).json()["data"]["status"] == "submitted"
