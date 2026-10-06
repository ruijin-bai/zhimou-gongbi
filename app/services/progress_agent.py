"""进度Agent的 AI 层：读预测结果与现场日志，提出赶工/纠偏方案；方案效果由 schedule.what_if 复算，不采信模型自报的天数。"""
from __future__ import annotations

from datetime import date, timedelta

from ..ai.client import call_json
from ..db import all_, dumps, loads, now_iso
from . import schedule

PROMPT_VERSION = "recovery-v1-20261006"

SYSTEM = """你是中国港湾海外项目的计划经理。系统已基于现场实绩用CPM与蒙特卡洛预测了里程碑，部分里程碑可能延误。
请针对预测关键路径上的作业提出2-4条赶工或纠偏措施，每条只针对一个作业，给出“工期系数”duration_factor（0.5-1.0，例如增加一个作业面约0.7）。
要求：措施须结合给定的日志资源与问题（如增加班组、增加设备、调整工序搭接、解决缺料），写明代价与风险；不要计算日期，日期由系统复算。
只输出JSON：{"diagnosis":"一句话诊断","measures":[{"activity_code":"代码","action":"措施","duration_factor":0.7,"cost":"代价","risk":"风险"}]}"""


def _norm(data, valid: set[str]) -> dict:
    if not isinstance(data, dict):
        raise ValueError("顶层不是对象")
    ms = []
    for m in data.get("measures") or []:
        if not isinstance(m, dict) or m.get("activity_code") not in valid:
            continue
        try:
            f = float(m.get("duration_factor"))
        except (TypeError, ValueError):
            continue
        ms.append({"activity_code": m["activity_code"], "action": str(m.get("action") or "")[:200], "duration_factor": min(1.0, max(0.5, f)),
                   "cost": str(m.get("cost") or "")[:120], "risk": str(m.get("risk") or "")[:120]})
    if not ms:
        raise ValueError("没有可用措施")
    return {"diagnosis": str(data.get("diagnosis") or "")[:200], "measures": ms[:4]}


def recovery(conn, project_id: int, user_id: int | None) -> dict:
    fc = schedule.latest_forecast(conn, project_id) or schedule.forecast(conn, project_id)
    if not fc:
        raise ValueError("尚未导入 P6 计划")
    late = [m for m in fc["milestones"] if (m["slip_days"] or 0) > 0 or (m["on_time_prob"] is not None and m["on_time_prob"] < 0.6)]
    crit = fc["critical_path"][:15]
    valid = {c["code"] for c in crit}
    since = (date.today() - timedelta(days=7)).isoformat()
    res_lines = []
    for r in all_(conn, "SELECT id, log_date, content_json FROM logs WHERE project_id=? AND log_date>=? AND status IN ('submitted','approved') ORDER BY log_date DESC LIMIT 30", (project_id, since)):
        c = loads(r["content_json"], {})
        lab = "、".join(f"{x['trade']}{x.get('count') or ''}" for x in c.get("labor", [])[:4])
        mac = "、".join(f"{x['name']}{x.get('count') or ''}" for x in c.get("machinery", [])[:4])
        iss = "；".join(i.get("desc", "") for i in c.get("issues", [])[:3])
        res_lines.append(f"L{r['id']} {r['log_date']} 人员:{lab or '未记'} 机械:{mac or '未记'} 问题:{iss or '无'}")
    prompt = ("可能延误的里程碑：\n" + ("\n".join(f"{m['code']} {m['name']} P6 {m['p6_date']} 预测 {m['forecast']} P80 {m['p80']} 按期概率 {m['on_time_prob']}" for m in late) or "无") +
              "\n\n预测关键路径作业（代码 名称 剩余工期天 工效依据 工效系数>1表示慢于计划）：\n" +
              "\n".join(f"{c['code']} {c['name']} {c['remaining_d']} {c['basis']} {c['productivity_factor']}" for c in crit) +
              "\n\n近7天日志资源与问题：\n" + ("\n".join(res_lines) or "无"))
    mock = lambda: {"diagnosis": "（离线模拟）关键路径作业工效偏低", "measures": [
        {"activity_code": c["code"], "action": "增加一个作业班组", "duration_factor": 0.75, "cost": "增加人工", "risk": "工作面受限"} for c in crit[:2]]}
    res = call_json("progress.recovery", system=SYSTEM, user=prompt, prompt_version=PROMPT_VERSION, mock=mock,
                    validate=lambda d: _norm(d, valid), project_id=project_id, user_id=user_id, max_tokens=1500,
                    input_meta={"late": len(late), "critical": len(crit)})
    verified = schedule.what_if(conn, project_id, res.data["measures"], fc["as_of"])
    out = {"diagnosis": res.data["diagnosis"], "verified": verified, "forecast_at": fc.get("created_at"), "ai_run_id": res.run_id,
           "note": "措施由交融大模型提出，工期效果由系统按CPM逻辑复算，模型不直接给出日期"}
    conn.execute("INSERT OR REPLACE INTO knowledge (project_id, kind, key, value_json, ai_run_id, updated_at) VALUES (?,?,?,?,?,?)",
                 (project_id, "recovery", "latest", dumps(out), res.run_id, now_iso()))
    return out
