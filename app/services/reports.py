"""周报/月报：统计事实冻结入库 → 交融起草叙述 → 数字守卫 → Word 导出。"""
from __future__ import annotations

import re
import time
import io
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

from ..ai import report_agent
from ..ai.client import call_json
from ..config import settings
from ..db import all_, dumps, event, insert, loads, now_iso, one, tx
from . import p6
from .progress import planned_pct
from .p6ext import norm_unit
from . import act_names as _an

LEVEL_NAMES = {"red": "红色", "orange": "橙色", "yellow": "黄色"}
STATUS_NAMES = {"open": "待处理", "confirmed": "已确认", "false_alarm": "误报", "closed": "已关闭"}
_QUANTITY = re.compile(r"(?<![A-Za-z\d.])(\d+(?:\.\d+)?)\s*"
                       r"(立方米|平方米|立方|平方|方(?!面)|米|吨|根|片|㎡|(?:m\^?[23]|m[²³]|km|m|t|nos?)(?![a-z\d]))", re.I)
_TEXT_QUANTITY = re.compile(r"[零一二三四五六七八九十百千万]+\s*(方|根|米|吨|立方|平方)")


# 按完整标识核验。保留编号前缀、大小写、前导零，不能因数字恰好等于工程量而放行。
_REFERENCE = re.compile(
    r"(?P<date>(?<!\d)(?:\d{4}[-/年]\d{1,2}[-/月]\d{1,2}日?|\d{1,2}月\d{1,2}日)(?!\d))"
    r"|(?P<station>(?<![A-Za-z\d])(?:[A-Za-z]*[Kk]|[Cc][Hh])\s*\d+\s*\+\s*\d+(?:\.\d+)?)"
    r"|(?P<pier>(?<![\d.])\d+\s*[#号]\s*墩)"
    r"|(?P<document>(?<![A-Za-z\d])(?=[A-Za-z\d_－./-]*\d)(?=[A-Za-z\d./]*[-_－])"
    r"[A-Za-z][A-Za-z\d]*(?:[-_－./][A-Za-z\d]+)+)")
_DOCUMENT_CONTEXT = re.compile(r"编号|单号|票号|原单|登记|重复|重报|剔除|扣除|核减|更正|冲销|作废")


def _document_use(text, match):
    """只认可有单号或更正语境的独立标记，不能把紧跟单位的数值当作编号。"""
    before = re.split(r"[。；;，,\n]", text[:match.start()])[-1][-16:]
    after = re.split(r"[。；;，,\n]", text[match.end():], maxsplit=1)[0][:16]
    return (_DOCUMENT_CONTEXT.search(before + " " + after)
            and not re.search(r"[-_－/＋+.·]\s*$", before)
            and not re.match(r"\s*(?:[-_－/＋+]|[.·][A-Za-z\d]|[%％]|立方|平方|[米吨根片方人台张项天个套车次]|m|km|t|nos?\b)", after, re.I))


def _verified_documents(facts):
    """只读本报冻结索引，不把更正理由里的旧数量或其他数字送进起草提示词。"""
    approved = {(p.get("code"), lid): p for p in facts.get("progress", []) for lid in p.get("log_ids_approved", [])}
    references = defaultdict(list)
    totals = defaultdict(float)
    for entry in (facts.get("field_index") or {}).get("entries", []):
        code = entry.get("code")
        if ((code, entry.get("log_id")) in approved and entry.get("origin") == "approved"
                and isinstance(entry.get("qty"), (int, float))):
            totals[code, norm_unit(entry.get("unit") or "")] += entry["qty"]
        reason = entry.get("correction_reason") or ""
        numbers = [m for m in _REFERENCE.finditer(reason) if m.lastgroup == "document"]
        for m in numbers:
            references[m[0]].append((entry, len(numbers) == 1 and _document_use(reason, m)))
    verified = set()
    for token, uses in references.items():
        if len(uses) != 1:  # 同号多处引用，不能判定是哪笔更正
            continue
        e, explicit = uses[0]
        choice = e.get("choice") or {}
        progress = approved.get((e.get("code"), e.get("log_id")))
        unit = norm_unit(e.get("unit") or "")
        total = round(totals[e.get("code"), unit], 2)
        if (explicit and progress and e.get("period") == "week" and e.get("origin") == "approved"
                and e.get("confirmed_at") and choice.get("decision") == "modify"
                and e.get("qty") is not None and choice.get("final") == e["qty"] and choice.get("ai") != e["qty"]
                and unit and any(norm_unit(q["unit"]) == unit and q.get("approved") == total
                                 and q.get("qty") == round(total + q.get("self", 0), 2) for q in progress["qty"])):
            verified.add(token)
    return verified


def _reference_key(m):
    if m.lastgroup == "date":
        return ("date", *(int(n) for n in re.findall(r"\d+", m[0])))
    return m.lastgroup, re.sub(r"\s+", "", m[0]).upper().replace("#", "号")


def number_checks(narrative: dict, facts: dict, prompt: str) -> list[dict]:
    """同一个数字也可能是日期、人数或百分比。写作完成量时，另核对数量和单位。"""
    issues = []
    known = {_reference_key(m) for m in _REFERENCE.finditer(prompt) if m.lastgroup != "document"}
    known |= {("date", key[2], key[3]) for key in known if key[0] == "date" and len(key) == 4}
    documents = _verified_documents(facts)
    allowed = {(q["qty"], norm_unit(q["unit"])) for p in facts.get("progress", []) for q in p["qty"]}
    fields = {"progress", "overview"} | {s["key"] for s in facts.get("template", {}).get("sections", [])
                                        if s.get("table") == "progress"}
    for field, value in narrative.items():
        text = "；".join(value) if isinstance(value, list) else str(value)

        def check_reference(match):
            if match.lastgroup == "document":
                valid = field in fields and match[0] in documents and _document_use(text, match)
            else:
                valid = _reference_key(match) in known
            if not valid:
                issues.append({"field": field, "number": match[0]})
            return " "  # 仅遮住本次已核验的完整标识，不影响相邻数字

        scrub = _REFERENCE.sub(check_reference, text)
        issues.extend(report_agent.number_guard({field: scrub}, prompt))
        if field not in fields:
            continue
        for match in _QUANTITY.finditer(text):
            number, unit = match.groups()
            if (float(number), norm_unit(unit)) not in allowed:
                issue = {"field": field, "number": number}
                if issue not in issues:
                    issues.append(issue)
    return issues


def has_snapshot(facts: dict) -> bool:
    """详情、起草和 Word 都要用的基础底稿。旧稿没有后增的溯源索引也可照常阅读。"""
    if not isinstance(facts, dict) or not isinstance(facts.get("logs"), dict):
        return False
    logs = facts["logs"]
    return (all(isinstance(facts.get(k), str) and facts[k] for k in ("project", "period_start", "period_end"))
            and isinstance(facts.get("photos"), int) and isinstance(logs.get("ids"), list)
            and all(isinstance(logs.get(k), int) for k in ("count", "authors"))
            and all(isinstance(facts.get(k), list) for k in
                    ("progress", "issues", "next", "labor", "machinery", "alerts", "works")))


def period_for(kind: str, ref: str | None) -> tuple[str, str]:
    d = date.fromisoformat(ref) if ref else date.today()
    if kind == "week":
        start = d - timedelta(days=d.weekday())
        return start.isoformat(), (start + timedelta(days=6)).isoformat()
    start = d.replace(day=1)
    nxt = (start + timedelta(days=32)).replace(day=1)
    return start.isoformat(), (nxt - timedelta(days=1)).isoformat()


def _finding_sources(rows):
    from .findings import status_label
    result = []
    for row in rows:
        data = loads(row["body_json"], {}) or {}
        original = row["ref_id"] if row["ref_type"] == "media" else data.get("media_id")
        result.append({"id": row["id"], "title": row["title"], "created_at": row["created_at"],
                       "confirmed_at": row["confirmed_at"], "resolved_at": row["resolved_at"],
                       "revision": row.get("handling_version"), "status": row["status"],
                       "label": status_label(row),
                       "before": original if isinstance(original, int) else None, "after": row["rectify_media_id"]})
    return result


def _inspections(conn, pid, start, end):
    """保留监理登记与证据齐备两个结论。旧批次保留在原期，不能证明本批放行。"""
    from . import conceal
    rows = all_(conn, """SELECT * FROM conceal_records WHERE project_id=?
            AND substr(COALESCE(NULLIF(inspection_date,''),created_at),1,10) BETWEEN ? AND ? ORDER BY id""",
                (pid, start, end))
    out = []
    for row in rows:
        check = conceal.verified_snapshot(conn, row)
        missing = check.get("shots") or []
        complete = check.get("complete") is True
        batch, current = conceal._basis(conn, row)
        status = conceal.STATUS_NAME.get(row["status"], "待核")
        if row["status"] == "passed" and not complete:
            status = "已登记通过，证据待补核"
        elif row.get("correcting"):
            status = "补正复核通过" if row["status"] == "passed" else "补正中 · " + status
        out.append({"id": row["id"], "revision": row.get("revision"), "part": row["part"],
                    "date": row["inspection_date"] or row["created_at"][:10], "batch": batch, "current": current,
                    "status": row["status"], "label": status, "complete": complete, "missing_shots": missing})
    return out


def build_facts(conn, project_id: int, start: str, end: str, *, field_index: dict | None = None) -> dict:
    project = one(conn, "SELECT * FROM projects WHERE id=?", (project_id,))
    # 施工内容/人机料/问题取已确认的每日日志；工程量与累计%只取正式进度记录（周确认），避免重复计量
    logs = all_(conn, """SELECT l.*, u.name author FROM logs l JOIN users u ON u.id=l.author_id WHERE l.project_id=? AND l.mode='ai'
                         AND l.period='day' AND l.status IN ('submitted','approved') AND l.log_date BETWEEN ? AND ? ORDER BY l.log_date, l.id""",
                      (project_id, start, end))
    weeks = all_(conn, """SELECT * FROM logs WHERE project_id=? AND mode='ai' AND period='week' AND status IN ('submitted','approved')
                          AND log_date<=? AND period_end>=?""", (project_id, end, start))
    techs = one(conn, "SELECT COUNT(*) n FROM users WHERE project_id=? AND role='tech' AND active=1", (project_id,))["n"]
    days = (min(date.fromisoformat(end), date.today()) - date.fromisoformat(start)).days + 1
    n_weeks = max(1, round(((date.fromisoformat(end) - date.fromisoformat(start)).days + 1) / 7))
    on_time = sum(1 for w in weeks if w["submitted_at"] and w["submitted_at"][:10] <= (date.fromisoformat(w["period_end"]) + timedelta(days=1)).isoformat())
    imp = p6.current_import(conn, project_id)
    acts = {a["code"]: a for a in p6.current_activities(conn, project_id)}

    works, issues = [], []
    qty: dict[str, dict[str, float]] = defaultdict(lambda: defaultdict(float))
    last_pct: dict[str, float] = {}
    labor_sum, mach_sum, labor_days, mach_days = defaultdict(float), defaultdict(float), defaultdict(set), defaultdict(set)
    materials: dict[tuple, float] = defaultdict(float)
    # 索引和统计读同一批记录。更正、确认人及时间只进入留档索引，不进入起草提示词。
    by_author_code = defaultdict(list)
    if field_index is not None:
        field_index.update(days=[], entries=[])
        excel_sources = {}
        for event in all_(conn, """SELECT e.ref_id,e.data_json FROM events e JOIN logs l
                                 ON e.ref_id=l.id AND e.project_id=l.project_id
                                 WHERE e.kind='log.submit' AND e.project_id=? AND l.log_date<=?
                                 AND COALESCE(l.period_end,l.log_date)>=? ORDER BY e.id""", (project_id, end, start)):
            frozen = loads(event["data_json"], {}) or {}
            if frozen.get("excel_sources"):
                excel_sources[event["ref_id"]] = frozen["excel_sources"]
        decisions = {(r["ref_id"], r["field_key"]): r
                     for r in all_(conn, """SELECT r.ref_id, r.field_key, r.ai_value, r.final_value, r.decision, r.reason
                                            FROM review_fields r JOIN logs l ON l.id=r.ref_id AND l.project_id=r.project_id
                                            WHERE r.project_id=? AND r.ref_type='log' AND r.kind='week_progress'
                                            AND l.period='week' AND l.log_date<=? AND l.period_end>=?""", (project_id, end, start))}
    for lg in logs:
        c = loads(lg["content_json"], {})
        if field_index is not None:
            field_index["days"].append({"id": lg["id"], "date": lg["log_date"], "version": lg["version"]})
            for code in {row.get("activity_code") for row in c.get("progress", []) if row.get("activity_code")}:
                by_author_code[lg["author_id"],lg["unit_owner"],lg["unit_role"],code].append((lg["log_date"], lg["id"]))
        for w in c.get("works", []):
            work = {"log_id": lg["id"], "date": lg["log_date"], "code": w.get("activity_code"),
                    "text": f"{w.get('part', '')}{w.get('process', '')}：{w.get('desc', '')}".strip("：")}
            # 各渠道日报原数都可能在周确认时更正。留原文供追溯，起草及数字守卫不采信自由文本中的旧量。
            if c.get("progress") or _QUANTITY.search(work["text"]) or _TEXT_QUANTITY.search(work["text"]):
                process = (w.get("process") or "").strip()
                work["process_only"] = process if not _QUANTITY.search(process) and not _TEXT_QUANTITY.search(process) else ""
            works.append(work)
        for x in c.get("labor", []):
            if x.get("count") is not None:
                labor_sum[x["trade"]] += x["count"]
                labor_days[x["trade"]].add(lg["log_date"])
        for x in c.get("machinery", []):
            if x.get("count") is not None:
                mach_sum[x["name"]] += x["count"]
                mach_days[x["name"]].add(lg["log_date"])
        for x in c.get("materials", []):
            if x.get("qty") is not None:
                materials[(x["name"], x.get("unit") or "", x.get("action") or "")] += x["qty"]
        for i in c.get("issues", []):
            issues.append({"log_id": lg["id"], "date": lg["log_date"], "author": lg["author"], **{k: i.get(k, "") for k in ("type", "severity", "desc", "measure", "activity_code")}})

    # 自报 = 日志待审核；核定 = 港湾已审核；失效（退回）行不计。合计 = 自报 + 核定，口径不变
    qty_by: dict[str, dict[str, dict[str, float]]] = {"self": defaultdict(lambda: defaultdict(float)), "approved": defaultdict(lambda: defaultdict(float))}
    unit_labels = {}
    prog_logs: dict[str, dict[str, list[int]]] = {"self": defaultdict(list), "approved": defaultdict(list)}
    for r in all_(conn, """SELECT lp.*, l.status lstatus, l.author_id, l.version, l.period, l.log_date start_day,
                          l.period_end, u.name reviewer, l.reviewed_at,l.unit_owner,l.unit_role,l.unit_company,l.unit_source,l.unit_version
                          FROM log_progress lp JOIN logs l ON l.id=lp.log_id AND l.project_id=lp.project_id
                          LEFT JOIN users u ON u.id=l.reviewed_by AND u.project_id=l.project_id
                          WHERE lp.project_id=? AND l.status IN ('submitted','approved')
                          AND lp.voided_at IS NULL AND lp.log_date BETWEEN ? AND ? ORDER BY lp.log_date, lp.id""", (project_id, start, end)):
        tk = "approved" if r["lstatus"] == "approved" else "self"
        if field_index is not None:
            # 周确认可能人工更正、补录，不拆摊到天。日报只能作为同人、同期、同作业的对照。
            related = [lid for day, lid in by_author_code[r["author_id"],r["unit_owner"],r["unit_role"],r["activity_code"]]
                       if r["start_day"] <= day <= (r["period_end"] or r["start_day"])]
            decision = decisions.get((r["log_id"], r["activity_code"]))
            choice = ({"ai": loads(decision["ai_value"]), "final": loads(decision["final_value"]),
                       "decision": decision["decision"]} if decision else None)
            excel = excel_sources.get(r["log_id"], {}).get(str(r["id"]))
            field_index["entries"].append({**({"excel_rows": excel} if excel else {}), "log_id": r["log_id"], "version": r["version"], "origin": tk,
                                           "company": r["unit_company"] or "归属待核", "unit_source":r["unit_source"] or "旧版缺证",
                                           "unit_version":r["unit_version"],
                                           "code": r["activity_code"], "qty": r["qty"], "unit": r["unit"],
                                           "pct": r["pct"], "period": r["period"], "date": r["log_date"],
                                           "choice": choice, "correction_reason": decision["reason"] if decision else "",
                                           "confirmed_by": r["reviewer"] if tk == "approved" else None,
                                           "confirmed_at": r["reviewed_at"] if tk == "approved" else None,
                                           "days": related if r["period"] == "week" else [r["log_id"]]})
        if r["qty"] is not None:
            unit = unit_labels.setdefault((r["activity_code"], norm_unit(r["unit"])), r["unit"] or "")
            qty[r["activity_code"]][unit] += r["qty"]
            qty_by[tk][r["activity_code"]][unit] += r["qty"]
        if r["log_id"] not in prog_logs[tk][r["activity_code"]]:
            prog_logs[tk][r["activity_code"]].append(r["log_id"])
        if r["pct"] is not None:
            last_pct[r["activity_code"]] = r["pct"]
    end_day = date.fromisoformat(end)
    dd = date.fromisoformat(imp["data_date"]) if imp else None
    progress = []
    for code in sorted(set(qty) | set(last_pct)):
        a = acts.get(code, {})
        planned = planned_pct(a, min(end_day, date.today()), dd) if a and dd else None
        plan = round(planned, 1) if planned is not None else None
        endp = last_pct.get(code)
        progress.append({"code": code, "name": a.get("name", "（不在当前计划）"),
                         "qty": [{"qty": round(v, 2), "unit": u, "self": round(qty_by["self"][code].get(u, 0.0), 2),
                                  "approved": round(qty_by["approved"][code].get(u, 0.0), 2)} for u, v in qty[code].items()],
                         "log_ids_self": prog_logs["self"].get(code, []), "log_ids_approved": prog_logs["approved"].get(code, []),
                         "end_pct": endp, "plan_pct": plan, "gap": round(endp - plan, 1) if endp is not None and plan is not None else None,
                         "critical": bool(a.get("is_critical"))})
    alerts = all_(conn, """SELECT id, level, title, status FROM alerts WHERE project_id=? AND rule<>'stale' AND substr(last_detected,1,10)>=? AND substr(first_detected,1,10)<=?
                           ORDER BY CASE level WHEN 'red' THEN 0 WHEN 'orange' THEN 1 ELSE 2 END, id""", (project_id, start, end))
    nxt_start, nxt_end = end_day + timedelta(days=1), end_day + timedelta(days=7 if (end_day - date.fromisoformat(start)).days < 8 else 31)
    nxt = [{"code": a["code"], "name": a["name"], "start": a["early_start"], "finish": a["early_finish"], "critical": bool(a["is_critical"])}
           for a in acts.values() if not a.get("act_finish") and a.get("early_start") and a.get("early_finish")
           and date.fromisoformat(a["early_start"]) <= nxt_end and date.fromisoformat(a["early_finish"]) >= nxt_start]
    nxt.sort(key=lambda n: (not n["critical"], n["start"]))
    # 冻结当时的照片引用，不向报表暴露文件路径、定位或上传者资料。
    photo_refs = all_(conn, """SELECT m.id, m.log_id, l.log_date, m.taken_at, m.uploaded_at
                                FROM media m JOIN logs l ON l.id=m.log_id AND l.project_id=m.project_id
                                WHERE l.project_id=? AND l.mode='ai' AND l.status IN ('submitted','approved')
                                AND l.log_date BETWEEN ? AND ? ORDER BY l.log_date, l.id, m.id""", (project_id, start, end))
    from . import output as output_svc, schedule
    fc = schedule.latest_forecast(conn, project_id)
    milestones = [{**m, "prob_pct": round(m["on_time_prob"] * 100) if m["on_time_prob"] is not None else None} for m in schedule.with_prob_text(dict(fc or {})).get("milestones", [])][:12]
    out = output_svc.compute(conn, project_id, start, end)
    records = [r for day, r in output_svc.period_records(conn, project_id).items() if start <= day <= end]
    currencies = {r["currency"] for r in records}
    if out["by_activity"]:
        currencies.add(out["currency"])
    if len(currencies) > 1 or out["currency_conflict"]:
        out_facts = {"total": None, "note": "币种不一致，未汇总产值"}
    elif records or out["by_activity"]:
        def record_sum(key):
            values = [r[key] for r in records if r[key] is not None]
            return round(sum(values), 2) if values else None
        out_facts = {**out, "currency": next(iter(currencies)), "record_actual": record_sum("actual"),
                     "planned": record_sum("planned"), "baseline": record_sum("baseline")}
        if not out["by_activity"]:
            out_facts.update(total=None, self_total=None, approved_total=None)
    else:
        out_facts = {"total": None}
    rows = all_(conn, """SELECT * FROM findings WHERE project_id=? AND agent IN ('safety','quality')
                     AND status<>'dismissed' AND substr(created_at,1,10) BETWEEN ? AND ? ORDER BY id""",
                (project_id, start, end))
    fs = [x for x in rows if x["agent"] == "safety" and x["confirmed_at"]]
    candidates = [x["id"] for x in rows if x["agent"] == "safety" and not x["confirmed_at"] and x["status"] == "open"]
    qs = [x for x in rows if x["agent"] == "quality" and x["confirmed_at"] and x["kind"] != "qc_reminder"]
    cats: dict[str, int] = defaultdict(int)
    for f in fs:
        cats[(loads(f["body_json"], {}) or {}).get("category") or "日志上报"] += 1
    open_high = all_(conn, """SELECT id, title, due_date FROM findings WHERE project_id=? AND agent='safety' AND level='high' AND confirmed_at IS NOT NULL
                              AND substr(created_at,1,10)<=? AND status IN ('open','rectifying','rejected') ORDER BY id""", (project_id, end))
    safety = {"pending": len(candidates), "pending_ids": candidates, "records": _finding_sources(fs),
              "found": len(fs), "high": sum(1 for f in fs if f["level"] == "high"), "resolved": sum(1 for f in fs if f["status"] == "resolved"),
              "open": sum(1 for f in fs if f["status"] in ("open", "rectifying", "rejected")), "by_category": dict(cats), "open_high": open_high}
    quality = {"issues": len(qs), "resolved": sum(x["status"] == "resolved" for x in qs), "records": _finding_sources(qs),
               "reminders": sum(x["agent"] == "quality" and x["kind"] == "qc_reminder" and bool(x["confirmed_at"]) for x in rows),
               "inspections": _inspections(conn, project_id, start, end)}
    from . import recovery_tracking
    return {
        "recovery_changes": recovery_tracking.changes(conn, project_id, start, end),
        "milestones": milestones, "output": out_facts, "safety": safety, "quality": quality,
        "project": project["name"], "period_start": start, "period_end": end,
        "p6_import_id": imp["id"] if imp else None,
        "p6": {"file": imp["file_name"], "data_date": imp["data_date"]} if imp else None,
        "logs": {"count": len(logs), "expected": techs * max(days, 0), "on_time": on_time, "authors": len({l["author_id"] for l in logs}),
                 "ids": [l["id"] for l in logs], "weeks": len(weeks), "weeks_expected": techs * n_weeks},
        "photos": len(photo_refs), "photo_refs": photo_refs, "works": works, "issues": issues, "progress": progress,
        "labor": [{"name": k, "avg": round(v / len(labor_days[k]), 1)} for k, v in sorted(labor_sum.items(), key=lambda x: -x[1])],
        "machinery": [{"name": k, "avg": round(v / len(mach_days[k]), 1)} for k, v in sorted(mach_sum.items(), key=lambda x: -x[1])],
        "materials": [{"name": k[0], "unit": k[1], "action": k[2], "qty": round(v, 2)} for k, v in materials.items()],
        "alerts": [{**a, "level_name": LEVEL_NAMES[a["level"]], "status_name": STATUS_NAMES[a["status"]]} for a in alerts],
        "next": nxt,
    }


def get_template(conn, project_id: int, kind: str) -> dict:
    row = one(conn, "SELECT value_json FROM knowledge WHERE project_id=? AND kind='report_template' AND key=?", (project_id, kind))
    return loads(row["value_json"]) if row else report_agent.default_template(kind)


def save_template(conn, project_id: int, kind: str, tpl: dict, user_id: int) -> dict:
    if kind not in ("week", "month"):
        raise ValueError("kind 只能是 week 或 month")
    clean = report_agent.validate_template(tpl, kind)
    conn.execute("INSERT OR REPLACE INTO knowledge (project_id, kind, key, value_json, ai_run_id, updated_at) VALUES (?,?,?,?,?,?)",
                 (project_id, "report_template", kind, dumps(clean), None, now_iso()))
    return clean


def sources_changed(conn, project_id: int, facts: dict) -> bool:
    """新草稿校验主要业务依据。已发布快照及旧版本不回填。"""
    if "p6_import_id" not in facts:
        return False
    index = {} if "field_index" in facts else None
    fresh = build_facts(conn, project_id, facts["period_start"], facts["period_end"], field_index=index)
    if index is not None and index != facts["field_index"]:
        return True
    fields = ("p6_import_id", "logs", "progress", "output", "works", "labor", "machinery", "materials", "issues",
              "safety", "quality", "alerts", "milestones", "next")
    if "recovery_changes" in facts:
        fields += ("recovery_changes",)
    if "photo_refs" in facts:
        fields += ("photo_refs",)
    return any(fresh[k] != facts.get(k) for k in fields)


def week_handoff(conn, log: dict) -> dict:
    """核定后只定位原周期，已有同依据的版本优先复用，过期或旧版不自动覆盖。"""
    start, end = period_for("week", log["log_date"])
    pid = log["project_id"]
    census = one(conn, """SELECT COUNT(*) n, COUNT(CASE WHEN status='submitted' THEN 1 END) pending
                           FROM logs WHERE project_id=? AND mode='ai' AND period='day'
                           AND status IN ('submitted','approved') AND log_date BETWEEN ? AND ?""", (pid, start, end))
    last = one(conn, """SELECT id, status, facts_json FROM reports WHERE project_id=? AND kind='week'
                         AND period_start=? AND period_end=? ORDER BY id DESC LIMIT 1""", (pid, start, end))
    result = {"start": start, "end": end, "count": census["n"], "pending": census["pending"], "latest": None}
    if last:
        facts = loads(last["facts_json"], {})
        current = "field_index" in facts and not sources_changed(conn, pid, facts)
        result["latest"] = {"id": last["id"], "status": last["status"], "current": current}
    return result


def report_photos(facts: dict) -> list[dict]:
    """旧快照只有张数时不拼接后来上传的照片。原图和缩略图沿用受权限控制的媒体接口。"""
    photos = []
    for m in facts.get("photo_refs", []):
        stamp = m["taken_at"] or m["uploaded_at"]
        prefix = "拍摄" if m["taken_at"] else "上传"
        photos.append({"id": m["id"], "thumb": f"/api/media/{m['id']}/thumb", "url": f"/api/media/{m['id']}/file",
                       "time": f"{prefix} {stamp[:16].replace('T', ' ')}" if stamp else "",
                       "caption": f"{m['log_date']} 施工日志 L{m['log_id']}"})
    return photos


def snapshot_names(facts):
    """重开、下载均按成稿时的作业名称展示，旧稿从已冻结的统计行还原。"""
    rows = [r for k in ("progress", "milestones", "next") for r in facts.get(k, [])
            if r.get("code") and r.get("name")]
    names = _an.build(rows)
    names.update(facts.get("activity_labels", {}))
    return names


def generate(conn, project_id: int, user: dict, kind: str, ref: str | None, *, previous_id=-1) -> dict:
    start, end = period_for(kind, ref)
    t0 = time.monotonic()
    index = {}
    facts = build_facts(conn, project_id, start, end, field_index=index)
    if not facts["logs"]["count"]:
        raise ValueError("该周期没有已提交的日志，无法生成报表")
    tpl = get_template(conn, project_id, kind)
    facts["template"] = tpl
    prompt = report_agent.build_prompt(facts)
    result = call_json(
        f"report.{kind}", system=report_agent.system_prompt(tpl), user=prompt,
        prompt_version=report_agent.PROMPT_VERSION, mock=lambda: report_agent.mock(facts, tpl), validate=lambda d: report_agent.normalize(d, tpl),
        project_id=project_id, user_id=user["id"], max_tokens=3500, input_meta={"logs": facts["logs"]["count"], "period": [start, end],
            "day_ids": sorted({d["id"] for d in index["days"]} | {e["log_id"] for e in index["entries"]})},
    )
    facts["draft_provider"] = result.provider
    stance = report_agent.stance_fix(result.data, facts)   # 定性与表格/预警矛盾的句子先改掉，再做数字守卫（验收 I11）
    facts["field_index"] = index
    guard = stance + number_checks(result.data, facts, prompt)
    tcheck = report_agent.template_check(result.data, tpl)
    names = _an.names(conn, project_id)
    facts["activity_labels"] = {c: names[c] for c in snapshot_names(facts) if c in names}
    with tx(conn):
        # 另一窗口在模型运行期间已起草同周期稿件，沿用该稿，避免一次交接生成两版。
        if previous_id != -1:
            latest = one(conn, """SELECT * FROM reports WHERE project_id=? AND kind=? AND period_start=?
                              AND period_end=? ORDER BY id DESC LIMIT 1""", (project_id, kind, start, end))
            if latest and latest["id"] != previous_id:
                return latest
        rid = insert(conn, "reports", {
            "project_id": project_id, "kind": kind, "period_start": start, "period_end": end, "facts_json": dumps(facts),
            "narrative_json": dumps(result.data), "number_check_json": dumps(guard + [{"field": x["field"], "number": "", "issue": x["issue"]} for x in tcheck]),
            "ai_run_id": result.run_id, "status": "draft", "created_by": user["id"], "created_at": now_iso(), "gen_seconds": round(time.monotonic() - t0, 1),
        })
        event(conn, "report.generate", project_id=project_id, user_id=user["id"], ref_id=rid, value=round(time.monotonic() - t0, 1),
              data={"kind": kind, "logs": facts["logs"]["count"]})
    return one(conn, "SELECT * FROM reports WHERE id=?", (rid,))


def _split_text(qty: list[dict], key: str) -> str:
    """某一层（self/approved）的完成量文字；没有这一层的数量写“0”，没有任何数量写“—”。旧报表事实里没有拆分字段，写“—”不补零。"""
    if not qty:
        return "—"
    if any(key not in q for q in qty):
        return "—"
    return "、".join(f"{q[key]:g}{q['unit']}" for q in qty)


# ----------------------------------------------------------------------------- 项目经理口径：报表不含产值节与自报/核定拆分

def output_keys(tpl: dict) -> set[str]:
    """模板里属于产值的栏目（键为 output 或挂产值表）。"""
    return {s["key"] for s in tpl.get("sections", []) if s.get("key") == "output" or s.get("table") == "output"}


_SENT_RE = re.compile(r"[^。；;！？!?\n]*(?:[。；;！？!?\n]|$)")


def strip_output(value):
    """其他栏目里顺带写到产值的句子（按中文句号/分号切句）去掉；字符串数组逐条处理，整条去空即删。"""
    if isinstance(value, list):
        return [x for x in (strip_output(v) for v in value) if x]
    if not isinstance(value, str) or "产值" not in value:
        return value
    return "".join(s for s in _SENT_RE.findall(value) if s and "产值" not in s).strip()


_SEC_NO = re.compile(r"^[一二三四五六七八九十]+、")


def _cn_no(n: int) -> str:
    d = "一二三四五六七八九"
    return d[n - 1] if n < 10 else "十" + (d[n - 11] if n > 10 else "") if n < 20 else str(n)


def renumber(sections: list[dict]) -> list[dict]:
    """剔除栏目后按显示顺序重新编号（“三、关键节点预测”后面接“四、安全管理”，不跳号）；标题不带编号的不动。网页与 Word 导出同一口径。"""
    out, n = [], 0
    for s in sections:
        if _SEC_NO.match(s.get("title") or ""):
            n += 1
            s = {**s, "title": _SEC_NO.sub(_cn_no(n) + "、", s["title"], count=1)}
        out.append(s)
    return out


def pm_scope(facts: dict, tpl: dict, narrative: dict, checks: list[dict], drop_output: bool = False) -> tuple[dict, dict, dict, list[dict]]:
    """给项目经理看的报表：去掉工程量的自报/核定拆分（日志审核数据，进度表与产值表同口径）；产值节只读照常显示（RJ 10-10）。
    drop_output=True（问答引用报表时）：另剔除产值栏目（叙述、表格、数字核验）、产值事实，其他栏目里含“产值”的句子同样裁掉——
    问答不向项目经理推产值。只裁剪返回给项目经理的视图，冻结入库的事实与叙述不改。"""
    hidden = output_keys(tpl) if drop_output else set()
    tpl = {**tpl, "sections": renumber([s for s in tpl["sections"] if s["key"] not in hidden])}
    facts = {k: v for k, v in facts.items() if not (drop_output and k == "output")}
    facts["progress"] = [{**{k: v for k, v in p.items() if k not in ("log_ids_self", "log_ids_approved")},
                          "qty": [{k: v for k, v in q.items() if k not in ("self", "approved")} for q in p.get("qty", [])]} for p in facts.get("progress", [])]
    if isinstance(facts.get("output"), dict):
        split_keys = {"self_total", "approved_total", "log_ids_self", "log_ids_approved"}
        o = {k: v for k, v in facts["output"].items() if k not in split_keys}
        if o.get("by_activity"):
            o["by_activity"] = [{k: v for k, v in a.items() if not k.endswith(("_self", "_approved"))} for a in o["by_activity"]]
        facts["output"] = o
    if "template" in facts:
        facts["template"] = tpl
    narrative = {k: (strip_output(v) if drop_output else v) for k, v in (narrative or {}).items() if k not in hidden}
    checks = [x for x in checks or [] if x.get("field") not in hidden]
    return facts, tpl, narrative, checks


def table_rows(facts: dict, name: str, split: bool = True) -> tuple[list[str], list[list]]:
    """split=False：进度表、产值表不列“分包自报/港湾核定”拆分（项目经理口径）。"""
    g = lambda v: "未知" if v is None else f"{v:g}"  # noqa: E731
    if name == "progress":
        if not split:
            return (["作业代码", "作业名称", "本期完成量", "期末累计%", "期末计划%", "偏差"],
                    [[x["code"], x["name"], "、".join(f"{q['qty']:g}{q['unit']}" for q in x["qty"]) or "—", g(x["end_pct"]), g(x["plan_pct"]), g(x["gap"])]
                     for x in facts["progress"]])
        return (["作业代码", "作业名称", "本期完成量（合计）", "其中分包自报", "其中港湾核定", "期末累计%", "期末计划%", "偏差"],
                [[x["code"], x["name"], "、".join(f"{q['qty']:g}{q['unit']}" for q in x["qty"]) or "—", _split_text(x["qty"], "self"), _split_text(x["qty"], "approved"),
                  g(x["end_pct"]), g(x["plan_pct"]), g(x["gap"])] for x in facts["progress"]])
    if name == "milestones":
        return (["节点", "P6日期", "预测", "P80", "按期概率"],
                [[f"{m['code']} {m['name']}", m["p6_date"], m["forecast"], m["p80"], m.get("prob_label") or (f"{m['prob_pct']}%" if m["prob_pct"] is not None else "—")] for m in facts.get("milestones", [])])
    if name == "output":
        o = facts.get("output") or {}
        if not split:
            return (["作业", "清单", "工程量", "内部产值统计（非计量认证）"],
                    [[f"{a['activity_code']} {a['name']}", a["boq"], f"{a['qty']:g}{a['unit']}", f"{a['value']:,.2f}"] for a in o.get("by_activity", [])])
        return (["作业", "清单", "工程量（合计）", "分包自报 / 港湾核定", "内部产值统计（非计量认证）", "其中自报 / 核定"],
                [[f"{a['activity_code']} {a['name']}", a["boq"], f"{a['qty']:g}{a['unit']}",
                  f"{a['qty_self']:g} / {a['qty_approved']:g}{a['unit']}" if "qty_self" in a else "—", f"{a['value']:,.2f}",
                  f"{a['value_self']:,.2f} / {a['value_approved']:,.2f}" if "value_self" in a else "—"] for a in o.get("by_activity", [])])
    if name == "safety":
        s = facts.get("safety") or {}
        return (["类别", "数量"], [[k, v] for k, v in (s.get("by_category") or {}).items()])
    if name == "issues":
        return (["日期", "类型", "等级", "问题", "措施", "来源"], [[i["date"], i["type"], i["severity"], i["desc"], i["measure"], f"L{i['log_id']}"] for i in facts["issues"]] +
                [[r["day"], "赶工跟踪", "—", f"{r['label']} · 原试算全线 {r['expected']}" +
                  (" · " + "、".join(a["name"] for a in r["activities"]) if r.get("activities") else ""), r["status"],
                  (f"例会#{r['meeting']} / " if r.get("meeting") else "") + f"复盘#{r['case']} / 行动项#{r['item']}"]
                 for r in facts.get("recovery_changes", [])])
    if name == "next":
        return (["作业", "计划开始", "计划完成", "关键"], [[f"{n['code']} {n['name']}", n["start"], n["finish"], "是" if n["critical"] else ""] for n in facts["next"]])
    return [], []


def superseded_ids(conn, project_id: int) -> set[int]:
    """历史草稿（RJ 10-18）：同类、同周期已有更新的一份（新起草的或已发布的）后，旧草稿不再算待办，列表里标“历史草稿”，也不能再发布。"""
    return {r["id"] for r in all_(conn, """SELECT r.id FROM reports r WHERE r.project_id=? AND r.status='draft' AND EXISTS (
                                          SELECT 1 FROM reports n WHERE n.project_id=r.project_id AND n.kind=r.kind AND n.period_start=r.period_start
                                          AND n.period_end=r.period_end AND n.id>r.id)""", (project_id,))}


def read_version(conn, project_id: int, rid: int):
    """一次读出同一版本的正文和最近一次写入。用审计流水号区分同秒、同文的多次改稿。"""
    return one(conn, """SELECT r.*, COALESCE(a.id,0) AS revision, a.created_at AS revised_at,
                          CASE WHEN a.action='report.returned' THEN a.detail ELSE '' END AS return_reason
                        FROM reports r LEFT JOIN audit a ON a.id=(
                          SELECT id FROM audit WHERE target='report:'||r.id
                          AND action IN ('report.draft','report.returned','report.published') ORDER BY id DESC LIMIT 1)
                        WHERE r.id=? AND r.project_id=?""", (rid, project_id))


def returned_ids(conn, project_id: int) -> set[int]:
    """只选最近一次处理仍是退回的草稿，供主管待办及报告清单显示。"""
    return {row["id"] for row in all_(conn, """
        SELECT r.id FROM reports r JOIN (
            SELECT target, MAX(id) last_id FROM audit
            WHERE action IN ('report.draft','report.returned','report.published') GROUP BY target
        ) t ON t.target='report:'||r.id JOIN audit a ON a.id=t.last_id
        WHERE r.project_id=? AND r.status='draft' AND a.action='report.returned'""", (project_id,))}


def quantity_sources(index):
    """经理核对数值及更正出处，不下发日志预审、自报和核定拆分。"""
    allowed = ("log_id","version","code","qty","unit","pct","period","date","choice",
               "correction_reason","confirmed_by","confirmed_at","days","excel_rows","company","unit_source","unit_version")
    return {"days": [{k:d[k] for k in ("date","id","version") if k in d} for d in index["days"]],
            "entries": [{k:e[k] for k in allowed if k in e} for e in index["entries"]]}


_EN_SECTION = {
    "本周施工概况": "Weekly overview", "本月施工概况": "Monthly overview", "形象进度与计划对比": "Progress against plan",
    "关键节点预测": "Milestone forecast", "产值完成情况": "Value of work", "安全管理": "Safety", "质量管理": "Quality",
    "存在问题及解决措施": "Issues and actions", "下周工作计划": "Next week", "下月工作计划": "Next month", "需协调事项": "Coordination",
}
_EN_HEAD = {
    "作业代码": "Code", "作业名称": "Activity", "本期完成量": "Quantity", "本期完成量（合计）": "Total qty",
    "其中分包自报": "Reported", "其中港湾核定": "Checked", "期末累计%": "Actual %", "期末计划%": "Plan %", "偏差": "Gap (pp)",
    "节点": "Milestone", "P6日期": "P6 date", "预测": "Forecast", "按期概率": "On time", "作业": "Activity", "清单": "BOQ",
    "工程量": "Quantity", "内部产值统计（非计量认证）": "Internal value", "工程量（合计）": "Total qty",
    "分包自报 / 港湾核定": "Reported / checked", "其中自报 / 核定": "Reported / checked",
    "类别": "Category", "数量": "Count", "日期": "Date", "类型": "Type", "等级": "Level", "问题": "Issue", "措施": "Action",
    "来源": "Source", "计划开始": "Start", "计划完成": "Finish", "关键": "Critical", "指标": "Indicator", "数值": "Value", "单位": "Unit",
}
_EN_KPI = {
    "last_baseline": "Weekly baseline", "last_planned": "Weekly updated plan", "last_actual": "Weekly actual",
    "last_diff": "Weekly actual less updated plan", "pct": "Overall progress by value",
    "plan_pct": "Planned progress", "gap": "Progress variance", "year_plan": "Annual target",
    "year_actual": "Year to date", "cum": "Cumulative value",
}


def _save_docx(doc, target):
    """统一 ZIP 元数据，使同一版本、语言、岗位和附图选择的重复下载可以按哈希复核。"""
    raw = io.BytesIO()
    doc.save(raw)
    with ZipFile(raw) as src, ZipFile(target, "w") as dst:
        for key in sorted(src.namelist()):
            dst.writestr(ZipInfo(key), src.read(key), compress_type=ZIP_DEFLATED)


def to_docx(report: dict, hide_split: bool = False, *, images=(), output=None, lang="zh", kpi10=None) -> Path | None:
    """hide_split=True：项目经理导出的版本，不含自报/核定拆分与相关说明（产值节照常，只读）。"""
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml.ns import qn
    from docx.shared import Cm, Pt, RGBColor
    from docx.oxml import OxmlElement

    en = lang == "en"
    published = report.get("status") == "published"
    facts, nar = loads(report["facts_json"]), loads(report["narrative_json"], {})
    guard = loads(report["number_check_json"], [])
    tpl = facts.get("template") or report_agent.default_template(report["kind"])
    if hide_split:
        facts, tpl, nar, guard = pm_scope(facts, tpl, nar, guard)
    # 与页面一样按冻结的名称替换一次，避免遍历 Word 时临时 XML 节点地址复用导致漏处理。
    names = snapshot_names(facts)
    _an.enrich(nar, names)
    _an.enrich(tpl, names)
    doc = Document()
    style = doc.styles["Normal"]
    style.font.name = "Arial" if en else "宋体"
    style.element.rPr.rFonts.set(qn("w:eastAsia"), "宋体")
    style.font.size = Pt(10.5)
    section = doc.sections[0]
    section.page_width, section.page_height = Cm(21), Cm(29.7)
    section.left_margin = section.right_margin = Cm(2.2)
    for name, size in (("Title", 20), ("Heading 1", 14)):
        heading = doc.styles[name]
        heading.font.name = "Arial" if en else "黑体"
        heading.element.rPr.rFonts.set(qn("w:eastAsia"), "黑体")
        heading.font.color.rgb = RGBColor(0, 0, 0)
        heading.font.size = Pt(size)
        heading.paragraph_format.keep_with_next = True
        rules = heading.element.get_or_add_pPr()
        for border in rules.findall(qn("w:pBdr")):
            rules.remove(border)
    kind = "Weekly" if report["kind"] == "week" else "Monthly"
    title_text = (tpl.get("title") or "{project} 施工报告").replace("{project}", facts["project"])
    if en:
        title_text = f"{facts['project']} · {kind} Construction Report"
    title = doc.add_heading(title_text, level=0)
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    date_text = f"{facts['period_start']} – {facts['period_end']}"
    summary = (f"{facts['logs']['count']} daily logs / {facts['photos']} log photos" if en
               else f"依据日报 {facts['logs']['count']} 份 / 日志照片 {facts['photos']} 张")
    if facts.get("p6"):
        summary += ("    P6 data date " if en else "    P6 数据日期 ") + str(facts["p6"]["data_date"])
    p = doc.add_paragraph(f"R{report['id']}    {date_text}    {summary}")
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    if en:
        doc.add_paragraph("English layout. Narrative, names and source units are retained as recorded.")

    def table(headers, rows):
        t = doc.add_table(rows=1, cols=len(headers))
        t.style = "Table Grid"
        for i, h in enumerate(headers):
            t.rows[0].cells[i].text = _EN_HEAD.get(h, h) if en else h
        for r in rows:
            cells = t.add_row().cells
            for i, v in enumerate(r):
                value = "" if v is None else str(v)
                cells[i].text = {"未知":"Unknown", "是":"Yes"}.get(value, value) if en else value
        t.rows[0]._tr.get_or_add_trPr().append(OxmlElement("w:tblHeader"))
        for ri, row in enumerate(t.rows):
            row._tr.get_or_add_trPr().append(OxmlElement("w:cantSplit"))
            for cell in row.cells:
                for par in cell.paragraphs:
                    par.paragraph_format.space_after = Pt(2)
                    par.paragraph_format.space_before = Pt(2)
                    for run in par.runs:
                        run.bold = ri == 0
                        run.font.size = Pt(9 if len(headers) >= 7 else 10)
        return t

    for i, sec in enumerate(tpl["sections"], 1):
        title = sec["title"]
        if en:
            text = _SEC_NO.sub("", title)
            title = f"{i}. {_EN_SECTION.get(text, text)}"
        doc.add_heading(title, level=1)
        val = nar.get(sec["key"])
        if sec["type"] == "list":
            for c in val or []:
                doc.add_paragraph(c.removeprefix("【资料代录】"), style="List Bullet")
            if not val:
                doc.add_paragraph("None" if en else "无")
        elif val:
            doc.add_paragraph(val.removeprefix("【资料代录】"))
        if sec["key"] in ("safety", "quality"):
            safety = sec["key"] == "safety"
            group = facts.get(sec["key"]) or {}
            if "records" in group:
                if safety:
                    doc.add_paragraph(f"本期发现，按起草时状态统计。待确认候选 {group['pending']} 项，另列不计入台账。"
                                      f"已确认 {group['found']} 项，其中已闭环 {group['resolved']} 项。")
                else:
                    doc.add_paragraph(f"本期质量问题 {group['issues']} 项，其中已闭环 {group['resolved']} 项。")
                if group["records"]:
                    table(["编号", "发现日期", "问题", "起草时状态", "原图 / 整改图编号"],
                          [[("S" if safety else "Q") + str(x["id"]), x["created_at"][:10], x["title"], x["label"],
                            f"{x['before'] or '—'} / {x['after'] or '—'}"] for x in group["records"]])
                if group.get("inspections"):
                    table(["验收单", "日期", "部位", "登记与核查", "缺照"],
                          [[f"#{x['id']}", x["date"], x["part"], x["label"] + ("" if x["current"] else "（非当前批次）"),
                            len(x["missing_shots"]) if x["complete"] or x["missing_shots"] else "待核"] for x in group["inspections"]])
        if sec.get("table"):
            headers, rows = table_rows(facts, sec["table"], split=not hide_split)
            if rows:
                table(headers, _an.enrich(rows, names))
    if kpi10 and kpi10.get("items"):
        doc.add_heading("Weekly indicators" if en else "公司周报十项指标", level=1)
        items = [[_EN_KPI.get(k["key"], k["label"]) if en else k["label"],
                  "—" if k["value"] is None else str(k["value"]), k["unit"]] for k in kpi10["items"]]
        table(["指标", "数值", "单位"], items)
        doc.add_paragraph(("Source version " if en else "来源版本 ") + str(kpi10["source"]["version"])
                          + ("    — indicates missing data." if en else "    — 表示暂无数据。"))
    doc.add_heading("Source notes" if en else "附：数据来源说明", level=1)
    provider = facts.get("draft_provider")
    if en:
        source = {"mock":"Offline simulation for rehearsal only", "manual":"Manual draft"}.get(
            provider, "AI-assisted draft" if provider else "Drafting source unavailable")
        state = "Reviewed and published" if published else "Unpublished draft"
        doc.add_paragraph(f"{source}. {state}. L identifies daily logs. W identifies schedule alerts.")
        if not hide_split:
            doc.add_paragraph("Totals include reported quantities pending review and checked quantities.")
        doc.add_paragraph("Returned quantities are excluded. Work values are internal estimates only.")
    else:
        source = {"mock":"离线模拟起草，仅供演练", "manual":"人工起草"}.get(
            provider, "AI 辅助起草" if provider else "原起草来源未记录")
        state = "已审核发布" if published else "草稿，尚未发布"
        doc.add_paragraph(f"本期数据依据施工日志、计划及相关台账汇总。{source}。{state}。"
                          f"引用编号 L 为施工日志编号（共 {len(facts['logs']['ids'])} 份），W 为进度预警编号。")
        if not hide_split:
            doc.add_paragraph("分包自报为技术员已提交、待港湾审核的数量。港湾核定为港湾已审核通过的数量。二者相加为合计。")
        doc.add_paragraph("被退回的数量不计入。产值为内部产值统计（非计量认证），不是业主计量或结算金额。")
    if guard:
        nums = [x["number"] for x in guard if x.get("number")]
        if nums:
            note = "以下表外数字已由审核人逐条核实后发布" if published else "以下表外数字请审核人核实"
            if en:
                note = "Reviewer-verified additional figures" if published else "Additional figures pending review"
            doc.add_paragraph(note + "    " + (", " if en else "、").join(nums))
    if images:
        # 本次导出附件，不修改报告或其发布快照。只使用服务端转码的去元数据副本。
        from docx.image.exceptions import UnexpectedEndOfFileError, UnrecognizedImageError
        for i, (m, path) in enumerate(images):
            if i % 2 == 0:
                label = "Site photos" + (" (continued)" if i else "") if en else "附：现场影像" + ("（续）" if i else "")
                title = doc.add_heading(label, level=1)
                title.paragraph_format.page_break_before = True
            par = doc.add_paragraph()
            par.alignment = WD_ALIGN_PARAGRAPH.CENTER
            par.paragraph_format.keep_with_next = True
            par.paragraph_format.space_after = Pt(4)
            try:
                shape = par.add_run().add_picture(io.BytesIO(path.read_bytes()), width=Cm(13))
            except (OSError, ValueError, UnrecognizedImageError, UnexpectedEndOfFileError) as exc:
                raise ValueError("所选的现场影像无法读取，请重新选择后导出") from exc
            if shape.height > Cm(9.1):
                shape.width = int(shape.width * Cm(9.1) / shape.height)
                shape.height = Cm(9.1)
            caption_text = f"图 {i+1}　{m['caption']}　{m['time']}"
            if en:
                caption_text = caption_text.replace("图 ", "Fig. ").replace("施工日志", "Daily log").replace("拍摄", "Taken").replace("上传", "Uploaded")
            caption = doc.add_paragraph(caption_text)
            caption.alignment = WD_ALIGN_PARAGRAPH.CENTER
    if output is not None:
        _save_docx(doc, output)
        return None
    out = settings.export_dir / f"report_{report['id']}{'_pm' if hide_split else ''}{'_en' if en else ''}.docx"
    _save_docx(doc, out)
    return out
