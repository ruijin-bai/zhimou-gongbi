"""阶段04。合成分包、两版同码作业、跨岗位专业问答，离线运行。"""
from datetime import date, timedelta

import pytest

from app import db
from app.agents import AGENTS
from app.services import findings
from conftest import login
from test_field_efficiency import seed, entry
from test_roles import _add


def sample(env, c):
    pid, u = env["project_id"], env["users"]
    start = seed(c, pid, u["tech1"], u["tech2"])
    c.execute("UPDATE users SET wbs_scope='A1010' WHERE id=?", (u["tech1"],))
    _add(env, "lead", "leader", "只读领导")
    _add(env, "sub", "sub_safety", "安全员甲", "甲分包")
    now = db.now_iso()
    plan = db.one(c, "SELECT id FROM p6_imports WHERE is_current=1")["id"]
    old = db.insert(c, "p6_imports", dict(project_id=pid, file_name="old.xer", sha256="old", data_date=str(start),
                    imported_at=str(start)+"T00:00:00", is_current=0, activity_count=1, relation_count=0))
    db.insert(c, "activities", dict(import_id=old, task_id="1", code="A1010", name="旧码沥青", wbs_path="旧桥"))
    for batch, title in ((old, "旧批同码"), (plan, "本批桩基滞后")):
        aid = db.insert(c, "alerts", dict(project_id=pid, import_id=batch, fingerprint="test:"+str(batch), activity_code="A1010",
                    activity_name="桩基", level="red", rule="behind", title=title, status="confirmed", detail_json="{}",
                    first_detected=now, last_detected=now, as_of=now[:10]))
    # 核定量与人机可归属分别验证，退回单不能补量，跨作业不能均摊人机。
    entry(c,pid,u["tech1"],start+timedelta(days=9),99,9,900,60,status="returned")
    entry(c,pid,u["tech1"],start+timedelta(days=10),8,2,31,30,code="A2010",extra={
        "works":[{"activity_code":"A1010"},{"activity_code":"A2010"}]})
    c.execute("INSERT INTO log_plan_basis(log_id,import_id) SELECT id,? FROM logs", (plan,))
    fid = findings.create(c, pid, "safety", "reported", "high", "3#墩通道待复查", {}, activity_code="A1010",
                          assignee_id=u["tech1"], due_days=2)
    eng, tech = login("eng"), login("tech1")
    doc = eng.post("/api/gongbi/docs", json={"kind":"work_contact", "ref":f"alert:{aid}|甲分包"})
    assert doc.status_code == 200, doc.text[:200]
    signed = eng.put(f"/api/gongbi/docs/{doc.json()['id']}", json={"narrative":{},"confirm":True})
    lid = signed.json()["letter"]["id"]
    assert tech.post(f"/api/gongbi/letters/{lid}/ack").status_code == 200
    c.execute("UPDATE sub_letters SET acked_at=issued_at WHERE id=?", (lid,))
    return eng, tech, fid, aid, lid


@pytest.fixture
def office(env):
    c = db.connect()
    try:
        yield c, *sample(env,c)
    finally:
        c.close()


def profile(client):
    return next(p for p in client.get("/api/sub-profiles").json()["items"] if p["company"]=="甲分包")


def test_same_batch_and_receipt(office):
    c, eng, tech, fid, aid, lid = office
    p = profile(eng)
    assert ([x["id"] for x in p["sources"]["progress"]],p["letters"]["acked_24h"]) == ([aid],1)
    c.execute("UPDATE sub_letters SET acked_at=datetime(issued_at, '-10 days') WHERE id=?", (lid,))
    assert profile(eng)["letters"]["acked_24h"] == 0


def test_scoped_evidence_and_followup(office):
    c, eng, tech, fid, aid, lid = office
    def evidence():
        return profile(eng)["evidence"][str(aid)]
    item = evidence()
    assert item["letters"][0]["id"] == lid and item["letters"][0]["status"] == "acked"
    r = item["samples"][0]
    assert r["unit"] == "米" and r["now"]["approved"] == 32
    assert r["now"]["people"] == 16 and r["now"]["rate"] == 2 and r["old"]["rate"] == 3
    assert len(r["now"]["refs"]) == 2 and len(item["samples"]) == 1
    assert "evidence" not in profile(login("safe"))
    assert "refs" not in profile(login("pm"))["evidence"][str(aid)]["samples"][0]["now"]
    url = f"/api/gongbi/letters/{lid}"
    text = {"text":"设备进场后复查工效","finish_date":str(date.today()+timedelta(days=2))}
    assert tech.post(url+"/reply",json=text).status_code == 200
    assert eng.post(url+"/review",json={"accept":False, "reason":"缺设备编号"}).status_code == 200
    assert evidence()["letters"][0]["status"] == "returned"
    assert tech.post(url+"/reply",json={**text,"text":"设备01到位，重新核实产量"}).status_code == 200
    assert eng.post(url+"/review",json={"accept":True}).status_code == 200
    assert evidence()["letters"][0]["status"] == "closed" and profile(eng)["progress"]["alerts"] == 1
    c.execute("UPDATE logs SET content_json=? WHERE id=?", (db.dumps({"works":[{"activity_code":"A2010"}]}), r["now"]["refs"][0]))
    shared = evidence()["samples"][0]["now"]
    assert shared["rate"] is None and shared["reasons"]


def test_stale_delete(office):
    c, eng, *_ = office
    card=eng.post("/api/my-agents",json={"name":"重点", "base":"progress"}).json()
    url=f"/api/my-agents/{card['id']}"
    fresh=eng.put(url,json={**card,"base":"safety"}).json()
    assert eng.delete(url+"?revision="+card["revision"]).status_code == 409
    assert eng.get("/api/my-agents").json()["items"] == [fresh]
    assert eng.delete(url+"?revision="+fresh["revision"]).status_code == 200
    assert eng.post("/api/ask",json={"question":"进度","custom":card["id"]}).status_code == 404


def test_saved_answer_rechecks_permissions(office):
    c,eng,*_ = office
    card=eng.post("/api/my-agents",json={"name":"预审", "base":"dq"}).json()
    c.execute("UPDATE logs SET dq_json=?", (db.dumps({"note":"核验明细甲"}),))
    q=dict(question="数据审核",custom=card["id"])
    assert "核验明细甲" in eng.post("/api/ask", json=q).text
    assert "核验明细甲" in eng.post("/api/nudge/pins", json=q).text
    c.execute("UPDATE users SET role='manager' WHERE username='eng'")
    assert eng.post("/api/ask",json=q).status_code == 403
    assert "核验明细甲" not in eng.get("/api/my-asks").text
    assert "核验明细甲" not in eng.get("/api/nudge/pins").text
    assert not eng.get("/api/my-agents").json()["items"]
    c.execute("UPDATE users SET role='tech' WHERE username='eng'")
    assert not eng.get("/api/my-asks").json()["items"]


def test_expired_reference_not_reused(office):
    c,eng,_,fid,*_ = office
    q=dict(question=f"F{fid} 隐患",agent="safety")
    res=eng.post("/api/ask",json=q).json()
    assert res["action_target"]==f"F{fid}"
    pin=eng.post("/api/nudge/pins",json=q).json()
    assert pin["answer"]["refs"]==[f"F{fid}"]
    c.execute("UPDATE findings SET status='dismissed' WHERE id=?", (fid,))
    h=eng.get("/api/my-asks").json()["items"][0]
    assert not h["action_target"] and "重新提问" in h["answer"]
    assert not eng.get("/api/nudge/pins").json()[0]["answer"]["refs"]


def test_other_project_named(office):
    c,eng,*_ = office
    other=db.insert(c,"projects",dict(name="马桥二期",code="Z88",created_at=db.now_iso()))
    findings.create(c,other,"safety","reported","high","别项隐患",{})
    before=db.one(c,"SELECT COUNT(*) n FROM ai_runs")["n"]
    for q in ("跨项目查 A1010 进度", "切到其他项目看安全隐患","项目编号 Z88 的安全隐患","马桥二期项目有哪些隐患",
              "项目代码 AT1 的安全隐患","项目=Z88 的安全隐患"):
        res=eng.post("/api/ask",json={"question":q}).json()
        assert not res["refs"] and res.get("out_of_scope"), res
    assert before == db.one(c,"SELECT COUNT(*) n FROM ai_runs")["n"]
    assert eng.post("/api/ask",json={"question":"本项目A1010进度"}).json()["refs"]


def test_pin_retries_and_switch_project(office):
    from app.services import nudge
    from datetime import datetime
    c,eng,*_ = office
    req={"agent":"progress","question":"A1010 进度","schedule":"daily"}
    def calls():
        return db.one(c, "SELECT COUNT(*) n FROM ai_runs WHERE kind IN ('qa.plan','qa.answer')")["n"]
    baseline=calls()
    p=eng.post("/api/nudge/pins",json=req).json()
    assert calls() == baseline+2
    assert eng.post("/api/nudge/pins",json=req).json()["id"] == p["id"]
    assert calls() == baseline+2
    other=db.insert(c,"projects",dict(name="马桥二期",code="Z88",created_at=db.now_iso()))
    c.execute("UPDATE users SET project_id=? WHERE username='eng'", (other,))
    assert not eng.get("/api/nudge/pins").json()
    assert nudge.run_due_pins(c,datetime.now()+timedelta(days=2)) == 0
    assert calls() == baseline+2


def test_same_code_reimport_invalidates_saved_answers(office):
    c,eng,*_ = office
    ask={"question":"A1010 进度","agent":"progress"}
    h=eng.post("/api/ask",json=ask).json()
    assert "A1010" in h["refs"]
    c.execute("UPDATE p6_imports SET is_current=1-is_current")
    saved=eng.get("/api/my-asks",params={"history_id":h["history_id"]}).json()["items"][0]
    assert "重新提问" in saved["answer"]
    assert "[A1010]" in db.one(c,"SELECT answer FROM ask_history WHERE id=?", (h["history_id"],))["answer"]


def test_cross_project_targets_and_actions(office):
    c,eng,tech,fid,*_ = office
    other=db.insert(c,"projects",dict(name="马桥二期",code="Z88",created_at=db.now_iso()))
    other_fid=findings.create(c,other,"safety","reported","high","别项隐患",{})
    q=dict(question=f"F{other_fid} 安全隐患",agent="safety")
    a=eng.post("/api/ask",json=q).json()
    assert not a["refs"] and not a["action_target"] and "别项隐患" not in a["answer"]
    assert not eng.post("/api/cmd/parse",json={"text":f"将F{other_fid}派给张工"}).json().get("card",{}).get("ready")
    assert tech.post("/api/ask",json=q).status_code == 403
    assert db.one(c,"SELECT assignee_id FROM findings WHERE id=?", (other_fid,))["assignee_id"] is None


def matrix():
    base=set("scribe safety quality dq progress output report analyst brief".split())
    expected = {"admin":base, "lead":base | {"archivist","gate","material","records"},
                "pm":set("safety quality progress brief analyst output report".split()),
                "safe":{a["key"] for a in AGENTS},"eng":{a["key"] for a in AGENTS},
                "tech1":set(), "sub":set()}
    rows=[]
    for user,allow in expected.items():
        client=login(user)
        resp=client.get("/api/agents")
        assert resp.status_code == (200 if allow else 403)
        active={a["key"] for a in resp.json()["agents"] if a["askable"]} if allow else set()
        assert active == (allow-{"output"} if user=="pm" else allow)
        for card in AGENTS:
            key = card["key"]
            r=client.post("/api/ask",json={"agent":key,"question":"最近进度怎么样"})
            assert r.status_code == (200 if key in allow else 403), (user,key,r.text[:180])
            rows.append((user,card["name"],key,"可问" if key in active else "不展示",r.status_code))
    return rows


def test_matrix(office):
    assert len(matrix()) == 112


@pytest.mark.parametrize("text",["X9999进度如何","W1 进度预警","L99999 进度情况"])
def test_missing_record_not_substituted(office,text):
    _,eng,*_ = office
    result=eng.post("/api/ask",json={"question":text, "agent":"progress"}).json()
    assert not result["refs"] and not result["facts_count"],result["refs"]
    valid=eng.post("/api/ask",json={"question":"W2 进度预警","agent":"progress"}).json()
    assert valid["refs"] == ["W2"]


def test_professional_evidence_keeps_the_requested_object(office, env):
    c, eng, _, _, _, _ = office
    pid = env["project_id"]
    batch = db.one(c, "SELECT id FROM p6_imports WHERE project_id=? AND is_current=1", (pid,))["id"]

    def ask(kind, text):
        r = eng.post("/api/ask", json={"agent": kind, "question": text})
        assert r.status_code == 200
        return r.json()

    q = "3号墩钢筋质量问题和提醒有哪些？"
    no_data = ask("quality", q)
    assert not no_data["refs"] and not no_data["facts_count"] and "质量" in no_data["answer"]
    for part, work, code in [("13#墩", "钢筋", "A2010"), ("3#墩", "模板", "A1010"), ("3#墩", "钢筋", "A1010")]:
        fid = findings.create(c, pid, "quality", "reported", "medium", part + work + "待复核", {}, activity_code=code)
    target = ask("quality", q)
    assert target["refs"] == [f"F{fid}"] and "13#墩" not in target["answer"]
    lag = ask("progress", "A1010 本期滞后多少天？")["answer"]
    assert "：：" not in lag and "未记录滞后天数" in lag
    c.execute("UPDATE alerts SET detail_json=? WHERE import_id=? AND activity_code='A1010'", (db.dumps({"slip_days": 7}), batch))
    lag = ask("progress", "A1010 本期滞后多少天？")["answer"]
    assert "滞后7天" in lag and "未记录滞后天数" not in lag

    c.execute("UPDATE activities SET early_start=?, name='3#墩承台钢筋' WHERE import_id=? AND code='A1010'",
              (str(date.today() + timedelta(days=27)), batch))
    result = ask("gate", "A1010 开工条件有哪些缺项？")
    assert "A1010" in result["refs"] and "A2010" not in result["refs"] and "缺项" in result["answer"]
    assert not ask("gate", "A9099 开工条件有哪些缺项？")["refs"]
    for uid, code, qty, people in [("tech1", "A1010", 53, 12), ("tech2", "A2010", 35, 7)]:
        lid = entry(c, pid, env["users"][uid], date.today(), people, 1, qty, 25, "吨", code,
                    extra={"works": [{"activity_code": code, "process": "承台"}]})
        db.insert(c, "log_plan_basis", {"log_id": lid, "import_id": batch})
    labor = ask("scribe", "本周3号墩承台完成多少，投入多少人员？")["answer"]
    assert "53吨" in labor and "12人" in labor and "35吨" not in labor and "7人" not in labor
    c.execute("UPDATE logs SET content_json=? WHERE id=?", (db.dumps({"works": [{"activity_code": "A1010"},
              {"activity_code": "A2010"}], "labor": [{"trade": "工人", "count": 27}]}), lid))
    mixed = ask("scribe", "本周3号墩承台完成多少，投入多少人员？")["answer"]
    assert "27人" not in mixed and "不可分摊" in mixed
