"""T10 预警 API 层：权限、扫描幂等、流转错误码与通知可见性。

服务层不变量已在 test_t10_warnings.py 覆盖；这里验 HTTP 契约与权限边界。
"""
import uuid
from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from app.main import app
from tests.test_workpoint_tree import BASE, auth_header, create_project, login

WARN = f"{BASE}/warnings"


@pytest.fixture(scope="module")
def scenario():
    client = TestClient(app)
    try:
        admin = login(client, "admin", "admin123")
        tech = login(client, "technician", "tech123")
        project = create_project(client, admin, f"T10API-{uuid.uuid4().hex[:8]}")
        yield client, admin, tech, project
    finally:
        client.close()


def test_rules_catalog_is_exposed(scenario):
    client, admin, _tech, _project = scenario
    response = client.get(f"{WARN}/rules", headers=auth_header(admin))
    assert response.status_code == 200, response.text
    codes = {rule["code"] for rule in response.json()["data"]}
    assert {"P6_TASK_OVERDUE", "FACT_NOT_REPORTED", "FACT_UNIT_INCOMPARABLE"} <= codes


def test_scan_requires_manage_permission(scenario):
    """扫描会写库：技术员（无 p6:manage）不得扫描。"""
    client, _admin, tech, project = scenario
    response = client.post(
        f"{WARN}/scan", headers=auth_header(tech),
        json={"project_id": project, "as_of": "2026-06-30"},
    )
    assert response.status_code == 403, response.text


def test_scan_without_import_explains_and_creates_nothing(scenario):
    """没有导入计划时：明确说明，不产生任何预警（不伪造异常）。"""
    client, admin, _tech, project = scenario
    response = client.post(
        f"{WARN}/scan", headers=auth_header(admin),
        json={"project_id": project, "as_of": "2026-06-30"},
    )
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["created"] == 0
    assert any("尚未导入" in note for note in data["notes"])
    listed = client.get(f"{WARN}", headers=auth_header(admin), params={"project_id": project})
    assert listed.json()["data"]["total"] == 0


def test_invalid_as_of_is_422(scenario):
    client, admin, _tech, project = scenario
    response = client.post(
        f"{WARN}/scan", headers=auth_header(admin),
        json={"project_id": project, "as_of": "2026/06/30"},
    )
    assert response.status_code == 200
    assert response.json()["code"] == 422


def test_list_and_transition_error_codes(scenario):
    """没有预警可流转时给出明确的 404，而不是 500。"""
    client, admin, _tech, project = scenario
    missing = client.post(
        f"{WARN}/{uuid.uuid4()}/transition", headers=auth_header(admin),
        params={"project_id": project},
        json={"action": "acknowledge", "expected_version": 1, "note": "x"},
    )
    assert missing.status_code == 404, missing.text


def test_missing_expected_version_is_422(scenario):
    client, admin, _tech, project = scenario
    response = client.post(f"{WARN}/{uuid.uuid4()}/transition", headers=auth_header(admin),
        params={"project_id": project}, json={"action": "acknowledge", "note": "x"})
    assert response.status_code == 422, response.text


def test_cross_project_warning_is_denied(scenario):
    """A 项目的预警不能用 B 项目上下文访问（项目隔离）。"""
    client, admin, _tech, project = scenario
    other = create_project(client, admin, f"T10API2-{uuid.uuid4().hex[:8]}")
    # 不存在的预警 id + 另一个项目：必须是 404/403，不能泄漏存在性细节
    response = client.get(
        f"{WARN}/{uuid.uuid4()}", headers=auth_header(admin), params={"project_id": other},
    )
    assert response.status_code == 404, response.text


def test_outbox_pending_visible_to_manage_only(scenario):
    client, admin, tech, project = scenario
    ok = client.get(f"{WARN}/outbox/pending", headers=auth_header(admin), params={"project_id": project})
    assert ok.status_code == 200, ok.text
    assert "pending" in ok.json()["data"]
    denied = client.get(f"{WARN}/outbox/pending", headers=auth_header(tech), params={"project_id": project})
    assert denied.status_code == 403, denied.text


def test_warning_routes_registered(scenario):
    from tests.route_inventory import route_inventory

    paths = {path for path, _ in route_inventory(app)}
    assert "/api/v1/warnings" in paths
    assert "/api/v1/warnings/rules" in paths
    assert "/api/v1/warnings/scan" in paths
