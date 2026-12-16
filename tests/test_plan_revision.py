"""计划换版与预检。仅使用程序生成的 XER。"""
from contextlib import closing
from hashlib import sha256

import pytest

from app import db
from app.services import p6, p6ext, plan_insight
from conftest import login, sample_xer
from test_plan_insight import DD1, DD2, make


def multi():
    return (sample_xer().decode()
            .replace("%T\tCALENDAR", "%R\t7\tOTHER-LOT\t2026-12-13 08:00\n%T\tCALENDAR")
            .replace("%T\tTASKPRED", "%R\t999\t7\tW7\t19\t33\tA1010\t其他项目同码桩基\tTT_Task\n%T\tTASKPRED")
            .encode())


def test_preview_is_read_only_and_smaller_project_can_be_chosen(env):
    raw = multi()
    files = {"file": ("two.xer", raw)}
    admin, pm = login("admin"), login("pm")
    for path in ("/api/p6/import", "/api/p6/preview"):
        assert pm.post(path, files=files).status_code == 403
        assert login("tech1").post(path, files=files).status_code == 403
    preview = admin.post("/api/p6/preview", files=files).json()
    assert preview["select"] and [(r["source_id"], r["tasks"]) for r in preview["projects"]] == [("1", 12), ("7", 1)]
    assert admin.post("/api/p6/import", files=files).status_code == 400
    assert admin.post("/api/p6/preview", files=files, data={"source_id": "8"}).status_code == 400
    review = admin.post("/api/p6/preview", files=files, data={"source_id": "7"}).json()
    assert review["missing_calendars"] == ["A1010"] and review["current_id"] == 0
    assert admin.get("/api/p6/imports").json() == []  # 取消无写入
    data = {"source_id": "7", "expected_sha": review["sha256"], "expected_current": 0}
    assert admin.post("/api/p6/import", files=files, data={**data, "expected_sha": "other"}).status_code == 409
    imp = admin.post("/api/p6/import", files=files, data=data).json()
    assert imp["activities"] == 1 and imp["source_id"] == "7"
    assert admin.post("/api/p6/import", files=files, data=data).status_code == 409
    with closing(db.connect()) as conn:
        assert p6.current_activities(conn, env["project_id"])[0]["name"] == "其他项目同码桩基"
        assert p6ext.ext_map(conn, imp["import_id"])["A1010"]["clndr_id"] == "19"
        assert p6ext.review(conn, imp["import_id"])["sha256"] == sha256(raw).hexdigest()


def test_same_day_revision_replaced_edge_and_old_name(env):
    pm = login("pm")
    raw = sample_xer().decode()
    new = raw.replace("3#墩桩基施工", "改型基础").replace("102\t101\tPR_FS", "102\t105\tPR_SS")
    with closing(db.connect()) as conn:
        pid, uid = env["project_id"], env["users"]["admin"]
        old, cur = [p6.import_schedule(conn, pid, uid, "plan.xer", data.encode())["import_id"] for data in (raw, new)]
        diff = plan_insight.compare(conn, pid)
        assert diff["same_date"] and diff["counts"]["relations_before"] == diff["counts"]["relations_after"] == 13
        assert [(e["action"], e["pred_code"], e["kind"], e["nodes"][0]["code"]) for e in diff["logic_changes"]] == [
            ("removed", "A1010", "FS", "M9000"), ("added", "A2010", "SS", "M9000")]
        assert pm.get("/api/plan/compare").json()["logic_changes"][0]["pred_short"] == "3#墩桩基施工"
        assert diff["identity_changes"][0]["code"] == "A1010" and plan_insight.productivity(conn, pid)["none"]
        conn.execute("UPDATE activities SET target_finish='2026-05-05' WHERE import_id=? AND code='A1010'", (old,))
        other = db.insert(conn, "projects", {"name": "合成第二项目", "code": "ZZ2", "created_at": db.now_iso()})
        hidden = p6.import_schedule(conn, other, uid, "test.xer", raw.encode())["import_id"]
    for path in ("/api/p6/activities", "/api/plan/gantt"):
        assert pm.get(path, params={"import_id": hidden}).status_code == 404
    a = pm.get("/api/p6/activities", params={"import_id": old, "code": "A1010"}).json()["items"][0]
    assert a["name"] == a["short_name"] == "3#墩桩基施工"
    assert a["level"] is a["plan_pct"] is a["log_pct"] is None
    assert pm.get("/api/plan/gantt", params={"import_id": old}).json()["baseline"]["A1010"][1] == "2026-05-05"
    assert pm.get("/api/plan/gantt", params={"import_id": cur}).json()["baseline"]["A1010"][1] != "2026-05-05"
    b = pm.get("/api/p6/activities", params={"import_id": cur, "code": "A1020"}).json()["items"][0]
    assert b["predecessors"][0]["pred_code"] == "A2010"


def test_duplicate_edges_and_missing_fields_are_not_valid_logic(env):
    raw = sample_xer().decode().replace("%E", "%R\t25\t102\t101\tPR_FS\t0\n%R\t26\t102\t105\t?\t0\n"
                                             "%R\t27\t102\t999\tPR_FS\t0\n%R\t28\t102\t104\tPR_SS\t\n%E")
    with closing(db.connect()) as conn:
        pid, uid = env["project_id"], env["users"]["admin"]
        imp = p6.import_schedule(conn, pid, uid, "test.xer", raw.encode())
        assert imp["unknown_relations"] == 2 and imp["unresolved_relations"] == 1 and imp["duplicate_relations"] == 1
        assert imp["relations"] == 14
        health = plan_insight.health(conn, pid)
        checks = {x["key"]: x for x in health["checks"]}
        assert len(checks) == 13 and health["duplicate_relations"] == 1
        assert checks["hard_cstr"]["level"] == "na"
        assert checks["non_fs"]["total"] == 13 and checks["non_fs"]["count"] == 0
        assert all(r["rule"] and r["why"] and (r["total"] or r["unavailable"]) for r in checks.values())


@pytest.mark.parametrize("problem", ["pct", "type", "identity", "calendar", "project"])
def test_productivity_does_not_use_incomparable_inputs(env, problem):
    with closing(db.connect()) as conn:
        pid, uid = env["project_id"], env["users"]["admin"]
        old = p6.import_schedule(conn, pid, uid, "a.xer", make(DD1))["import_id"]
        new = make(DD2)
        if problem == "type":
            new = new.replace(b"CP_Phys", b"CP_Drtn")
        if problem == "project":
            new = new.replace(b"PLAN-T", b"OTHER")
        current = p6.import_schedule(conn, pid, uid, "b.xer", new)["import_id"]
        if problem == "pct":
            conn.execute("UPDATE activities SET phys_pct=NULL WHERE import_id=? AND code='A200'", (old,))
        if problem == "calendar":
            conn.execute("DELETE FROM p6_calendars WHERE import_id=?", (current,))
        if problem == "identity":
            conn.execute("UPDATE activities SET task_id='999' WHERE import_id=? AND code='A200'", (old,))
        result = plan_insight.productivity(conn, pid)
        if problem == "project":
            assert result["none"] and plan_insight.compare(conn, pid)["none"]
        else:
            assert "A200" not in [row["code"] for row in result["rows"]]
            assert result["skipped"]["incomparable"] + result["skipped"]["no_calendar"] > 0


def test_overlapping_internal_ids_need_unambiguous_relations():
    with pytest.raises(p6.P6Error, match="重用作业编号"):
        p6.preview_schedule("multi.xer", multi().replace(b"999\t7", b"101\t7"), source_id="7")


def test_moved_milestone_earliest_change_is_not_actual_completion(env):
    with closing(db.connect()) as conn:
        pid, uid = env["project_id"], env["users"]["admin"]
        p6.import_schedule(conn, pid, uid, "base.xer", sample_xer())
        p6.import_schedule(conn, pid, uid, "later.xer", sample_xer(shift={"M9000": 5}))
        result = plan_insight.compare(conn, pid)
        m = next(x for x in result["milestones"] if x["code"] == "M9000")
        assert m["days"] == 5 and not m["done"] and m["target_before"] == m["target_after"]
        assert "最早日期调整" in m["basis"] and not result["logic_changes"]


def test_node_question_checks_batch_before_answer_and_again_before_history(env, monkeypatch):
    from app.services import node_advice

    pm = login("pm")
    uid, pid = env["users"]["admin"], env["project_id"]
    with closing(db.connect()) as conn:
        def publish(project=pid):
            return p6.import_schedule(conn, project, uid, "synthetic.xer", sample_xer())["import_id"]

        old, current = publish(), publish()
        other = db.insert(conn, "projects", {"name": "隔离项目", "code": "ALT", "created_at": db.now_iso()})
        hidden = publish(other)
        original = node_advice.try_ask
        calls = []

        def switched(*args):
            calls.append(1)
            answer = original(*args)
            publish()
            return answer

        monkeypatch.setattr(node_advice, "try_ask", switched)
        data = {"question": "M9000 节点怎么保住？", "plan_batch": current}
        assert login("tech1").post("/api/ask", json=data).status_code == 403
        for batch in (old, hidden, current):
            response = pm.post("/api/ask", json={**data, "plan_batch": batch})
            assert response.status_code == 409 and "换版" in response.json()["detail"]
        assert calls == [1]
        assert not db.one(conn, "SELECT 1 FROM ask_history WHERE project_id=?", (pid,))
        assert not db.one(conn, "SELECT 1 FROM events WHERE kind='qa.ask' AND project_id=?", (pid,))


@pytest.mark.parametrize("kind,field", [("TT_Mile", "start"), ("TT_FinMile", "finish")])
def test_node_dates_use_separate_fields_and_same_identity(env, kind, field):
    pm = login("pm")
    uid, pid = env["users"]["admin"], env["project_id"]
    with closing(db.connect()) as conn:
        def compare():
            data = {"question": "M9000 这个节点为什么改变？与上一版相比，目标和最早日期各变了几天？"}
            response = pm.post("/api/ask", json=data)
            assert response.status_code == 200
            return response.json()["answer"]

        def publish(name, shift):
            raw = sample_xer(shift={"M9000": shift}).replace(b"TT_Mile", kind.encode())
            return p6.import_schedule(conn, pid, uid, name, raw)["import_id"]

        publish("a.xer", 0)
        assert "只有一期" in compare()
        current = publish("b.xer", 5)
        answer = compare()
        assert "同日修订" in answer and "推迟 5 天" in answer and "不变（0 天）" in answer
        sql = "UPDATE activities SET {} WHERE import_id=? AND code='M9000'"
        conn.execute(sql.format(f"target_{field}=date(target_{field},'-3 day'),act_{field}=early_{field}"), (current,))
        answer = compare()
        assert "提前 3 天" in answer and "推迟 5 天" in answer and "实际日期记录变化" in answer
        conn.execute(sql.format(f"act_{field}=NULL,target_{field}=NULL"), (current,))
        answer = compare()
        assert "日期缺失" in answer and "目标日期变化" not in answer and "推迟 5 天" in answer
        conn.execute(sql.format("name='另一座桥'"), (current,))
        answer = compare()
        assert "同码作业身份变化" in answer and "推迟" not in answer
