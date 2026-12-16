"""参赛版端到端走查（2026-10-18）发现的断点回归：催办时区、记录节奏、放行/隐蔽验收匹配、产值单位、简报与周确认在 AI 不可用时的降级、
项目经理问答口径、扫码上报待认领、领导只看已发布、条款检索等。"""
from contextlib import closing
from datetime import datetime, timedelta
from types import SimpleNamespace

from conftest import login
from test_roles import _add, _team

from app import db as dbmod
from app.ai import log_agent
from app.ai.client import AIError
from app.services import brief as brief_svc
from app.services import conceal as conceal_svc
from app.services import contract_kb
from app.services import findings as find_svc
from app.services import gate as gate_svc
from app.services import logs as log_svc
from app.services import nudge as nudge_svc
from app.services.p6ext import norm_unit


def test_nudge_run_accepts_timezone_aware_sent_at(env):
    """导入/仿真数据的 nudge_log.sent_at 带时区（+01:00），与程序写的本地时间混在一起时不能 500。"""
    _team(env)
    conn = dbmod.connect()
    conn.execute("UPDATE projects SET config_json='{\"cadence\":\"day\",\"nudge\":{\"sources\":{\"logs\":false}}}'")
    fid = find_svc.create(conn, env["project_id"], "safety", "hazard", "high", "临边防护缺失", {}, fingerprint="tz", assignee_id=env["users"]["tech1"], due_days=-3)
    conn.execute("UPDATE findings SET confirmed_at=created_at WHERE id=?", (fid,))
    now = datetime.now().replace(hour=10, minute=0, second=0, microsecond=0)   # 避开 21:00–07:00 静默时段，结果不随运行时刻变化
    sent = (now - timedelta(hours=30)).astimezone().isoformat(timespec="seconds")
    assert "+" in sent or "-" in sent[19:]
    conn.execute("INSERT INTO nudge_log (project_id, obj_type, obj_key, stage, to_user_id, status, subject, status_text, owner_id, area, link, sent_at) "
                 "VALUES (?,?,?,?,?,'sent','s','t',?,?,?,?)", (env["project_id"], "finding", str(fid), 1, env["users"]["tech1"], env["users"]["tech1"], "safety", f"finding?id={fid}", sent))
    rep = nudge_svc.run_project(conn, env["project_id"], now=now, dry=True)
    conn.close()
    assert [s["stage"] for s in rep["sent"]] == [2]


def test_manager_owned_item_is_not_escalated_to_supervisors(env):
    _team(env)
    users = {u: {"id": env["users"][u], "role": r, "company": c} for u, r, c in
             (("pm", "manager", ""), ("eng", "eng_sup", ""), ("ss", "safety_sup", ""))}
    t = {"owner_id": env["users"]["pm"], "area": "action", "type": "action", "level": "medium", "kind": ""}
    by_id = {v["id"]: v for v in users.values()}
    for stage in (3, 4):
        r, why = nudge_svc._recipients(stage, t, by_id)
        assert r == [] and "项目经理" in why


def test_cadence_weekly_alias_is_week_mode():
    assert log_svc.cadence_of({"cadence": "weekly"}) == "week"
    assert log_svc.cadence_of({}) == "week"
    assert log_svc.cadence_of({"cadence": "day"}) == "day"


def test_gate_rebar_not_satisfied_by_other_template():
    ctx = SimpleNamespace(conceal={"A1": [{"template_key": "foundation_pit", "part": "涵洞", "status": "passed", "inspection_date": "2026-10-01"}]})
    assert gate_svc.chk_conceal(ctx, {"code": "A1"}, "rebar")["state"] != "ok"
    ctx.conceal["A1"].append({"template_key": "rebar", "part": "涵洞", "status": "passed", "inspection_date": "2026-10-02"})
    assert gate_svc.chk_conceal(ctx, {"code": "A1"}, "rebar")["state"] == "ok"


def test_conceal_record_linked_to_activity_does_not_cover_sibling(env):
    from test_conceal import _new, _up

    pm = login("pm")
    pid = env["project_id"]

    def ready(k):
        record = _new(pm, "foundation_pit", "涵洞", None)
        rid = record["id"]
        for i, shot in enumerate(record["template"]["shots"]):
            _up(pm, rid, shot=shot["key"], place="涵洞", color=(45 + i * 25, k, 120))
        assert pm.put(f"/api/conceal/{rid}/fields", json={"fields": {
            "elev": {"value": 10}, "strata": {"value": "合成试样"}}}).is_success
        response = pm.post(f"/api/conceal/{rid}/ready", json={})
        assert response.is_success and response.json()["status"] == "ready", response.text
        return rid

    with closing(dbmod.connect()) as conn:
        dbmod.insert(conn, "conceal_records", {"project_id": pid, "activity_code": "CUL001", "part": "涵洞",
            "template_key": "foundation_pit", "status": "ready", "created_at": dbmod.now_iso()})
        assert not conceal_svc.covered(conn, pid, activity_code="CUL001")
        rid = ready(40)
        conn.execute("UPDATE conceal_records SET activity_code='CUL001' WHERE id=?", (rid,))
        assert conceal_svc.covered(conn, pid, activity_code="CUL001")
        assert not conceal_svc.covered(conn, pid, activity_code="CUL002", part="涵洞")
        ready(60)
        assert conceal_svc.covered(conn, pid, activity_code="CUL002", part="涵洞")


def test_output_unit_aliases():
    assert norm_unit("m³") == norm_unit("M3") == norm_unit("方") == norm_unit("立方米") == "m3"
    assert norm_unit("㎡") == norm_unit("平方米") == "m2"


def test_contract_terms_extract_chinese_clause_number():
    assert "20" in contract_kb._terms("第20条怎么规定")[0]
    assert "12.3" in contract_kb._terms("第12.3款")[0]


def test_pm_ask_scope_refuses_colloquial_log_questions():
    for q in ("谁没有提交周确认", "哪些人没交周确认", "谁没写日志", "本周日志交了多少份", "预审结果怎么样", "日志评分多少", "周确认完成情况"):
        assert not brief_svc.ask_scope_ok(q), q
    for q in ("本月产值多少", "关键路径哪些作业滞后", "CH1+500 沟槽隐患整改了吗"):
        assert brief_svc.ask_scope_ok(q), q


def test_brief_refresh_with_ai_unavailable_keeps_todays_brief(env, monkeypatch):
    conn = dbmod.connect()
    first = brief_svc.generate(conn, env["project_id"], None)
    assert first["headline"] and not first["headline"].startswith("简报Agent暂不可用")

    def boom(*a, **k):
        raise AIError("系统管理员已暂停 AI 调用")
    monkeypatch.setattr(brief_svc.F, "guarded", boom)
    again = brief_svc.generate(conn, env["project_id"], None)
    assert again["headline"] == first["headline"] and "保留今日已有简报" in again["note"]
    assert not brief_svc.latest(conn, env["project_id"])["headline"].startswith("简报Agent暂不可用")
    conn.close()


def test_week_rule_summary_keeps_unknown_quantity_unknown():
    ctx = {"days": [{"ref": "D1", "date": "2026-10-05", "summary": "路面摊铺", "content": {"works": [], "issues": []}}],
           "sums": {"PAV001": {"qty": None, "unit": "", "last_pct": 40.0, "days": 1, "refs": ["D1"]}},
           "activities": [], "week_start": "2026-10-05", "week_end": "2026-10-11", "labor_avg": {}, "mach_avg": {}}
    out = log_agent.rule_week(ctx, "系统管理员已暂停 AI 调用")
    assert out["summary"].startswith("规则汇总") and out["progress"][0]["qty"] is None and out["tomorrow"] == []


def test_leader_cannot_download_draft_report(env):
    _add(env, "boss", "leader", "领导")
    conn = dbmod.connect()
    rid = dbmod.insert(conn, "reports", {"project_id": env["project_id"], "kind": "week", "period_start": "2026-10-05", "period_end": "2026-10-11",
                                         "status": "draft", "facts_json": "{}", "narrative_json": "{}", "created_at": dbmod.now_iso()})
    conn.close()
    assert login("boss").get(f"/api/reports/{rid}/docx").status_code == 404


# ============================================================================ RJ 10-18 拍板后的改动

def test_sub_cannot_close_quality_issue_only_report_for_review(env):
    _team(env)
    conn = dbmod.connect()
    q = find_svc.create(conn, env["project_id"], "quality", "reported", "medium", "钢筋保护层不足", {}, fingerprint="q1", assignee_id=env["users"]["tech1"], due_days=3)
    qc = find_svc.create(conn, env["project_id"], "quality", "qc_reminder", "low", "开工前质控点", {}, fingerprint="qc1", assignee_id=env["users"]["tech1"], due_days=3)
    conn.execute("UPDATE findings SET confirmed_at=created_at")
    conn.close()
    tech = login("tech1")
    assert tech.post(f"/api/findings/{q}/status", json={"status": "resolved"}).status_code == 400
    assert tech.post(f"/api/findings/{qc}/status", json={"revision": tech.get(f"/api/findings/{qc}").json()["revision"], "status": "resolved"}).status_code == 200      # 质控提醒可自己勾选完成
    r = tech.post(f"/api/findings/{q}/status", json={"revision": tech.get(f"/api/findings/{q}").json()["revision"], "status": "rectifying", "note": "已补垫块"})
    assert r.status_code == 200 and r.json()["status"] == "rectifying"
    eng = login("eng")
    todo = eng.get("/api/todo").json()["items"]
    it = next(i for i in todo if i["id"] == f"quality:{q}")
    assert [b["label"] for b in it["quick"]] == ["确认闭环", "退回重改"]
    assert any("质量整改待复核" in n["title"] for n in eng.get("/api/notifications").json())
    assert eng.post(f"/api/findings/{q}/status", json={"revision": eng.get(f"/api/findings/{q}").json()["revision"], "status": "resolved"}).json()["status"] == "resolved"


def test_pm_todo_lists_docs_waiting_for_confirmation(env):
    _team(env)
    conn = dbmod.connect()
    for i, ref in enumerate(("a", "a", "b")):   # 同一对象两版只列最新一版
        dbmod.insert(conn, "gongbi_docs", {"project_id": env["project_id"], "kind": "letter_to_sub", "ref": ref, "title": f"致分包函 {ref}{i}", "lang": "zh",
                                            "facts_json": "{}", "narrative_json": "{}", "status": "draft", "created_at": dbmod.now_iso()})
    conn.close()
    items = [i for i in login("pm").get("/api/todo").json()["items"] if i["source"] == "doc_confirm"]
    assert sorted(i["title"] for i in items) == ["致分包函 a1", "致分包函 b2"]
    assert items[0]["action_route"].startswith("reports?kind=letter_to_sub&doc=")


def test_superseded_draft_report_is_history_not_todo(env):
    _team(env)
    conn = dbmod.connect()
    ids = [dbmod.insert(conn, "reports", {"project_id": env["project_id"], "kind": "week", "period_start": "2026-09-28", "period_end": "2026-10-04",
                                          "status": "draft", "facts_json": "{}", "narrative_json": "{}", "created_at": dbmod.now_iso()}) for _ in range(2)]
    conn.close()
    pm = login("pm")
    todo = [i for i in pm.get("/api/todo").json()["items"] if i["source"] == "report"]
    assert [i["id"] for i in todo] == [f"report:{ids[1]}"]
    lst = {r["id"]: r for r in pm.get("/api/reports").json()}
    assert lst[ids[0]]["superseded"] and not lst[ids[1]]["superseded"]
    assert pm.put(f"/api/reports/{ids[0]}", json={"narrative": {}, "status": "published"}).status_code == 400


def test_gate_material_retest_partitioned_by_unit():
    ctx = SimpleNamespace(batches=[{"id": 1, "category": "rebar", "name": "HRB400", "retest_status": "pending"}],
                          batch_units={1: {"甲"}}, act_units=lambda act: {"乙"})
    act = {"code": "B1", "name": "承台钢筋绑扎", "wbs_path": ""}
    assert gate_svc.chk_material(ctx, act, "rebar_form")["state"] != "missing"       # 甲单位待复试的钢筋不影响乙单位的作业
    ctx.act_units = lambda act: {"甲"}
    assert gate_svc.chk_material(ctx, act, "rebar_form")["state"] == "missing"
    ctx.batch_units = {}                                                               # 港湾入账、不归单位的批次全项目通用
    ctx.act_units = lambda act: {"乙"}
    assert gate_svc.chk_material(ctx, act, "rebar_form")["state"] == "missing"


# ============================================================================ 生产库副本复测（10-18 第二轮）发现的问题

def test_gap_text_strips_done_tail():
    t = gate_svc.gap_text(["前道工序已完成并验收", "材料已到场（需复试的复试合格）"], 2, 3)
    assert t == "缺 2 项：前道工序、材料（需复试的复试合格）；另 3 项待现场确认"


def test_more_line_does_not_double_measure_word():
    from app.services import todo as todo_svc
    rows = [{"id": f"x:{i}", "title": "t", "action_route": "", "tone": "", "due": ""} for i in range(10)]
    assert todo_svc._cap(rows, "crash", 10, "条已确认红色预警", "r", "progress")[-1]["title"] == "另有 2 条已确认红色预警"
    assert todo_svc._cap(rows, "doc_confirm", 10, "文书待确认", "r", "report")[-1]["title"] == "另有 2 项文书待确认"


def test_qc_reminder_escalation_stops_at_eng_sup(env):
    _team(env)
    by_id = {env["users"][u]: {"id": env["users"][u], "role": r, "company": c} for u, r, c in (("pm", "manager", ""), ("eng", "eng_sup", ""), ("tech1", "tech", "甲"))}
    t = {"owner_id": env["users"]["tech1"], "area": "quality", "type": "finding", "level": "info", "kind": "qc_reminder", "agent": "quality"}
    r, why = nudge_svc._recipients(4, t, by_id)
    assert r == [] and "工程主管" in why


def test_gate_owner_must_be_able_to_open_activity():
    act = {"code": "CON-1110", "wbs_path": "道路/路基", "name": "路基填筑"}
    assert gate_svc._owner_ok({"role": "eng_sup", "wbs_scope": ""}, act)
    assert gate_svc._owner_ok({"role": "tech", "wbs_scope": "路基"}, act)
    assert not gate_svc._owner_ok({"role": "tech", "wbs_scope": "桥梁"}, act)
    assert not gate_svc._owner_ok({"role": "sub_safety", "wbs_scope": ""}, act)


def test_sub_safety_sees_quality_item_assigned_to_self(env):
    _team(env)
    conn = dbmod.connect()
    fid = find_svc.create(conn, env["project_id"], "quality", "qc_reminder", "low", "开工前质控点", {}, fingerprint="qcsa", assignee_id=env["users"]["sa_a"], due_days=-1)
    conn.execute("UPDATE findings SET confirmed_at=created_at")
    conn.close()
    assert any(i["id"] == f"qc:{fid}" for i in login("sa_a").get("/api/todo").json()["items"])
