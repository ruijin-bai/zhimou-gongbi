"""产值页“周报口径”指标（2026-10-09）：基准/更新产值计划、完成、差值、开累与完成百分比、本年度；缺数据为 None，不补零。
RJ 10-10 决定 2：项目整体完成百分比 = 开累产值 ÷ 清单总产值（按产值口径），分母缺失或为零为 None；
总体计划完成百分比来源未核实，不套用、恒为 None。周报发布时冻结十项指标快照，历史不回填。"""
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
    assert cum["boq_total"] is None and cum["pct"] is None and cum["gap"] is None   # 没有清单总产值：不算百分比
    assert "清单总产值" in rep["missing"] and cum["pct_why"] == "清单总产值未录入"
    # 只录合同额：不拿合同额顶替分母
    yr = rep["year"]["year"]
    assert c.put("/api/output/plan", json={"contract_amount": 10000, "year": yr, "year_plan": 2000}).status_code == 200
    cum = c.get("/api/output/overview").json()["report"]["cumulative"]
    assert cum["contract"] == 10000 and cum["pct"] is None
    # 录入清单总产值后：整体完成 = 600/10000；总体计划完成百分比来源未核实，不算，进度差随之为空
    assert c.put("/api/output/plan", json={"contract_amount": 10000, "boq_total": 10000, "year": yr, "year_plan": 2000}).status_code == 200
    rep = c.get("/api/output/overview").json()["report"]
    assert rep["cumulative"]["pct"] == 6.0 and rep["cumulative"]["plan_pct"] is None and rep["cumulative"]["gap"] is None
    assert rep["year"]["plan"] == 2000 and rep["missing"] == []


def test_plan_only_file_keeps_actual_and_missing_baseline_not_zero(env):
    _eng(env)
    w = _weeks()
    c = login("eng")
    c.post("/api/output/records", files={"file": ("a.xlsx", _xlsx([["开始日期", "实际产值"], [w[1], 50], [w[2], 70]]))})
    c.post("/api/output/records", files={"file": ("p.xlsx", _xlsx([["开始日期", "更新产值计划"], [w[2], 90]]))})   # 只补计划，不清空实际
    rep = c.get("/api/output/overview").json()["report"]
    assert rep["last_week"]["actual"] == 70 and rep["last_week"]["planned"] == 90 and rep["last_week"]["baseline"] is None
    assert rep["cumulative"]["actual"] == 120 and rep["cumulative"]["baseline_cum"] is None and rep["cumulative"]["plan_pct"] is None


def test_weekly_import_conflicts_rollback_without_clearing_actuals(env):
    _eng(env)
    eng, pm = login("eng"), login("pm")
    start = _weeks()[2]
    row = [start, 150000, 120000, "usd"]

    def upload(*rows):
        data = [["Week Start", "Actual", "Plan", "Currency"], *rows]
        return eng.post("/api/output/records", files={"file": ("ledger.xlsx", _xlsx(data))})

    def check():
        return pm.get("/api/output/overview").json()["kpi10"]

    assert upload(row, row).json()["rows"] == 1
    before = check()
    assert before["calculation"]["actual"] == 150000
    assert upload(row).json()["rows"] == 1
    for bad in ([start, "待复核", 100, "USD"], [start, 90, 100, "NGN"], ["2026-02-30", 150000, 1, "USD"]):
        assert upload([_weeks()[1], 10, 12, "USD"], bad).status_code == 400
        assert check()["source"] == before["source"]
    assert upload([start, 90, 100, "USD"], [start, 95, 100, "USD"]).status_code == 400
    assert check()["source"] == before["source"]
    assert upload([start, None, 0, "USD"]).status_code == 200
    assert check()["calculation"]["actual"] == 150000
    assert check()["items"][1]["value"] == 0
    assert upload([_weeks()[1], 600000, 700000, "NGN"]).status_code == 200
    mixed = check()["calculation"]
    assert mixed["actual"] is None and mixed["pct"] is None and "不跨币种" in mixed["why"]


def test_boq_update_requires_new_review_and_stale_batch_is_atomic(env):
    from conftest import sample_xer
    _eng(env)
    eng = login("eng")
    adm = login("admin")
    assert adm.post("/api/p6/import", files={"file": ("plan.xer", sample_xer())}).status_code == 200
    header = ["Item No.", "Description", "Unit Price", "Unit", "Currency"]
    row = ["B1", "3#墩桩基施工", 10000, "根", "USD"]
    revised = [*row[:2], 15000, "根", "USD"]

    def upload(*rows):
        return eng.post("/api/output/boq", files={"file": ("boq.xlsx", _xlsx([header, *rows]))})

    def maps():
        return eng.get("/api/output/maps").json()

    def current():
        return next(m for m in maps() if m["activity_code"] == "A1010")

    def decide(m, status="confirmed", legacy=False):
        data = {"ids": [m["id"]], "status": status}
        if not legacy:
            data["versions"] = {m["id"]: m["version"]}
        return eng.post("/api/output/maps", json=data)

    assert upload(row, row).json()["items"] == 1
    assert eng.post("/api/output/map/suggest").json()["suggested"] > 0
    suggested = current()
    assert not any(m["activity_code"] == "A2010" for m in maps())  # 4#墩不能按 3#墩专属单价计
    assert not output._mapping_conflict("4#墩桩基施工", "桩基施工")
    assert not output._mapping_conflict("4#墩桩基施工", "3#墩、4#墩桩基施工")
    assert output._mapping_conflict("Pier 4", "3#墩桩基施工")
    assert suggested["unit"] == "根" and suggested["unit_price"] == 10000
    assert decide(suggested).json()["updated"] == 1
    confirmed = current()
    assert upload(row).json()["review"] == 0
    assert upload(revised, row).status_code == 400
    assert current() == confirmed
    assert upload(revised).json()["review"] == 1
    new = current()
    assert new["status"] == "suggested" and new["confirmed_by"] is None and new["unit_price"] == 15000
    assert decide(suggested).status_code == decide(confirmed).status_code == 409
    assert decide(confirmed, legacy=True).status_code == 409
    batch = {"ids": [new["id"], 99999999], "status": "confirmed", "versions": {new["id"]: new["version"]}}
    assert eng.post("/api/output/maps", json=batch).status_code == 409
    assert current() == new
    assert decide(new, "rejected").status_code == 200
    assert decide(new).status_code == 409
    assert decide(current()).status_code == 200
    assert current()["status"] == "confirmed"
    assert upload(revised[:-1] + ["NGN"]).json()["review"] == 1
    assert current()["status"] == "suggested"


def test_plan_api_validation_and_roles(env):
    _eng(env)
    c = login("eng")
    assert c.put("/api/output/plan", json={"contract_amount": -1}).status_code == 400
    assert c.put("/api/output/plan", json={"year": "26", "year_plan": 1}).status_code == 400
    assert login("tech1").put("/api/output/plan", json={"contract_amount": 1}).status_code == 403
    assert login("pm").put("/api/output/plan", json={"contract_amount": 1}).status_code == 403   # 项目经理只读产值，不维护计划
    assert c.put("/api/output/plan", json={"boq_total": 0}).status_code == 400


def test_report_kpis_no_data(env):
    conn = dbmod.connect()
    rep = output.report_kpis(conn, env["project_id"])
    conn.close()
    assert rep["last_week"]["actual"] is None and rep["cumulative"]["actual"] is None and rep["year"]["actual"] is None


def test_boq_total_denominator_and_report_lag_year(env):
    """与产值台账一致：百分比分母用清单总产值；周产值按“上报日 = 周末 + N 天”归年度（跨年那一周算新年）。"""
    uid = _eng(env)
    conn = dbmod.connect()
    pid = env["project_id"]
    for s, e, a, b in (("2025-12-15", "2025-12-21", 100, 100), ("2025-12-22", "2025-12-28", 50, 60), ("2025-12-29", "2026-01-04", 30, 40)):
        dbmod.insert(conn, "output_records", {"project_id": pid, "period_start": s, "period_end": e, "actual": a, "baseline": b, "planned": b,
                                              "currency": "USD", "source": "record"})
    output.save_plan_config(conn, pid, uid, 5000, "2026", 1000, boq_total=1000, report_lag_days=4)
    series = output.weekly_series(conn, pid, 4, date(2026, 1, 7))
    rep = output.report_kpis(conn, pid, series, date(2026, 1, 7))
    conn.close()
    cum = rep["cumulative"]
    assert cum["denom_name"] == "清单总产值" and cum["pct"] == 18.0 and cum["plan_pct"] is None and cum["gap"] is None
    assert rep["year"]["year"] == "2026" and rep["year"]["actual"] == 80   # 12-22 那周上报日 12-28+4=01-01，算 2026


def test_pct_none_when_currencies_differ(env):
    """开累产值与清单总产值币种不一致：不换算，整体完成百分比为空并说明原因。"""
    uid = _eng(env)
    conn = dbmod.connect()
    pid = env["project_id"]
    dbmod.insert(conn, "output_records", {"project_id": pid, "period_start": "2026-01-05", "period_end": "2026-01-11", "actual": 100,
                                          "currency": "USD", "source": "record"})
    dbmod.insert(conn, "boq_items", {"project_id": pid, "code": "1-1", "name": "土方", "unit": "m3", "unit_price": 1, "currency": "CNY", "contract_qty": 1})
    output.save_plan_config(conn, pid, uid, None, boq_total=1000)
    cum = output.report_kpis(conn, pid, today=date(2026, 1, 14))["cumulative"]
    conn.close()
    assert cum["actual"] == 100 and cum["pct"] is None and "币种不一致" in cum["pct_why"]


def test_kpi10_items_units_and_diff(env):
    """十项指标：名称照用户原名，金额按万美元，差值 = 完成产值 − 更新计划；未报送为空不补零。"""
    uid = _eng(env)
    conn = dbmod.connect()
    pid = env["project_id"]
    dbmod.insert(conn, "output_records", {"project_id": pid, "period_start": "2026-01-05", "period_end": "2026-01-11", "actual": 30000,
                                          "planned": 50000, "baseline": 60000, "currency": "USD", "source": "record"})
    output.save_plan_config(conn, pid, uid, None, "2026", 1000000, boq_total=200000)
    k = output.kpi10(conn, pid, week="2026-01-05")
    conn.close()
    items = {x["key"]: x for x in k["items"]}
    assert [x["label"] for x in k["items"]] == [x[1] for x in output.KPI10] and len(items) == 10
    assert k["period"] == {"week": "2026-01-05", "start": "2026-01-05", "end": "2026-01-11"} and k["unit"] == "万美元"
    assert (items["last_baseline"]["value"], items["last_planned"]["value"], items["last_actual"]["value"]) == (6.0, 5.0, 3.0)
    assert items["last_diff"]["value"] == -2.0 and items["last_diff"]["unit"] == "万美元"
    assert items["pct"]["value"] == 15.0 and items["plan_pct"]["value"] is None and items["plan_pct"]["why"] == "来源未核实，暂不计算"
    assert items["gap"]["value"] is None and items["gap"]["unit"] == "个百分点"
    assert items["year_plan"]["value"] == 100.0 and items["year_actual"]["value"] == 3.0 and items["cum"]["value"] == 3.0
    assert k["source"]["version"] and k["source"]["data_date"] == "2026-01-11"


def test_report_publish_freezes_kpi10_snapshot(env):
    """周报发布时冻结十项指标；之后数据再变，已发布周报仍读快照；快照上线前已发布的周报不回填。"""
    from test_pm_scope import _eng_sup, _submitted_report
    _eng_sup(env)
    pm, rep = _submitted_report(env)
    assert rep["kpi10"]["kind"] == "live" and len(rep["kpi10"]["items"]) == 10
    verified = [{"field": x["field"], "number": x["number"]} for x in rep["number_check"]]
    pub = pm.put(f"/api/reports/{rep['id']}", json={"narrative": rep["narrative"], "status": "published", "verified": verified}).json()
    snap = pub["kpi10"]
    assert snap["kind"] == "snapshot" and snap["period"]["start"] == rep["period_start"]
    conn = dbmod.connect()
    dbmod.insert(conn, "output_records", {"project_id": env["project_id"], "period_start": rep["period_start"], "period_end": rep["period_end"],
                                          "actual": 99999, "currency": "USD", "source": "record"})
    conn.close()
    again = pm.get(f"/api/reports/{rep['id']}").json()["kpi10"]
    assert again == snap   # 已发布读快照，不随后来的数据变化
    # 快照上线前已发布的周报：没有快照，如实说明，不回填
    conn = dbmod.connect()
    conn.execute("DELETE FROM knowledge WHERE kind='report_kpi10'")
    conn.close()
    old = pm.get(f"/api/reports/{rep['id']}").json()["kpi10"]
    assert old["kind"] == "none" and "不回填" in old["note"]
    conn = dbmod.connect()
    assert conn.execute("SELECT COUNT(*) n FROM knowledge WHERE kind='report_kpi10'").fetchone()["n"] == 0
    conn.close()


def test_output_questions_respect_week_and_currency(env):
    pm = login("pm")
    monday = date.today() - timedelta(days=date.today().weekday())

    def ask(week):
        response = pm.post("/api/ask", json={"question": week + "产值计划和实际分别是多少？", "agent": "output"})
        assert response.status_code == 200
        return response.json()

    def record(start, actual, planned, cur):
        conn = dbmod.connect()
        dbmod.insert(conn, "output_records", {"project_id": env["project_id"], "period_start": start.isoformat(),
                                              "period_end": (start + timedelta(days=6)).isoformat(), "actual": actual,
                                              "planned": planned, "currency": cur, "source": "record"})
        conn.close()

    record(monday - timedelta(days=7), 15700, None, "NGN")
    empty = ask("本周")
    assert not empty["refs"] and empty["facts_count"] == 0
    assert not any(word in empty["answer"] for word in ("15700", "NGN", "None"))
    record(monday, 0, 350, "USD")
    current = ask("本周")
    assert current["facts_count"] == 1 and current["refs"] == ["产值"]
    assert all(word in current["answer"] for word in (monday.isoformat(), "USD", "台账实际 0", "计划 350"))
    assert "15700" not in current["answer"] and "NGN" not in current["answer"]
    last = ask("上周")["answer"]
    assert all(word in last for word in ("15700", "NGN", "计划未登记"))
    assert not any(word in last for word in ("USD", "None", "350.0"))


def test_output_question_keeps_internal_estimate_separate(monkeypatch):
    from app.services import qa

    row = dict(week="2026-01-05", record_actual=None, system=24, planned=0, currency="")
    monkeypatch.setattr(output, "overview", lambda *_: {"series": [row]})
    line, = qa._output_facts(None, 1, ("2026-01-05", "2026-01-06"))
    assert "台账实际未登记" in line and "内部测算 24" in line and "非业主认证" in line
    assert "币种未注明" in line and "计划 0" in line and "None" not in line
