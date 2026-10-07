"""T05：各岗位首页统一待办队列（GET /api/todo）。

- 每个来源至少生成一条条目；
- 角色过滤：分包只见本单位，项目经理不出现日志预审/缺报/数据缺口/产值类条目，领导/管理员只读无待办；
- AI 候选隐患是待办来源之一（唯一展示位），确认后条目消失；扫码待认领与候选是同一件事时只出一条；
- 空库返回带按钮的引导，不是一片“暂无”。
"""
import json
from contextlib import closing
from datetime import date, timedelta

import pytest
from conftest import PW, TODAY, jpeg, login, sample_xer
from test_roles import _add, _team

from app import db as dbmod
from app.services import brief
from app.services import findings as F
from app.services import quick as quick_svc
from app.services import todo as todo_svc

PM_BAD = brief._OUT_OF_SCOPE


def _get(c):
    r = c.get("/api/todo")
    assert r.status_code == 200, r.text
    return r.json()


def _src(d, source):
    return [i for i in d["items"] if i["source"] == source]


def _sources(d):
    return {i["source"] for i in d["items"]}


def _snap(c, color=(200, 50, 50)):
    c.post("/api/media", data={"purpose": "safety"}, files=[("files", ("hz.jpg", jpeg(color), "image/jpeg"))])


def _finding(env, title, *, agent="safety", level="high", kind="hazard", assignee="tech1", due_days=3, status="open", confirmed=True):
    with closing(dbmod.connect()) as conn:
        fid = F.create(conn, env["project_id"], agent, kind, level, title, {"measure": "按方案整改", "category": "高处作业"},
                       assignee_id=env["users"][assignee] if assignee else None, due_days=due_days, confirmed_by=env["users"]["ss"] if confirmed else None,
                       candidate=not confirmed)
        if status != "open":
            conn.execute("UPDATE findings SET status=? WHERE id=?", (status, fid))
        return fid


@pytest.fixture()
def world(env):
    """甲/乙两个分包单位 + 港湾岗位 + P6 计划 + 各来源的原始记录。"""
    _team(env)
    _add(env, "lead", "leader", "公司领导")
    eng = login("eng")
    assert eng.post("/api/p6/import", files={"file": ("plan.xer", sample_xer(), "application/octet-stream")}).status_code == 200
    assert eng.post("/api/quality/reminders").status_code == 200       # 质控提醒 → 技术员的“质控待执行”
    pid = env["project_id"]
    u = env["users"]
    _snap(login("tech1"))                                                # AI 候选隐患（甲单位）
    with closing(dbmod.connect()) as conn:
        conn.execute("UPDATE findings SET level='high' WHERE confirmed_at IS NULL AND status='open'")
    with closing(dbmod.connect()) as conn:
        env["fid_cand"] = conn.execute("SELECT id FROM findings WHERE confirmed_at IS NULL AND status='open'").fetchone()["id"]
    env["fid_rect"] = _finding(env, "甲：临边防护缺失", assignee="tech1", due_days=3)                         # 待整改（技术员/安全员）
    env["fid_over"] = _finding(env, "甲：吊装警戒缺失", assignee="tech1", due_days=-2)                        # 超期督办
    env["fid_review"] = _finding(env, "乙：基坑防护已整改", assignee="tech2", status="rectifying")           # 整改待复核
    env["fid_unas"] = _finding(env, "未指派的高风险隐患", assignee=None)                                     # 未指派
    env["fid_q"] = _finding(env, "钢筋间距偏差", agent="quality", kind="reported", level="medium", assignee="tech1")   # 质量问题
    with closing(dbmod.connect()) as conn:
        now = dbmod.now_iso()
        ws = (TODAY - timedelta(days=TODAY.weekday())).isoformat()
        pws = (TODAY - timedelta(days=TODAY.weekday() + 7)).isoformat()
        base = {"project_id": pid, "mode": "ai", "started_at": now, "content_json": "{}", "checks_json": "[]"}
        env["log_hi"] = dbmod.insert(conn, "logs", {**base, "author_id": u["tech1"], "log_date": (TODAY - timedelta(days=1)).isoformat(), "status": "submitted", "period": "day",
                                                   "dq_json": json.dumps({"risk": "high", "score": 40, "summary": "照片与日志矛盾"})})
        env["log_lo"] = dbmod.insert(conn, "logs", {**base, "author_id": u["tech2"], "log_date": (TODAY - timedelta(days=1)).isoformat(), "status": "submitted", "period": "day",
                                                   "dq_json": json.dumps({"risk": "low", "score": 95, "summary": "正常"})})
        dbmod.insert(conn, "logs", {**base, "author_id": u["tech1"], "log_date": pws, "status": "draft", "period": "week", "period_end": (date.fromisoformat(pws) + timedelta(days=6)).isoformat()})
        bid = dbmod.insert(conn, "boq_items", {"project_id": pid, "code": "B1", "name": "承台混凝土", "unit": "m3", "unit_price": 100.0, "currency": "CNY"})
        dbmod.insert(conn, "boq_map", {"project_id": pid, "activity_code": "A1020", "boq_id": bid, "status": "suggested", "reason": "名称接近", "updated_at": now})
        dbmod.insert(conn, "reports", {"project_id": pid, "kind": "week", "period_start": ws, "period_end": TODAY.isoformat(), "facts_json": "{}", "narrative_json": "{}",
                                       "status": "draft", "created_by": u["eng"], "created_at": now})
        mid = dbmod.insert(conn, "meetings", {"project_id": pid, "title": "周例会", "meeting_date": TODAY.isoformat(), "created_by": u["eng"], "created_at": now, "confirmed_at": now})
        dbmod.insert(conn, "meeting_items", {"project_id": pid, "meeting_id": mid, "text": "补齐 3#墩 交底记录", "owner_id": u["tech1"], "due_date": (TODAY - timedelta(days=1)).isoformat(),
                                             "created_at": now})
    # 数据缺口：数据日期早于今天且 A1010 之后没有任何日报
    login("eng").post("/api/p6/import", files={"file": ("plan.xer", sample_xer(data_date=(TODAY - timedelta(days=5)).isoformat()), "application/octet-stream")})
    login("eng").post("/api/alerts/detect", json={"as_of": TODAY.isoformat()})
    from test_facts import _add_alert
    _add_alert(pid, code="A1020", level="red", slip=8.0)                 # 红色进度预警（判定之后再写，避免被重新判定清掉）
    # 扫码上报：没有候选隐患的一条（识别后未发现问题）
    with closing(dbmod.connect()) as conn:
        sa_a = conn.execute("SELECT * FROM users WHERE username='sa_a'").fetchone()
        qr = quick_svc.create_token(conn, sa_a, "3号墩承台", 30)
        t = conn.execute("SELECT * FROM quick_tokens WHERE id=?", (qr["id"],)).fetchone()
        quick_svc.submit(conn, t, [jpeg((10, 120, 200))], "老王", "钢筋班", "围挡缺口", "cid-1", "1.2.3.4")
    return env


# ----------------------------------------------------------------------------- 每个来源至少一条

def test_every_source_generates_items(world):
    seen: dict[str, set] = {}
    for u in ("tech1", "sa_a", "eng", "ss", "pm"):
        seen[u] = _sources(_get(login(u)))
    allsrc = set().union(*seen.values())
    expected = {"candidate", "rectify", "qc", "my_finding", "week", "gate", "meeting", "review", "overdue", "unassigned", "quick", "alert", "finding", "quality",
                "log_review", "log_low", "log_missing", "week_missing", "data_gap", "mapping", "report"}
    missing = expected - allsrc
    # my_finding 只在派给本人的非隐患非质控事项时出现（质量问题 reported 种类也会出）；允许它缺席，其余来源必须有
    missing.discard("my_finding")
    assert not missing, f"这些来源没有生成条目：{sorted(missing)}；各角色：{ {k: sorted(v) for k, v in seen.items()} }"


def test_item_fields_complete_and_routes_valid(world):
    for u in ("tech1", "sa_a", "eng", "ss", "pm"):
        d = _get(login(u))
        assert d["items"], u
        for i in d["items"]:
            assert {"id", "module", "title", "reason", "status", "due", "action_label", "action_route", "overdue"} <= set(i)
            assert i["module"] in {"site", "progress", "safety", "quality", "report"}
        assert len({i["id"] for i in d["items"]}) == len(d["items"])          # 条目 id 唯一
        assert d["tabs"]["all"] == d["total"] and sum(d["tabs"][k] for k in ("site", "progress", "safety", "quality", "report")) == len(d["items"])
        assert d["overview"] and len(d["overview"]) == 4
        assert d["boundary"].startswith("AI 只整理线索")
    d = _get(login("tech1"))
    due = [i["due"] for i in d["items"] if not i["overdue"] and i["due"]]
    assert all(x >= TODAY.isoformat() for x in due)                            # 未超期的期限都不早于今天
    over = [i for i in d["items"] if i["overdue"]]
    first_non_over = next((n for n, i in enumerate(d["items"]) if not i["overdue"]), len(d["items"]))
    assert over and [i["overdue"] for i in d["items"][:first_non_over]] == [True] * first_non_over   # 超期置顶


# ----------------------------------------------------------------------------- 角色过滤

def test_sub_company_isolation(world):
    a, b = _get(login("sa_a")), _get(login("sa_b"))
    ta, tb = _get(login("tech1")), _get(login("tech2"))
    assert world["fid_cand"] in {i["finding"]["id"] for i in _src(a, "candidate")}        # 甲单位候选只给甲单位安全员
    assert not _src(b, "candidate")
    titles_b = " ".join(i["title"] for i in b["items"] + tb["items"])
    assert "甲：" not in titles_b and "3#墩" not in " ".join(i["title"] for i in tb["items"] if i["source"] != "gate")
    assert {i["finding"]["id"] for i in _src(a, "rectify")} == {world["fid_rect"], world["fid_over"]}
    assert all(i["source"] in ("rectify", "qc", "my_finding", "week", "gate", "meeting", "ticket_pending", "conceal_todo") for i in ta["items"])
    assert not _src(b, "rectify") and not _src(b, "quick")                                # 乙单位看不到甲单位的整改、甲单位生成的二维码上报
    # 技术员乙：只有自己的整改（没有甲的），且分包单位绝不出现港湾侧来源
    for d in (ta, tb, a, b):
        assert not (_sources(d) & {"alert", "log_review", "log_missing", "week_missing", "data_gap", "mapping", "report", "review", "overdue", "unassigned", "decision"})
    for i in tb["items"]:
        assert "吊装警戒" not in i["title"] and "临边防护" not in i["title"]


def test_pm_has_no_log_review_gap_or_output_items(world):
    d = _get(login("pm"))
    assert d["items"]
    assert not (_sources(d) & todo_svc.PM_FORBIDDEN)
    for i in d["items"]:
        assert not PM_BAD.search(f"{i['title']} {i['reason']} {i['status']}"), i
    assert not any("预审" in i["title"] or "缺口" in i["status"] or "缺报" in i["status"] for i in d["items"])
    # 项目经理仍然看到进度、质量、安全：预警、高风险候选、质量与安全事项
    assert {"alert", "candidate"} <= _sources(d)
    # 概览条与“智能体今日处理”也不带日志/产值
    assert not any(PM_BAD.search(f"{o['label']} {o.get('sub', '')}") for o in d["overview"])
    assert all(a["key"] in todo_svc.PM_AGENTS for a in d["did"])
    # 工程主管同一项目里确实有这些条目（说明被过滤的是角色，不是数据没造出来）
    e = _get(login("eng"))
    assert {"log_review", "log_missing", "week_missing", "data_gap", "mapping"} <= _sources(e)


def test_pm_attention_only_progress_quality_safety(env, monkeypatch):
    with closing(dbmod.connect()) as conn:
        conn.execute("INSERT INTO briefs (project_id, day, content_json, created_at) VALUES (?,?,?,?)",
                     (env["project_id"], date.today().isoformat(), json.dumps({"headline": "进度预警 红1", "items": [
                         {"level": "high", "area": "进度", "title": "A1020 滞后", "detail": "滞后 8 天", "action": "赶工"},
                         {"level": "medium", "area": "产值", "title": "产值超计划", "detail": "x", "action": "x"},
                         {"level": "medium", "area": "质量", "title": "现场记录填报率不足", "detail": "x", "action": "x"},
                         {"level": "medium", "area": "安全", "title": "2项隐患", "detail": "x", "action": "督促"},
                         {"level": "info", "area": "质量", "title": "质量问题 1 项", "detail": "x", "action": "督促"}]}), dbmod.now_iso()))
    d = _get(login("pm"))
    att = d["attention"]
    assert att["enabled"] and not att["missing"] and len(att["items"]) <= 3
    assert [i["area"] for i in att["items"]] == ["进度", "安全", "质量"]            # 越界条目已丢弃，其余保持简报顺序
    assert all(i["locate"] for i in att["items"])
    # 没有今日简报：给生成入口（前端按钮），不编造
    with closing(dbmod.connect()) as conn:
        conn.execute("DELETE FROM briefs")
    att = _get(login("pm"))["attention"]
    assert att["enabled"] and att["missing"] and att["items"] == []


def test_readonly_roles_have_no_todo(world):
    for u in ("lead", "admin"):
        d = _get(login(u))
        assert d["readonly"] is True and d["items"] == [] and d["total"] == 0 and d["overview"] == []


def test_role_comes_from_session_not_query(world):
    r = login("tech1").get("/api/todo?role=manager")
    assert r.json()["role"] == "tech"
    assert login("pm").get("/api/todo?role=tech").json()["role"] == "manager"
    from fastapi.testclient import TestClient
    from app.main import app
    anon = TestClient(app)
    anon.headers.update({"x-zb": "1"})
    assert anon.get("/api/todo").status_code == 401


# ----------------------------------------------------------------------------- 候选隐患：唯一展示位 + 就地处理

def test_candidate_single_place_and_confirm_removes_item(world):
    sa = login("sa_a")
    d = _get(sa)
    c = _src(d, "candidate")
    assert len(c) == 1 and c[0]["inline"] == "candidate" and c[0]["status"] == "候选·待确认" and c[0]["finding"]["id"] == world["fid_cand"]
    assert c[0]["finding"]["title"] and "body" in c[0]["finding"]
    assert c[0]["module"] == "safety"
    # 候选不在“待整改”口径里：整改来源只有已确认的两条
    assert {i["finding"]["id"] for i in _src(d, "rectify")} == {world["fid_rect"], world["fid_over"]}
    # 原独立“待确认隐患”区块不再在首页接口里单列：安全员首页数据仍有 candidate_count（供其它页面使用），但待办表是唯一展示位
    r = sa.post(f"/api/findings/{world['fid_cand']}/confirm", json={"assignee_id": None, "due_date": None})
    assert r.status_code == 200, r.text
    d2 = _get(sa)
    assert not _src(d2, "candidate")                                         # 确认后条目消失
    assert world["fid_cand"] in {i["finding"]["id"] for i in _src(d2, "rectify")}      # 确认并派单后进入原流程（待整改）


def test_candidate_dismiss_requires_reason_and_item_disappears(world):
    ss = login("ss")
    assert len(_src(_get(ss), "candidate")) == 1
    assert ss.post(f"/api/findings/{world['fid_cand']}/dismiss", json={"reason": " "}).status_code == 400
    assert ss.post(f"/api/findings/{world['fid_cand']}/dismiss", json={"reason": "光线造成的误识别"}).status_code == 200
    assert not _src(_get(ss), "candidate")


def test_pm_candidate_only_high_and_safety_sup_sees_all(world):
    with closing(dbmod.connect()) as conn:
        conn.execute("UPDATE findings SET level='medium' WHERE id=?", (world["fid_cand"],))
    assert len(_src(_get(login("ss")), "candidate")) == 1
    assert not _src(_get(login("pm")), "candidate")
    assert not _src(_get(login("eng")), "candidate") and not _src(_get(login("tech1")), "candidate")   # 工程主管、技术员无权决定


def test_qr_pending_and_candidate_are_one_entry(world):
    """扫码上报识别出候选隐患时，只出候选一条；没有候选的上报才出“待认领”。"""
    sa = login("sa_a")
    d = _get(sa)
    assert len(_src(d, "quick")) == 1 and "3号墩承台" in _src(d, "quick")[0]["title"]
    assert _src(d, "quick")[0]["quick"][0]["api"]["url"].endswith("/claim")
    # 给该上报的照片造一个候选隐患：待认领条目让位给候选
    with closing(dbmod.connect()) as conn:
        s = conn.execute("SELECT * FROM quick_submissions").fetchone()
        mid = json.loads(s["media_json"])[0]
        sa_row = conn.execute("SELECT id FROM users WHERE username='sa_a'").fetchone()
        F.create(conn, world["project_id"], "safety", "hazard", "high", "扫码：围挡缺口", {"desc": "围挡缺口", "category": "临边洞口", "source": "扫码"},
                 ref_type="media", ref_id=mid, assignee_id=world["users"]["sa_a"], candidate=True)
    d2 = _get(sa)
    assert not _src(d2, "quick")
    assert any("扫码" in i["title"] and i["source"] == "candidate" for i in d2["items"])


# ----------------------------------------------------------------------------- 各来源的细节

def test_tech_items_and_actions(world):
    d = _get(login("tech1"))
    s = _sources(d)
    assert {"rectify", "qc", "gate", "week", "meeting"} <= s
    rect = {i["finding"]["id"]: i for i in _src(d, "rectify")}
    assert rect[world["fid_over"]]["overdue"] is True and rect[world["fid_over"]]["tone"] == "red" and rect[world["fid_rect"]]["inline"] == "rectify"
    wk = _src(d, "week")[0]
    assert wk["overdue"] is True and wk["action_route"].startswith("week?date=")
    g = _src(d, "gate")[0]
    assert g["action_route"].startswith("gate?open=") and g["module"] == "progress"      # 放行清单缺项并入待办（原 top:todo 小卡从未渲染）
    m = _src(d, "meeting")[0]
    assert m["quick"][0]["api"]["url"].endswith("/done") and m["overdue"]
    # 本周进度确认就在首页卡片上，不在待办里重复
    assert not any(i["title"] == "本周进度确认" for i in d["items"])
    labels = [o["label"] for o in d["overview"]]
    assert labels == ["今日随手记", "待处理", "超期/高风险", "本周确认"]


def test_eng_items_and_actions(world):
    d = _get(login("eng"))
    lo = _src(d, "log_low")[0]
    assert lo["quick"][0]["api"]["body"]["ids"] == [world["log_lo"]]
    hi = _src(d, "log_review")[0]
    assert hi["status"] == "高风险" and hi["action_route"] == f"log?id={world['log_hi']}"
    assert {i["title"].split("（")[0] for i in _src(d, "log_missing")} >= {"张工", "李工"}
    assert {i["title"].split("（")[0] for i in _src(d, "week_missing")} >= {"李工"} and all(i["quick"] for i in _src(d, "week_missing"))
    gap = _src(d, "data_gap")[0]
    assert gap["status"] == "数据缺口" and gap["quick"][0]["api"] and "没报" in gap["reason"]
    assert _src(d, "alert")[0]["quick"][0]["api"]["url"].endswith("/feedback")
    assert _src(d, "mapping")[0]["action_route"] == "output" and _src(d, "report")[0]["action_route"].startswith("report?id=")
    assert [o["label"] for o in d["overview"]] == ["今日新增记录", "待处理", "超期/高风险", "本周确认进度"]
    # 一键提醒 / 通过低风险 复用既有接口：执行后条目消失
    eng = login("eng")
    r = eng.post("/api/logs/batch-approve", json={"ids": lo["quick"][0]["api"]["body"]["ids"]})
    assert r.status_code == 200 and r.json()["approved"] == 1
    assert not _src(_get(eng), "log_low")


def test_safety_sup_items_and_review_detail(world):
    d = _get(login("ss"))
    rv = _src(d, "review")[0]
    assert rv["inline"] == "review" and rv["status"] == "整改待复核" and [q["label"] for q in rv["quick"]] == ["确认闭环", "退回重改"]
    assert rv["quick"][1]["prompt"]["required"] is True
    ov = _src(d, "overdue")[0]
    assert ov["overdue"] and ov["quick"][0]["label"] == "催办" and "已超期" in ov["reason"]
    assert _src(d, "unassigned")[0]["tone"] == "red"
    assert [o["label"] for o in d["overview"]] == ["今日新增隐患", "待处理", "超期/高风险", "本周已闭环"]
    assert d["overdue"] >= 1 and d["tabs"]["safety"] >= 4


def test_gate_item_for_tech_limited_to_own_scope(world):
    t1, t2 = _get(login("tech1")), _get(login("tech2"))
    assert _src(t1, "gate")
    for i in _src(t2, "gate"):
        assert not any(k in i["title"] for k in ("3#墩",))                                # 乙单位技术员（路基范围）看不到 3#墩作业


def test_items_capped_per_source_with_more_row(env):
    _team(env)
    eng = login("eng")
    eng.post("/api/p6/import", files={"file": ("plan.xer", sample_xer(), "application/octet-stream")})
    for n in range(12):
        _finding(env, f"质量问题{n}", agent="quality", kind="reported", level="medium", assignee="tech1")
    d = _get(eng)
    q = _src(d, "quality")
    assert len(q) == todo_svc.PER_SOURCE
    more = _src(d, "quality_more")[0]
    assert "另有 4 项" in more["title"] and more["tone"] == "gray" and more["action_route"] == "quality"


# ----------------------------------------------------------------------------- 空库引导

def test_empty_state_has_guidance_and_buttons(env):
    _team(env)
    pm, eng, tech, sa = login("pm"), login("eng"), login("tech1"), login("sa_a")
    d = _get(pm)
    assert d["items"] == [] and d["total"] == 0
    e = d["empty"]
    assert "P6" in e["title"] and e["actions"] and e["actions"][0]["route"] == "progress?tab=plan"
    assert _get(tech)["empty"]["actions"][0].get("focus") == "note"
    assert _get(sa)["empty"]["actions"][0].get("focus") == "snap"
    with closing(dbmod.connect()) as conn:                                  # 还没有技术员时，工程主管没有“今日无记录”之类条目，同样得到引导
        conn.execute("UPDATE users SET active=0 WHERE role='tech'")
    e_eng = _get(eng)
    assert e_eng["items"] == [] and e_eng["empty"]["actions"][0]["route"] == "progress?tab=plan" and e_eng["p6"] is None
    # 管理员/领导：只读，不给引导
    assert _get(login("admin"))["empty"] is None
    # 导入 P6 后空库仍有说明（项目经理只写原因，不放“看项目总览”这类只多点一次的按钮），而不是空白
    eng.post("/api/p6/import", files={"file": ("plan.xer", sample_xer(), "application/octet-stream")})
    e2 = _get(pm)["empty"]
    assert e2 is None or (e2["hint"] and not e2["actions"])


def test_one_source_failure_does_not_break_todo(world, monkeypatch):
    def boom(c):
        raise RuntimeError("坏了")
    monkeypatch.setitem(todo_svc.SOURCES, "tech", [boom] + todo_svc.SOURCES["tech"][1:])
    d = _get(login("tech1"))
    assert d["items"] and d["total"] == len(d["items"])
    assert {"gate", "week"} <= _sources(d)           # 其余来源照常


# ----------------------------------------------------------------------------- 前端接线（无构建，静态检查）

def test_frontend_wiring_single_place_for_candidates_and_gate():
    import shutil
    import subprocess
    from pathlib import Path
    root = Path(__file__).resolve().parent.parent / "app" / "static"
    read = lambda n: (root / n).read_text(encoding="utf-8")  # noqa: E731
    html = read("index.html")
    assert "/static/todo.js" in html and "/static/todo.css" in html
    assert html.index("/static/aifeed.js") < html.index("/static/todo.js") < html.index("/static/tech.js") < html.index("/static/mgr.js") < html.index("/static/roles.js")
    # 候选隐患只在待办表里有完整展示位：安全员首页不再另放“待确认隐患”区块，各首页都用同一待办组件
    roles, mgr, tech = read("roles.js"), read("mgr.js"), read("tech.js")
    assert "待确认隐患" not in roles and "candidate-box" not in roles and "shome:due" not in roles
    assert "todo-home" in roles and "todo-home" in mgr and "todo-mobile" in roles and "todo-mobile" in tech
    assert "ai-feed" not in roles + mgr and "AiFeed" not in read("aifeed.js")
    # 放行清单缺项并入待办；无效的 top:todo 注册已清理；扩展不再各自往首页顶部塞卡片
    assert 'EXT.slot("top:todo"' not in read("x_gate.js") and "GateDigest" not in read("x_gate.js")
    for n in ("x_gate.js", "x_conceal.js", "x_tickets.js", "x_quick.js"):
        assert "EXT.feed(" not in read(n), n
    assert "CandidateBox" in read("todo.js") and "candidate-box" in read("todo.js")
    node = shutil.which("node")
    if node:
        for n in ("todo.js", "roles.js", "mgr.js", "tech.js", "aifeed.js", "core.js"):
            r = subprocess.run([node, "--check", str(root / n)], capture_output=True, text=True, timeout=60)
            assert r.returncode == 0, f"{n}: {r.stderr}"


def test_action_routes_point_to_existing_pages(world):
    """“下一步”按钮必须能到达真实存在的页面（main.js 内置路由 + 各 x_*.js 注册的扩展路由）。"""
    import re
    from pathlib import Path
    root = Path(__file__).resolve().parent.parent / "app" / "static"
    main = (root / "main.js").read_text(encoding="utf-8")
    builtin = set(re.findall(r"r\.name === '([a-z]+)'", main)) | {"home", "week", "logs", "work", "cockpit"}
    ext = set()
    for f in root.glob("x_*.js"):
        ext |= set(re.findall(r'EXT\.route\("([a-z]+)"', f.read_text(encoding="utf-8")))
    known = builtin | ext
    assert {"finding", "alert", "log", "gate", "progress", "qrcodes", "tickets", "conceal"} <= known
    for u in ("tech1", "sa_a", "eng", "ss", "pm"):
        for i in _get(login(u))["items"]:
            if i["action_route"]:
                assert i["action_route"].split("?")[0] in known, (u, i["id"], i["action_route"])
