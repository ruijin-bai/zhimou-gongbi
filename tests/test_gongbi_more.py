"""工笔文书增补类型：例会底稿、三周滚动计划、月度复盘。表格数字由程序填，规则版只拼事实，数字守卫通过；不写人名、产值。离线模拟模型，合成数据。"""
from datetime import date, timedelta

from conftest import TODAY, login
from test_site import D, _world

from app import db as dbmod
from app.ai import docs_registry as reg
from app.services import gongbi_docs as gd  # noqa: F401  注册增补类型
from app.services import gongbi_more as gm


def _meeting(env, items):
    conn = dbmod.connect()
    pid = env["project_id"]
    mid = dbmod.insert(conn, "meetings", {"project_id": pid, "title": "第 12 周生产例会", "meeting_date": D(7), "created_at": dbmod.now_iso(), "confirmed_at": dbmod.now_iso()})
    for text, owner, due, status in items:
        dbmod.insert(conn, "meeting_items", {"project_id": pid, "meeting_id": mid, "text": text, "owner_id": env["users"][owner], "due_date": due, "status": status,
                                             "created_at": dbmod.now_iso()})
    conn.close()


def _draft(c, kind, ref=None):
    r = c.post("/api/gongbi/docs", json={"kind": kind, "ref": ref or TODAY.isoformat()})
    assert r.status_code == 200, r.text
    return r.json()


def test_types_listed_with_roles(env):
    _world(env)
    kinds = {t["kind"]: t for t in login("pm").get("/api/gongbi/types").json()["types"]}
    for k, g in (("meeting_pack", "例会"), ("three_week_plan", "例会"), ("monthly_review", "分析")):
        assert k in kinds and kinds[k]["group"] == g and kinds[k]["can_draft"]
    # RJ 10-10：工笔文书按用途分四个同级分区，每种文书只属于其中一个
    assert {t["group"] for t in kinds.values()} == {"报表", "函件", "例会", "分析"}


def test_meeting_pack_first_section_is_last_actions(env):
    _world(env)
    _meeting(env, [("请甲分包周五前补齐 3#墩钢筋", "tech1", D(2), "open"), ("路基排水沟清理", "tech2", D(9), "done"), ("提交吊装方案", "tech1", D(-3), "open")])
    d = _draft(login("pm"), "meeting_pack")
    assert d["template"]["sections"][0]["key"] == "actions"
    assert d["narrative"]["actions"].startswith(f"上次例会（{D(7)}）行动项 3 项，已完成 1 项，未完成 1 项，超期 1 项")
    rows = d["tables"]["actions"]["rows"]
    assert [r[4] for r in rows] == ["超期", "已完成", "未完成"]
    assert all("张工" not in str(x) and "李工" not in str(x) for r in rows for x in r)   # 不写人名，写单位/岗位
    assert "甲" in rows[0][2]
    # 未闭环高风险隐患（world 里 3#墩临边）进入底稿
    assert any("临边" in r[2] for r in d["tables"]["hazards"]["rows"])
    assert d["check"] == []          # 规则版只拼事实，数字守卫通过
    assert "建议本次议题" in d["template"]["sections"][-1]["title"] and d["narrative"]["topics"]


def test_meeting_pack_without_previous_meeting(env):
    _world(env)
    d = _draft(login("pm"), "meeting_pack")
    assert "还没有已确认的例会纪要" in d["narrative"]["actions"] and d["tables"].get("actions", {"rows": []})["rows"] == []


def test_three_week_plan(env):
    _world(env)
    d = _draft(login("pm"), "three_week_plan")
    start = TODAY - timedelta(days=TODAY.weekday())
    assert d["period_start"] == start.isoformat() and d["period_end"] == (start + timedelta(days=20)).isoformat()
    names = [r[0] for r in d["tables"]["summary"]["rows"]]   # 作业栏显示中文简称（app/services/act_names.py）
    assert "3#墩承台钢筋绑扎" in names and "开工" not in names          # 里程碑不列
    assert "参考推演" in d["narrative"]["summary"] and d["narrative"]["en_summary"].startswith("Three-week look-ahead")
    assert d["check"] == []


def test_three_week_confirmation_rechecks_import(env):
    from conftest import sample_xer
    from app.services import p6
    _world(env)
    pm = login("pm")
    d = _draft(pm, "three_week_plan")
    conn = dbmod.connect()
    p6.import_schedule(conn, env["project_id"], env["users"]["eng"], "revision.xer", sample_xer())
    conn.close()
    r = pm.put(f"/api/gongbi/docs/{d['id']}", json={"narrative": d["narrative"], "confirm": True})
    assert r.status_code == 400 and "重新起草" in r.text


def test_three_week_plan_needs_p6(env):
    r = login("pm").post("/api/gongbi/docs", json={"kind": "three_week_plan", "ref": TODAY.isoformat()})
    assert r.status_code in (400, 422) and "P6" in r.text


def test_three_week_day_selects_window_not_forecast_origin(env):
    _world(env)
    pm = login("pm")
    monday = TODAY - timedelta(days=TODAY.weekday())
    for first in (monday, monday + timedelta(days=7)):
        a, b = [_draft(pm, "three_week_plan", (first + timedelta(days=i)).isoformat()) for i in (0, 6)]
        assert a["period_start"] == b["period_start"] == first.isoformat()
        assert a["tables"] == b["tables"] and a["narrative"] == b["narrative"]
        assert f"推演基准日为 {TODAY.isoformat()}" in a["narrative"]["summary"]
        assert f"as of {TODAY.isoformat()}" in a["narrative"]["en_summary"]
        assert pm.put(f"/api/gongbi/docs/{a['id']}", json={"confirm": True, "verified": a["check"]}).is_success


def test_review_preserves_period_end_before_resolution_and_reopening(env):
    from app.services import findings
    _world(env)
    c, pid = dbmod.connect(), env["project_id"]
    prev = (TODAY.replace(day=1) - timedelta(days=1)).isoformat()
    at = prev + "T09:00:00"
    ids = []
    for i in range(2):
        fid = findings.create(c, pid, "quality", "reported", "high", "合成检查", {"category": "钢筋"},
                              fingerprint=f"cross:{i}", due_days=2)
        c.execute("UPDATE findings SET confirmed_at=?,created_at=? WHERE id=?", (at, at, fid))
        ids.append(fid)
    c.execute("UPDATE findings SET status='resolved',resolved_at=? WHERE id=?", (prev + "T11:00:00", ids[1]))
    dbmod.insert(c, "audit", dict(action="finding.resolved", target=f"finding:{ids[1]}", created_at=prev+"T11:00:00"))
    user = {"project_id":pid}
    old = gm.review_facts(c, user, "monthly_review", prev)
    c.execute("UPDATE findings SET status='resolved',resolved_at=? WHERE id=?", (D(0), ids[0]))
    c.execute("UPDATE findings SET status='open',resolved_at=NULL,feedback_at=? WHERE id=?", (D(0), ids[1]))
    dbmod.insert(c, "audit", dict(action="finding.open", target=f"finding:{ids[1]}", created_at=D(0)))
    assert old["closed"] == old["still_open"]["n"] == 1
    assert gm.review_facts(c, user, "monthly_review", prev) == old
    assert gm.review_facts(c, user, "monthly_review", D(0))["closed"] == 1
    c.close()


def _followup_case(env, c):
    from app.services import p6
    pid, users = env["project_id"], env["users"]
    bid = p6.current_import(c, pid)["id"]
    first = TODAY.replace(day=1)
    prev = (first - timedelta(days=1)).isoformat()
    this = TODAY.isoformat()
    c.execute("UPDATE p6_imports SET imported_at=?,data_date=? WHERE id=?", (prev,prev,bid))
    private = "合成私密备注"
    mid = dbmod.insert(c, "meetings", dict(project_id=pid, title=private, meeting_date=prev, created_at=prev, confirmed_at=prev))
    item = dbmod.insert(c, "meeting_items", dict(project_id=pid, meeting_id=mid, text=private, owner_id=users["eng"],
                                              due_date=prev, created_at=prev))
    case = dbmod.insert(c, "recovery_cases", dict(project_id=pid, batch=bid, source_hid=1, plan="revision",
               fingerprint="test-mr", measures_json=dbmod.dumps([dict(activity_code="A1010", action=private)]),
               created_by=users["pm"], created_at=prev))
    dbmod.insert(c, "recovery_trials", dict(case_id=case, basis="A", feedback="B",
             summary_json=dbmod.dumps({"project":{"after":D(-14)}})))
    dbmod.insert(c, "recovery_links", dict(case_id=case, item_id=item, owner_id=users["eng"], owner=private, due=prev,
             linked_at=prev, actor=users["pm"], decision=private, ack_at=prev, executed_at=this, execution=private))
    for i, kind in enumerate(("ineffective", "missing", "effective", "available")):
        dbmod.insert(c, "recovery_experience", dict(case_id=case, kind=kind, day=this, code="A1010", reason="",
                 resource={1:"人员", 3:"设备"}.get(i, ""), evidence=private, actor=users["eng"], actor_role="eng_sup",
                 created_at=D(-1) if i==2 else this))
    aid = dbmod.insert(c, "alerts", dict(project_id=pid, import_id=bid, fingerprint="followup", activity_code="A1010",
             activity_name="作业", level="red", rule="behind", title=private, first_detected=prev, last_detected=this,
             as_of=this, status="confirmed", feedback_at=prev, detail_json=dbmod.dumps({"slip_days":99})))
    did = dbmod.insert(c, "alert_decisions", dict(project_id=pid, alert_id=aid, decision="adopt", level_at="red",
             slip_at=4, decided_by=users["pm"], decided_at=prev+"T14:00:00", note=private))
    dbmod.insert(c, "crash_snapshots", dict(decision_id=did, plan_json=dbmod.dumps({
             "verified":{"import_id":bid, "project_finish":{"after":D(-10)}}, "diagnosis":private})))
    for i in (1, 2):
        row = dict(code="A1010", kind="activity", predicted=True, reason="", alerts=[aid], projected=first.isoformat() if i==1 else D(-2))
        dbmod.insert(c, "warning_checks", dict(project_id=pid, import_id=bid, judge_date=prev,
                  created_at=prev+f"T1{i}:00:00", signature=f"case{i}", evidence_json=dbmod.dumps({"rows":[row]})))
    log_id = dbmod.insert(c, "logs", dict(project_id=pid, author_id=users["pm"], status="approved", log_date=this,
                    started_at=this, submitted_at=this, reviewed_at=this, reviewed_by=users["eng"]))
    dbmod.insert(c, "log_plan_basis", dict(log_id=log_id, import_id=bid))
    dbmod.insert(c, "log_progress", dict(project_id=pid, log_id=log_id, log_date=this, activity_code="A1010", pct=72))
    return case, item, aid, did, log_id


def test_review_frozen_source_numbers_no_private_notes_or_cross_batch(env):
    from conftest import sample_xer
    from app.services import p6
    import io
    from docx import Document
    _world(env)
    c, pm = dbmod.connect(), login("pm")
    case, item, aid, did, log_id = _followup_case(env, c)
    d = _draft(pm, "monthly_review")
    url = f"/api/gongbi/docs/{d['id']}"
    track, alert = d["tables"]["summary"]["rows"]
    assert f"复盘#{case}" in track[0] and f"行动项#{item}" in track[1]
    assert "晚于限期" in track[3] and "未达预期" in track[3] and "资源未落实" in track[3] and "重新会审" in track[4]
    assert "现场核实有效" not in track[3] and "合成私密备注" not in str(d)
    assert f"W{aid}" in alert[0] and f"决定#{did}" in alert[1]
    assert f"作业预计 {TODAY.replace(day=1)}" in alert[2] and "滞后 4 天" in alert[2] and D(-10) in alert[2]
    assert f"72% L{log_id}" in alert[3] and "原因待核" in alert[4]
    assert "合成私密备注" not in dbmod.one(c, "SELECT facts_json FROM gongbi_docs WHERE id=?", (d["id"],))["facts_json"]
    assert pm.put(url, json={"confirm": True,"verified": d["check"]}).is_success
    doc = Document(io.BytesIO(login("boss").get(url+"/docx").content))
    assert "未达预期" in doc.tables[0].rows[1].cells[3].text
    draft = _draft(pm, "monthly_review")
    c.execute("UPDATE recovery_experience SET revoked_at=? WHERE case_id=? AND kind='ineffective'", (D(0), case))
    c.execute("UPDATE logs SET status='returned' WHERE id=?", (log_id,))
    assert pm.put(f"/api/gongbi/docs/{draft['id']}", json={"confirm":True,"verified":draft["check"]}).status_code==400
    fresh = _draft(pm, "monthly_review")
    assert "未达预期" not in str(fresh["tables"]) and "缺本月同批已核进度" in str(fresh["tables"])
    p6.import_schedule(c, env["project_id"], env["users"]["eng"], "revision.xer", sample_xer())
    assert "summary" not in _draft(pm, "monthly_review")["tables"]
    assert pm.get(url).json()["tables"] == d["tables"]
    c.close()


def test_review_prior_alert_feedback_and_conflicting_progress(env):
    _world(env)
    c, pid = dbmod.connect(), env["project_id"]
    _, _, aid, _, lid = _followup_case(env, c)
    first = TODAY.replace(day=1)
    prev = (first - timedelta(days=1)).isoformat()
    old = gm.review_facts(c, {"project_id":pid}, "monthly_review", prev)
    dbmod.insert(c, "audit", dict(action="alert.feedback", target=f"alert:{aid}", detail="confirmed", created_at=prev))
    c.execute("UPDATE alerts SET status='closed',feedback_at=? WHERE id=?", (D(0), aid))
    assert old["alerts"]["confirmed"] == 1
    assert gm.review_facts(c, {"project_id":pid}, "monthly_review", prev) == old
    dbmod.insert(c, "log_progress", dict(project_id=pid,log_id=lid,log_date=D(0),activity_code="A1010",pct=61))
    fresh = _draft(login("pm"), "monthly_review")
    assert "同日进度冲突" in fresh["tables"]["summary"]["rows"][1][3]
    assert "72%" not in str(fresh["tables"])
    c.close()


def test_monthly_review_counts_closed_items(env):
    _world(env)
    conn = dbmod.connect()
    now = dbmod.now_iso()
    from app.services import findings as find_svc
    for i in range(4):
        fid = find_svc.create(conn, env["project_id"], "safety", "hazard", "medium", f"未系安全带 {i}", {"category": "高处作业", "measure": "现场教育并补系安全带"},
                              fingerprint=f"t:mr{i}", due_days=2)
        conn.execute("UPDATE findings SET status='resolved', confirmed_at=created_at, resolved_at=? WHERE id=?", (now if i < 3 else (TODAY+timedelta(days=1)).isoformat(), fid))
    conn.close()
    d = _draft(login("pm"), "monthly_review")
    assert d["period_end"] == TODAY.isoformat()
    assert d["period_start"] == TODAY.replace(day=1).isoformat()
    row = next(r for r in d["tables"]["top"]["rows"] if r[0] == "安全·高处作业")
    assert row[1] == 3
    assert "安全·高处作业 3 次" in d["narrative"]["repeat"]
    assert d["narrative"]["lessons"] and "现场教育并补系安全带" in d["narrative"]["lessons"][0]
    assert d["check"] == []
    # 确认后，经验条目可供问工笔引用
    pm = login("pm")
    assert pm.put(f"/api/gongbi/docs/{d['id']}", json={"narrative": d["narrative"], "confirm": True}).status_code == 200
    conn = dbmod.connect()
    got = gm.lessons(conn, env["project_id"])
    conn.close()
    assert got and got[0].startswith(f"[月度复盘 {TODAY.isoformat()[:7]}]")


def test_number_guard_falls_back_per_section(env, monkeypatch):
    _world(env)
    _meeting(env, [("补齐钢筋", "tech1", D(2), "open")])
    pm_user = {"id": env["users"]["pm"], "project_id": env["project_id"], "role": "manager"}
    conn = dbmod.connect()
    facts = gm.meeting_facts(conn, pm_user, "meeting_pack", TODAY.isoformat())
    conn.close()
    bad = {**gm.meeting_rule("meeting_pack", facts), "opening": "本周有 99 项重点。"}
    nar, issues, back = gd.finalize("meeting_pack", bad, facts, ai=True)
    assert back == ["opening"] and "99" not in nar["opening"] and issues == []
    assert reg.facts_text("meeting_pack", facts).startswith("【统计事实】")


def test_docx_export(env):
    _world(env)
    pm = login("pm")
    d = _draft(pm, "three_week_plan")
    r = pm.get(f"/api/gongbi/docs/{d['id']}/docx")
    assert r.status_code == 200 and r.content[:2] == b"PK"


def test_roles(env):
    _world(env)
    assert login("tech1").post("/api/gongbi/docs", json={"kind": "meeting_pack", "ref": date.today().isoformat()}).status_code == 403
