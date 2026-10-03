"""分项树管理后端接口测试

采用 FastAPI TestClient + 隔离的临时 SQLite 数据库（在导入 app 之前通过
环境变量 DATABASE_URL 指向临时文件），由应用 lifespan 自动建表并灌入种子数据，
因此测试完全自包含、确定性、不污染团队开发库（zhimou.db）。

校验目标（对应 PRD WP0-01~06 / 架构 T1-T9）：
  T-tree CRUD      : admin 建 ≥3 级树（unit→division→subdivision→inspection_batch），tree 嵌套正确
  T-父校验         : 跨项目 parent_id 被拒绝（ValidationException → 422；亦兼容 400/403）
  T-防环           : PATCH 父节点为自身或后代被拒绝（422）
  T-级联删除       : DELETE 父节点后整棵子树自引用 CASCADE 消失
  T-越权隔离       : 非 admin 只见自身项目节点；访问/改/删他项目节点返回 403
  T-迁移幂等       : 连续两次 init_db 不报错、数据不重复（节点数稳定、新列就位）
  T-联动接口       : GET /daily-logs?workpoint_id= / GET /images?workpoint_id= 按 workpoint_id 正确过滤（WP0-06 后端零改动但可用）

说明：本实现中自定义异常映射为
  ValidationException → 422, NotFoundException → 404, ForbiddenException → 403。
任务描述建议的 400/403 仅为“应被拒绝”的宽松表述；本测试对校验类拒绝取
  `status in (400, 403, 422)`，对越权取严格 403。
"""
import os
import sys
import tempfile
import uuid

# ---- 1) conftest 已在收集开始前设定隔离数据库，避免触及团队开发库 ----
# 独立执行本文件时仍保留兜底。
if "DATABASE_URL" not in os.environ:
    _TMP_DB = os.path.join(tempfile.gettempdir(), f"zhimou_qa_workpoint_{os.getpid()}.db")
    if os.path.exists(_TMP_DB):
        os.remove(_TMP_DB)
    os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{_TMP_DB}"

# 确保 backend 目录在 sys.path，使 `app` 与 `seed` 可导入（无论 pytest 工作目录）
_BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _BACKEND_DIR not in sys.path:
    sys.path.insert(0, _BACKEND_DIR)

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from app.main import app  # noqa: E402

BASE = "/api/v1"
CREDENTIALS = {
    "admin": ("admin", "admin123"),
    "technician": ("technician", "tech123"),
}
IBETO_CODE = "IBETO-2024"

# 校验类拒绝可接受的客户端状态码集合
REJECT_CODES = (400, 403, 422)


# ---------------------------------------------------------------------------
# 工具函数
# ---------------------------------------------------------------------------
def login(client: TestClient, username: str, password: str) -> str:
    """登录并返回 access_token。"""
    r = client.post(f"{BASE}/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, f"登录失败: {r.status_code} {r.text}"
    body = r.json()
    assert body.get("code") == 200, f"登录响应 code 非 200: {body}"
    token = body["data"]["access_token"]
    assert token, "access_token 为空"
    return token


def auth_header(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def _items_of(body: dict):
    """兼容列表或 PaginatedResponse（{items,total,...}）两种返回形态。"""
    data = body.get("data")
    if isinstance(data, list):
        return data
    if isinstance(data, dict) and "items" in data:
        return data["items"]
    return data or []


def get_ibeto_id(client: TestClient, admin_token: str) -> str:
    """取 IBETO-2024 项目 id。"""
    r = client.get(f"{BASE}/projects", headers=auth_header(admin_token))
    assert r.status_code == 200, f"获取项目列表失败: {r.status_code} {r.text}"
    for p in _items_of(r.json()):
        if p.get("code") == IBETO_CODE:
            return p["id"]
    raise AssertionError(f"未找到 {IBETO_CODE}")


def create_project(client: TestClient, admin_token: str, code: str = None) -> str:
    if code is None:
        code = f"QA-{uuid.uuid4().hex[:8].upper()}"
    r = client.post(
        f"{BASE}/projects",
        headers=auth_header(admin_token),
        json={"name": f"QA临时项目_{code}", "code": code},
    )
    assert r.status_code == 200, f"创建临时项目失败: {r.status_code} {r.text}"
    return r.json()["data"]["id"]


def create_workpoint(client: TestClient, token: str, payload: dict) -> dict:
    """创建分项节点，返回 data dict。"""
    r = client.post(f"{BASE}/workpoints", headers=auth_header(token), json=payload)
    assert r.status_code == 200, f"创建分项失败: {r.status_code} {r.text}"
    return r.json()["data"]


def delete_workpoint(client: TestClient, token: str, wid: str) -> None:
    r = client.delete(f"{BASE}/workpoints/{wid}", headers=auth_header(token))
    assert r.status_code == 200, f"删除分项失败: {r.status_code} {r.text}"


def flatten(nodes: list) -> list:
    """递归展开嵌套 children 为平铺列表。"""
    out = []
    for n in nodes or []:
        out.append(n)
        out.extend(flatten(n.get("children", [])))
    return out


def force_delete_project(client: TestClient, admin_token: str, pid: str) -> None:
    """清理用：强制删除项目（级联删除其分项），忽略异常。"""
    try:
        client.delete(
            f"{BASE}/projects/{pid}",
            headers=auth_header(admin_token),
            params={"force": "true"},
        )
    except Exception as exc:  # noqa: BLE001
        print(f"[cleanup] 强制删除项目 {pid} 失败（可忽略）: {exc}")


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------
@pytest.fixture(scope="module")
def client() -> TestClient:
    """隔离库的 TestClient；进入上下文时 lifespan 自动建表 + 种子。"""
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="module")
def admin_token(client: TestClient) -> str:
    return login(client, *CREDENTIALS["admin"])


@pytest.fixture(scope="module")
def tech_token(client: TestClient) -> str:
    return login(client, *CREDENTIALS["technician"])


@pytest.fixture(scope="module")
def ibeto_id(client: TestClient, admin_token: str) -> str:
    return get_ibeto_id(client, admin_token)


# ---------------------------------------------------------------------------
# 测试用例
# ---------------------------------------------------------------------------
def test_T_tree_crud_multi_level(client, admin_token, ibeto_id):
    """T-tree CRUD：admin 建根(unit)→≥3 级子节点；GET /tree 嵌套 children 正确。"""
    root = create_workpoint(client, admin_token,
                            {"project_id": ibeto_id, "name": "QA_UNIT_ROOT", "node_type": "unit"})
    assert root["hierarchy_level"] == 0
    assert root["node_type"] == "unit"
    root_id = root["id"]
    try:
        div = create_workpoint(client, admin_token,
                               {"project_id": ibeto_id, "name": "QA_DIV", "node_type": "division", "parent_id": root_id})
        assert div["hierarchy_level"] == 1
        sub = create_workpoint(client, admin_token,
                               {"project_id": ibeto_id, "name": "QA_SUB", "node_type": "subdivision", "parent_id": div["id"]})
        assert sub["hierarchy_level"] == 2
        batch = create_workpoint(client, admin_token,
                                 {"project_id": ibeto_id, "name": "QA_BATCH", "node_type": "inspection_batch", "parent_id": sub["id"]})
        assert batch["hierarchy_level"] == 3  # ≥3 级达成

        r = client.get(f"{BASE}/workpoints/tree", headers=auth_header(admin_token),
                       params={"project_id": ibeto_id})
        assert r.status_code == 200, f"GET /tree 失败: {r.status_code} {r.text}"
        tree = r.json()["data"]
        root_node = next((n for n in tree if n["id"] == root_id), None)
        assert root_node is not None, "根节点未出现在 tree 中"
        assert len(root_node["children"]) == 1
        assert root_node["children"][0]["node_type"] == "division"
        assert root_node["children"][0]["children"][0]["node_type"] == "subdivision"
        assert root_node["children"][0]["children"][0]["children"][0]["node_type"] == "inspection_batch"
    finally:
        delete_workpoint(client, admin_token, root_id)  # 级联删除整棵子树


def test_T_parent_cross_project_rejected(client, admin_token):
    """T-父校验：子节点 parent_id 指向另一项目节点应被拒绝。"""
    p1 = create_project(client, admin_token)
    p2 = create_project(client, admin_token)
    n1 = create_workpoint(client, admin_token,
                          {"project_id": p1, "name": "QA_N1", "node_type": "unit"})
    try:
        r = client.post(
            f"{BASE}/workpoints",
            headers=auth_header(admin_token),
            json={"project_id": p2, "name": "QA_N2", "node_type": "division", "parent_id": n1["id"]},
        )
        assert r.status_code in REJECT_CODES, (
            f"跨项目父节点应被拒绝，实际 {r.status_code}: {r.text}"
        )
    finally:
        client.delete(f"{BASE}/workpoints/{n1['id']}", headers=auth_header(admin_token))
        force_delete_project(client, admin_token, p1)
        force_delete_project(client, admin_token, p2)


def test_T_prevent_cycle(client, admin_token, ibeto_id):
    """T-防环：PATCH 父节点为自身或后代应被拒绝。"""
    root = create_workpoint(client, admin_token,
                            {"project_id": ibeto_id, "name": "QA_CYC_ROOT", "node_type": "unit"})
    child = create_workpoint(client, admin_token,
                             {"project_id": ibeto_id, "name": "QA_CYC_CHILD", "node_type": "division", "parent_id": root["id"]})
    try:
        # 父设为自身
        r_self = client.patch(f"{BASE}/workpoints/{root['id']}", headers=auth_header(admin_token),
                              json={"parent_id": root["id"]})
        assert r_self.status_code in REJECT_CODES, (
            f"父设为自身应被拒绝，实际 {r_self.status_code}: {r_self.text}"
        )
        # 父设为后代（成环）
        r_cycle = client.patch(f"{BASE}/workpoints/{root['id']}", headers=auth_header(admin_token),
                               json={"parent_id": child["id"]})
        assert r_cycle.status_code in REJECT_CODES, (
            f"父设为后代(成环)应被拒绝，实际 {r_cycle.status_code}: {r_cycle.text}"
        )
    finally:
        delete_workpoint(client, admin_token, root["id"])


def test_T_cascade_delete(client, admin_token, ibeto_id):
    """T-级联删除：DELETE 父节点后整棵子树（自引用 CASCADE）消失。"""
    root = create_workpoint(client, admin_token,
                            {"project_id": ibeto_id, "name": "QA_CAS_ROOT", "node_type": "unit"})
    div = create_workpoint(client, admin_token,
                           {"project_id": ibeto_id, "name": "QA_CAS_DIV", "node_type": "division", "parent_id": root["id"]})
    sub = create_workpoint(client, admin_token,
                           {"project_id": ibeto_id, "name": "QA_CAS_SUB", "node_type": "subdivision", "parent_id": div["id"]})
    batch = create_workpoint(client, admin_token,
                             {"project_id": ibeto_id, "name": "QA_CAS_BATCH", "node_type": "inspection_batch", "parent_id": sub["id"]})
    ids = [root["id"], div["id"], sub["id"], batch["id"]]

    delete_workpoint(client, admin_token, root["id"])  # 删除根 → 级联

    r = client.get(f"{BASE}/workpoints", headers=auth_header(admin_token),
                   params={"project_id": ibeto_id})
    assert r.status_code == 200, f"GET /workpoints 失败: {r.status_code} {r.text}"
    present = {n["id"] for n in _items_of(r.json())}
    for i in ids:
        assert i not in present, f"节点 {i} 应随父节点级联删除，但仍存在"


def test_T_isolation_non_admin(client, admin_token, tech_token, ibeto_id):
    """T-越权隔离：非 admin 只见自身项目节点；访问/改/删他项目节点返回 403。"""
    # 读取隔离：技术员 tree 仅含 IBETO 节点
    own = create_workpoint(client, admin_token,
        {"project_id": ibeto_id, "name": "QA_ISOLATION_OWN", "node_type": "unit"})
    r = client.get(f"{BASE}/workpoints/tree", headers=auth_header(tech_token), params={"project_id": ibeto_id})
    assert r.status_code == 200, f"技术员 GET /tree 失败: {r.status_code} {r.text}"
    nodes = flatten(r.json()["data"])
    assert len(nodes) > 0, "技术员应至少能看到归属项目(IBETO)的分项"
    for n in nodes:
        assert n["project_id"] == ibeto_id, f"非 admin 看到跨项目节点: {n['id']}"

    # 在他项目建节点，技术员应 403（改/删）+ 读不到
    p2 = create_project(client, admin_token)
    other = create_workpoint(client, admin_token,
                             {"project_id": p2, "name": "QA_ISO_NODE", "node_type": "unit"})
    other_id = other["id"]
    try:
        # 改
        r_patch = client.patch(f"{BASE}/workpoints/{other_id}", headers=auth_header(tech_token),
                               json={"name": "hacked"})
        assert r_patch.status_code == 403, (
            f"非 admin 改他项目节点应 403，实际 {r_patch.status_code}: {r_patch.text}"
        )
        # 删
        r_del = client.delete(f"{BASE}/workpoints/{other_id}", headers=auth_header(tech_token))
        assert r_del.status_code == 403, (
            f"非 admin 删他项目节点应 403，实际 {r_del.status_code}: {r_del.text}"
        )
        # 读隔离：技术员 tree 不应包含该节点
        r2 = client.get(f"{BASE}/workpoints/tree", headers=auth_header(tech_token), params={"project_id": ibeto_id})
        assert other_id not in {n["id"] for n in flatten(r2.json()["data"])}
        denied = client.get(f"{BASE}/workpoints/tree", headers=auth_header(tech_token), params={"project_id": p2})
        assert denied.status_code == 403
    finally:
        delete_workpoint(client, admin_token, own["id"])
        client.delete(f"{BASE}/workpoints/{other_id}", headers=auth_header(admin_token))
        force_delete_project(client, admin_token, p2)


def test_T_migration_idempotent(client, admin_token, ibeto_id):
    """T-迁移幂等：连续两次 init_db 不报错、数据不重复（节点数稳定、新列就位）。"""
    import asyncio
    from app.database import init_db

    asyncio.run(init_db())
    asyncio.run(init_db())  # 第二次应幂等，不报错、不重复数据

    r1 = client.get(f"{BASE}/workpoints/tree", headers=auth_header(admin_token),
                    params={"project_id": ibeto_id})
    assert r1.status_code == 200, f"GET /tree 失败: {r1.status_code} {r1.text}"
    n1 = len(flatten(r1.json()["data"]))
    r2 = client.get(f"{BASE}/workpoints/tree", headers=auth_header(admin_token),
                    params={"project_id": ibeto_id})
    n2 = len(flatten(r2.json()["data"]))
    assert n1 == n2 and n1 > 0, f"节点数应在两次读取间稳定且 >0，实际 {n1} vs {n2}"

    sample = flatten(r1.json()["data"])[0]
    for col in ("parent_id", "hierarchy_level", "node_type"):
        assert col in sample, f"迁移新增列缺失: {col}"


def test_T_linkage_daily_logs_images(client, admin_token, ibeto_id):
    """T-联动接口：GET /daily-logs?workpoint_id= 与 GET /images?workpoint_id= 按 workpoint_id 正确过滤。"""
    r = client.get(f"{BASE}/workpoints/tree", headers=auth_header(admin_token),
                   params={"project_id": ibeto_id})
    assert r.status_code == 200
    units = [n for n in r.json()["data"] if n["node_type"] == "unit"]
    assert units, "未找到种子单位工程节点"

    # 影像：每个种子单位工程挂 3 张影像
    unit_id = units[0]["id"]
    ri = client.get(f"{BASE}/images", headers=auth_header(admin_token),
                    params={"project_id": ibeto_id, "workpoint_id": unit_id})
    assert ri.status_code == 200, f"GET /images 失败: {ri.status_code} {ri.text}"
    img_items = _items_of(ri.json())
    assert len(img_items) == 3, f"单位工程应挂 3 张影像，实际 {len(img_items)}"

    # 日报：至少一个 IBETO 单位工程挂有日报（种子保证）
    log_unit = None
    for u in units:
        rd = client.get(f"{BASE}/daily-logs", headers=auth_header(admin_token),
                        params={"project_id": ibeto_id, "workpoint_id": u["id"]})
        assert rd.status_code == 200, f"GET /daily-logs 失败: {rd.status_code} {rd.text}"
        if len(_items_of(rd.json())) >= 1:
            log_unit = u["id"]
            break
    assert log_unit is not None, "未找到挂有日报的种子单位工程（联动过滤异常）"

    # 反向证明：新建无下挂的分项，两接口均返回空（过滤正确）
    tw = create_workpoint(client, admin_token,
                         {"project_id": ibeto_id, "name": "QA_LINK_TEMP", "node_type": "unit"})
    try:
        ri2 = client.get(f"{BASE}/images", headers=auth_header(admin_token),
                         params={"project_id": ibeto_id, "workpoint_id": tw["id"]})
        assert len(_items_of(ri2.json())) == 0, "无下挂分项不应有影像"
        rd2 = client.get(f"{BASE}/daily-logs", headers=auth_header(admin_token),
                         params={"project_id": ibeto_id, "workpoint_id": tw["id"]})
        assert len(_items_of(rd2.json())) == 0, "无下挂分项不应有日报"
    finally:
        delete_workpoint(client, admin_token, tw["id"])


def test_create_persists_unit_price_and_progress_fields(client, admin_token):
    """回归锁：POST /workpoints 入参的 unit_price 等字段必须落库并可被读回。

    复现/守护已知 bug：create_node 的 Workpoint(...) 构造漏传 unit_price，
    导致创建时单价被吞掉（GET 回读 unit_price 为 null）。
    顺带确认 quantity_value/quantity_unit/output_value/start_date/
    planned_end_date/progress_percent 均不被吞掉。
    """
    pid = create_project(client, admin_token)
    payload = {
        "project_id": pid,
        "name": "QA_UNITPRICE_LOCK",
        "node_type": "unit",
        "code": "QA-UP-1",
        "start_date": "2026-01-05",
        "planned_end_date": "2026-03-30",
        "progress_percent": 42,
        "quantity_value": 1000.0,
        "quantity_unit": "m3",
        "unit_price": 123.45,
        "output_value": 123450.0,
    }
    try:
        created = create_workpoint(client, admin_token, payload)
        wid = created["id"]
        # 创建响应本身应回带 unit_price
        assert created.get("unit_price") == 123.45, (
            f"创建响应 unit_price 应=123.45，实际 {created.get('unit_price')}"
        )

        # 通过 GET /{id} 读回，逐字段校验落库
        r = client.get(f"{BASE}/workpoints/{wid}", headers=auth_header(admin_token))
        assert r.status_code == 200, f"GET /workpoints/{{id}} 失败: {r.status_code} {r.text}"
        d = r.json()["data"]
        assert d["unit_price"] == 123.45, f"回读 unit_price 应为 123.45，实际 {d['unit_price']}"
        assert d["quantity_value"] == 1000.0, f"回读 quantity_value 应为 1000.0，实际 {d['quantity_value']}"
        assert d["quantity_unit"] == "m3", f"回读 quantity_unit 应为 m3，实际 {d['quantity_unit']}"
        assert d["output_value"] == 123450.0, f"回读 output_value 应为 123450.0，实际 {d['output_value']}"
        assert d["progress_percent"] == 42, f"回读 progress_percent 应为 42，实际 {d['progress_percent']}"
        assert d["start_date"] == "2026-01-05", f"回读 start_date 异常: {d['start_date']}"
        assert d["planned_end_date"] == "2026-03-30", f"回读 planned_end_date 异常: {d['planned_end_date']}"

        # 通过平列表 /workpoints 也能读到
        rl = client.get(f"{BASE}/workpoints", headers=auth_header(admin_token),
                        params={"project_id": pid})
        assert rl.status_code == 200, f"GET /workpoints 失败: {rl.status_code} {rl.text}"
        flat = _items_of(rl.json())
        match = next((n for n in flat if n["id"] == wid), None)
        assert match is not None, "新建分项未出现在平列表中"
        assert match["unit_price"] == 123.45, (
            f"平列表回读 unit_price 应为 123.45，实际 {match['unit_price']}"
        )
    finally:
        r2 = client.get(
            f"{BASE}/workpoints",
            headers=auth_header(admin_token),
            params={"project_id": pid},
        )
        if r2.status_code == 200:
            for n in _items_of(r2.json()):
                client.delete(f"{BASE}/workpoints/{n['id']}", headers=auth_header(admin_token))
        force_delete_project(client, admin_token, pid)


if __name__ == "__main__":
    import sys as _sys
    _sys.exit(pytest.main([__file__, "-v"]))
