"""产值页“周报口径”指标（2026-10-09）：基准/更新产值计划、完成、差值、开累与完成百分比、本年度；缺数据为 None，不补零。"""
import io
from datetime import date, timedelta

from openpyxl import Workbook

from app import db as dbmod
from app.security import hash_password
from app.services import output
from conftest import PW, login


def _xlsx(rows):
    wb = Workbook()
    ws = wb.active
    for r in rows:
        ws.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _eng(env):
    conn = dbmod.connect()
    uid = dbmod.insert(conn, "users", {"username": "eng", "name": "主管", "role": "eng_sup", "password_hash": hash_password(PW),
                                       "project_id": env["project_id"], "wbs_scope": "", "email": "", "active": 1, "created_at": dbmod.now_iso()})
    conn.close()
    return uid


def _weeks():
    mon = date.today() - timedelta(days=date.today().weekday())
    return [(mon - timedelta(days=7 * i)).isoformat() for i in (3, 2, 1, 0)]   # 前三周 + 本周


def test_import_two_plan_columns_and_kpis(env):
    _eng(env)
    w = _weeks()
    c = login("eng")
    head = ["开始日期", "结束日期", "实际产值", "基准产值计划", "更新产值计划", "币种"]
    rows = [head] + [[w[i], None, a, b, p, "USD"] for i, (a, b, p) in enumerate([(100, 120, 110), (200, 220, 210), (300, 330, 320)])]
    rows.append([w[3], None, None, 400, 350, "USD"])
    r = c.post("/api/output/records", files={"file": ("r.xlsx", _xlsx(rows))})
    assert r.status_code == 200, r.text
    rep = c.get("/api/output/overview").json()["report"]
    lw = rep["last_week"]
    assert (lw["week"], lw["baseline"], lw["planned"], lw["actual"], lw["diff"]) == (w[2], 330, 320, 300, -20)
    assert rep["this_week"] == {"week": w[3], "baseline": 400, "planned": 350}
    cum = rep["cumulative"]
    assert cum["actual"] == 600 and cum["baseline_cum"] == 670
    assert cum["contract"] is None and cum["pct"] is None and cum["gap"] is None   # 没有合同额：不算百分比
    assert "合同额" in rep["missing"]
    # 录入合同额后：整体完成 = 600/10000，计划完成 = 670/10000，进度差 = 两者之差
    yr = rep["year"]["year"]
    assert c.put("/api/output/plan", json={"contract_amount": 10000, "year": yr, "year_plan": 2000}).status_code == 200
    rep = c.get("/api/output/overview").json()["report"]
    assert rep["cumulative"]["pct"] == 6.0 and rep["cumulative"]["plan_pct"] == 6.7 and rep["cumulative"]["gap"] == -0.7
    assert rep["year"]["plan"] == 2000 and rep["missing"] == []


def test_plan_only_file_keeps_actual_and_missing_baseline_not_zero(env):
    _eng(env)
    w = _weeks()
    c = login("eng")
    c.post("/api/output/records", files={"file": ("a.xlsx", _xlsx([["开始日期", "实际产值"], [w[1], 50], [w[2], 70]]))})
    c.post("/api/output/records", files={"file": ("p.xlsx", _xlsx([["开始日期", "更新产值计划"], [w[2], 90]]))})   # 只补计划，不清空实际
    rep = c.get("/api/output/overview").json()["report"]
    assert rep["last_week"]["actual"] == 70 and rep["last_week"]["planned"] == 90 and rep["last_week"]["baseline"] is None
    assert rep["cumulative"]["actual"] == 120 and rep["cumulative"]["baseline_cum"] is None   # 基准计划不全：不算计划完成百分比
    assert any(m.startswith("基准产值计划（2 周未录入）") for m in rep["missing"])


def test_plan_api_validation_and_roles(env):
    _eng(env)
    c = login("eng")
    assert c.put("/api/output/plan", json={"contract_amount": -1}).status_code == 400
    assert c.put("/api/output/plan", json={"year": "26", "year_plan": 1}).status_code == 400
    assert login("tech1").put("/api/output/plan", json={"contract_amount": 1}).status_code == 403
    assert login("pm").get("/api/output/overview").status_code == 403   # 产值不给项目经理


def test_report_kpis_no_data(env):
    conn = dbmod.connect()
    rep = output.report_kpis(conn, env["project_id"])
    conn.close()
    assert rep["last_week"]["actual"] is None and rep["cumulative"]["actual"] is None and rep["year"]["actual"] is None
