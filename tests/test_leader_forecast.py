"""领导只读总览和预测比较。使用合成周记录及本地 Vue 渲染。"""
from conftest import login
from test_acceptance_fixes import render
from test_output_report import _eng, _weeks, _xlsx
from test_roles import _add


def test_complete_week_retains_its_currency_and_zero(env):
    _eng(env)
    _add(env, "boss", "leader", "领导")
    week = _weeks()
    rows = [["开始日期", "实际产值", "更新计划", "币种"],
            [week[2], 0, 120000, "USD"], [week[3], 600000, 700000, "NGN"]]
    r = login("eng").post("/api/output/records", files={"file": ("weeks.xlsx", _xlsx(rows))})
    assert r.is_success
    for name in ("pm", "boss"):
        c = login(name)
        cp = c.get("/api/cockpit").json()
        values = cp["kpis"]["output"]
        assert cp["output_series"][-1]["currency"] == "NGN"
        assert values["week"] == 0 and values["currency"] == "USD"
        assert values["week_planned"] == 120000 and values["week_source"] == "record"
        assert ("week_approved" in values) == (name == "boss")
    screen = render("Cockpit", {}, c.get("/api/me").json(), {
        "/api/cockpit": cp, "/api/alerts?status=confirmed": [], "/api/companies": []})
    assert not screen["errs"]
    assert "统计截至 " + cp["kpis"]["day"] in screen["text"]
    assert "上周内部统计 · USD" in screen["text"] and "0 万" in screen["text"]


def test_node_comparison_requires_same_batch_node_and_target(env):
    _add(env, "boss", "leader", "领导")
    me = login("boss").get("/api/me").json()
    target = "2026-03-10"
    ms = dict(code="M1", name="第一节点", p6_date=target, p50="2026-03-09", prob_label="85%")
    node = dict(code="M1", target=target, predicted=True, projected="2026-03-14")
    def risk(i, **changes):
        return dict(id=i, level="red", status="confirmed", import_id=2, detail={"node_impacts": [node]}) | changes
    alerts = [risk(1), risk(2, import_id=1), risk(3, archived=True),
              risk(4, detail={"node_impacts": [dict(node, code="M2")]}),
              risk(5, detail={"node_impacts": [dict(node, target="2026-03-11")]}),
              risk(6, detail={"node_impacts": [dict(node, predicted=False, projected=target)]})]
    screen = render("Cockpit", {}, me, {
        "/api/cockpit": dict(kpis={}, forecast_import_id=2, milestones=[ms]),
        "/api/alerts?status=confirmed": alerts, "/api/companies": []})
    assert not screen["errs"]
    assert screen["text"].count("预测有分歧") == 1
    assert "交接推算 2026-03-14 · 查预警 #1" in screen["text"]


def test_old_forecast_does_not_load_current_work_progress_or_deadlines(env):
    _add(env, "boss", "leader", "领导")
    me = login("boss").get("/api/me").json()
    # 读取预测与读取批次清单之间发生同日换版。
    fc = dict(import_id=1, data_date="2026-03-02", stale_p6=False, created_at="2026-03-02T10:00:00",
              iterations=400, milestones=[], project_finish={}, critical_path=[])
    screen = render("Forecast", {}, me, {
        "/api/schedule/forecast": fc, "/api/schedule/recovery": {"none": True},
        "/api/p6/imports": [dict(id=2, is_current=1, data_date=fc["data_date"])]})
    assert not screen["errs"]
    assert "批次 #1" in screen["text"] and "当前批次 #2" in screen["text"]
    assert "预测已过期" in screen["text"]
    assert not any(x.startswith(("/api/p6/activities", "/api/plan/", "/api/alerts")) for x in screen["fetched"])
