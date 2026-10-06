"""产值Agent：清单只在后台使用。AI 建立 P6 作业→清单单价映射，商务确认一次；此后按日志工程量自动算产值。

产值 = Σ 日志确认工程量 × 映射系数 × 清单单价（单位一致才计入；不一致或未映射的工程量单列，不补零）。
这是内部产值统计（非计量认证），不是业主计量或结算金额。工程量分两层：分包自报（日志待审核）与港湾核定（日志已审核），合计=两者之和。
"""
from __future__ import annotations

import io
import re
from collections import defaultdict
from datetime import date, timedelta

from ..ai.client import AIError, call_json
from ..db import all_, audit, dumps, loads, now_iso, one, tx
from . import p6

_BOQ_ALIASES = {
    "code": ("编码", "清单编号", "清单编码", "项目编码", "item", "item no", "item no.", "code", "编号"),
    "name": ("名称", "项目名称", "清单名称", "description", "name", "工作内容"),
    "unit": ("单位", "unit"),
    "unit_price": ("单价", "综合单价", "rate", "unit price", "unit rate"),
    "contract_qty": ("数量", "合同数量", "工程量", "qty", "quantity"),
    "currency": ("币种", "currency"),
}
_REC_ALIASES = {
    "start": ("开始", "周起", "起始日期", "开始日期", "start", "week start", "from"),
    "end": ("结束", "周止", "截止日期", "结束日期", "end", "week end", "to"),
    "planned": ("计划", "计划产值", "planned", "plan"),
    "actual": ("实际", "实际产值", "完成产值", "产值", "actual", "value"),
    "currency": ("币种", "currency"),
}


def _sheet_rows(raw: bytes, aliases: dict) -> tuple[list[tuple], dict]:
    from openpyxl import load_workbook

    wb = load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
    for ws in wb.worksheets:
        rows = list(ws.iter_rows(values_only=True))
        for i, row in enumerate(rows[:8]):
            labels = [str(c).strip().lower() if c is not None else "" for c in row]
            found = {}
            for key, names in aliases.items():
                for j, lab in enumerate(labels):
                    if lab in names or any(lab.startswith(n) for n in names if len(n) >= 2):
                        found.setdefault(key, j)
            if len(found) >= 2:
                return rows[i + 1:], found
    raise ValueError("未找到可识别的表头")


def _num(v):
    if v in (None, ""):
        return None
    try:
        return float(str(v).replace(",", "").strip())
    except ValueError:
        return None


def import_boq(conn, project_id: int, user_id: int, raw: bytes) -> dict:
    rows, m = _sheet_rows(raw, _BOQ_ALIASES)
    if "code" not in m or "name" not in m:
        raise ValueError("清单需包含“编码”和“名称”列")
    n = 0
    with tx(conn):
        for r in rows:
            code = str(r[m["code"]] or "").strip() if m["code"] < len(r) else ""
            name = str(r[m["name"]] or "").strip() if m["name"] < len(r) else ""
            if not code or not name:
                continue
            g = lambda k: r[m[k]] if k in m and m[k] < len(r) else None  # noqa: E731
            conn.execute("""INSERT INTO boq_items (project_id, code, name, unit, unit_price, currency, contract_qty) VALUES (?,?,?,?,?,?,?)
                            ON CONFLICT(project_id, code) DO UPDATE SET name=excluded.name, unit=excluded.unit, unit_price=excluded.unit_price,
                            currency=excluded.currency, contract_qty=excluded.contract_qty""",
                         (project_id, code[:60], name[:200], str(g("unit") or "").strip(), _num(g("unit_price")), str(g("currency") or "").strip(), _num(g("contract_qty"))))
            n += 1
        audit(conn, user_id, "boq.import", f"project:{project_id}", f"{n} items")
    return {"items": n}


def import_records(conn, project_id: int, user_id: int, raw: bytes, source: str = "record") -> dict:
    """导入周/月产值记录（计划与实际）。真实记录 source=record；仿真生成 source=sim。"""
    from .p6 import _d
    rows, m = _sheet_rows(raw, _REC_ALIASES)
    if "start" not in m or ("actual" not in m and "planned" not in m):
        raise ValueError("产值记录需包含开始日期及实际/计划产值列")
    n = 0
    with tx(conn):
        for r in rows:
            g = lambda k: r[m[k]] if k in m and m[k] < len(r) else None  # noqa: E731
            s = _d(g("start"))
            if not s:
                continue
            e = _d(g("end")) or (date.fromisoformat(s) + timedelta(days=6)).isoformat()
            conn.execute("""INSERT INTO output_records (project_id, period_start, period_end, planned, actual, currency, source) VALUES (?,?,?,?,?,?,?)
                            ON CONFLICT(project_id, period_start, source) DO UPDATE SET period_end=excluded.period_end, planned=excluded.planned,
                            actual=excluded.actual, currency=excluded.currency""",
                         (project_id, s, e, _num(g("planned")), _num(g("actual")), str(g("currency") or ""), source))
            n += 1
        audit(conn, user_id, "output.records", f"project:{project_id}", f"{n} rows {source}")
    return {"rows": n}


# ----------------------------------------------------------------------------- AI 映射

MAP_SYSTEM = """你是工程商务人员，负责把P6进度作业对应到工程量清单子目，以便按完成工程量计算产值。
对每个作业，从给定候选清单中选出最匹配的一项（工作内容与计量单位都要匹配），没有合适的填空字符串；factor为作业工程量换算到清单单位的系数，通常为1。
只输出JSON：{"maps":[{"activity_code":"作业代码","boq_code":"清单编码或空","factor":1,"reason":"简要理由"}]}"""


def _grams(s: str) -> set[str]:
    s = re.sub(r"[\s\d#（）()\-_/、，,.]+", "", s or "")
    return {s[i:i + 2] for i in range(len(s) - 1)} | set(s)


def suggest_map(conn, project_id: int, user_id: int | None, limit: int = 120) -> dict:
    boq = all_(conn, "SELECT * FROM boq_items WHERE project_id=?", (project_id,))
    if not boq:
        raise ValueError("请先导入工程量清单")
    done = {r["activity_code"] for r in all_(conn, "SELECT activity_code FROM boq_map WHERE project_id=? AND status IN ('confirmed','rejected')", (project_id,))}
    acts = [a for a in p6.current_activities(conn, project_id) if not a["is_milestone"] and a["code"] not in done][:limit]
    bg = [(b, _grams(b["name"])) for b in boq]
    by_code = {b["code"]: b for b in boq}
    made = 0
    for i in range(0, len(acts), 25):
        batch = acts[i:i + 25]
        lines, cands = [], {}
        for a in batch:
            ag = _grams(a["name"] + (a["wbs_path"] or "").split(" / ")[-1])
            ranked = sorted(bg, key=lambda x: -len(ag & x[1]))[:6]
            cands[a["code"]] = {b["code"] for b, _ in ranked}
            lines.append(f"作业 {a['code']} {a['name']}（{a['wbs_path']}）候选：" + "；".join(f"{b['code']} {b['name']} [{b['unit']}]" for b, _ in ranked))

        def mock(batch=batch, cands=cands):
            out = []
            for a in batch:
                ag = _grams(a["name"])
                best = max((by_code[c] for c in cands[a["code"]]), key=lambda b: len(ag & _grams(b["name"])), default=None)
                ok = best is not None and len(ag & _grams(best["name"])) >= 3
                out.append({"activity_code": a["code"], "boq_code": best["code"] if ok else "", "factor": 1, "reason": "（离线模拟）名称相似"})
            return {"maps": out}

        def norm(d, cands=cands):
            if not isinstance(d, dict) or not isinstance(d.get("maps"), list):
                raise ValueError("缺少maps")
            return [m for m in d["maps"] if isinstance(m, dict) and m.get("activity_code") in cands]
        try:
            res = call_json("output.map", system=MAP_SYSTEM, user="\n".join(lines), prompt_version="map-v1-20261006", mock=mock,
                            validate=norm, project_id=project_id, user_id=user_id, max_tokens=3000, input_meta={"acts": len(batch)})
        except AIError:
            continue
        with tx(conn):
            for mp in res.data:
                code = str(mp.get("boq_code") or "")
                if code not in cands[mp["activity_code"]]:
                    continue
                f = _num(mp.get("factor")) or 1.0
                conn.execute("""INSERT INTO boq_map (project_id, activity_code, boq_id, factor, status, reason, ai_run_id, updated_at)
                                VALUES (?,?,?,?,?,?,?,?) ON CONFLICT(project_id, activity_code) DO UPDATE SET boq_id=excluded.boq_id,
                                factor=excluded.factor, reason=excluded.reason, ai_run_id=excluded.ai_run_id, updated_at=excluded.updated_at
                                WHERE boq_map.status='suggested'""",
                             (project_id, mp["activity_code"], by_code[code]["id"], f, "suggested", str(mp.get("reason") or "")[:200], res.run_id, now_iso()))
                made += 1
    return {"suggested": made, "activities": len(acts)}


def mappings(conn, project_id: int) -> list[dict]:
    acts = {a["code"]: a for a in p6.current_activities(conn, project_id)}
    rows = all_(conn, """SELECT m.*, b.code boq_code, b.name boq_name, b.unit, b.unit_price, b.currency FROM boq_map m
                         JOIN boq_items b ON b.id=m.boq_id WHERE m.project_id=? ORDER BY m.status, m.activity_code""", (project_id,))
    return [{**r, "activity_name": acts.get(r["activity_code"], {}).get("name", "（不在当前计划）")} for r in rows]


def set_map(conn, project_id: int, user_id: int, ids: list[int], status: str) -> int:
    if status not in ("confirmed", "rejected", "suggested"):
        raise ValueError("状态无效")
    n = 0
    with tx(conn):
        for i in ids:
            n += conn.execute("UPDATE boq_map SET status=?, confirmed_by=?, updated_at=? WHERE id=? AND project_id=?",
                              (status, user_id, now_iso(), i, project_id)).rowcount
        audit(conn, user_id, f"boq_map.{status}", f"project:{project_id}", f"{n}")
    return n


# ----------------------------------------------------------------------------- 产值计算

def compute(conn, project_id: int, start: str, end: str) -> dict:
    """产值统计。total = 自报 + 核定（原口径不变）；另给出拆分：
    自报 = 来自“待审核”日志的工程量；核定 = 来自“港湾已审核”日志的工程量。失效（退回）行不计。"""
    maps = {m["activity_code"]: m for m in mappings(conn, project_id) if m["status"] == "confirmed"}
    rows = all_(conn, """SELECT lp.activity_code, lp.log_date, lp.qty, lp.unit, lp.log_id, l.status FROM log_progress lp JOIN logs l ON l.id=lp.log_id
                         WHERE lp.project_id=? AND l.status IN ('submitted','approved') AND lp.voided_at IS NULL
                         AND lp.log_date BETWEEN ? AND ? AND lp.qty IS NOT NULL ORDER BY lp.log_date, lp.id""",
                      (project_id, start, end))
    by_act: dict[str, dict] = {}
    by_day: dict[str, float] = defaultdict(float)
    unmapped, unit_mismatch, currency = defaultdict(lambda: {"self": 0.0, "approved": 0.0}), [], ""
    src: dict[str, list[int]] = {"self": [], "approved": []}
    for r in rows:
        k = "approved" if r["status"] == "approved" else "self"
        if r["log_id"] not in src[k]:
            src[k].append(r["log_id"])
        m = maps.get(r["activity_code"])
        if not m or m["unit_price"] is None:
            unmapped[f"{r['activity_code']}|{r['unit']}"][k] += r["qty"]
            continue
        if (r["unit"] or "").lower() != (m["unit"] or "").lower() and m["factor"] == 1:
            unit_mismatch.append({"activity_code": r["activity_code"], "log_unit": r["unit"], "boq_unit": m["unit"]})
            continue
        v = r["qty"] * m["factor"] * m["unit_price"]
        currency = currency or m["currency"]
        a = by_act.setdefault(r["activity_code"], {"activity_code": r["activity_code"], "name": m["activity_name"], "boq": m["boq_code"],
                                                    "qty": 0.0, "unit": m["unit"], "value": 0.0, "qty_self": 0.0, "qty_approved": 0.0,
                                                    "value_self": 0.0, "value_approved": 0.0, "log_ids_self": [], "log_ids_approved": []})
        a["qty"] += r["qty"] * m["factor"]
        a["value"] += v
        a["qty_" + k] += r["qty"] * m["factor"]
        a["value_" + k] += v
        if r["log_id"] not in a["log_ids_" + k]:
            a["log_ids_" + k].append(r["log_id"])
        by_day[r["log_date"]] += v
    total = round(sum(a["value"] for a in by_act.values()), 2)
    r2 = lambda x: round(x, 2)  # noqa: E731
    return {"start": start, "end": end, "total": total, "currency": currency,
            "self_total": r2(sum(a["value_self"] for a in by_act.values())), "approved_total": r2(sum(a["value_approved"] for a in by_act.values())),
            "log_ids_self": src["self"], "log_ids_approved": src["approved"],
            "by_activity": sorted(({**a, "qty": r2(a["qty"]), "value": r2(a["value"]), "qty_self": r2(a["qty_self"]), "qty_approved": r2(a["qty_approved"]),
                                    "value_self": r2(a["value_self"]), "value_approved": r2(a["value_approved"])} for a in by_act.values()), key=lambda a: -a["value"]),
            "by_day": [{"day": d, "value": round(v, 2)} for d, v in sorted(by_day.items())],
            "unmapped": [{"activity_code": k.split("|")[0], "unit": k.split("|")[1], "qty": r2(v["self"] + v["approved"]),
                          "qty_self": r2(v["self"]), "qty_approved": r2(v["approved"])} for k, v in unmapped.items()],
            "unit_mismatch": unit_mismatch[:20],
            "note": "内部产值统计（非计量认证）：日志工程量×清单单价，不是业主计量或结算金额；自报=分包提交待审核，核定=港湾已审核"}


def weekly_series(conn, project_id: int, weeks: int = 16, end: date | None = None) -> list[dict]:
    end = end or date.today()
    monday = end - timedelta(days=end.weekday())
    recs = {r["period_start"]: r for r in all_(conn, "SELECT * FROM output_records WHERE project_id=? ORDER BY period_start", (project_id,))}
    out = []
    for i in range(weeks - 1, -1, -1):
        s = monday - timedelta(days=7 * i)
        e = s + timedelta(days=6)
        c = compute(conn, project_id, s.isoformat(), e.isoformat())
        rec = recs.get(s.isoformat())
        out.append({"week": s.isoformat(), "system": c["total"] or None, "record_actual": rec["actual"] if rec else None,
                    "planned": rec["planned"] if rec else None, "source": rec["source"] if rec else None,
                    # 系统统计的自报/核定拆分（自报+核定=system）与来源日志；无统计时为 None（不补零）
                    "system_self": c["self_total"] if c["total"] else None, "system_approved": c["approved_total"] if c["total"] else None,
                    "log_ids_self": c["log_ids_self"], "log_ids_approved": c["log_ids_approved"]})
    return out


def month_forecast(series: list[dict], today: date | None = None) -> dict:
    """月末预测：近4周平均周产值 × 本月剩余周数 + 本月已完成（只用实际值，不足4周不预测）。"""
    today = today or date.today()
    vals = [w["record_actual"] if w["record_actual"] is not None else w["system"] for w in series]
    recent = [v for v in vals[-5:-1] if v is not None]
    if len(recent) < 4:
        return {"forecast": None, "note": "近4周产值数据不足，不做预测"}
    avg = sum(recent) / 4
    month_start = today.replace(day=1)
    mtd = sum((v or 0) for w, v in zip(series, vals) if date.fromisoformat(w["week"]) >= month_start)
    nxt = (month_start + timedelta(days=32)).replace(day=1)
    remain_weeks = (nxt - today).days / 7
    return {"forecast": round(mtd + avg * remain_weeks, 2), "avg_week": round(avg, 2), "mtd": round(mtd, 2),
            "note": "近4周平均周产值×本月剩余周数+本月已完成"}


ANALYZE_SYSTEM = """你是项目商务经理。根据给定的产值统计写简短分析：本周产值与计划/上周对比、主要贡献作业、偏差原因（只能引用给定日志问题）、需要采取的措施。
只能使用给定数字，不得自行计算新数字。只输出JSON：{"summary":"两句话结论","drivers":["主要贡献或拖累作业"],"actions":["建议措施"]}"""


def analyze(conn, project_id: int, user_id: int | None) -> dict:
    series = weekly_series(conn, project_id, 8)
    cur = series[-1]
    week = compute(conn, project_id, cur["week"], (date.fromisoformat(cur["week"]) + timedelta(days=6)).isoformat())
    fc = month_forecast(series)
    issues = []
    for r in all_(conn, "SELECT id, content_json FROM logs WHERE project_id=? AND log_date>=? AND status IN ('submitted','approved')", (project_id, cur["week"])):
        issues += [f"L{r['id']} {i.get('desc')}" for i in loads(r["content_json"], {}).get("issues", [])[:2]]
    facts = ("近8周（周起 系统产值 记录实际 计划）：\n" + "\n".join(f"{w['week']} {w['system']} {w['record_actual']} {w['planned']}" for w in series) +
             f"\n本周按作业：" + "；".join(f"{a['activity_code']} {a['name']} {a['value']:g}" for a in week["by_activity"][:8]) +
             f"\n月末预测：{fc.get('forecast')}（{fc['note']}）\n本周日志问题：" + ("；".join(issues[:10]) or "无"))
    res = call_json("output.analyze", system=ANALYZE_SYSTEM, user=facts, prompt_version="output-v1-20261006",
                    mock=lambda: {"summary": f"（离线模拟）本周系统统计产值 {week['total']:g}。", "drivers": [a["name"] for a in week["by_activity"][:2]], "actions": []},
                    validate=lambda d: {"summary": str(d.get("summary") or ""), "drivers": [str(x) for x in d.get("drivers") or []][:4],
                                        "actions": [str(x) for x in d.get("actions") or []][:4]},
                    project_id=project_id, user_id=user_id, max_tokens=800)
    out = {**res.data, "week": week, "series": series, "month_forecast": fc, "at": now_iso()}
    conn.execute("INSERT OR REPLACE INTO knowledge (project_id, kind, key, value_json, ai_run_id, updated_at) VALUES (?,?,?,?,?,?)",
                 (project_id, "output_analysis", "latest", dumps(out), res.run_id, now_iso()))
    return out


def overview(conn, project_id: int) -> dict:
    series = weekly_series(conn, project_id, 16)
    boq = one(conn, "SELECT COUNT(*) n, MAX(currency) cur FROM boq_items WHERE project_id=?", (project_id,))
    mp = one(conn, "SELECT SUM(status='confirmed') c, SUM(status='suggested') s FROM boq_map WHERE project_id=?", (project_id,))
    latest = one(conn, "SELECT value_json FROM knowledge WHERE project_id=? AND kind='output_analysis' AND key='latest'", (project_id,))
    cur_rec = [w for w in series if w["record_actual"] is not None]
    return {"series": series, "month_forecast": month_forecast(series), "boq_items": boq["n"], "currency": boq["cur"] or "",
            "maps_confirmed": mp["c"] or 0, "maps_suggested": mp["s"] or 0,
            "analysis": loads(latest["value_json"]) if latest else None, "has_records": bool(cur_rec)}
