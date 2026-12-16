"""使用独立合成项目覆盖现场量率、人机比较、资源约束和统一问答。"""
from datetime import date, timedelta
from decimal import Decimal
from itertools import product
from random import Random

import pytest

from app import db
from app.services import crew_options, field_efficiency, resource_agent
from conftest import login

COMPARE = "上周哪个分包人日投入最多、工效最低？"
QUOTE = "资源比选 A1010，目标50米，限4天，每天最多8人2台，人工100元/人天，机械500元/台天"


def entry(c, pid, uid, day, people, machines, qty, pct, unit="米", code="A1010", status="approved",
          period="day", end=None, extra=None):
    data = dict(works=[{"activity_code": code, "part": "3#墩", "process": "桩基"}],
                progress=[dict(activity_code=code, qty=qty, unit=unit, pct=pct)],
                labor=[dict(trade="工人", count=people)], machinery=[dict(name="钻机", count=machines)])
    data.update(extra or {})
    now = db.now_iso()
    lid = db.insert(c, "logs", dict(project_id=pid, author_id=uid, log_date=str(day), started_at=now,
                    submitted_at=now, status=status, period=period, period_end=str(end) if end else None,
                    content_json=db.dumps(data)))
    db.insert(c, "log_progress", dict(log_id=lid, project_id=pid, log_date=str(end or day),
              activity_code=code, pct=pct, qty=qty, unit=unit))
    return lid


def seed(c, pid, u1, u2):
    start = date.today() - timedelta(days=date.today().weekday()+14)
    d = str(start - timedelta(days=5))
    iid = db.insert(c, "p6_imports", dict(project_id=pid, file_name="sample.xer", sha256="sample",
                    data_date=d, imported_at=d+"T00:00:00", is_current=1, activity_count=2, relation_count=0))
    for no, part in enumerate(("3#墩", "13#墩"), 1):
        db.insert(c, "activities", dict(import_id=iid, task_id=str(no), code=f"A{no}010", name=part+"桩基",
                  wbs_path="主桥 / "+part, early_start=d, early_finish=str(start + timedelta(days=16)), phys_pct=0))
    c.execute("UPDATE users SET company='甲分包' WHERE id=?", (u1,))
    c.execute("UPDATE users SET company='乙分包' WHERE id=?", (u2,))
    ids = {}
    for who, role in (("eng","eng_sup"), ("tech3","tech"), ("safe","safety_sup")):
        c.execute("""INSERT INTO users(username,name,role,password_hash,project_id,created_at,company)
          SELECT ?,?,?,password_hash,project_id,created_at,? FROM users WHERE id=?""",
                  (who, {"eng":"工程主管","tech3":"丙队技术员","safe":"安全主管"}[who], role,
                   "丙分包" if who=="tech3" else "", u1))
        ids[who] = db.one(c,"SELECT id FROM users WHERE username=?", (who,))["id"]
    for j in range(2):
        entry(c,pid,u1,start+timedelta(days=j),4,1,12,20)
        entry(c,pid,u1,start+timedelta(days=7+j),8,2,16,20)
        entry(c,pid,u2,start+timedelta(days=7+j),5,1,15,None)
        entry(c,pid,ids["tech3"],start+timedelta(days=7+j),7,2,24+2*j,None)
    return start


@pytest.fixture
def site(env):
    c = db.connect()
    pid, a, b = env["project_id"], env["users"]["tech1"], env["users"]["tech2"]
    start = seed(c, pid, a, b)
    yield c, pid, a, b, start
    c.close()


def ask(client, question=COMPARE, **kw):
    r = client.post("/api/ask", json={"question": question, **kw})
    assert r.status_code == 200, r.text[:300]
    return r.json()


def test_period_actual_plan_and_peer_drilldown(site):
    c, pid, a, b, start = site
    eng = login("eng")
    res = ask(eng)
    r = res["resource"]["rows"][0]
    assert r["team"] == "甲分包" and r["peers"] == 3 and r["most"] and r["lowest"]
    assert r["now"]["people"] == 16 and r["now"]["machines"] == 4 and r["now"]["approved"] == 32
    assert r["old"]["rate"] == 3 and r["now"]["rate"] == 2
    assert r["now"]["pct"] == r["old"]["pct"] == 20 and r["now"]["plan"] > 20
    assert {"增投人日但单位产出下降","有核定量但完成率持平","完成率低于计划"} <= set(r["flags"])
    assert len(res["refs"]) == 8 and res["provider"] == "mock"
    r = ask(eng, "上周分包工效，区段=3#墩，分包=乙分包")["resource"]["rows"]
    assert [x["team"] for x in r] == ["乙分包"]
    assert not ask(eng, "13#墩分包工效")["resource"]["rows"]
    assert not ask(eng, "A10101 分包工效")["resource"]["rows"]
    assert "目前支持" in ask(eng, "最近30天分包工效")["answer"]
    assert ask(eng, "那本周呢？", previous_id=res["history_id"])["continued"]


def test_filter_increased_input_with_current_lag_and_disputed_sources(site):
    c, pid, a, b, start = site
    eng = login("eng")
    q = "上周哪个分包增人后仍落后？"
    rows = ask(eng, q)["resource"]["rows"]
    assert [r["team"] for r in rows] == ["甲分包"]
    assert [r["team"] for r in ask(eng,"上周乙分包工效如何")["resource"]["rows"]] == ["乙分包"]
    c.execute("UPDATE log_progress SET pct=97 WHERE log_id IN (SELECT id FROM logs WHERE author_id=? AND log_date>=?)",
              (a,str(start+timedelta(days=7))))
    assert not ask(eng, q)["resource"]["rows"]
    assert ask(eng,"上周哪个分包增人后工效下降？")["resource"]["rows"]


def test_units_shared_missing_returned_and_true_zero(site):
    c,pid,a,b,start = site
    day = start + timedelta(days=10)
    entry(c,pid,a,day,2,1,10,80,"根")
    entry(c,pid,a,day+timedelta(days=1),2,1,0,80,extra={"works":[{"activity_code":"A2010"}]})
    entry(c,pid,b,day,1,1,200,88,status="returned")
    lid = entry(c,pid,b,day+timedelta(days=1),0,0,300,98)
    c.execute("UPDATE log_progress SET voided_at='x' WHERE log_id=?", (lid,))
    entry(c,pid,b,day+timedelta(days=2),5,1,0,50)
    rows = ask(login("eng"))["resource"]["rows"]
    r = {(x["team"],x["unit"]):x for x in rows}
    assert r["甲分包","根"]["peers"] == 0
    assert not r["甲分包","米"]["now"]["rate"] and "多作业或归属不清" in r["甲分包","米"]["now"]["reasons"]
    assert r["乙分包","米"]["now"]["rate"] == 2
    assert r["乙分包","米"]["now"]["approved"] == 30


def test_week_must_tie_to_days_and_not_double_count(site):
    c,pid,a,b,start = site
    start += timedelta(days=7)
    c.execute("UPDATE logs SET status='submitted' WHERE author_id=? AND log_date>=?", (a,str(start)))
    c.execute("DELETE FROM log_progress WHERE log_id IN (SELECT id FROM logs WHERE author_id=? AND log_date>=?)",(a,str(start)))
    lid = entry(c,pid,a,start,0,0,32,30,period="week",end=start+timedelta(days=6))
    eng = login("eng")
    def row():
        return ask(eng, "量率核对 分包=甲分包")["resource"]["rows"][0]["now"]
    assert row()["rate"] == 2 and len(row()["refs"]) == 3
    c.execute("UPDATE log_progress SET qty=39 WHERE log_id=?", (lid,))
    assert row()["rate"] is None and row()["approved"] == 39
    c.execute("UPDATE logs SET status='submitted' WHERE id=?", (lid,))
    assert row()["reported"] == 39 and row()["approved"] is None and row()["pct"] is None


def test_same_job_conflicting_actuals_suspend_variance(site):
    c,pid,a,b,start = site
    c.execute("UPDATE log_progress SET pct=90 WHERE log_id IN (SELECT id FROM logs WHERE author_id=?)", (b,))
    x = ask(login("eng"), "量率核对 分包=甲分包")["resource"]["rows"][0]
    assert "同日完成率冲突" in x["flags"] and not any("低于计划" in f for f in x["flags"])
    assert x["now"]["gap"] is None and x["now"]["pct"] is None and x["now"]["approved"] == 32


def test_quote_cost_stress_and_budget_follow(site):
    eng = login("eng")
    a = ask(eng, QUOTE)
    result = a["resource"]["quote"]
    x,y = result["alternatives"]
    assert x["team"] == "丙分包" and x["cost"] == "3400" and x["days"] == 2
    assert x["low"] == 48 and y["cost"] == "4000" and y["machine_days"] == 4
    assert result["loss"]["cost"] == "4000" and result["eligible"] == 4
    b = ask(eng, "那预算改为3000元呢？", previous_id=a["history_id"])
    assert b["continued"] and b["resource"]["quote"]["status"] == "budget" and "差额 400元" in b["answer"]
    c = ask(eng, "每天最多8人1台", previous_id=b["history_id"])
    assert c["resource"]["quote"]["gap"] == "1000"
    assert ask(eng, QUOTE.replace("限4","限1"))["resource"]["quote"]["status"] == "deadline"
    assert ask(eng, QUOTE.replace("8人","1人"))["resource"]["quote"]["status"] == "cap"
    assert ask(eng, QUOTE.replace("50米","50根"))["resource"]["quote"]["status"] == "data"


@pytest.mark.parametrize("q", [QUOTE.replace("500元","500USD"), QUOTE+"，预算3美元", QUOTE+"，另加1台",
                               QUOTE.replace("限4","限0"), QUOTE.replace("100元","0元"), QUOTE.replace("50米","-50米")])
def test_ambiguous_parameters_never_guessed(q):
    assert crew_options.parse(q) is None


def test_scope_personal_agent_pins_and_no_business_write(site):
    c,pid,a,b,start = site
    pm, eng = login("pm"),login("eng")
    def count():
        return [db.one(c, f"SELECT count(*) n FROM {table}")["n"] for table in
                ("logs","log_progress","notifications","activities","findings")]
    before = count()
    card = eng.post("/api/my-agents",json={"name":"人机顾问","base":"progress","instructions":"优先排查人机"}).json()
    x = ask(eng,"@人机顾问 "+COMPARE)
    assert x["custom"] == card["id"] and x["resource"]["rows"]
    assert "skipped" not in ask(pm)["resource"]
    assert ask(pm,"分包工效，谁没写日志")["out_of_scope"]
    assert ask(login("safe"))["out_of_scope"]
    assert "resource" not in ask(eng, COMPARE, agent="safety")
    assert "resource" not in ask(pm, "那本周呢", previous_id=x["history_id"])
    pin = eng.post("/api/nudge/pins",json=dict(question=COMPARE,agent="progress")).json()
    assert "甲分包" in str(pin)
    assert count() == before


def test_model_cannot_manufacture_numbers_or_use_replaced_data(site, monkeypatch):
    c, pid, a, b, start = site
    from types import SimpleNamespace
    eng = login("eng")
    monkeypatch.setattr(resource_agent,"call_json",lambda *a,**k: SimpleNamespace(data=dict(pick=-1)))
    ans = ask(eng)
    assert ans["degraded"] and "甲分包" in ans["answer"]
    def swap(*a,**kw):
        c.execute("UPDATE p6_imports SET is_current=0")
        return SimpleNamespace(data=dict(pick=0),provider="fake",degraded=False)
    monkeypatch.setattr(resource_agent,"call_json",swap)
    ans = ask(eng)
    assert "重新查询" in ans["answer"] and not ans["refs"] and "甲分包" not in ans["answer"]


def test_conservative_result_and_followup_switch(site):
    eng = login("eng")
    q = ask(eng, QUOTE)
    low = ask(eng, "按样本低值重算", previous_id=q["history_id"])
    best = low["resource"]["quote"]["alternatives"][0]
    assert best["team"] == "乙分包" and best["cost"] == "4000" and best["low"] == 60
    capped = ask(eng, "预算改为3900元", previous_id=low["history_id"])
    assert capped["resource"]["quote"]["gap"] == "100"
    back = ask(eng, "按中位数重算", previous_id=capped["history_id"])
    assert back["resource"]["quote"]["alternatives"][0]["cost"] == "3400"
    assert back["resource"]["quote"]["params"]["budget"] == "3900"


def test_true_mix_and_no_cross_company_or_machine_blending():
    p = {**crew_options.parse(QUOTE), "qty": "28", "days": 2}
    samples = [dict(team="甲",classes=("钻机",),staff=n,machines=m,qty=Decimal(v),stopped=False,sources=[n])
               for n,m,v in [(4,1,12),(8,2,16)]]
    mixed = crew_options.compare(samples, p)["alternatives"][0]
    assert len(mixed["steps"]) == 2 and mixed["cost"] == "2700" and mixed["volume"] == 28
    for override in (dict(team="乙"), dict(classes=("挖机",))):
        best = crew_options.compare([samples[0],{**samples[1],**override}], p)["alternatives"][0]
        assert best["cost"] == "3600" and len(best["steps"]) == 1
    assert crew_options.compare([dict(samples[0],stopped=True)],p)["status"] == "data"


def test_reimport_and_borrowed_personnel_excluded(site):
    c,pid,a,b,start = site
    eng = login("eng")
    entry(c,pid,a,start+timedelta(days=9),5,1,20,32,extra={"labor":[dict(count=5,sources=["Y"])]})
    row = ask(eng, "分包工效 分包=甲分包")["resource"]["rows"][0]
    assert row["now"]["rate"] is None and row["now"]["approved"] == 52
    c.execute("UPDATE p6_imports SET imported_at='2099-01-01'")
    r = ask(eng)
    assert not r["resource"]["rows"] and not r["refs"]
    assert "提交时计划批次待核" in r["resource"]["skipped"]
    assert ask(eng, QUOTE)["resource"]["quote"]["status"] == "data"


def test_cost_algorithm_matches_exhaustive_daily_schedules():
    rng = Random(1223)
    for _ in range(100):
        max_days, target = rng.randint(1,6),rng.randint(1,100)
        params = {**crew_options.parse(QUOTE),"days":max_days,"qty":str(target)}
        samples = [dict(team="A", classes=("钻机",), staff=n, machines=m, qty=Decimal(rng.randint(1,30)),
                        stopped=False,sources=[n]) for n,m in [(3,1),(5,1),(7,2)]]
        expected = set()
        for n in range(1,max_days+1):
            for mix in product(range(3), repeat=n):
                if len(set(mix))>2:
                    continue
                days = [samples[i] for i in mix]
                if sum(d["qty"] for d in days) >= target:
                    expected.add((sum(d["staff"]*100+d["machines"]*500 for d in days),n,max(d["machines"] for d in days)))
        got = crew_options.compare(samples, params)
        if not expected:
            assert got["status"] == "deadline"
            continue
        assert got["status"] == "ok"
        plans = {k:v for v in got["alternatives"] for k in v["labels"]}
        for label,order in (("直接费最低",(0,1,2)),("用时最短",(1,0,2)),("设备峰值最低",(2,0,1))):
            best = min(expected, key=lambda t:tuple(t[i] for i in order))
            x = plans[label]
            assert (int(x["cost"]),x["days"],max(d["machines"] for d in x["steps"])) == best
