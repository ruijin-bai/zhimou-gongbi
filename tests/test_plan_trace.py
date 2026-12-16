"""节点倒查与计划体检。均使用独立测试库和合成计划。"""
import io
from datetime import date, timedelta

import pytest
from openpyxl import Workbook

from app import db
from app.services import gate, p6, plan_health_agent, plan_insight, plan_trace
from conftest import login, sample_xer


@pytest.fixture()
def plan(env):
    c = db.connect()
    try:
        pid = env["project_id"]
        uid = env["users"]["admin"]
        p6.import_schedule(c, pid, uid, "bridge.xer", sample_xer())
        yield c, {"id": uid, "project_id": pid, "role": "manager"}, p6.current_import(c, pid)["id"]
    finally:
        c.close()


def by_code(t):
    return {a["code"]: a for a in t["rows"]}


def test_network_paths_are_read_only_and_unique(plan):
    c, user, imp = plan
    writes = c.total_changes
    r = plan_trace.trace(c, user, imp)
    rows = by_code(r)
    assert c.total_changes == writes
    assert r["target"]["code"] == "M9000" and not r["cycle"]
    assert len(r["rows"]) == len(rows) == 9
    assert "A3010" not in rows and "A3020" not in rows
    assert {k for k, a in rows.items() if a["edge"]["succ_code"] == "M9000"} == {"A4020", "A2020"}
    assert rows["M0000"]["done"] and not rows["M0000"]["follow"]
    assert rows["A1010"]["follow"] and not rows["A4020"]["follow"]
    assert rows["A1010"]["edge"] == {"succ_code": "A1020", "kind": "FS", "lag_d": 0}
    assert sum(a["critical"] and not a["done"] for a in rows.values()) == 6
    assert not r["show_gate"] and not any(a["gate"] for a in r["rows"])
    assert plan_trace.trace(c, user, imp, "M0000")["reason"]
    with pytest.raises(LookupError):
        plan_trace.trace(c, user, imp, "A1010")
    with pytest.raises(ValueError):
        plan_trace.trace(c, user, imp, days=16)


def test_parallel_branches_cycles_and_one_hop(plan):
    c, user, imp = plan
    c.executemany("INSERT INTO relations(import_id,pred_code,succ_code,kind,lag_d) VALUES(?,?,?,?,?)",
                  [(imp, "A1010", "M9000", "FF", 2), (imp, "A1030", "A1010", "SS", -1)])
    t = plan_trace.trace(c, user, imp)
    assert len(by_code(t)) == len(t["rows"]) == 9
    assert by_code(t)["A1010"]["edge"] == {"succ_code": "M9000", "kind": "FF", "lag_d": 2}
    assert {a["code"] for a in t["cycle"]} == {"A1010", "A1020", "A1030"}
    assert {x["key"] for x in t["target"]["checks"]} >= {"lags", "non_fs"}
    c.execute("DELETE FROM relations WHERE import_id=?", (imp,))
    r = plan_trace.trace(c, user, imp, "M9000")
    assert r["reason"] and not r["rows"] and not r["cycle"]
    checks = {a["key"]: a for a in plan_insight.health(c, user["project_id"])["checks"]}
    assert all(checks[k]["level"] == "na" for k in ("open_start", "open_finish", "lags", "leads", "non_fs", "out_of_seq"))


def test_long_chain_is_iterative_and_not_limited_to_health_tree(plan):
    c, user, imp = plan
    n = 1100
    c.executemany("INSERT INTO activities(import_id,task_id,code,name,total_float_d) VALUES(?,?,?,?,-1)",
                  [(imp, str(9000+i), f"T{i}", f"分项{i}") for i in range(n)])
    c.executemany("INSERT INTO relations(import_id,pred_code,succ_code,kind,lag_d) VALUES(?,?,?,'FS',0)",
                  [(imp, f"T{i}", f"T{i+1}" if i < n-1 else "M9000") for i in range(n)])
    t = plan_trace.trace(c, user, imp)
    assert not t["cycle"] and sum(any(x["key"] == "neg_float" for x in a["checks"]) for a in t["rows"]) == n


def test_notes_separate_missing_float_and_fs_lead(plan):
    c, user, imp = plan
    c.execute("UPDATE activities SET orig_dur_d=50,total_float_d=-7 WHERE code='A1020' AND import_id=?", (imp,))
    c.execute("UPDATE relations SET lag_d=-1 WHERE pred_code='A1010' AND import_id=?", (imp,))
    c.execute("UPDATE activities SET act_start=? WHERE code='A1020' AND import_id=?", (date.today().isoformat(), imp))
    c.execute("UPDATE activities SET total_float_d=NULL WHERE code='A2010' AND import_id=?", (imp,))
    rows = by_code(plan_trace.trace(c, user, imp))
    notes = {x["key"]: x["note"] for x in rows["A1020"]["checks"]}
    assert "50" in notes["long_dur"] and "-7" in notes["neg_float"]
    assert "leads" in notes and "out_of_seq" not in notes
    assert rows["A2010"]["total_float_d"] is None
    c.execute("UPDATE p6_act_ext SET cstr_type='CS_MSO', cstr_type2='CS_MEO' WHERE code='A1020' AND import_id=?", (imp,))
    by = {a["key"]: a for a in plan_insight.health(c, user["project_id"])["checks"]}
    assert by["hard_cstr"]["count"] == 1 and "完成于" in by["hard_cstr"]["sample"][0]["note"]


def test_excel_unknown_results_not_green(plan):
    c, user, _ = plan
    book = Workbook()
    book.active.append(["作业代码", "作业名称", "紧前作业"])
    book.active.append(["A", "路基"])
    book.active.append(["B", "路面", "A"])
    data = io.BytesIO()
    book.save(data)
    imp = p6.import_schedule(c, user["project_id"], user["id"], "simple.xlsx", data.getvalue(), date.today().isoformat())["import_id"]
    h = plan_insight.health(c, user["project_id"])
    checks = {a["key"]: a for a in h["checks"]}
    for k in ["non_fs", "leads", "lags", "hard_cstr", "neg_float", "high_float", "long_dur", "udf_unit", "udf_dur", "bad_actual", "out_of_seq"]:
        assert checks[k]["level"] == "na" and checks[k]["unavailable"]
    assert sum(h["summary"].values()) == len(checks) and h["summary"]["ok"] == 0
    assert "未判定" in plan_health_agent._prompt(h)
    assert "未判定" in plan_health_agent.template(h)["diagnosis"]
    assert all(checks[a["key"]]["level"] in {"bad", "warn"} for a in plan_health_agent.template(h)["advice"])
    assert plan_trace.trace(c, user, imp)["none"]


def test_current_window_and_live_gate_scope(plan, monkeypatch):
    c, user, imp = plan
    user["role"] = "eng_sup"
    today = date.today()
    c.execute("UPDATE activities SET early_start=? WHERE import_id=? AND code='A1020'", ((today+timedelta(days=14)).isoformat(), imp))
    def no_model(*args, **kwargs):
        raise AssertionError("倒查不可触发模型")
    monkeypatch.setattr(gate, "ai_classify", no_model)
    writes = c.total_changes
    t = plan_trace.trace(c, user, imp, days=14)
    row = by_code(t)["A1020"]
    assert t["show_gate"] and row["follow"] and row["gate"]["unknown"] > 0
    assert row["gate"]["blocked"] == 0 and c.total_changes == writes
    assert not by_code(plan_trace.trace(c, user, imp, days=7))["A1020"]["follow"]
    c.execute("UPDATE projects SET config_json=? WHERE id=?", ('{"features":{"gate":false}}', user["project_id"]))
    disabled = plan_trace.trace(c, user, imp)
    assert not disabled["show_gate"] and not any(a["gate"] for a in disabled["rows"])


def test_api_permissions_version_and_same_code_reimport(plan):
    c, user, imp = plan
    pm = login("pm")
    url = f"/api/plan/trace?import_id={imp}&code=M9000"
    res = pm.get(url)
    assert res.status_code == 200 and res.json()["target"]["code"] == "M9000"
    assert all(term not in res.text for term in ("日志", "产值", "催办"))
    assert login("tech1").get(url).status_code == 403
    assert pm.get(url.replace("M9000", "A1010")).status_code == 404
    assert pm.get("/api/plan/trace?import_id=999999").status_code == 409
    pid = user["project_id"]
    c.execute("INSERT INTO knowledge(project_id,kind,key,value_json,updated_at) VALUES(?, 'plan_health','latest',?,?)",
              (pid, db.dumps({"import_id": imp, "diagnosis": "旧口径"}), db.now_iso()))
    assert pm.get("/api/plan/health").json()["agent"] is None
    p6.import_schedule(c, pid, user["id"], "again.xer", sample_xer())
    assert pm.get(url).status_code == 409
    assert pm.get("/api/gate").json()["import_id"] != imp


def test_old_baseline_past_dates_are_separate_from_current_work(plan):
    c, user, imp = plan
    old = (date.today()-timedelta(days=80)).isoformat()
    c.execute("UPDATE p6_imports SET data_date=? WHERE id=?", (old, imp))
    c.execute("UPDATE activities SET act_start=NULL,act_finish=NULL,early_start=?,phys_pct=0 WHERE import_id=?", (old, imp))
    c.execute("UPDATE activities SET task_type='TT_FinMile' WHERE import_id=? AND code='M9000'", (imp,))
    c.execute("UPDATE activities SET early_start=? WHERE import_id=? AND code='A4020'", (date.today().isoformat(), imp))
    t = plan_trace.trace(c, user, imp)
    assert t["target"]["code"] == "M9000" and len(t["warnings"]) == 2
    assert {x["code"] for x in t["rows"] if x["follow"]} == {"A4020"}
    assert sum(x["past"] for x in t["rows"]) == 7
    assert not any(x["follow"] and x["past"] for x in t["rows"])
    assert not by_code(t)["M0000"]["past"]


def test_separate_project_and_batch_changed_during_read(plan, monkeypatch):
    c, user, imp = plan
    pid = db.insert(c, "projects", dict(name="其他项目", code="OTHER", config_json="{}", created_at=db.now_iso()))
    iid = p6.import_schedule(c, pid, user["id"], "other.xer", sample_xer())["import_id"]
    with pytest.raises(ValueError):
        plan_trace.trace(c, user, iid, "M9000")
    previous = gate.build_list
    def replace_after_lookup(*args, **kwargs):
        res = previous(*args, **kwargs)
        p6.import_schedule(c, user["project_id"], user["id"], "new.xer", sample_xer())
        return res
    monkeypatch.setattr(gate, "build_list", replace_after_lookup)
    with pytest.raises(ValueError, match="批次已变化"):
        plan_trace.trace(c, {**user, "role": "eng_sup"}, imp)
