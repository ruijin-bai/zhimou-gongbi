"""成效统计：全部取自系统自动记录，口径随数据一起返回；样本不足时不出结论。"""
from __future__ import annotations

from statistics import median

from ..db import all_, loads, one

MIN_SAMPLES = 3


def _stats(values: list[float]) -> dict:
    vals = [v for v in values if v is not None]
    if not vals:
        return {"n": 0, "median": None, "mean": None}
    return {"n": len(vals), "median": round(median(vals), 2), "mean": round(sum(vals) / len(vals), 2)}


def summary(conn, project_id: int) -> dict:
    ai = all_(conn, "SELECT * FROM logs WHERE project_id=? AND mode='ai' AND submitted_at IS NOT NULL", (project_id,))
    manual = all_(conn, "SELECT * FROM logs WHERE project_id=? AND mode='manual' AND submitted_at IS NOT NULL", (project_id,))
    ai_min = _stats([l["edit_seconds"] / 60 for l in ai if l["edit_seconds"]])
    man_min = _stats([l["edit_seconds"] / 60 for l in manual if l["edit_seconds"]])
    saving = None
    if ai_min["n"] >= MIN_SAMPLES and man_min["n"] >= MIN_SAMPLES and man_min["median"]:
        saving = round(1 - ai_min["median"] / man_min["median"], 4)
    on_time = [l for l in ai if l["submitted_at"][:10] <= l["log_date"]]
    ratios = _stats([l["edit_ratio"] for l in ai if l["edit_ratio"] is not None])
    adopted = [l for l in ai if l["edit_ratio"] is not None and l["edit_ratio"] <= 0.3]
    runs = all_(conn, """SELECT kind, provider, COUNT(*) n, SUM(ok) ok, AVG(latency_ms) lat FROM ai_runs WHERE project_id=?
                         GROUP BY kind, provider""", (project_id,))
    reports = all_(conn, "SELECT kind, gen_seconds FROM reports WHERE project_id=?", (project_id,))
    baselines = all_(conn, "SELECT * FROM events WHERE project_id=? AND kind LIKE 'baseline.%' ORDER BY id DESC", (project_id,))
    users = one(conn, """SELECT COUNT(DISTINCT user_id) n FROM events WHERE project_id=? AND kind IN ('log.submit','report.generate','qa.ask')""",
                (project_id,))["n"]
    photos = one(conn, "SELECT COUNT(*) n FROM media WHERE project_id=?", (project_id,))["n"]
    alerts = one(conn, "SELECT COUNT(*) n, SUM(status='confirmed') c, SUM(status='false_alarm') f FROM alerts WHERE project_id=?", (project_id,))
    backtest = one(conn, "SELECT data_json, created_at FROM events WHERE project_id=? AND kind='backtest' ORDER BY id DESC LIMIT 1", (project_id,))
    return {
        "daily_log": {
            "ai_minutes": ai_min, "manual_minutes": man_min, "time_saving": saving,
            "time_saving_note": None if saving is not None else f"AI与手工对照日志各需至少{MIN_SAMPLES}份才计算节省比例",
            "on_time_rate": round(len(on_time) / len(ai), 4) if ai else None,
            "edit_ratio": ratios, "adopted_rate": round(len(adopted) / len([l for l in ai if l['edit_ratio'] is not None]), 4) if ratios["n"] else None,
            "submitted": len(ai), "manual_submitted": len(manual),
        },
        "reports": {"count": len(reports), "gen_seconds": _stats([r["gen_seconds"] for r in reports])},
        "baselines": [{"kind": b["kind"], "minutes": b["value"], **loads(b["data_json"], {}), "at": b["created_at"]} for b in baselines[:30]],
        "ai_runs": [{"kind": r["kind"], "provider": r["provider"], "n": r["n"], "ok": r["ok"], "avg_latency_s": round((r["lat"] or 0) / 1000, 1)} for r in runs],
        "usage": {"active_users": users, "photos": photos},
        "alerts": {"total": alerts["n"], "confirmed": alerts["c"] or 0, "false_alarm": alerts["f"] or 0,
                   "feedback_precision": round(alerts["c"] / (alerts["c"] + alerts["f"]), 4) if (alerts["c"] or 0) + (alerts["f"] or 0) else None},
        "backtest": {**loads(backtest["data_json"], {}), "at": backtest["created_at"]} if backtest else None,
        "definitions": {
            "日报编制耗时": "从开始编写到提交的页面活跃时长（页面在后台时不计），单位分钟，取中位数",
            "手工对照": "同一技术员不使用AI、按同一模板手工填写的日志，用于同口径对比",
            "节省比例": "1 − AI日志耗时中位数 / 手工日志耗时中位数",
            "当日提交率": "日志日期当天提交的比例",
            "修改率": "提交内容相对AI草稿的文本差异（0=原样采用，1=全部重写）",
            "草稿采纳率": "修改率≤0.3的日志占比",
            "预警反馈命中率": "确认属实/(确认属实+误报)",
        },
    }
