"""HTTP regressions for project isolation in report lists and P6 alignment writes."""

import asyncio
import uuid
from datetime import date

import pytest
from fastapi.testclient import TestClient

from app.database import async_session_factory
from app.main import app
from app.models.p6 import P6Import, P6Task
from app.models.report import MonthlyReport, WeeklyReport
from tests.test_workpoint_tree import auth_header, create_project, create_workpoint, login

BASE = "/api/v1"


def _create_user(client, admin_token, role, project_ids):
    name = f"t02_{uuid.uuid4().hex[:10]}"
    response = client.post(
        f"{BASE}/users",
        headers=auth_header(admin_token),
        json={
            "username": name,
            "password": "temporary-t02-pass",
            "full_name": name,
            "role": role,
            "project_ids": project_ids,
        },
    )
    assert response.status_code == 200, response.text
    return login(client, name, "temporary-t02-pass")


async def _seed_resources(project_a, project_b):
    records = {}
    async with async_session_factory() as db:
        for label, project_id in (("a", project_a), ("b", project_b)):
            weekly = WeeklyReport(
                project_id=project_id,
                week_start=date(2026, 9, 21),
                week_end=date(2026, 9, 27),
                progress=f"report-{label}",
            )
            monthly = MonthlyReport(
                project_id=project_id,
                month="2026-09",
                progress=f"report-{label}",
            )
            import_rec = P6Import(project_id=project_id, file_name=f"{label}.xer")
            db.add_all([weekly, monthly, import_rec])
            await db.flush()
            task = P6Task(
                import_id=import_rec.id,
                project_id=project_id,
                task_id=f"TASK-{label}",
                task_code=f"TASK-{label}",
                excluded=False,
            )
            db.add(task)
            await db.flush()
            records[label] = {
                "weekly": str(weekly.id),
                "monthly": str(monthly.id),
                "task": str(task.id),
            }
        await db.commit()
    return records


@pytest.fixture(scope="module")
def scenario():
    with TestClient(app) as client:
        admin = login(client, "admin", "admin123")
        project_a = create_project(client, admin)
        project_b = create_project(client, admin)
        foreign_workpoint = create_workpoint(client, admin, {
            "project_id": project_b,
            "name": "T02 foreign workpoint",
            "code": f"T02-{uuid.uuid4().hex[:8]}",
            "node_type": "subdivision",
        })
        manager_a = _create_user(client, admin, "manager", [project_a])
        manager_empty = _create_user(client, admin, "manager", [])
        documenter_empty = _create_user(client, admin, "documenter", [])
        records = asyncio.run(_seed_resources(project_a, project_b))
        records["b"]["workpoint"] = foreign_workpoint["id"]
        yield client, admin, manager_a, manager_empty, documenter_empty, project_a, project_b, records


def test_report_lists_fail_closed_and_admin_global_is_explicit(scenario):
    client, admin, manager_a, _, documenter_empty, project_a, project_b, records = scenario
    for kind in ("weekly", "monthly"):
        path = f"{BASE}/reports/{kind}"
        assert client.get(path, headers=auth_header(documenter_empty)).status_code == 403

        global_response = client.get(path, headers=auth_header(admin))
        assert global_response.status_code == 200, global_response.text
        global_ids = {item["id"] for item in global_response.json()["data"]}
        assert records["a"][kind] in global_ids
        assert records["b"][kind] in global_ids

        own_response = client.get(path, headers=auth_header(manager_a))
        assert own_response.status_code == 200, own_response.text
        own_ids = {item["id"] for item in own_response.json()["data"]}
        assert records["a"][kind] in own_ids
        assert records["b"][kind] not in own_ids
        assert client.get(path, headers=auth_header(manager_a), params={"project_id": project_b}).status_code == 403
        assert client.get(f"{path}/{records['b'][kind]}", headers=auth_header(manager_a)).status_code == 403
        assert client.get(path, headers=auth_header(admin), params={"project_id": project_a}).status_code == 200

    assert client.post(
        f"{BASE}/reports/weekly/generate-all",
        headers=auth_header(manager_a),
        params={"week_start": "2026-09-21", "project_id": project_b},
    ).status_code == 403


def test_p6_mixed_batch_rejected_without_partial_write(scenario):
    client, admin, manager_a, manager_empty, _, project_a, project_b, records = scenario
    path = f"{BASE}/p6/alignments"
    mixed = {"items": [
        {"task_id": records["a"]["task"], "workpoint_id": None, "excluded": True},
        {"task_id": records["b"]["task"], "workpoint_id": None, "excluded": True},
    ]}
    assert client.post(path, headers=auth_header(manager_a), json=mixed).status_code == 403
    assert client.post(path, headers=auth_header(manager_empty), json={"items": mixed["items"][1:]}).status_code == 403
    foreign_reference = {"items": [
        mixed["items"][0],
        {"task_id": records["a"]["task"], "workpoint_id": records["b"]["workpoint"], "excluded": True},
    ]}
    assert client.post(path, headers=auth_header(manager_a), json=foreign_reference).status_code == 403
    assert client.get(
        f"{BASE}/p6/tasks", headers=auth_header(manager_a), params={"project_id": project_b},
    ).status_code == 403
    assert client.get(
        f"{BASE}/p6/tasks", headers=auth_header(manager_empty), params={"project_id": project_b},
    ).status_code == 403

    for label, project_id in (("a", project_a), ("b", project_b)):
        response = client.get(f"{BASE}/p6/tasks", headers=auth_header(admin), params={"project_id": project_id})
        assert response.status_code == 200, response.text
        task = next(item for item in response.json()["data"] if item["id"] == records[label]["task"])
        assert task["excluded"] is False

    own = client.post(path, headers=auth_header(manager_a), json={"items": mixed["items"][:1]})
    assert own.status_code == 200, own.text
    assert own.json()["data"]["updated"] == 1


def test_shared_scope_denies_unassigned_and_explicit_foreign_project(scenario):
    client, admin, manager_a, _, documenter_empty, project_a, project_b, _ = scenario
    for path in ("/daily-logs", "/images", "/workpoints", "/dashboard/kpi"):
        response = client.get(f"{BASE}{path}", headers=auth_header(documenter_empty))
        assert response.status_code == 403, (path, response.status_code, response.text)
        response = client.get(
            f"{BASE}{path}", headers=auth_header(manager_a), params={"project_id": project_b},
        )
        assert response.status_code == 403, (path, response.status_code, response.text)
    assert client.get(
        f"{BASE}/daily-logs", headers=auth_header(manager_a), params={"project_id": project_a},
    ).status_code == 200
    assert client.get(f"{BASE}/daily-logs", headers=auth_header(admin)).status_code == 200
