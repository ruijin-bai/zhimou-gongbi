"""事前预警合成样本，独立于逐期诊断表。"""
from datetime import date, timedelta
from contextlib import closing
import time_machine
import pytest

from conftest import login, PW
from app import db
from app.security import hash_password
from app.services import backtest, p6, alerts, progress, warning_evidence as we
from test_plan_insight import cal_data


def day(n):
    return str(date(2026, 1, 1) + timedelta(days=n))


def xer(n, *, change="", actual=False):
    lines = ["ERMHDR\t19.12\t2026-01-01"]

    def table(name, rows):
        lines.extend(["%T\t"+name, "%F\t"+"\t".join(rows[0])])
        for r in rows:
            lines.append("%R\t"+"\t".join(map(str, r.values())))
    table("PROJECT", [dict(proj_id=1, proj_short_name="BRG-03", last_recalc_date=day(n))])
    table("CALENDAR", [dict(clndr_id=1, clndr_name="合成日历", day_hr_cnt=8,
                            clndr_data="" if change=="calendar" else cal_data())])
    table("PROJWBS", [dict(wbs_id=1, proj_id=1, wbs_name="跨线桥", proj_node_flag="N")])
    acts, rels = [], []
    for i, name in enumerate(("甲段", "乙段", "丙段", "丁段", "戊段"),1):
        end = 19 if i in (1,3,5) else 14
        pct = 20 if n==1 else 23 if i<=2 else 74 if i<=4 else ""
        for k in ("A","M"):
            code = k+str(i)
            ms = k=="M"
            acts.append(dict(task_id=code, task_code=code, task_name=name+("交工" if ms else "开挖"),
                             task_type="TT_FinMile" if ms else "TT_Task", proj_id=1, wbs_id=1, clndr_id=1,
                             target_start_date=day(15 if ms else 0), target_end_date=day(15),
                             early_start_date=day(15 if ms else 0), early_end_date=day(15),
                             total_float_hr_cnt=0, driving_path_flag="Y", complete_pct_type="CP_Phys",
                             status_code="TK_Complete" if actual else "TK_NotStart" if ms else "TK_Active",
                             phys_complete_pct=100 if actual else 0 if ms else pct,
                             act_start_date="" if ms else day(0), act_end_date=day(end) if actual else ""))
        rels.append(dict(task_pred_id=i,task_id="M"+str(i),pred_task_id="A2" if i==1 and change=="swap" else "A"+str(i),
                         pred_type="PR_FS",lag_hr_cnt=0))
    table("TASK",acts)
    table("TASKPRED",rels)
    return ("\n".join(lines)+"\n%E\n").encode()


def periods():
    return [(f"period-{n}.xer",xer(n,actual=n==24)) for n in (1,7,9,24)]


def team(env):
    with closing(db.connect()) as c:
        pid=env["project_id"]
        c.execute("""UPDATE projects SET config_json='{"cadence":"day","simulation":true}' WHERE id=?""",(pid,))
        for name,role in (("eng","eng_sup"),("lead","leader")):
            env["users"][name]=db.insert(c,"users",dict(username=name,role=role,project_id=pid,name=name,
                              created_at=db.now_iso(),password_hash=hash_password(PW)))


def field(c, pid, uid, iid, pcts):
    rows=[dict(activity_code=k,pct=v) for k,v in pcts.items()]
    lid=db.insert(c,"logs",dict(project_id=pid,author_id=uid,log_date=str(date.today()),started_at=db.now_iso(),
                  submitted_at=db.now_iso(),content_json=db.dumps({"progress":rows}),status="approved"))
    db.insert(c,"log_plan_basis",dict(log_id=lid,import_id=iid))
    for row in rows:
        db.insert(c,"log_progress",dict(log_id=lid,project_id=pid,log_date=str(date.today()),**row))
    return lid


def matrix(e):
    for kind in ("activity","node"):
        s=e["summary"][kind]
        assert [s[k] for k in ("tp","fp","fn","tn","unknown")]==[1,1,1,1,1]
        assert s["lead_days"]==[8]
        assert s["precision"]==s["recall"]==dict(k=1,n=2,rate=None)
        assert s["accuracy"]==dict(k=2,n=4,rate=None)


def test_freeze_first_and_controls():
    v=backtest.run(backtest.parse_files(periods()))["evidence"]
    matrix(v)
    assert v["mode"]=="history" and v["sent"] is None
    assert we.summary([])["node"]["accuracy"]==dict(k=0,n=0,rate=None)
    assert all(r["judge"]==day(7) for r in v["rows"] if r["outcome"]!="unknown")


@pytest.mark.parametrize("change",["calendar","swap","backcast","known"])
def test_chain_breaks(change):
    seq=periods()
    seq[1]=("产值反推.xer" if change=="backcast" else "b.xer",xer(7,change=change,actual=change=="known"))
    assert not backtest.run(backtest.parse_files(seq))["evidence"]["summary"]["node"]["samples"]


def test_no_net_delay_from_reachable_path():
    base=backtest.parse_files(periods())[0]
    a,m=base["acts"][:2]
    rows=we.assess([a,dict(m,early_start=day(30),early_finish=day(30),target_finish=day(30))],
                   base["rels"][:1],day(1),day(7),progress.DEFAULT_THRESHOLDS,{"A1":dict(pct=23,date=day(7))})
    assert rows[0]["predicted"] and not rows[1]["predicted"] and rows[1]["slip"]==0


def test_online_originals_and_controls(env,monkeypatch):
    monkeypatch.setattr(alerts,"_send_email",lambda *_:"failed:stub")
    monkeypatch.setattr(alerts,"_send_webhook",lambda *_:"failed:HTTP503")
    pid,u=env["project_id"],env["users"]
    with time_machine.travel(day(7)+" 12:00:00",tick=False),closing(db.connect()) as c:
        team(env)
        eng=login("eng")
        iid=p6.import_schedule(c,pid,u["eng"],"base.xer",xer(1))["import_id"]
        target=dict(import_id=iid,reference="合成批复-1")
        for user in ("pm","lead","tech1"):
            cl=login(user)
            assert cl.post("/api/warnings/target",json=target).status_code==403
            assert cl.post("/api/p6/import",files={"file":("x.xer",xer(1))}).status_code==403
        assert eng.post("/api/warnings/target",json=target).status_code==200
        assert eng.post("/api/warnings/target",json=target).status_code==400
        field(c,pid,u["tech1"],iid,{"A1":23,"A2":23,"A3":74,"A4":74})
        assert eng.post("/api/alerts/detect",json={"as_of":day(6)}).status_code==409
        assert eng.post("/api/alerts/detect",json={}).json()["new"]==2
        assert eng.post("/api/alerts/detect",json={}).json()["new"]==0
        e=eng.get("/api/warnings").json()
        assert e["simulation"] and len(e["rows"])==10 and all(len(r["observations"])==1 for r in e["rows"])
        a=next(r for r in e["rows"] if r["code"]=="M1")
        aid=a["alerts"][0]
        assert a["predicted"] and not a["can_verify"] and a["outcome"]=="unknown"
        assert all("failed:HTTP503" in n["channels_json"] for n in a["evidence"][0]["notifications"])
        assert eng.post(f"/api/alerts/{aid}/feedback",json={"status":"confirmed"}).status_code==200
        assert login("lead").post(f"/api/alerts/{aid}/notify").status_code==403
    with time_machine.travel(day(24)+" 12:00:00",tick=False),closing(db.connect()) as c:
        eng=login("eng")
        nxt=p6.import_schedule(c,pid,u["eng"],"result.xer",xer(24,actual=True))["import_id"]
        assert eng.post(f"/api/alerts/{aid}/notify").status_code==409
        assert eng.get(f"/api/alerts/{aid}").json()["archived"]
        for r in eng.get("/api/warnings").json()["rows"]:
            body=dict(check_id=r["check_id"],kind=r["kind"],code=r["code"],outcome_import=nxt,reason="verified",reference="独立合成原件-"+r["code"])
            assert eng.post("/api/warnings/review",json=body).status_code==(200 if r["can_verify"] else 400)
            assert eng.post("/api/warnings/review",json=body).status_code==400
        matrix(eng.get("/api/warnings").json())
        db.event(c,"metrics.source",project_id=pid,user_id=u["admin"],ref_id=a["logs"][0]["id"],data={"kind":"log","source":"trial"})
        assert not eng.get("/api/warnings").json()["summary"]["node"]["samples"]


def test_revoked_only_import_is_read_only(env):
    pid, u = env["project_id"], env["users"]
    with time_machine.travel(day(7)+" 12:00:00",tick=False), closing(db.connect()) as c:
        team(env)
        eng = login("eng")
        iid = p6.import_schedule(c, pid, u["eng"], "base.xer", xer(1))["import_id"]
        field(c, pid, u["tech1"], iid, {"A1": 23})
        assert eng.post("/api/alerts/detect", json={}).json()["new"] > 0
        aid = eng.get("/api/alerts").json()[0]["id"]
        path = f"/api/alerts/{aid}"
        from app.services import brief, facts
        pf = facts.project_facts(c, pid)
        assert pf["node_warnings"][0]["code"] == "M1"
        sim = dict(code="M1", name="甲段交工", p6_date=day(15), forecast=day(14), p80=day(14), on_time_prob=1)
        lines = facts.render_project(dict(pf, milestones=[sim], iterations=400))
        assert "节点条件推算 2026-01-22" in lines and "排程模拟为 2026-01-15，两者有差异" in lines
        assert brief.counts(c, pid, date.today())["alerts"]["red"] == 1
        c.execute("UPDATE p6_imports SET is_current=0 WHERE id=?", (iid,))
        assert brief.counts(c, pid, date.today())["alerts"]["red"] == 0
        archived = facts.project_facts(c, pid)
        assert not archived["node_warnings"] and not archived["lag_alerts"] and not archived["alerts"]["red"]
        assert eng.get("/api/alerts").json()[0]["archived"]
        before = eng.get(path).json()
        assert before["archived"] and not before["logs"]
        assert eng.post(path+"/notify").status_code == 409
        assert eng.post(path+"/feedback", json={"status":"confirmed"}).status_code == 400
        assert eng.post(path+"/explain").status_code == 409
        assert alerts.notify(c, aid)["recipients"] == []
        alerts.explain(c, aid, u["eng"])
        assert eng.get(path).json() == before


def test_same_day_conflicting_rates(env):
    pid,u=env["project_id"],env["users"]
    with time_machine.travel(day(7)+" 12:00:00",tick=False),closing(db.connect()) as c:
        iid=p6.import_schedule(c,pid,u["admin"],"base.xer",xer(1))["import_id"]
        field(c,pid,u["tech1"],iid,{"A1":89})
        field(c,pid,u["tech2"],iid,{"A1":23})
        assert not progress.detect(c,pid)["new"]
        assert next(r for r in we.read(c,pid)["rows"] if r["code"]=="M1")["reason"]=="上游 A1 · 同日完成率冲突"

