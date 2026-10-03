"""P6 计划对齐端到端测试（隔离 SQLite + TestClient）。

覆盖：
- XER 导入 → code 对齐候选 → 显式施工任务/分配映射 → 已发布账本 → 偏差读取。
- 日报和工点候选不替代账本；目标量来自配置，日期线性进度只作参考。
- 不同单位/币种分别保留，未映射或无已发布账本均保持未知。
- 权限：manage 才能导入/对齐，view 才能查看；非授权角色被拒。
- 路由已注册（覆盖 test_route_shadowing 的静态优先要求）。
"""
import asyncio
import os
import sys
import uuid

if "DATABASE_URL" not in os.environ:
    _TMP = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".pytest_tmp")
    os.makedirs(_TMP, exist_ok=True)
    _DB = os.path.join(_TMP, f"zhimou_p6_{os.getpid()}.db")
    if os.path.exists(_DB):
        os.remove(_DB)
    os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{_DB}"

_BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _BACKEND not in sys.path:
    sys.path.insert(0, _BACKEND)

import pytest  # noqa: E402
from datetime import date, datetime  # noqa: E402
from decimal import Decimal  # noqa: E402
from sqlalchemy import select  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.database import async_session_factory  # noqa: E402
from app.main import app  # noqa: E402
from app.models.daily_log import DailyLog  # noqa: E402
from app.models.fact_ledger import ActualEntry, ActualEntryKind, SourceKind  # noqa: E402
from app.models.user_project_link import UserProjectLink  # noqa: E402
from tests.test_workpoint_tree import (  # noqa: E402
    BASE,
    auth_header,
    create_project,
    create_workpoint,
    login,
)
from tests.route_inventory import route_inventory  # noqa: E402

XER_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "leki_sample.xer")
AS_OF = "2026-05-01"


@pytest.fixture
def client():
    # run_isolated_tests 已提供最小合成夹具；不启动应用 lifespan / 产品 seed。
    yield TestClient(app)


@pytest.fixture
def admin(client):
    return login(client, "admin", "admin123")


def _synthetic_ledger(project_id, task_by_code, wp_by_code, author_id, releaser_id):
    """隔离库的合成发布快照，仅测试账本读取；审批流程另有端到端验收。

    编制人与批准人不同。source/发生日期/入账日期均明确留存，不用今天
    伪装历史，也不把旧 completion_percent 或日报手填金额算进实绩。
    """
    async def _run():
        async with async_session_factory() as db:
            db.add(UserProjectLink(user_id=author_id, project_id=project_id))
            specs = [
                # 稳定任务、净量、单位、冻结价格、币种。混合单位使用不同合法任务。
                ("A1010", "A1010", 300, "m³", 100, "NGN"),
                ("A1020", "A1020", 200, "m³", 200, "NGN"),
                ("B2010-M3", "B2010", 500, "m³", 50, "USD"),
                ("B2010-T", "B2010", 50, "t", 30, "NGN"),
            ]
            log_ids, entry_ids = {}, {}
            for task_code, wp_code, qty, unit, price, currency in specs:
                log = DailyLog(
                    project_id=project_id, workpoint_id=wp_by_code[wp_code],
                    work_task_id=task_by_code[task_code]["id"], date=date(2026, 4, 20),
                    status="submitted", quantity_done=qty, quantity_unit=unit,
                    completion_percent=99, daily_output_value=999999,
                    created_by=author_id, approved_by=releaser_id, approved_at=datetime(2026, 4, 21, 12),
                    output_value_published_by=releaser_id, output_value_published_at=datetime(2026, 4, 21, 12),
                    version=1, source_kind="synthetic", created_at=datetime(2026, 4, 20, 12),
                    updated_at=datetime(2026, 4, 21, 12),
                )
                db.add(log)
                await db.flush()
                entry = ActualEntry(
                    project_id=project_id, work_task_id=task_by_code[task_code]["id"],
                    metric_code="quantity", quantity=Decimal(qty), unit=unit,
                    occurrence_date=date(2026, 4, 20), released_at=datetime(2026, 4, 21, 12),
                    created_at=datetime(2026, 4, 21, 12), kind=ActualEntryKind.original,
                    source_kind=SourceKind.synthetic, source_log_id=log.id, source_revision=1,
                    unit_price=Decimal(price), currency=currency,
                    pricing_basis={"source": "synthetic_fixture", "version": "1"},
                    released_by=releaser_id, release_key=f"synthetic-p6-{uuid.uuid4().hex}",
                )
                db.add(entry)
                await db.flush()
                log_ids[task_code], entry_ids[task_code] = str(log.id), str(entry.id)
            legacy = DailyLog(
                project_id=project_id, workpoint_id=wp_by_code["C3010"],
                work_task_id=task_by_code["C3010"]["id"], date=date(2026, 4, 20),
                status="submitted", quantity_done=999, quantity_unit="m³", completion_percent=100,
                daily_output_value=999999, source_kind="synthetic", created_by=author_id,
                approved_by=releaser_id, approved_at=datetime(2026, 4, 21, 12),
                output_value_published_by=releaser_id, output_value_published_at=datetime(2026, 4, 21, 12),
                version=1, created_at=datetime(2026, 4, 20, 12), updated_at=datetime(2026, 4, 21, 12),
            )
            db.add(legacy)
            await db.commit()
            return log_ids, entry_ids, str(legacy.id)
    return asyncio.run(_run())


def _configure_task(client, token, project_id, workpoint_id, code, target, unit, price=None, currency=None):
    response = client.post(f"{BASE}/ledger/tasks", headers=auth_header(token), json={
        "project_id": project_id, "workpoint_id": workpoint_id, "process_code": f"SYN-{code}",
        "process_name": f"合成工序 {code}", "target_quantity": target, "unit": unit,
        "unit_price": price, "currency": currency, "price_basis": "合成清单 v1" if price is not None else None,
    })
    assert response.status_code == 200, response.text
    return response.json()["data"]


def _map_task(client, token, work_task_id, p6_task_id):
    response = client.post(f"{BASE}/ledger/plan-mappings", headers=auth_header(token), json={
        "work_task_id": work_task_id, "p6_task_id": p6_task_id,
        "allocation_ratio": 1, "note": "合成验收的明确计划关联",
    })
    assert response.status_code == 200, response.text
    return response.json()["data"]


def _import_xer(client, token, project_id):
    with open(XER_PATH, "rb") as f:
        content = f.read()
    r = client.post(
        f"{BASE}/p6/imports",
        headers=auth_header(token),
        files={"file": ("leki_sample.xer", content, "application/octet-stream")},
        data={"project_id": project_id},
    )
    assert r.status_code == 201, f"导入失败: {r.status_code} {r.text}"
    return r.json()["data"]


def test_p6_routes_registered():
    paths = {p for p, _ in route_inventory(app)}
    assert "/api/v1/p6/imports" in paths
    assert "/api/v1/p6/tasks" in paths
    assert "/api/v1/p6/variance" in paths
    assert "/api/v1/p6/alignments" in paths


def test_full_p6_variance_chain(client, admin):
    pid = create_project(client, admin, f"P6QA-{uuid.uuid4().hex[:8].upper()}")
    # 工点编码只形成候选；同一部位仍可有两个不同计量单位的独立工序。
    wp_a = create_workpoint(client, admin, {
        "project_id": pid, "name": "Earthwork Excavation", "code": "A1010",
        "node_type": "subdivision", "quantity_unit": "m3", "unit_price": 100.0,
        "quantity_value": 500.0,
    })
    wp_b = create_workpoint(client, admin, {
        "project_id": pid, "name": "Bored Piles", "code": "A1020",
        "node_type": "subdivision", "quantity_unit": "m3", "unit_price": 200.0,
        "quantity_value": 1000.0,
    })
    wp_c = create_workpoint(client, admin, {
        "project_id": pid, "name": "Road Base Construction", "code": "B2010",
        "node_type": "subdivision", "quantity_unit": "m3", "unit_price": 50.0,
        "quantity_value": 2000.0,
    })
    wp_d = create_workpoint(client, admin, {
        "project_id": pid, "name": "Bridge Superstructure Erection", "code": "C3010",
        "node_type": "subdivision", "quantity_unit": "m3", "unit_price": 500.0,
        "quantity_value": 300.0,
    })
    wp_by_code = {
        "A1010": wp_a["id"], "A1020": wp_b["id"],
        "B2010": wp_c["id"], "C3010": wp_d["id"],
    }

    # 1) 导入
    imp = _import_xer(client, admin, pid)
    assert imp["task_count"] == 5
    assert imp["aligned_count"] == 4  # D4010 无对应分项
    assert imp["replaced_import_id"] is None

    # 页面需读取非空批次详情；条件计数必须能实际执行。
    detail = client.get(
        f"{BASE}/p6/imports/{imp['id']}", headers=auth_header(admin),
        params={"project_id": pid},
    )
    assert detail.status_code == 200
    assert {key: detail.json()["data"][key] for key in ("task_total", "aligned_total", "excluded_total")} == {
        "task_total": 5, "aligned_total": 4, "excluded_total": 0,
    }

    # 2) 作业列表：对齐情况
    tasks = client.get(
        f"{BASE}/p6/tasks", headers=auth_header(admin), params={"project_id": pid}
    ).json()["data"]
    assert len(tasks) == 5
    by_code = {t["task_code"]: t for t in tasks}
    assert by_code["A1010"]["align_method"] == "code_exact"
    assert by_code["A1010"]["align_confidence"] == "high"
    assert by_code["A1010"]["workpoint_id"] == wp_a["id"]
    assert by_code["D4010"]["align_method"] == "none"
    assert by_code["D4010"]["workpoint_id"] is None

    # 3) 正常任务配置接口：正式目标量不能自动继承 XER/工点候选的量。
    task_by_code = {
        "A1010": _configure_task(client, admin, pid, wp_a["id"], "A1010", 600, "m3", 100, "NGN"),
        "A1020": _configure_task(client, admin, pid, wp_b["id"], "A1020", 800, "m3", 200, "NGN"),
        "B2010-M3": _configure_task(client, admin, pid, wp_c["id"], "B2010-M3", 2000, "m3", 50, "USD"),
        "B2010-T": _configure_task(client, admin, pid, wp_c["id"], "B2010-T", 1000, "t", 30, "NGN"),
        "C3010": _configure_task(client, admin, pid, wp_d["id"], "C3010", 300, "m3"),
    }
    me = client.get(f"{BASE}/auth/me", headers=auth_header(admin)).json()["data"]
    tech = login(client, "technician", "tech123")
    author = client.get(f"{BASE}/auth/me", headers=auth_header(tech)).json()["data"]
    assert author["id"] != me["id"]
    log_ids, entry_ids, legacy_log_id = _synthetic_ledger(
        pid, task_by_code, wp_by_code, author["id"], me["id"],
    )

    # 即使存在同工点已发布账本，未明确任务映射前也不能猜配。
    unmapped = client.get(f"{BASE}/p6/variance", headers=auth_header(admin),
        params={"project_id": pid, "as_of": AS_OF}).json()["data"]
    assert unmapped["summary"]["aligned_total"] == 0
    assert unmapped["summary"]["no_data_count"] == 5
    assert all(i["actual_quantity"] is None and i["actual_percent"] is None
               and i["mappings"] == [] for i in unmapped["items"])
    missing = {r["id"]: r for r in unmapped["approved_logs_without_ledger"]}
    assert legacy_log_id in missing
    assert missing[legacy_log_id]["source_kind"] == "synthetic"
    assert missing[legacy_log_id]["reason"] == "not_published"

    mapping_ids = {}
    for stable_code, p6_code in [("A1010", "A1010"), ("A1020", "A1020"),
                               ("B2010-M3", "B2010"), ("B2010-T", "B2010"),
                               ("C3010", "C3010")]:
        mapping_ids[stable_code] = _map_task(client, admin, task_by_code[stable_code]["id"],
            by_code[p6_code]["id"])["id"]

    # 4) 偏差只采用账本。日报中的 99%/999999 故意污染旧字段，必须被忽略。
    var = client.get(
        f"{BASE}/p6/variance",
        headers=auth_header(admin),
        params={"project_id": pid, "as_of": AS_OF},
    ).json()["data"]
    s = var["summary"]
    assert s["task_total"] == 5
    assert s["aligned_total"] == 4
    assert s["lagging_count"] == 1, var  # A1010 已逾期且确认量仍未完成。
    assert s["no_data_count"] == 4  # 日期线性曲线不能判定其余作业的过程进度。

    items = {i["task_code"]: i for i in var["items"]}
    a = items["A1010"]
    assert (a["planned_quantity"], a["actual_quantity"], a["quantity_gap"]) == (600, 300, -300)
    assert a["planned_quantity_reference"] == 500
    assert a["actual_percent"] == 50
    assert a["status"] == "lagging"
    assert (a["planned_value"], a["actual_value"], a["value_gap"], a["currency"]) == (60000, 30000, -30000, "NGN")
    assert a["entry_ids"] == [entry_ids["A1010"]]
    assert a["daily_log_ids"] == [log_ids["A1010"]]
    b = items["A1020"]
    assert (b["planned_quantity"], b["actual_quantity"], b["actual_percent"]) == (800, 200, 25)
    assert b["planned_percent"] == 61.8
    assert b["p6_reported_actual_percent"] == 30, "P6 实物完成度必须单独返回"
    assert b["percent_gap_reference"] == -36.8
    assert b["status"] == "no_data", "参考日期位置不能判为正式计划曲线落后"
    c = items["B2010"]
    assert c["planned_quantity"] is None and c["actual_quantity"] is None and c["actual_percent"] is None
    assert {(g["unit"], g["source_kind"], g["net_quantity"]) for g in c["actual_groups"]} == {
        ("m³", "synthetic", 500), ("t", "synthetic", 50),
    }
    assert {(g["currency"], g["source_kind"], g["amount"]) for g in c["amounts"]} == {
        ("USD", "synthetic", 25000), ("NGN", "synthetic", 1500),
    }
    assert c["actual_value"] is None and c["currency"] is None
    assert "不可合计" in c["note"] and "不同单位" in c["note"]
    assert c["planned_percent"] != c["p6_reported_actual_percent"]
    # 映射但无账本：旧已批准日报的 999/100% 不能伪装已发布实绩。
    assert items["C3010"]["status"] == "no_data"
    assert items["C3010"]["actual_quantity"] is None and items["C3010"]["actual_percent"] is None
    assert items["C3010"]["entry_ids"] == []
    assert items["D4010"]["status"] == "no_data"
    assert items["D4010"]["mappings"] == [] and items["D4010"]["actual_quantity"] is None
    assert s["actual_quantity_total"] is None and s["planned_quantity_total"] is None
    assert s["actual_value_total"] is None and s["currency"] is None
    assert {(g["currency"], g["source_kind"], g["amount"]) for g in s["amounts"]} == {
        ("NGN", "synthetic", 71500), ("USD", "synthetic", 25000),
    }
    for item in var["items"]:
        assert item["actual_basis"] == "actual_entries"
        assert item["quantity_basis"] == "confirmed_work_tasks"
        assert item["planned_percent_basis"] == "date_linear_reference"
        assert item["percent_gap"] is None and item["forecast_finish"] is None and item["schedule_gap_days"] is None
        assert item["p6_task_id"] == by_code[item["task_code"]]["id"]
        assert item["import_id"] == imp["id"] and item["source_sha256"] == imp["sha256"]
    assert s["source_kinds"] == ["synthetic"]
    assert a["source_kinds"] == ["synthetic"]

    before_occurrence = client.get(f"{BASE}/p6/variance", headers=auth_header(admin),
        params={"project_id": pid, "as_of": "2026-04-19"}).json()["data"]
    assert all(i["entry_ids"] == [] and i["actual_quantity"] is None for i in before_occurrence["items"])

    async def check_published_snapshot():
        async with async_session_factory() as db:
            rows = (await db.execute(select(ActualEntry).where(ActualEntry.project_id == pid))).scalars().all()
            assert {str(row.id) for row in rows} == set(entry_ids.values())
            assert all(row.occurrence_date == date(2026, 4, 20) and row.released_at == datetime(2026, 4, 21, 12)
                       and row.source_kind == SourceKind.synthetic and str(row.released_by) == me["id"]
                       and row.source_revision == 1 for row in rows)
    asyncio.run(check_published_snapshot())

    # 5) 手工排除 D4010，验证 excluded_total 与 items 缩减。
    did = by_code["D4010"]["id"]
    al = client.post(
        f"{BASE}/p6/alignments",
        headers=auth_header(admin),
        json={"items": [{"task_id": did, "workpoint_id": None, "excluded": True}]},
    ).json()["data"]
    assert al["updated"] == 1

    var2 = client.get(
        f"{BASE}/p6/variance",
        headers=auth_header(admin),
        params={"project_id": pid, "as_of": AS_OF},
    ).json()["data"]
    assert var2["summary"]["task_total"] == 4
    assert var2["summary"]["excluded_total"] == 1
    assert all(i["task_code"] != "D4010" for i in var2["items"])

    # 6) 同 hash 重导保持快照、作业 ID、映射和人工排除，不破坏已有事实引用。
    repeated = _import_xer(client, admin, pid)
    assert repeated["id"] == imp["id"] and repeated["replaced_import_id"] is None
    retained = client.get(f"{BASE}/p6/tasks", headers=auth_header(admin),
        params={"project_id": pid}).json()["data"]
    assert {t["task_code"]: t["id"] for t in retained} == {code: t["id"] for code, t in by_code.items()}
    assert next(t for t in retained if t["task_code"] == "D4010")["excluded"] is True
    var3 = client.get(f"{BASE}/p6/variance", headers=auth_header(admin),
        params={"project_id": pid, "as_of": AS_OF}).json()["data"]
    assert {m["id"] for i in var3["items"] for m in i["mappings"]} == set(mapping_ids.values())
    assert var3["summary"]["task_total"] == 4 and var3["summary"]["excluded_total"] == 1


def test_variance_without_import_explains(client, admin):
    pid = create_project(client, admin, f"P6EMPTY-{uuid.uuid4().hex[:8].upper()}")
    var = client.get(
        f"{BASE}/p6/variance",
        headers=auth_header(admin),
        params={"project_id": pid, "as_of": AS_OF},
    ).json()["data"]
    assert var["import"] is None
    assert any("尚未导入" in n for n in var["notes"])
    assert var["items"] == []
    assert var["summary"]["task_total"] == 0


def test_permissions_enforced(client, admin):
    pid = create_project(client, admin, f"P6PERM-{uuid.uuid4().hex[:8].upper()}")
    # 技术员（无 p6:manage）不能导入
    tech = login(client, "technician", "tech123")
    with open(XER_PATH, "rb") as f:
        content = f.read()
    r = client.post(
        f"{BASE}/p6/imports",
        headers=auth_header(tech),
        files={"file": ("x.xer", content, "application/octet-stream")},
        data={"project_id": pid},
    )
    assert r.status_code in (403,), r.status_code
