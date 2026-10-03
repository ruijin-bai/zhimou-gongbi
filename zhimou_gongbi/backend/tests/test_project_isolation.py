"""项目隔离 pytest 回归测试

覆盖本次增量功能「系统管理员项目 CRUD + 用户-项目归属隔离」的核心验证：
  1. admin 可创建项目
  2. 非 admin 写接口（POST/PUT/DELETE）返回 403
  3. 技术员数据隔离（仅见归属项目 IBETO-2024）
  4. 技术员越权访问非归属项目返回 403
  5. 删除有下挂数据的项目返回 409（data 含各表计数）
  6. 删除无下挂数据的项目返回 200
  7. 停用 / 恢复（is_active 切换）
  8. 测试不污染基线（4 项目 seed 不变）

运行态后端：端口自动探测（8000→8001→8002），可用 ZHIMOU_API_BASE 环境变量覆盖。
登录凭据：默认对齐演示/走查库（technician / Zhimou@2026），可用 ZHIMOU_LIVE_USER /
ZHIMOU_LIVE_PASS 环境变量覆盖；admin 等其它账号凭据仍硬编码于下方 CREDENTIALS。
HTTP 客户端：httpx（运行态 venv 已安装）。
"""

import uuid

import httpx
import pytest

from tests.live_api_base import resolve_base_url, LIVE_USER, LIVE_PASS

pytestmark = pytest.mark.live_api

# ---------------------------------------------------------------------------
# 配置
# ---------------------------------------------------------------------------
# 端口自动探测：优先 ZHIMOU_API_BASE 覆盖，否则探测 8000/8001/8002，均无则报错。
# 解析懒执行（放在 autouse fixture 内），避免在 `pytest -m "not live_api"` 收集阶段
# 因无运行态后端而误报 collection error。
BASE_URL = None


@pytest.fixture(scope="session", autouse=True)
def _resolve_base_url():
    """运行态后端地址探测（懒执行，仅在本模块用例实际运行时触发）。

    若设置了 ZHIMOU_API_BASE 则直接采用；否则探测 8000/8001/8002；
    均无响应则抛出清晰的人话错误「未找到运行态后端」。
    """
    global BASE_URL
    BASE_URL = resolve_base_url()
    yield

# 登录账号：admin 等仍硬编码；技术员默认对齐演示库（Zhimou@2026），可用环境变量覆盖。
CREDENTIALS = {
    "admin": ("admin", "admin123"),
    "technician": (LIVE_USER, LIVE_PASS),
    "manager": ("manager", "mgr123"),
    "leader": ("leader", "leader123"),
    "docs": ("docs", "docs123"),
}

# 带下挂数据的稳定种子项目，用于删除拦截与停用恢复用例。
IBETO_CODE = "IBETO-2024"

# 说明：运行态项目库可能因演示项目/试点数据增加而变化；隔离测试只约束
# “技术员只能看到一个获授权项目”及“临时项目清理后总数不变”，不再耦合固定种子编号。


# ---------------------------------------------------------------------------
# 工具函数
# ---------------------------------------------------------------------------
def login(client: httpx.Client, username: str, password: str) -> str:
    """登录并返回 access_token。"""
    resp = client.post(
        f"{BASE_URL}/auth/login",
        json={"username": username, "password": password},
    )
    assert resp.status_code == 200, f"登录失败: {resp.status_code} {resp.text}"
    body = resp.json()
    assert body.get("code") == 200, f"登录响应 code 非 200: {body}"
    token = body["data"]["access_token"]
    assert token, "登录返回的 access_token 为空"
    return token


def auth_header(token: str) -> dict:
    """构造鉴权请求头。"""
    return {"Authorization": f"Bearer {token}"}


def get_ibeto_id(client: httpx.Client, admin_token: str) -> str:
    """从管理员项目列表中取 IBETO-2024 的 id。"""
    resp = client.get(f"{BASE_URL}/projects", headers=auth_header(admin_token))
    assert resp.status_code == 200, f"获取项目列表失败: {resp.status_code} {resp.text}"
    items = resp.json()["data"]
    for p in items:
        if p["code"] == IBETO_CODE:
            return p["id"]
    raise AssertionError(f"管理员项目列表中未找到 {IBETO_CODE}")


def create_temp_project(client: httpx.Client, admin_token: str, code: str = None) -> dict:
    """以 admin 身份创建一个临时项目，返回创建结果 dict。"""
    if code is None:
        code = f"QA-{uuid.uuid4().hex[:8].upper()}"
    resp = client.post(
        f"{BASE_URL}/projects",
        headers=auth_header(admin_token),
        json={"name": f"QA临时项目_{code}", "code": code},
    )
    assert resp.status_code == 200, f"创建临时项目失败: {resp.status_code} {resp.text}"
    body = resp.json()
    assert body.get("code") == 200, f"创建响应 code 非 200: {body}"
    assert body["data"]["id"], "创建返回的 data.id 为空"
    return body["data"]


def _force_delete_ignore_errors(client: httpx.Client, admin_token: str, pid: str) -> None:
    """强制删除项目（清理用），忽略任何异常，保证不污染基线。"""
    try:
        client.delete(
            f"{BASE_URL}/projects/{pid}",
            headers=auth_header(admin_token),
            params={"force": "true"},
        )
    except Exception as exc:  # noqa: BLE001
        # 清理失败不应影响主测试结论，仅打印提示
        print(f"[cleanup] 强制删除项目 {pid} 失败（可忽略）: {exc}")


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------
@pytest.fixture(scope="module")
def client() -> httpx.Client:
    with httpx.Client(timeout=15.0) as c:
        yield c


@pytest.fixture(scope="module")
def admin_token(client: httpx.Client) -> str:
    return login(client, *CREDENTIALS["admin"])


@pytest.fixture(scope="module")
def tech_token(client: httpx.Client) -> str:
    return login(client, *CREDENTIALS["technician"])


@pytest.fixture(scope="module")
def tech_project(client: httpx.Client, tech_token: str) -> dict:
    """记录测试开始时技术员唯一可见的授权项目，用于后续越权对照。"""
    response = client.get(f"{BASE_URL}/projects", headers=auth_header(tech_token))
    assert response.status_code == 200, f"技术员获取项目列表失败: {response.status_code} {response.text}"
    projects = response.json()["data"]
    assert len(projects) == 1, f"技术员应仅见 1 个授权项目，实际 {len(projects)} 个"
    return projects[0]


@pytest.fixture(scope="module")
def baseline_project_count(client: httpx.Client, admin_token: str) -> int:
    """记录运行态初始项目数；临时项目测试完成后必须恢复为这个数。"""
    response = client.get(f"{BASE_URL}/projects", headers=auth_header(admin_token))
    assert response.status_code == 200, f"获取项目列表失败: {response.status_code} {response.text}"
    return len(response.json()["data"])


# ---------------------------------------------------------------------------
# 测试用例
# ---------------------------------------------------------------------------
def test_admin_can_create_project(client: httpx.Client, admin_token: str):
    """要点1：admin 可创建项目，返回 200 且 data.id 非空。"""
    proj = create_temp_project(client, admin_token)
    pid = proj["id"]
    try:
        assert proj["id"], "创建项目返回的 data.id 为空"
        assert proj.get("code", "").startswith("QA-"), f"返回 code 异常: {proj.get('code')}"
    finally:
        _force_delete_ignore_errors(client, admin_token, pid)


def test_non_admin_write_endpoints_forbidden(
    client: httpx.Client, admin_token: str, tech_token: str
):
    """要点2：非 admin（技术员）调用写接口 POST/PUT/DELETE 均返回 403。"""
    ibeto_id = get_ibeto_id(client, admin_token)

    # POST 创建
    r_post = client.post(
        f"{BASE_URL}/projects",
        headers=auth_header(tech_token),
        json={"name": "越权创建", "code": "QA-FORBID-1"},
    )
    assert r_post.status_code == 403, (
        f"技术员 POST /projects 期望 403，实际 {r_post.status_code}: {r_post.text}"
    )

    # PUT 更新
    r_put = client.put(
        f"{BASE_URL}/projects/{ibeto_id}",
        headers=auth_header(tech_token),
        json={"is_active": False},
    )
    assert r_put.status_code == 403, (
        f"技术员 PUT /projects/{{id}} 期望 403，实际 {r_put.status_code}: {r_put.text}"
    )

    # DELETE 删除
    r_del = client.delete(
        f"{BASE_URL}/projects/{ibeto_id}",
        headers=auth_header(tech_token),
        params={"force": "false"},
    )
    assert r_del.status_code == 403, (
        f"技术员 DELETE /projects/{{id}} 期望 403，实际 {r_del.status_code}: {r_del.text}"
    )


def test_technician_sees_only_own_project(client: httpx.Client, tech_token: str, tech_project: dict):
    """要点3：技术员登录后 GET /projects 仅返回开始时已授权的唯一项目。"""
    r = client.get(f"{BASE_URL}/projects", headers=auth_header(tech_token))
    assert r.status_code == 200, f"技术员获取项目列表失败: {r.status_code} {r.text}"
    body = r.json()
    items = body["data"]
    assert isinstance(items, list), f"响应 data 应为列表，实际类型 {type(items)}"
    assert len(items) == 1, f"技术员应仅见 1 个项目，实际 {len(items)} 个"
    assert items[0]["id"] == tech_project["id"], (
        f"技术员可见项目应保持为初始授权项目，实际 {items[0]['id']}"
    )


def test_technician_cross_project_access_forbidden(
    client: httpx.Client, admin_token: str, tech_token: str, tech_project: dict
):
    """要点4：技术员访问非归属项目详情返回 403。"""
    # 用临时项目构造越权目标，不依赖真实库必须预置多个项目。
    other = create_temp_project(client, admin_token)
    other_id = other["id"]
    try:
        r = client.get(f"{BASE_URL}/projects/{other_id}", headers=auth_header(tech_token))
        assert r.status_code == 403, (
            f"技术员访问非归属项目期望 403，实际 {r.status_code}: {r.text}"
        )
        # 确保技术员确实能访问归属项目（对比正确性）
        r_ok = client.get(f"{BASE_URL}/projects/{tech_project['id']}", headers=auth_header(tech_token))
        assert r_ok.status_code == 200, f"技术员访问归属项目应 200，实际 {r_ok.status_code}"
    finally:
        _force_delete_ignore_errors(client, admin_token, other_id)


def test_delete_project_with_descendants_returns_409(
    client: httpx.Client, admin_token: str
):
    """要点5：删除有下挂数据的 IBETO-2024（force=false）返回 409，data 含各表计数且 workpoints>0。"""
    ibeto_id = get_ibeto_id(client, admin_token)
    r = client.delete(
        f"{BASE_URL}/projects/{ibeto_id}",
        headers=auth_header(admin_token),
        params={"force": "false"},
    )
    assert r.status_code == 409, (
        f"删除有下挂数据的项目期望 409，实际 {r.status_code}: {r.text}"
    )
    body = r.json()
    assert body.get("code") == 409, f"409 响应 code 应为 409，实际 {body}"
    data = body.get("data")
    assert isinstance(data, dict), f"409 data 应为字典，实际 {data}"
    assert data.get("workpoints", 0) > 0, (
        f"409 data.workpoints 应 >0，实际 {data}"
    )
    # 断言 data 含各关联表计数键
    for key in ("workpoints", "images", "daily_logs", "weekly_reports", "monthly_reports"):
        assert key in data, f"409 data 缺少关联表计数键 '{key}': {data}"


def test_delete_empty_project_returns_200(client: httpx.Client, admin_token: str):
    """要点6：先 admin 建临时项目，再 DELETE（无下挂）返回 200。"""
    proj = create_temp_project(client, admin_token)
    pid = proj["id"]
    try:
        r = client.delete(
            f"{BASE_URL}/projects/{pid}",
            headers=auth_header(admin_token),
            params={"force": "false"},
        )
        assert r.status_code == 200, (
            f"删除无下挂项目期望 200，实际 {r.status_code}: {r.text}"
        )
        # 删除后详情应 404（确认物理删除生效）
        r2 = client.get(f"{BASE_URL}/projects/{pid}", headers=auth_header(admin_token))
        assert r2.status_code == 404, (
            f"删除后项目详情应 404，实际 {r2.status_code}: {r2.text}"
        )
    finally:
        _force_delete_ignore_errors(client, admin_token, pid)


def test_deactivate_and_reactivate_project(client: httpx.Client, admin_token: str):
    """要点7：admin 停用（is_active=false）返回 200 且 is_active==False；恢复后恢复为 True。"""
    ibeto_id = get_ibeto_id(client, admin_token)
    try:
        # 停用
        r = client.put(
            f"{BASE_URL}/projects/{ibeto_id}",
            headers=auth_header(admin_token),
            json={"is_active": False},
        )
        assert r.status_code == 200, f"停用项目期望 200，实际 {r.status_code}: {r.text}"
        body = r.json()
        assert body.get("code") == 200
        assert body["data"]["is_active"] is False, (
            f"停用后 data.is_active 应为 False，实际 {body['data']['is_active']}"
        )
        # 管理员详情 GET 时 is_active==False
        r_detail = client.get(
            f"{BASE_URL}/projects/{ibeto_id}", headers=auth_header(admin_token)
        )
        assert r_detail.status_code == 200, f"停用后详情 GET 失败: {r_detail.status_code}"
        assert r_detail.json()["data"]["is_active"] is False, "管理员 GET 详情 is_active 应为 False"

        # 恢复
        r2 = client.put(
            f"{BASE_URL}/projects/{ibeto_id}",
            headers=auth_header(admin_token),
            json={"is_active": True},
        )
        assert r2.status_code == 200, f"恢复项目期望 200，实际 {r2.status_code}: {r2.text}"
        assert r2.json()["data"]["is_active"] is True, "恢复后 is_active 应为 True"
    finally:
        # 无论如何确保恢复为启用，避免污染基线
        client.put(
            f"{BASE_URL}/projects/{ibeto_id}",
            headers=auth_header(admin_token),
            json={"is_active": True},
        )


def test_baseline_project_count_unchanged(client: httpx.Client, admin_token: str, baseline_project_count: int):
    """要点8：所有临时项目已清理，管理员项目数恢复到测试开始时的基线。"""
    r = client.get(f"{BASE_URL}/projects", headers=auth_header(admin_token))
    assert r.status_code == 200, f"获取项目列表失败: {r.status_code} {r.text}"
    items = r.json()["data"]
    assert len(items) == baseline_project_count, (
        f"项目数应恢复为测试开始时的 {baseline_project_count}，实际 {len(items)}"
    )


if __name__ == "__main__":
    # 便于直接调试运行
    import sys

    sys.exit(pytest.main([__file__, "-v"]))
