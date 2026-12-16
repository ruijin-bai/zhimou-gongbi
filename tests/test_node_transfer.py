"""隔离合成计划验证跨段借调。两段和其他里程碑必须在同一张网络内复算。"""
from datetime import date, timedelta

import pytest

from app import db
from app.services import agent_session, node_advice
from conftest import login


def day(n):
    return str(date.today()+timedelta(days=n))


ASK = "从哪个施工段调多少人、多少台设备，既能保住这个节点，又不会影响其他节点？"
TRIAL = "假设从 D100 调4人1台，借8个工作日，调入段日产42米，调出段日产24米"


@pytest.fixture()
def pair(env):
    c = db.connect()
    pid, ids = env["project_id"], env["users"]
    user = dict(id=ids["pm"], project_id=pid, role="manager")
    iid = db.insert(c, "p6_imports", dict(project_id=pid, file_name="pair.xer", sha256="fake",
                    proj_name="LPR1", imported_at=day(-12), data_date=day(-12), is_current=1,
                    activity_count=6, relation_count=2))
    for code, name, start, dur in [
        ("A100", "右侧护坡 CH2+140-CH3+300", 2, 20), ("D100", "左侧护坡 CH3+300-CH4+400", 2, 20),
        ("H100", "左侧护坡 CH0+950-CH2+140", -12, 9), ("X100", "其他工序", 10, 28),
        ("M100", "边坡防护完成", 22, 0), ("M200", "排水交接", 26, 0)]:
        db.insert(c, "activities", dict(import_id=iid, code=code, task_id=code, name=name, wbs_path="路基 / 护坡",
                  early_start=day(start), early_finish=day(start+dur), orig_dur_d=dur, remain_dur_d=dur,
                  act_start=day(start) if start < 0 else None, act_finish=day(start+dur) if start < 0 else None,
                  task_type="TT_Task" if dur else "TT_FinMile", is_milestone=int(not dur), phys_pct=100 if start < 0 else 0))
        if dur:
            db.insert(c, "p6_act_ext", dict(import_id=iid, code=code, qty_text="600", unit="m", prod_text="30m/d"))
    c.executemany("INSERT INTO relations VALUES(?,?,?,'FS',0)", [(iid,"A100","M100"), (iid,"D100","M200")])
    c.execute("UPDATE users SET company='示例护坡队' WHERE id=?", (ids["tech1"],))
    try:
        yield c, user, iid, ids["tech1"]
    finally:
        c.close()


def history(pair):
    c, u, _, who = pair
    for i in range(4):
        fast = i >= 2
        data = dict(works=[dict(activity_code="H100")], labor=[dict(trade="护坡工", count=12 if fast else 8)],
                    machinery=[dict(name="泵车", count=2 if fast else 1)],
                    progress=[dict(activity_code="H100", qty=42 if fast else 24, unit="米")])
        mark = day(i-8)
        lid = db.insert(c, "logs", dict(author_id=who, project_id=u["project_id"], log_date=mark, status="approved",
                        started_at=mark, submitted_at=mark, content_json=db.dumps(data)))
        db.insert(c, "log_progress", dict(log_id=lid, project_id=u["project_id"], log_date=mark,
                  activity_code="H100", qty=data["progress"][0]["qty"], unit="米", pct=10*i))


def ask(pair, q="LOT1 边坡防护完成节点资源调配，假设设备晚到3天", prev=None):
    return agent_session.ask(*pair[:2], q, previous_id=prev)


def tr(r):
    return r["node"]["calc"]["transfer"]


def test_question_then_assumed_transfer_and_short_follow(pair):
    c, u = pair[:2]
    client = login("pm")
    first = client.post("/api/ask", json={"question":"LOT1护坡节点怎么保住？设备晚到3天"}).json()
    answer = client.post("/api/ask", json={"question":ASK,"previous_id":first["history_id"]}).json()
    assert answer["continued"] and not tr(answer)["options"]
    assert tr(answer)["sources"][0]["code"] == "D100" and "缺少" in tr(answer)["summary"]
    a = ask(pair, TRIAL, answer["history_id"])
    r = tr(a)["options"][0]
    assert r["ok"] and r["finish"] == day(22) and r["project"] == day(38)
    assert r["start"] == day(5) and r["end"] == day(12)
    assert r["donor_before"] == day(22) and r["donor_after"] == day(24)
    assert r["guard"]["delayed"] == 1 and 24 < r["guard"]["rate"] <= 30
    assert "假设" in r["basis"] and tr(a)["milestone_count"] == 1
    b = ask(pair, "那只借5天呢？", a["history_id"])
    assert tr(b)["options"][0]["status"] == "目标仍晚"
    assert tr(ask(pair,"假设设备按时到场呢？",b["history_id"]))["options"] == []
    assert not tr(ask(pair,"按最新情况再算",a["history_id"]))["options"]
    assert not db.one(c, "SELECT * FROM logs") and not db.one(c,"SELECT * FROM gate_items")
    assert db.one(c, "SELECT orig_dur_d d FROM activities WHERE code='A100'")["d"] == 20


def test_cannot_sacrifice_another_milestone_or_project(pair):
    c = pair[0]
    h = ask(pair)["history_id"]
    c.execute("UPDATE activities SET early_start=?,early_finish=? WHERE code='M200'", (day(22), day(22)))
    item = tr(ask(pair, TRIAL, h))["options"][0]
    assert item["finish"] == day(22) and not item["ok"] and item["blocked"][0]["code"] == "M200"
    assert item["blocked"][0]["after"] == day(24)
    c.execute("DELETE FROM relations WHERE succ_code='M200'")
    c.execute("UPDATE activities SET orig_dur_d=12 WHERE code='X100'")
    item = tr(ask(pair, TRIAL.replace("24米","0米"), h))["options"][0]
    assert not item["ok"] and item["status"] == "全线推迟"


def test_auto_profiles_and_invalidation(pair):
    c = pair[0]
    history(pair)
    ans = ask(pair)
    row = tr(ans)["options"][0]
    assert (row["people"], row["machines"]) == (4, 1) and row["ok"] and "核定" in row["basis"]
    assert row["source_code"] == "D100" and "泵车" in row["basis"]
    assert not tr(ask(pair, "最多调3人1台", ans["history_id"]))["options"]
    c.execute("UPDATE logs SET status='returned' WHERE log_date=?", (day(-5),))
    assert not tr(ask(pair,"按最新情况再算",ans["history_id"]))["options"]


@pytest.mark.parametrize("change", ["trade", "machine", "status", "yesterday", "shared"])
def test_incompatible_profiles_cannot_supply_the_assumed_crew(pair, change):
    c = pair[0]
    history(pair)
    for item in db.all_(c, "SELECT id,content_json FROM logs WHERE log_date>=?", (day(-6),)):
        data = db.loads(item["content_json"], {})
        if change == "trade":
            data["labor"][0]["trade"] = "钢筋工"
        elif change == "machine":
            data["machinery"][0]["name"] = "挖机"
        elif change == "status":
            data["machinery"][0]["status"] = "维修"
        elif change == "yesterday":
            data["labor"][0]["sources"] = ["Y"]
        else:
            data["works"].append({"activity_code": "X100"})
        c.execute("UPDATE logs SET content_json=? WHERE id=?", (db.dumps(data),item["id"]))
    assert not tr(ask(pair))["options"]


def test_avoid_cross_scope_and_unavailable_sources(pair):
    c, u, iid, who = pair
    h = ask(pair)["history_id"]
    for q in [TRIAL.replace("D100","X100"), TRIAL.replace("D100","H100"), TRIAL.replace("24米","24方"),
              TRIAL.replace("8个","80个"), TRIAL.replace("4人","-4人"), TRIAL.replace("42米","24米")]:
        assert not tr(ask(pair,q,h))["options"]
    assert "node" not in ask(pair,"LOT2护坡节点资源调配",h)
    assert "node" not in node_advice.try_ask(c,{**u, "id":who},ASK,None,h,"ask","")
    assert node_advice.try_ask(c,{**u, "role":"safety_sup"},ASK,None,h,"ask","") is None
    assert node_advice.try_ask(c,u,"资源比选 A100，目标50米",None,h,"ask","") is None
    c.execute("UPDATE activities SET act_start=? WHERE code='D100'", (day(0),))
    assert not tr(ask(pair,TRIAL,h))["sources"]
    c.execute("UPDATE p6_imports SET is_current=0 WHERE id=?", (iid,))
    db.insert(c,"p6_imports",dict(project_id=u["project_id"], file_name="new.xer", sha256="fake2",
              data_date=day(0), is_current=1, imported_at=db.now_iso(), activity_count=0, relation_count=0))
    assert "换版" in ask(pair,ASK,h)["answer"]
