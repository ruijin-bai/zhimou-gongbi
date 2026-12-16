"""保节点问答。合成计划相对今天排布，严禁访问实库。"""
from datetime import date, timedelta

import pytest

from app import db
from app.services import agent_session, node_advice, p6
from conftest import login
from tools.sample_xer import make_xer


@pytest.fixture()
def case(env):
    today = date.today()
    raw = make_xer(str(today), str(today - timedelta(days=9)),
                   progress={"M0000": 100, "A1010": 50, "A2010": 60, "A4010": 15})
    raw = raw.replace("主桥合龙节点\tTT_Mile", "Slope Protection Completion\tTT_FinMile").encode()
    c = db.connect()
    try:
        user = dict(project_id=env["project_id"], id=env["users"]["pm"], role="manager")
        iid = p6.import_schedule(c, user["project_id"], user["id"], "bridge.xer", raw)["import_id"]
        c.execute("UPDATE p6_imports SET proj_name='LPR1-BL' WHERE id=?", (iid,))
        c.execute("INSERT OR REPLACE INTO p6_act_ext(import_id,code,qty_text,unit,prod_text) VALUES(?, 'A1020','120','m','30m/d')", (iid,))
        yield c, user, iid, env["users"], raw
    finally:
        c.close()


def ask(case, q="LOT1 边坡防护完成节点怎么保住？", prev=None):
    return agent_session.ask(*case[:2], q, previous_id=prev)


def record(case, code="A1010", status="approved", n=18, extra=None, author="tech1"):
    c, u, _, ids, _ = case
    today, now = str(date.today()), db.now_iso()
    lid = db.insert(c, "logs", dict(author_id=ids[author], project_id=u["project_id"], log_date=today,
        status=status, submitted_at=now, started_at=now, content_json=db.dumps({
            "works": [{"activity_code": code}] + (extra or []), "labor": [{"count": n}],
            "machinery": [{"count": 3, "status": "故障"}]})))
    db.insert(c, "log_progress", dict(log_id=lid, activity_code=code, project_id=u["project_id"],
                                     log_date=today, pct=80, qty=42, unit="m"))
    return lid


def test_api_and_same_node_follow(case):
    c, u, iid, _, _ = case
    before = p6.current_activities(c, u["project_id"])
    pm = login("pm")
    r = pm.post("/api/ask", json={"question": "LOT1 护坡节点怎么保住？"})
    assert r.status_code == 200, r.text
    a = r.json()
    node = a["node"]
    assert node["focus_code"] == "A1020" and node["milestone_code"] == "M9000"
    assert "进度待现场核实" in a["answer"] and "近 14 天" in a["answer"]
    assert node["calc"]["slip"] == 0 and node["calc"]["arrival"]["kind"] == "baseline"
    a = pm.post("/api/ask", json={"question":"设备晚到3天", "previous_id":a["history_id"]}).json()
    s = a["node"]["calc"]
    assert s["recent"] and s["slip"] == 3 and [x["cut"] for x in s["options"]] == [10, 20]
    assert s["options"][1]["demand"] == "37.5 m/天"
    b = ask(case, "那设备晚到7天呢？", a["history_id"])
    assert b["continued"] and b["node"]["calc"]["slip"] == 7
    d = ask(case, "改成15%呢？", b["history_id"])["node"]
    assert d["calc"]["slip"] == 7 and [r["cut"] for r in d["calc"]["options"]] == [15]
    assert d["focus_code"] == node["focus_code"] and d["import_id"] == iid
    assert before == p6.current_activities(c, u["project_id"])
    assert not db.one(c, "SELECT * FROM gate_items")
    assert node_advice.suggestion(c, u, date.today())[0].startswith("边坡防护")


def test_sources_and_recheck(case):
    c, u, _, ids, _ = case
    lid = record(case)
    db.insert(c, "gate_items", dict(project_id=u["project_id"], activity_code="A1020", cond_key="resources",
        label="人机", manual_state="blocked", manual_at=db.now_iso(), updated_at=db.now_iso(), owner_id=ids["tech1"],
        due_date=str(date.today())))
    a = ask(case)
    assert "港湾核定累计 80%" in a["answer"] and "18 人、3 台、含非运行设备" in a["answer"]
    assert "人机到位" in a["node"]["lead"] and "张工" in a["node"]["lead"]
    c.execute("UPDATE logs SET status='submitted' WHERE id=?", (lid,))
    b = ask(case, "按最新情况再算", a["history_id"])
    assert "分包自报累计 80%" in b["answer"] and "港湾核定" not in b["answer"]
    c.execute("UPDATE log_progress SET voided_at=? WHERE log_id=?", (db.now_iso(), lid))
    c.execute("UPDATE logs SET status='returned' WHERE id=?", (lid,))
    c.execute("""UPDATE projects SET config_json='{"features":{"gate":false}}' WHERE id=?""", (u["project_id"],))
    d = ask(case, "再算", b["history_id"])
    assert "未启用" in d["answer"] and "18 人" not in d["answer"] and "80%" not in d["answer"]


def test_no_shared_old_or_copied_inputs(case):
    c = case[0]
    lid = record(case, extra=[{"activity_code": "A2020"}])
    assert "18 人" not in ask(case)["answer"]
    c.execute("UPDATE logs SET content_json=? WHERE id=?", (db.dumps({"works": [{"activity_code": "A1010"}],
              "labor": [{"count": 18, "sources": ["Y"]}]}), lid))
    assert "18 人" not in ask(case)["answer"]
    record(case, n=11, author="tech2")
    assert "11 人" not in ask(case)["answer"]
    c.execute("UPDATE logs SET submitted_at='2001-01-01'")
    assert "80%" not in ask(case)["answer"]


def test_scoped_follow_reimport_and_moved_handoff(case):
    c, u, _, ids, raw = case
    first = ask(case)["history_id"]
    assert node_advice.try_ask(c, {**u, "id": ids["admin"]}, "晚到7天呢", None, first, "ask", "") is None
    assert node_advice.try_ask(c, u, "晚到7天呢", "progress", first, "ask", "progress") is None
    assert node_advice.try_ask(c, {**u, "role": "safety_sup"}, "护坡怎么保住", None, None, "ask", "") is None
    assert node_advice.try_ask(c, u, "护坡怎么保住，谁没写日志", None, None, "ask", "") is None
    record(case, code="A1020")
    assert "未沿用" in ask(case, "晚到7天呢", first)["answer"]
    p6.import_schedule(c, u["project_id"], u["id"], "bridge2.xer", raw + b"\n")
    assert "换版" in ask(case, "晚到7天呢", first)["answer"]


def test_guard_against_wrong_target_and_inputs(case):
    c, _, iid, _, _ = case
    assert "标段" in ask(case, "LOT2 边坡防护怎么保住")["answer"]
    assert "choices" in ask(case, "隧道节点怎么保住")
    assert "整数" in ask(case, "护坡怎么保住，晚到3.5天")["answer"]
    assert "整数" in ask(case, "护坡怎么保住，压缩100%")["answer"]
    due = db.one(c, "SELECT early_finish d FROM activities WHERE code='M9000'")["d"]
    assert ask(case, f"{due}节点怎么保住")["node"]["milestone_code"] == "M9000"
    c.execute("UPDATE activities SET name='Slope Protection Completion' WHERE code='M0000'")
    assert len(ask(case)["choices"]) == 2
    c.execute("INSERT INTO relations VALUES(?, 'A1020','A1010','FS',0)", (iid,))
    assert "循环" in ask(case, "M9000 节点怎么保住")["answer"]


def test_old_plan_is_never_rebased_to_today(case):
    c, _, iid, _, _ = case
    c.execute("UPDATE p6_imports SET data_date='2020-01-01' WHERE id=?", (iid,))
    a = ask(case)
    assert not a["node"]["calc"]["recent"] and "仅按原计划" in a["answer"]
    c.execute("UPDATE activities SET orig_dur_d=NULL WHERE code='A1020'")
    assert "无法可靠复算" in ask(case)["answer"]


def test_handover_and_equipment_are_parallel_constraints(case):
    c, _, iid, _, _ = case
    c.execute("INSERT OR REPLACE INTO p6_act_ext(import_id,code,qty_text,unit,prod_text) VALUES(?, 'A1010','600','m','30m/d')", (iid,))
    c.execute("UPDATE activities SET early_start=?, early_finish=? WHERE code='A1010'",
              (str(date.today()-timedelta(days=8)), str(date.today()+timedelta(days=12))))
    a = ask(case)
    assert a["node"]["calc"]["handover"]["threshold"] == 240
    b = ask(case, "如果只完成了180米呢？", a["history_id"])
    calc = b["node"]["calc"]
    assert calc["handover"]["need"] == 35 and calc["delayed"]["start"] == calc["handover"]["available"]
    d = ask(case, "设备晚到18天呢？", b["history_id"])
    calc = d["node"]["calc"]
    assert calc["handover"]["assumed"] == 180 and calc["delayed"]["start"] == calc["ready"]
    on_time = ask(case, "如果设备按时到场呢？", d["history_id"])["node"]["calc"]
    assert on_time["slip"] == 0 and on_time["delayed"]["start"] == on_time["handover"]["available"]
    assert "assumed" not in ask(case, "按最新情况再算", d["history_id"])["node"]["calc"]["handover"]
    assert "暂不套用" in ask(case, "前段累计601米", d["history_id"])["answer"]
    assert not db.one(c, "SELECT * FROM log_progress")
