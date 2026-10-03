"""Report scope and submitted-record immutability, exercised through HTTP."""

import asyncio
import uuid
from datetime import date

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.database import async_session_factory
from app.models.daily_log import DailyLog, DailyLogStatus
from tests.test_workpoint_tree import auth_header, create_project, create_workpoint, login

BASE = "/api/v1/reports"


async def _seed_source_log(project_id, workpoint_id, user_id):
    async with async_session_factory() as db:
        log = DailyLog(
            project_id=project_id,
            workpoint_id=workpoint_id,
            date=date(2026, 9, 22),
            created_by=user_id,
            status=DailyLogStatus.submitted,
            version=3,
            completion="T03 synthetic source",
        )
        db.add(log)
        await db.commit()
        return str(log.id)


@pytest.fixture(scope="module")
def scenario():
    with TestClient(app) as client:
        admin = login(client, "admin", "admin123")
        project_a = create_project(client, admin, f"T03A-{uuid.uuid4().hex[:8]}")
        project_b = create_project(client, admin, f"T03B-{uuid.uuid4().hex[:8]}")
        workpoint = create_workpoint(client, admin, {
            "project_id": project_a,
            "name": "T03 synthetic workpoint",
            "code": f"T03-{uuid.uuid4().hex[:8]}",
            "node_type": "subdivision",
        })
        user_id = client.get("/api/v1/auth/me", headers=auth_header(admin)).json()["data"]["id"]
        source_log_id = asyncio.run(_seed_source_log(project_a, workpoint["id"], user_id))
        workpoint_b = create_workpoint(client, admin, {
            "project_id": project_b, "name": "T03 synthetic B source",
            "code": f"T03B-{uuid.uuid4().hex[:8]}", "node_type": "subdivision",
        })
        asyncio.run(_seed_source_log(project_b, workpoint_b["id"], user_id))
        yield client, auth_header(admin), project_a, project_b, source_log_id


def _generate(client, headers, kind, project_id, regenerate=False):
    payload = {"project_id": project_id, "regenerate": regenerate}
    payload.update({"week_start": "2026-09-21"} if kind == "weekly" else {"month": "2026-09"})
    return client.post(f"{BASE}/{kind}/generate", headers=headers, json=payload)


@pytest.mark.parametrize("kind", ["weekly", "monthly"])
def test_same_period_different_projects_and_submitted_freeze(scenario, kind):
    client, headers, project_a, project_b, source_log_id = scenario
    a = _generate(client, headers, kind, project_a)
    assert a.status_code == 200, a.text
    a_id = a.json()["data"]["id"]
    assert a.json()["data"]["source_state"] == "captured"
    assert a.json()["data"]["metric_version"] == "report-ledger-v2"
    assert a.json()["data"]["source_cutoff_at"] is not None
    assert a.json()["data"]["source_snapshot"] == {
        "daily_logs": [{"id": source_log_id, "version": 3}],
    }
    b = _generate(client, headers, kind, project_b)
    assert b.status_code == 200, b.text
    b_id = b.json()["data"]["id"]

    b_refresh = _generate(client, headers, kind, project_b, regenerate=True)
    assert b_refresh.status_code == 200, b_refresh.text
    a_after = client.get(f"{BASE}/{kind}/{a_id}", headers=headers)
    assert a_after.status_code == 200, a_after.text
    assert a_after.json()["data"]["project_id"] == project_a

    submit = client.post(f"{BASE}/{kind}/{a_id}/submit", headers=headers)
    assert submit.status_code == 200, submit.text
    original = client.get(f"{BASE}/{kind}/{a_id}", headers=headers).json()["data"]
    assert original["status"] == "submitted"

    edit = client.patch(f"{BASE}/{kind}/{a_id}", headers=headers, json={"progress": "forbidden-edit"})
    assert edit.status_code == 409, edit.text
    regen = _generate(client, headers, kind, project_a, regenerate=True)
    assert regen.status_code == 409, regen.text
    narrative = client.post(f"{BASE}/{kind}/{a_id}/ai-narrative", headers=headers)
    assert narrative.status_code == 409, narrative.text
    after = client.get(f"{BASE}/{kind}/{a_id}", headers=headers).json()["data"]
    assert after == original

    latest_b = b_refresh.json()["data"]["id"]
    draft_edit = client.patch(f"{BASE}/{kind}/{latest_b}", headers=headers, json={"progress": "draft-edit"})
    assert draft_edit.status_code == 200, draft_edit.text
    assert draft_edit.json()["data"]["progress"] == "draft-edit"

    revised = client.post(
        f"{BASE}/{kind}/{a_id}/revisions", headers=headers,
        json={"reason": "Correct the reviewed period narrative"},
    )
    assert revised.status_code == 200, revised.text
    revision = revised.json()["data"]
    assert revision["id"] != a_id
    assert revision["status"] == "draft"
    assert revision["revision_number"] == 2
    assert revision["revision_of_id"] == a_id
    assert revision["revision_reason"] == "Correct the reviewed period narrative"
    assert revision["source_snapshot"] == original["source_snapshot"]
    assert client.post(
        f"{BASE}/{kind}/{a_id}/revisions", headers=headers,
        json={"reason": "Duplicate correction"},
    ).status_code == 409
    # 修订必须显式给原因：缺失/过短在参数层即被拒绝（422）
    assert client.post(f"{BASE}/{kind}/{a_id}/revisions", headers=headers, json={}).status_code == 422
    assert client.post(
        f"{BASE}/{kind}/{a_id}/revisions", headers=headers, json={"reason": "ab"},
    ).status_code == 422
    changed = client.patch(
        f"{BASE}/{kind}/{revision['id']}", headers=headers,
        json={"progress": "correction-draft"},
    )
    assert changed.status_code == 200, changed.text
    assert client.post(f"{BASE}/{kind}/{revision['id']}/submit", headers=headers).status_code == 200
    assert client.get(f"{BASE}/{kind}/{a_id}", headers=headers).json()["data"] == original


def test_regenerate_keeps_revision_chain_on_revision_draft(scenario):
    """对修订草稿执行重算：修订号/指回/原因必须沿用，不得回退成 rev1 新行。"""
    client, headers, _project_a, project_b, _source_log_id = scenario
    kind = "weekly"
    refreshed = _generate(client, headers, kind, project_b, regenerate=True)
    assert refreshed.status_code == 200, refreshed.text
    base = refreshed.json()["data"]
    assert base["revision_number"] == 1
    assert client.post(f"{BASE}/{kind}/{base['id']}/submit", headers=headers).status_code == 200

    revised = client.post(
        f"{BASE}/{kind}/{base['id']}/revisions", headers=headers,
        json={"reason": "Chain preservation check"},
    )
    assert revised.status_code == 200, revised.text
    revision = revised.json()["data"]
    assert revision["revision_number"] == 2
    assert revision["revision_of_id"] == base["id"]

    regen = _generate(client, headers, kind, project_b, regenerate=True)
    assert regen.status_code == 200, regen.text
    regen_data = regen.json()["data"]
    assert regen_data["id"] != revision["id"]
    assert regen_data["status"] == "draft"
    assert regen_data["revision_number"] == 2
    assert regen_data["revision_of_id"] == base["id"]
    assert regen_data["revision_reason"] == "Chain preservation check"
    assert regen_data["source_state"] == "captured"
