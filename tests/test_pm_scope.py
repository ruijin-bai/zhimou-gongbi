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
