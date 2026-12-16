"""应用成效 CSV。只从同一次统计结果挑选汇总字段，不导出原文、驳回理由或人员资料。"""
from __future__ import annotations

import csv
import io
import math

from .metrics import MIN_ADOPT, MIN_SAMPLES

_SOURCES = (("field", "现场核验"), ("historical", "历史补录"), ("trial", "试填"),
            ("mock", "离线模拟"), ("simulation", "项目仿真"), ("unknown", "来源未知"),
            ("rule", "规则"), ("manual", "人工"))


def _text(value) -> str:
    """表格软件会执行以公式符号开头的文本。数字和程序生成的百分数不经过这里。"""
    text = " ".join(str(value).split()).lstrip("\ufeff\u200b ")
    return "'" + text if text.startswith(("=", "+", "-", "@", "＝", "＋", "－", "＠")) else text


def _pct(value, n, minimum=MIN_ADOPT):
    if value is None or not math.isfinite(value) or n is None or n < minimum:
        return None
    return f"{value * 100:.1f}".removesuffix(".0") + "%"


def render(summary: dict) -> bytes:
    """返回带 UTF-8 BOM 的 CSV。运营列保留计数和计时，不把混合来源算成实测比例。"""
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(("项目编号", "统计时间", "项目属性", "分组", "指标", "单位",
                     "运营总量或中位数", "运营分子", "运营分母或样本数",
                     "合格实测值", "实测分子", "实测分母或样本数", "口径说明"))
    ops = summary["operations"]
    sim = summary["ai_adoption"]["simulation"]
    prefix = (_text(summary["project_id"]), _text(summary["as_of"]), "仿真项目，不计入成效" if sim else "非仿真项目")

    def row(group, label, unit, raw=None, field=None, *, raw_k=None, raw_n=None, k=None, n=None, note=""):
        measured = (None, None, None) if sim else (field, k, n)
        values = (raw, raw_k, raw_n, *measured)
        writer.writerow((*prefix, _text(group), _text(label), unit,
                         *("—" if v is None else v for v in values), note))

    def counts(group, left, right, entries):
        for key, label, unit in entries:
            row(group, label, unit, left.get(key), right.get(key))

    def timing(group, label, unit, left, right):
        row(group, label, unit, left["median"], right["median"], raw_n=left["n"], n=right["n"],
            note="中位数只用有效计时，缺失不计，零值保留")

    def rate(group, label, left, right, note):
        row(group, label, "%", field=_pct(right.get("rate"), right.get("n")),
            raw_k=left.get("k"), raw_n=left.get("n"), k=right.get("k"), n=right.get("n"),
            note=f"{note}。实测分母至少 {MIN_ADOPT} 才列比例")

    counts("使用情况", ops["usage"], summary["usage"], (
        ("active_users", "活跃用户", "人"), ("photos", "现场照片", "张")))
    raw, dl = ops["daily_log"], summary["daily_log"]
    weekly = dl["cadence"] == "week"
    counts("记录", raw, dl, (
        ("notes", "随手记", "条"), ("submitted", "周确认" if weekly else "日志提交", "份"),
        ("manual_submitted", "手工对照日志", "份"), ("edited_count", "人工改稿", "份"),
        ("unchanged_count", "草稿未修改", "份")))
    for key, label, unit in (("week_minutes", "每人每周记录耗时" if weekly else "每份日志耗时", "分钟"),
                             ("manual_minutes", "手写日志耗时", "分钟"), ("note_seconds", "随手记录入耗时", "秒")):
        timing("记录", label, unit, raw[key], dl[key])
    if weekly:
        row("记录", "每周工作天数", "天", field=dl["workdays_per_week"])
    row("记录", "原方式每周耗时" if weekly else "原方式每份耗时", "分钟", field=dl["baseline_week_minutes"],
        n=dl["manual_minutes"]["n"], note="手写日志中位数乘每周工作天数，周报另列" if weekly else "手写日志耗时中位数")
    system_n, manual_n = dl["week_minutes"]["n"], dl["manual_minutes"]["n"]
    row("记录", "记录耗时节省比例", "%", field=_pct(dl["time_saving"], min(system_n, manual_n), MIN_SAMPLES),
        note=f"1 − 记录耗时中位数 ÷ 原方式耗时。同人同批次同{'周折算' if weekly else '日'}配对，至少 {MIN_SAMPLES} 份完整计时。仅记录环节")
    row("记录", "净节时", "分钟", note="等待、改稿和返工耗时尚未完整核验")
    row("使用情况", "实际成本", "金额", note="缺少经核验的账单和成本依据")
    if "on_time_rate" in dl:
        rate("记录", "按时确认率", {"k": raw.get("on_time_count"), "n": raw["submitted"]},
             {"k": dl.get("on_time_count"), "n": dl["submitted"], "rate": dl["on_time_rate"]}, "按时提交份数除以提交份数")
    edits = dl["edit_ratio"]
    row("记录", "草稿修改率中位数", "%", field=_pct(edits["median"], edits["n"]),
        raw_n=raw["edit_ratio"]["n"], n=edits["n"], note=f"提交内容相对 AI 草稿的差异，至少 {MIN_ADOPT} 份")
    rate("记录", "草稿采纳率", {"k": raw.get("adopted_count"), "n": raw["edit_ratio"]["n"]},
         {"k": dl.get("adopted_count"), "n": edits["n"], "rate": dl["adopted_rate"]}, "修改率不超过 30% 的份数占比")

    row("周/月报", "报表总量", "份", raw=ops["reports"]["count"], field=summary["reports"].get("verified_count"), note="含未计时的报表")
    timing("周/月报", "生成用时", "秒", ops["reports"]["gen_seconds"], summary["reports"]["gen_seconds"])
    raw_alerts, alerts = ops["alerts"], summary["alerts"]
    counts("预警", raw_alerts, alerts, (
        ("total", "预警数", "条"), ("confirmed", "确认属实", "条"), ("false_alarm", "误报", "条")))

    def feedback(a):
        return {"k": a["confirmed"], "n": a["confirmed"] + a["false_alarm"], "rate": a["feedback_precision"]}

    rate("预警", "规则预警反馈命中率", feedback(raw_alerts), feedback(alerts),
         "运营列为当前状态，实测取首次有效反馈。属实数除以属实与误报之和，不代表预测准确率")
    row("预警", "排除回放", "条", raw=raw_alerts["replay_excluded"])
    row("预警", "当前数据缺口", "项", raw=raw_alerts["data_gaps_now"], note="单列，不计入反馈命中率")
    row("预警", "历史数据缺口", "条", raw=raw_alerts["data_gaps_history"], note="单列，不计入反馈命中率")

    measured = {a["key"]: a for a in summary["ai_adoption"]["agents"]}
    for agent in ops["ai_adoption"]["agents"]:
        name = agent["name"]
        other = measured.get(agent["key"], {})
        counts(name, agent, other, (("calls", "调用", "次"), ("degraded", "降级", "次"),
                                    ("repaired", "修复", "次"), ("regen", "补跑", "次")))
        for key, label, note in (("success", "成功率", "成功调用数除以调用数，失败计入分母"),
                                 ("adoption", "采纳率", "人工采纳数除以已处置数，采纳率不代表准确率"),
                                 ("rejection", "驳回率", "人工驳回数除以已处置数")):
            rate(name, label, agent[key], other.get(key, {}), note)
        confirmed = {r["label"]: r for r in other.get("confirm_only", [])}
        for r in agent.get("confirm_only", []):
            match = confirmed.get(r["label"], {})
            row(name, r["label"], "项", raw_k=r["done"], raw_n=r["offered"],
                k=match.get("done"), n=match.get("offered"), note="仅列确认数和提出数")

    for source in summary["sources"]:
        for key, label in _SOURCES:
            row("来源分布", f"{source['label']} · {label}", "条", raw=source[key], raw_n=source["total"],
                note="运营分母为该类全部记录，现场核验后仍须满足各指标的样本条件")
    return output.getvalue().encode("utf-8-sig")
