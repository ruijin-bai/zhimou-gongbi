"""用户多项目分配回归测试

覆盖「用户管理」页面为同一用户分配多个项目时的 PATCH /users/{id} 行为：

  1. 单项目分配 project_ids=[A]                     -> 200，返回 [A]
  2. 多项目分配 project_ids=[A, B]（含已分配项目）   -> 200，返回 [A, B]
     （Bug 复现点：旧实现用裸 text() DELETE 传入带连字符的 user.id，
      而 SQLite 以 32 位 hex 存储，DELETE 无法命中旧关联，再次写入已分配
      项目触发 UNIQUE/PRIMARY KEY 冲突 -> 500）
  3. 多项目分配 project_ids=[A, B, C]               -> 200，返回 [A, B, C]
  4. 清空项目 project_ids=[]                         -> 200，返回 []

运行态后端：端口自动探测（8000→8001→8002），可用 ZHIMOU_API_BASE 环境变量覆盖。
登录凭据：本文件仅用 admin（admin/admin123，演示库硬编码）；如需换账号，可参照
tests/live_api_base 的 ZHIMOU_LIVE_USER / ZHIMOU_LIVE_PASS 环境变量覆盖模式。
HTTP 客户端：httpx（运行态 venv 已安装）。
"""
import uuid

import httpx
import pytest

from tests.live_api_base import resolve_base_url

pytestmark = pytest.mark.live_api

# 端口自动探测：解析懒执行（见下方 autouse fixture），避免无运行态后端时误报 collection error。
BASE_URL = None
ADMIN = ("admin", "admin123")


@pytest.fixture(scope="session", autouse=True)
def _resolve_base_url():
    """运行态后端地址探测（仅在本模块用例实际运行时触发）。

    ZHIMOU_API_BASE 优先；否则探测 8000/8001/8002；均无响应则抛出「未找到运行态后端」。
    """
    global BASE_URL
    BASE_URL = resolve_base_url()
    yield


@pytest.fixture(scope="module")
def client() -> httpx.Client:
    with httpx.Client(timeout=15.0) as c:
        yield c


@pytest.fixture(scope="module")
def admin_token(client: httpx.Client) -> str:
    resp = client.post(
        f"{BASE_URL}/auth/login",
        json={"username": ADMIN[0], "password": ADMIN[1]},
    )
    assert resp.status_code == 200, f"登录失败: {resp.status_code} {resp.text}"
    return resp.json()["data"]["access_token"]


def _auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def _create_temp_projects(client: httpx.Client, token: str, n: int = 3) -> list[str]:
    ids = []
    for _ in range(n):
        code = f"QA-MULTI-{uuid.uuid4().hex[:8].upper()}"
        resp = client.post(
            f"{BASE_URL}/projects",
            headers=_auth(token),
            json={"name": f"QA多项目_{code}", "code": code},
        )
        assert resp.status_code == 200, f"创建临时项目失败: {resp.status_code} {resp.text}"
        ids.append(resp.json()["data"]["id"])
    return ids


def _safe_delete_project(client: httpx.Client, token: str, project_id: str) -> None:
    try:
        client.delete(
            f"{BASE_URL}/projects/{project_id}",
            headers=_auth(token),
            params={"force": "true"},
        )
    except Exception as exc:  # noqa: BLE001
        print(f"[cleanup] 删除临时项目 {project_id} 失败（可忽略）: {exc}")


def _create_temp_user(client: httpx.Client, token: str) -> dict:
    username = f"qa_multi_{uuid.uuid4().hex[:8]}"
    resp = client.post(
        f"{BASE_URL}/users",
        headers=_auth(token),
        json={"username": username, "password": "test123",
              "full_name": "QA多项目", "role": "technician"},
    )
    assert resp.status_code == 200, f"创建临时用户失败: {resp.status_code} {resp.text}"
    return resp.json()["data"]


def _patch_projects(client: httpx.Client, token: str, uid: str, project_ids: list[str]) -> dict:
    resp = client.patch(
        f"{BASE_URL}/users/{uid}",
        headers=_auth(token),
        json={"project_ids": project_ids},
    )
    return resp


def _safe_delete_user(client: httpx.Client, token: str, uid: str) -> None:
    try:
        client.delete(f"{BASE_URL}/users/{uid}", headers=_auth(token))
    except Exception as exc:  # noqa: BLE001
        print(f"[cleanup] 删除临时用户 {uid} 失败（可忽略）: {exc}")


def test_user_multi_project_assignment(client: httpx.Client, admin_token: str):
    """单/多/清空 三种 PATCH 均返回 200，且响应 project_ids 与入参一致。"""
    project_ids = _create_temp_projects(client, admin_token, n=3)
    user = _create_temp_user(client, admin_token)
    uid = user["id"]
    try:
        A, B, C = project_ids[0], project_ids[1], (
            project_ids[2] if len(project_ids) > 2 else project_ids[1]
        )

        # 1) 单项目
        r1 = _patch_projects(client, admin_token, uid, [A])
        assert r1.status_code == 200, f"单项目分配应 200: {r1.status_code} {r1.text}"
        assert r1.json()["data"]["project_ids"] == [A]

        # 2) 多项目（含已分配项目 A）—— 旧实现此处 500
        r2 = _patch_projects(client, admin_token, uid, [A, B])
        assert r2.status_code == 200, f"多项目[A,B]分配应 200: {r2.status_code} {r2.text}"
        assert r2.json()["data"]["project_ids"] == [A, B]

        # 3) 三项目覆盖
        r3 = _patch_projects(client, admin_token, uid, [A, B, C])
        assert r3.status_code == 200, f"多项目[A,B,C]分配应 200: {r3.status_code} {r3.text}"
        assert r3.json()["data"]["project_ids"] == [A, B, C]

        # 4) 清空
        r4 = _patch_projects(client, admin_token, uid, [])
        assert r4.status_code == 200, f"清空项目应 200: {r4.status_code} {r4.text}"
        assert r4.json()["data"]["project_ids"] == []
    finally:
        _safe_delete_user(client, admin_token, uid)
        for project_id in project_ids:
            _safe_delete_project(client, admin_token, project_id)
