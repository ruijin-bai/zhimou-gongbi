"""成效统计：全部取自系统自动记录，口径随数据一起返回；样本不足时不出结论。"""
from __future__ import annotations

from datetime import date, timedelta
from statistics import median

from ..db import all_, loads, one
from ..roles import hides_fill_rate
from . import progress as progress_svc

MIN_SAMPLES = 3


def _stats(values: list[float]) -> dict:
    vals = [v for v in values if v is not None]
    if not vals:
        return {"n": 0, "median": None, "mean": None}
    return {"n": len(vals), "median": round(median(vals), 2), "mean": round(sum(vals) / len(vals), 2)}


def summary(conn, project_id: int, role: str = "") -> dict:
    proj = one(conn, "SELECT config_json FROM projects WHERE id=?", (project_id,))
    cfg = loads(proj["config_json"], {}) if proj else {}
    wpw = float(cfg.get("workdays_per_week") or 6)
    weekly = cfg.get("cadence", "week") == "week"
    manual = all_(conn, "SELECT * FROM logs WHERE project_id=? AND mode='manual' AND submitted_at IS NOT NULL", (project_id,))
    man_min = _stats([l["edit_seconds"] / 60 for l in manual if l["edit_seconds"]])
    per = "week" if weekly else "day"
    weeks = all_(conn, "SELECT * FROM logs WHERE project_id=? AND mode='ai' AND period=? AND submitted_at IS NOT NULL" +
                 ("" if weekly else " AND ai_draft_json IS NOT NULL"), (project_id, per))
    days = all_(conn, "SELECT * FROM logs WHERE project_id=? AND mode='ai' AND period='day' AND submitted_at IS NOT NULL AND ai_draft_json IS NOT NULL", (project_id,))
    # 每人每周记录负担 = 本周随手记录入时长 + 周确认编写时长
    burden = []
    for w in weeks:
        n = one(conn, "SELECT SUM(seconds) s, COUNT(*) c FROM notes WHERE author_id=? AND note_date BETWEEN ? AND ?",
                (w["author_id"], w["log_date"], w["period_end"] or w["log_date"]))
        burden.append(((n["s"] or 0) + (w["edit_seconds"] or 0)) / 60)
    sys_week = _stats(burden)
    confirm_min = _stats([w["edit_seconds"] / 60 for w in weeks if w["edit_seconds"]])
    note_sec = _stats([n["seconds"] for n in all_(conn, "SELECT seconds FROM notes WHERE project_id=? AND seconds IS NOT NULL", (project_id,))])
    rep_base = [b["value"] for b in all_(conn, "SELECT value FROM events WHERE project_id=? AND kind='baseline.report_week'", (project_id,))]
    if weekly:
        base_week = round(man_min["median"] * wpw + (median(rep_base) if rep_base else 0), 1) if man_min["median"] else None
    else:  # 按日模式：同口径比较单份日志
        base_week = man_min["median"]
    saving = None
    if base_week and sys_week["n"] >= MIN_SAMPLES and man_min["n"] >= MIN_SAMPLES and sys_week["median"] is not None:
        saving = round(1 - sys_week["median"] / base_week, 4)
    on_time = [w for w in weeks if w["submitted_at"][:10] <= (date.fromisoformat(w["period_end"] or w["log_date"]) + timedelta(days=0 if not weekly else 1)).isoformat()]
    ratios = _stats([w["edit_ratio"] for w in weeks if w["edit_ratio"] is not None])
    adopted = [w for w in weeks if w["edit_ratio"] is not None and w["edit_ratio"] <= 0.3]
    notes_n = one(conn, "SELECT COUNT(*) n, COUNT(DISTINCT author_id || note_date) d FROM notes WHERE project_id=?", (project_id,))
    daily = {
        "cadence": "week" if weekly else "day",
        "week_minutes": sys_week, "confirm_minutes": confirm_min, "note_seconds": note_sec,
        "manual_minutes": man_min, "baseline_week_minutes": base_week, "workdays_per_week": wpw,
        "baseline_report_minutes": round(median(rep_base), 1) if rep_base else None,
        "time_saving": saving,
        "time_saving_note": None if saving is not None else f"周确认与手工对照日志各需至少{MIN_SAMPLES}份才计算节省比例",
        "on_time_rate": round(len(on_time) / len(weeks), 4) if weeks else None,
        "edit_ratio": ratios, "adopted_rate": round(len(adopted) / ratios["n"], 4) if ratios["n"] else None,
        "submitted": len(weeks), "manual_submitted": len(manual), "auto_days": len(days),
        "notes": notes_n["n"], "note_days": notes_n["d"],
        # 兼容旧字段
        "ai_minutes": confirm_min,
    }
    runs = all_(conn, """SELECT kind, provider, COUNT(*) n, SUM(ok) ok, AVG(latency_ms) lat FROM ai_runs WHERE project_id=?
                         GROUP BY kind, provider""", (project_id,))
    reports = all_(conn, "SELECT kind, gen_seconds FROM reports WHERE project_id=?", (project_id,))
    baselines = all_(conn, "SELECT * FROM events WHERE project_id=? AND kind LIKE 'baseline.%' ORDER BY id DESC", (project_id,))
    users = one(conn, """SELECT COUNT(DISTINCT user_id) n FROM events WHERE project_id=? AND kind IN ('log.submit','report.generate','qa.ask')""",
                (project_id,))["n"]
    photos = one(conn, "SELECT COUNT(*) n FROM media WHERE project_id=?", (project_id,))["n"]
    # 预警准确率只统计真实滞后/风险类规则；“数据缺口”（含历史 stale 旧预警）单列，不计入
    alerts = one(conn, "SELECT COUNT(*) n, SUM(status='confirmed') c, SUM(status='false_alarm') f FROM alerts WHERE project_id=? AND rule<>?",
                 (project_id, progress_svc.GAP_RULE))
    gap_hist = one(conn, "SELECT COUNT(*) n FROM alerts WHERE project_id=? AND rule=?", (project_id, progress_svc.GAP_RULE))["n"]
    gap_now = len(progress_svc.data_gaps(conn, project_id)) if one(conn, "SELECT 1 FROM p6_imports WHERE project_id=? AND is_current=1", (project_id,)) else None
    backtest = one(conn, "SELECT data_json, created_at FROM events WHERE project_id=? AND kind='backtest' ORDER BY id DESC LIMIT 1", (project_id,))
    out = {
        "daily_log": daily,
        "reports": {"count": len(reports), "gen_seconds": _stats([r["gen_seconds"] for r in reports])},
        "baselines": [{"kind": b["kind"], "minutes": b["value"], **loads(b["data_json"], {}), "at": b["created_at"]} for b in baselines[:30]],
        "ai_runs": [{"kind": r["kind"], "provider": r["provider"], "n": r["n"], "ok": r["ok"], "avg_latency_s": round((r["lat"] or 0) / 1000, 1)} for r in runs],
        "usage": {"active_users": users, "photos": photos},
        "alerts": {"total": alerts["n"], "confirmed": alerts["c"] or 0, "false_alarm": alerts["f"] or 0,
                   "feedback_precision": round(alerts["c"] / (alerts["c"] + alerts["f"]), 4) if (alerts["c"] or 0) + (alerts["f"] or 0) else None,
                   "data_gaps_now": gap_now, "data_gaps_history": gap_hist, "gap_note": progress_svc.GAP_NOTE},
        "backtest": {**loads(backtest["data_json"], {}), "at": backtest["created_at"]} if backtest else None,
        "definitions": {
            "日报编制耗时": "从开始编写到提交的页面活跃时长（页面在后台时不计），单位分钟，取中位数",
            "手工对照": "同一技术员不使用AI、按同一模板手工填写的日志，用于同口径对比",
            "节省比例": "1 − AI日志耗时中位数 / 手工日志耗时中位数",
            "当日提交率": "日志日期当天提交的比例",
            "修改率": "提交内容相对AI草稿的文本差异（0=原样采用，1=全部重写）",
            "草稿采纳率": "修改率≤0.3的日志占比",
            "预警反馈命中率": "确认属实/(确认属实+误报)，只统计进度滞后、应开未开、日报风险信号类预警",
            "数据缺口": "已开工关键作业连续多日没有日报进度，说明“没报/证据不足”而非“实际落后”；" + progress_svc.GAP_NOTE + "，回测混淆矩阵也不含缺口，仅单列数量",
        },
    }
    if hides_fill_rate(role):  # 项目经理口径：不出现按时确认率（统计口径不变，只是不返回）
        out["daily_log"].pop("on_time_rate", None)
        out["definitions"].pop("当日提交率", None)
    return out
