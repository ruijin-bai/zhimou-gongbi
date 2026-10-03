"""影像绑定的 ID 格式与归属校验回归测试

背景（真实事故）：
`POST /daily-logs/{id}/images` 的路由层曾自带一份「影像是否属于本项目」的校验，
用 `str(UUID)`（带连字符，36 字符）去和库内存储形式（32 位无连字符 hex）比较，
并且把 project_id 直接拼进 WHERE 条件。结果是同一张影像：

  带连字符 ID → 200 绑定成功
  无连字符 ID → 403「存在不属于本项目分项的影像」

即同一个功能因「ID 写法」而时好时坏，且错误信息完全是误导性的。
项目里其它所有接口对 ID 格式都不敏感（UUID 列有 bind/result 处理器归一化），
只有这里在 Python 侧裸比字符串。

本测试锁定两条契约：
1. 两种写法**结果一致**（接口对 ID 格式不敏感）；
2. 真正的越权（跨项目 / 跨分项 / 跨日期）依然被拒 —— 归一化不能变成放宽权限。
"""
import os
import sqlite3
import uuid
from datetime import date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
# 该测试直接操作 SQLite 隔离库文件（断言 DATABASE_URL 为 sqlite），PG 模式不适用
pytestmark = pytest.mark.skipif(
    bool(os.environ.get("ZHIMOU_TEST_PG_DSN")),
    reason="直接操作 SQLite 隔离库文件，PG 模式跳过（阶段 2B）",
)


from app.main import app

BASE = "/api/v1"
LOG_DATE = date.today()


# ---------------------------------------------------------------------------
# 工具
# ---------------------------------------------------------------------------
def _db_file() -> str:
    """取隔离测试库路径（conftest 已把 DATABASE_URL 指向临时 SQLite）。"""
    url = os.environ["DATABASE_URL"]
    assert url.startswith("sqlite"), f"期望 sqlite 隔离库，实际 {url}"
    return url.split("///", 1)[1]


def _hex(value) -> str:
    """转成库内存储形式：32 位无连字符 hex。"""
    return uuid.UUID(str(value)).hex


def _login(client: TestClient, username: str, password: str) -> dict:
    r = client.post(f"{BASE}/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, f"登录失败: {r.status_code} {r.text}"
    return r.json()["data"]


def _auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def _create_project(client: TestClient, token: str, suffix: str) -> str:
    r = client.post(
        f"{BASE}/projects",
        headers=_auth(token),
        json={"name": f"影像绑定QA_{suffix}", "code": f"IMGQA-{suffix}"},
    )
    assert r.status_code == 200, f"建项目失败: {r.status_code} {r.text}"
    return r.json()["data"]["id"]


def _create_workpoint(client: TestClient, token: str, project_id: str, name: str) -> str:
    r = client.post(
        f"{BASE}/workpoints",
        headers=_auth(token),
        json={"project_id": project_id, "name": name, "node_type": "unit"},
    )
    assert r.status_code == 200, f"建分项失败: {r.status_code} {r.text}"
    return r.json()["data"]["id"]


def _insert_image(project_id: str, workpoint_id, uploaded_by: str, capture_time: datetime) -> str:
    """直接落一张影像（绕开文件上传），返回带连字符的影像 ID。"""
    image_id = uuid.uuid4()
    conn = sqlite3.connect(_db_file())
    try:
        conn.execute(
            "insert into site_images (id, project_id, workpoint_id, file_path,"
            " original_filename, capture_method, recognition_status, uploaded_by,"
            " capture_time, created_at)"
            " values (?,?,?,?,?,?,?,?,?,?)",
            (
                image_id.hex,
                _hex(project_id),
                _hex(workpoint_id) if workpoint_id else None,
                f"qa/{image_id.hex}.jpg",
                "qa.jpg",
                "phone",
                "pending",
                _hex(uploaded_by),
                # capture_time 必须写：日期口径校验读的是它（缺失会回落到 created_at）
                capture_time.strftime("%Y-%m-%d %H:%M:%S.%f"),
                datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f"),
            ),
        )
        conn.commit()
    finally:
        conn.close()
    return str(image_id)


def _create_log(client: TestClient, token: str, project_id: str, workpoint_id: str) -> str:
    r = client.post(
        f"{BASE}/daily-logs",
        headers=_auth(token),
        json={
            "project_id": project_id,
            "workpoint_id": workpoint_id,
            "date": LOG_DATE.isoformat(),
            "weather": "晴",
            "process": "QA 影像绑定",
            "completion": "QA 当日完成",
        },
    )
    assert r.status_code == 200, f"建日报失败: {r.status_code} {r.text}"
    return r.json()["data"]["id"]


def _bind(client: TestClient, token: str, log_id: str, image_ids: list):
    return client.post(
        f"{BASE}/daily-logs/{log_id}/images",
        headers=_auth(token),
        json={"image_ids": image_ids},
    )


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="module")
def ctx(client: TestClient):
    """建一套 QA 沙盒：项目 + 两个分项 + 一个外来项目。"""
    admin = _login(client, "admin", "admin123")
    token, user_id = admin["access_token"], admin["user"]["id"] if "user" in admin else None
    if not user_id:
        me = client.get(f"{BASE}/auth/me", headers=_auth(token))
        user_id = me.json()["data"]["id"]

    suffix = uuid.uuid4().hex[:8].upper()
    project_id = _create_project(client, token, suffix)
    other_project_id = _create_project(client, token, f"X{suffix}")
    workpoint_id = _create_workpoint(client, token, project_id, "QA 路基填筑")
    other_workpoint_id = _create_workpoint(client, token, project_id, "QA 桥涵工程")
    return {
        "token": token,
        "user_id": user_id,
        "project_id": project_id,
        "other_project_id": other_project_id,
        "workpoint_id": workpoint_id,
        "other_workpoint_id": other_workpoint_id,
    }


# ---------------------------------------------------------------------------
# 1) ID 格式不敏感
# ---------------------------------------------------------------------------
def test_bind_image_with_dashed_uuid(client, ctx):
    """带连字符（36 字符）写法：绑定成功。"""
    image_id = _insert_image(
        ctx["project_id"], ctx["workpoint_id"], ctx["user_id"],
        datetime.combine(LOG_DATE, datetime.min.time()).replace(hour=9),
    )
    log_id = _create_log(client, ctx["token"], ctx["project_id"], ctx["workpoint_id"])
    r = _bind(client, ctx["token"], log_id, [str(uuid.UUID(image_id))])
    assert r.status_code == 200, f"带连字符 ID 绑定应成功: {r.status_code} {r.text}"

    listed = client.get(f"{BASE}/daily-logs/{log_id}/images", headers=_auth(ctx["token"]))
    assert len(listed.json()["data"]) == 1


def test_bind_image_with_hex_uuid(client, ctx):
    """无连字符（32 位 hex）写法：必须同样成功。

    这是本次修复的核心回归点——修复前这里返回 403
    「存在不属于本项目分项的影像，无法绑定」。
    """
    image_id = _insert_image(
        ctx["project_id"], ctx["workpoint_id"], ctx["user_id"],
        datetime.combine(LOG_DATE, datetime.min.time()).replace(hour=10),
    )
    log_id = _create_log(client, ctx["token"], ctx["project_id"], ctx["workpoint_id"])
    r = _bind(client, ctx["token"], log_id, [uuid.UUID(image_id).hex])
    assert r.status_code == 200, (
        f"无连字符 ID 绑定应成功（曾经的 bug 点）: {r.status_code} {r.text}"
    )

    listed = client.get(f"{BASE}/daily-logs/{log_id}/images", headers=_auth(ctx["token"]))
    assert len(listed.json()["data"]) == 1


def test_duplicate_binding_is_idempotent(client, ctx):
    """重复绑定（一次带连字符、一次无连字符）不应产生重复关联行。"""
    image_id = _insert_image(
        ctx["project_id"], ctx["workpoint_id"], ctx["user_id"],
        datetime.combine(LOG_DATE, datetime.min.time()).replace(hour=11),
    )
    log_id = _create_log(client, ctx["token"], ctx["project_id"], ctx["workpoint_id"])
    assert _bind(client, ctx["token"], log_id, [image_id]).status_code == 200
    assert _bind(client, ctx["token"], log_id, [uuid.UUID(image_id).hex]).status_code == 200

    listed = client.get(f"{BASE}/daily-logs/{log_id}/images", headers=_auth(ctx["token"]))
    assert len(listed.json()["data"]) == 1, "同一影像被重复绑定成多行"


# ---------------------------------------------------------------------------
# 2) 越权仍必须被拒（归一化 ≠ 放宽权限）
# ---------------------------------------------------------------------------
def test_reject_image_from_other_project(client, ctx):
    """跨项目影像必须被拒（用无连字符写法，确认修复没有把校验变成空转）。"""
    image_id = _insert_image(
        ctx["other_project_id"], None, ctx["user_id"],
        datetime.combine(LOG_DATE, datetime.min.time()).replace(hour=9),
    )
    log_id = _create_log(client, ctx["token"], ctx["project_id"], ctx["workpoint_id"])
    r = _bind(client, ctx["token"], log_id, [uuid.UUID(image_id).hex])
    assert r.status_code in (400, 403, 422), f"跨项目影像应被拒: {r.status_code} {r.text}"


def test_reject_image_from_other_workpoint(client, ctx):
    """同一项目、其它分项的影像必须被拒。"""
    image_id = _insert_image(
        ctx["project_id"], ctx["other_workpoint_id"], ctx["user_id"],
        datetime.combine(LOG_DATE, datetime.min.time()).replace(hour=9),
    )
    log_id = _create_log(client, ctx["token"], ctx["project_id"], ctx["workpoint_id"])
    r = _bind(client, ctx["token"], log_id, [uuid.UUID(image_id).hex])
    assert r.status_code in (400, 403, 422), f"跨分项影像应被拒: {r.status_code} {r.text}"


def test_reject_image_from_other_date(client, ctx):
    """非施工日期当天的影像必须被拒（口径：日报只能绑当天影像）。"""
    image_id = _insert_image(
        ctx["project_id"], ctx["workpoint_id"], ctx["user_id"],
        datetime.combine(LOG_DATE - timedelta(days=1), datetime.min.time()).replace(hour=9),
    )
    log_id = _create_log(client, ctx["token"], ctx["project_id"], ctx["workpoint_id"])
    r = _bind(client, ctx["token"], log_id, [uuid.UUID(image_id).hex])
    assert r.status_code in (400, 403, 422), f"非当日影像应被拒: {r.status_code} {r.text}"


def test_reject_missing_image(client, ctx):
    """不存在的影像必须被拒（不能静默成功）。"""
    log_id = _create_log(client, ctx["token"], ctx["project_id"], ctx["workpoint_id"])
    r = _bind(client, ctx["token"], log_id, [str(uuid.uuid4())])
    assert r.status_code in (400, 403, 404, 422), f"不存在的影像应被拒: {r.status_code} {r.text}"


# ---------------------------------------------------------------------------
# 3) 「先拍照、后填单」断点修复：未指定分项的影像可绑定并补全分项
# ---------------------------------------------------------------------------
def test_bind_unassigned_image_backfills_workpoint(client, ctx):
    """拍照时没选分项的影像应能绑到日报，并补全为该日报的分项。

    修复前：这类影像既进不了日报页的候选（按 workpoint_id 过滤），
    直接调用也会被拒 —— 而日报审核门禁要求至少 1 张影像，等于日报过不了复核。
    """
    image_id = _insert_image(
        ctx["project_id"], None, ctx["user_id"],
        datetime.combine(LOG_DATE, datetime.min.time()).replace(hour=14),
    )
    log_id = _create_log(client, ctx["token"], ctx["project_id"], ctx["workpoint_id"])
    r = _bind(client, ctx["token"], log_id, [image_id])
    assert r.status_code == 200, f"未指定分项的影像应可绑定: {r.status_code} {r.text}"

    conn = sqlite3.connect(_db_file())
    try:
        row = conn.execute(
            "select workpoint_id from site_images where id=?", (uuid.UUID(image_id).hex,)
        ).fetchone()
    finally:
        conn.close()
    assert row is not None and row[0] == uuid.UUID(ctx["workpoint_id"]).hex, (
        "绑定后应把影像的分项补全为该日报的分项"
    )


def test_unassigned_image_still_checks_date(client, ctx):
    """放开的是"未指定分项"，**不是**其他校验：日期不符仍须拒绝。"""
    image_id = _insert_image(
        ctx["project_id"], None, ctx["user_id"],
        datetime.combine(LOG_DATE - timedelta(days=1), datetime.min.time()).replace(hour=9),
    )
    log_id = _create_log(client, ctx["token"], ctx["project_id"], ctx["workpoint_id"])
    r = _bind(client, ctx["token"], log_id, [image_id])
    assert r.status_code in (400, 403, 422), (
        f"未指定分项但日期不符的影像仍应被拒: {r.status_code} {r.text}"
    )


def test_unassigned_image_still_checks_project(client, ctx):
    """跨项目的未指定分项影像同样必须拒绝。"""
    image_id = _insert_image(
        ctx["other_project_id"], None, ctx["user_id"],
        datetime.combine(LOG_DATE, datetime.min.time()).replace(hour=9),
    )
    log_id = _create_log(client, ctx["token"], ctx["project_id"], ctx["workpoint_id"])
    r = _bind(client, ctx["token"], log_id, [image_id])
    assert r.status_code in (400, 403, 422), (
        f"跨项目的未指定分项影像应被拒: {r.status_code} {r.text}"
    )
