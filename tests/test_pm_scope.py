"""项目经理口径：只关注进度、质量、安全，不审核日志。简报、催办链不得把日志填报、产值带给项目经理（离线 mock 模型）。"""
from contextlib import closing

from test_facts import _add_alert, _bad_call, _gen, _setup_site

from app import db as dbmod
from app.services import brief
from app.services import nudge as nudge_svc

GOOD_ITEM = {"level": "high", "area": "进度", "title": "A1020 滞后", "detail": "滞后 8 天，超出总浮时 8 天", "action": "赶工"}


def test_brief_drops_log_filling_and_output_items(env, monkeypatch):
    _setup_site(env)
    _add_alert(env["project_id"])
    payload = {"headline": "现场记录填报率不足50%，产值超计划", "items": [
        {"level": "medium", "area": "进度", "title": "现场记录填报率不足50%", "detail": "今日仅2/4技术员填报", "action": "加强填报考核"},
        {"level": "info", "area": "产值", "title": "本周产值超计划", "detail": "本周产值超计划", "action": "保持节奏"},
        {"level": "info", "area": "质量", "title": "数据审核发现重复照片", "detail": "数据审核评分偏低", "action": "核查"},
        GOOD_ITEM]}
    _bad_call(monkeypatch, "brief", "brief.daily", [payload])
    out = _gen(env)
    assert [i["title"] for i in out["items"]] == ["A1020 滞后"]  # 越界条目直接丢弃，不靠提示词自觉
    assert "填报" not in out["headline"] and "产值" not in out["headline"]  # 越界标题换成系统模板标题
    assert out["headline"].startswith("进度预警")
    assert all(i["area"] in brief.BRIEF_AREAS for i in out["items"])


def test_brief_facts_do_not_carry_log_filling_or_output(env):
    _setup_site(env)
    _add_alert(env["project_id"])
    with closing(dbmod.connect()) as conn:
        k = brief.kpis(conn, env["project_id"], brief.date.today())
        text = brief.facts_text(conn, env["project_id"], k)
    for word in ("产值", "填报", "现场记录", "周确认", "今日无现场记录"):
        assert word not in text
    assert "进度预警" in text and "安全隐患" in text and "质量问题" in text
    assert "产值" not in brief.SYSTEM.split("只输出JSON")[1]  # 输出格式里不再有产值类别


def test_log_nudge_chain_never_reaches_project_manager():
    users = {1: {"id": 1, "role": "tech", "company": "甲", "name": "张工"}, 2: {"id": 2, "role": "eng_sup", "company": "", "name": "郑工"},
             3: {"id": 3, "role": "manager", "company": "", "name": "项目经理"}}
    log_t = {"area": "log", "owner_id": 1}
    r, why = nudge_svc._recipients(3, log_t, users)
    assert [u["id"] for u in r] == [2]  # 日志缺报升级到工程主管为止
    r, why = nudge_svc._recipients(4, log_t, users)
    assert r == [] and "项目经理" in why
    # 隐患、质控等进度质量安全事项仍然升级到项目经理待决策
    for area in ("safety", "quality", "action"):
        r, _ = nudge_svc._recipients(4, {"area": area, "owner_id": 1}, users)
        assert [u["id"] for u in r] == [3]


# ----------------------------------------------------------------------------- 应用成效 / 周报：填报率数字不给项目经理

def _eng_sup(env) -> None:
    from app.security import hash_password
    from conftest import PW
    with closing(dbmod.connect()) as conn:
        dbmod.insert(conn, "users", {"username": "eng", "name": "郑工", "role": "eng_sup", "password_hash": hash_password(PW), "project_id": env["project_id"],
                                     "wbs_scope": "", "email": "", "active": 1, "created_at": dbmod.now_iso()})


def _submitted_report(env):
    from conftest import backdate, login, TODAY
    from test_flow import _draft_today, _import
    pm = login("pm")
    _import(pm)
    tech = login("tech1")
    log = _draft_today(tech)
    backdate(log["id"])
    tech.post(f"/api/logs/{log['id']}/submit", json={"version": log["version"], "active_seconds": 300})
    rep = pm.post("/api/reports", json={"kind": "week", "ref_date": TODAY.isoformat()})
    assert rep.status_code == 200, rep.text
    return pm, rep.json()


def test_metrics_hide_on_time_rate_from_project_manager(env):
    from conftest import login
    _eng_sup(env)
    pm_m, eng_m, adm_m = (login(u).get("/api/metrics").json() for u in ("pm", "eng", "admin"))
    assert "on_time_rate" not in pm_m["daily_log"] and "当日提交率" not in pm_m["definitions"]
    assert "按时" not in str(pm_m) and "应报" not in str(pm_m)
    for m in (eng_m, adm_m):  # 工程主管、系统管理员口径不变
        assert "on_time_rate" in m["daily_log"] and "当日提交率" in m["definitions"]
    # 其余成效数字不受影响
    assert {k: v for k, v in eng_m["daily_log"].items() if k != "on_time_rate"} == pm_m["daily_log"]


def test_report_hides_expected_counts_from_project_manager(env):
    from conftest import login
    _eng_sup(env)
    pm, rep = _submitted_report(env)
    hidden = ("expected", "on_time", "weeks_expected")
    assert not any(k in rep["facts"]["logs"] for k in hidden)
    assert rep["facts"]["logs"]["count"] == 1  # 依据日志份数仍在
    assert not any(k in pm.get(f"/api/reports/{rep['id']}").json()["facts"]["logs"] for k in hidden)
    edited = pm.put(f"/api/reports/{rep['id']}", json={"narrative": rep["narrative"], "status": "draft"}).json()
    assert not any(k in edited["facts"]["logs"] for k in hidden)
    eng = login("eng").get(f"/api/reports/{rep['id']}").json()
    assert all(k in eng["facts"]["logs"] for k in hidden)  # 冻结的事实没改，工程主管仍可见
    assert "应" not in report_agent_prompt(eng["facts"]).split("依据：")[1].split("\n")[0]  # 叙述起草依据里也不带应报/按时份数


def report_agent_prompt(facts: dict) -> str:
    from app.ai import report_agent
    return report_agent.build_prompt(facts)


def test_front_end_hides_when_fields_absent():
    from pathlib import Path
    js = (Path(__file__).resolve().parent.parent / "app" / "static" / "views.js").read_text(encoding="utf-8")
    assert "v-if=\"'on_time_rate' in dl\"" in js
    assert "v-if=\"f.logs.expected !== undefined\"" in js
