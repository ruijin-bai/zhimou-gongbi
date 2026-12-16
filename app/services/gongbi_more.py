"""工笔文书增补类型（2026-10-08 增补能力 2、5、6）：周生产例会底稿、三周滚动计划、月度智能复盘。

与已有类型同一套规则（见 ai/docs_registry.py 文件头）：事实底稿由程序从系统数据算好并冻结，表格数字不经模型；
交融只组织文字，逐栏数字守卫，不过的栏退回规则版；AI 写的是草稿，人确认后冻结；不写人名、金额、产值，不写日志填报率。

- meeting_pack 例会底稿：上次例会行动项完成情况（来自 meeting_items）放第一节；近 7 天新的红橙预警；未闭环高风险隐患与质量问题；
  超期工作联系单；未来两周开工作业的放行缺项（放行Agent，不调用模型）。会上用统一输入框录纪要 → 行动项派单（已有），
  下一份底稿第一节就是这些行动项的完成情况。
- three_week_plan 三周滚动计划：当前 P6 计划里未来 21 天进行或开工的作业，附按实测工效重排的预计开始 / 完成（schedule 前推，参考推演）、
  放行缺项和 P6 日历不计工天数；中文说明 + 英文摘要（报监理用）。
- monthly_review 月度复盘：当月已闭环的隐患、质量问题、预警和联系单，由程序统计类别、次数、平均闭环天数、重复出现的类别；
  AI 写经验条目（每条须引用统计数字）。确认后的经验条目进入问工笔的周月报来源，提问时可以引用。
"""
from __future__ import annotations

from collections import Counter
from datetime import date, datetime, timedelta

from ..ai import docs_registry as reg
from ..db import all_, loads, one
from . import p6, reports
from .findings import current_body

PACK_ROLES = frozenset({"manager", "eng_sup"})
PLAN_ROLES = frozenset({"manager", "eng_sup"})
REVIEW_ROLES = frozenset({"manager", "eng_sup", "safety_sup"})
ACTIVE = ("open", "rectifying", "rejected")
_g = reg._g


def _project(conn, pid: int) -> str:
    return one(conn, "SELECT name FROM projects WHERE id=?", (pid,))["name"]


def _days(a: str | None, b: str | None) -> float | None:
    try:
        return max(0.0, (datetime.fromisoformat(b[:19]) - datetime.fromisoformat(a[:19])).total_seconds() / 86400)
    except (TypeError, ValueError):
        return None


def _avg(xs: list[float]) -> float | None:
    xs = [x for x in xs if x is not None]
    return round(sum(xs) / len(xs), 1) if xs else None


def _cat(f: dict) -> str:
    from .findings import _cat_of
    return _cat_of(f) or "未分类"


def _has_table(conn, name: str) -> bool:
    return bool(one(conn, "SELECT name FROM sqlite_master WHERE type='table' AND name=?", (name,)))


def _gate_gaps(conn, user: dict, days: int, today: date) -> list[dict]:
    """放行清单里有缺项 / 受阻 / 临近缺项的作业（不调用模型；放行功能关闭或没有 P6 时为空）。"""
    from . import gate
    try:
        data = gate.build_list(conn, {**user, "role": "eng_sup" if user["role"] not in gate.VIEWERS else user["role"]}, days, today, allow_ai=False)
    except (PermissionError, ValueError):
        return []
    return [{"code": r["code"], "name": r["name"], "start": r.get("plan_start"), "days_to_start": r["days_to_start"], "critical": r["is_critical"],
             "verdict": r["verdict_name"], "short": r.get("short_labels") or [], "unknown_n": r.get("unknown_n", 0)}
            for r in data["items"] if r["verdict"] != "ready"]


# ============================================================================ 例会底稿

def meeting_facts(conn, user: dict, kind: str, ref: str | None) -> dict:
    pid = user["project_id"]
    d = date.fromisoformat(ref) if ref else date.today()
    start, end = reports.period_for("week", d.isoformat())
    cutoff = min(date.today(), d)
    until = (cutoff + timedelta(days=1)).isoformat()
    since = (d - timedelta(days=6)).isoformat()
    last = one(conn, "SELECT * FROM meetings WHERE project_id=? AND confirmed_at IS NOT NULL AND meeting_date<=? ORDER BY meeting_date DESC, id DESC LIMIT 1",
               (pid, cutoff.isoformat())) if _has_table(conn, "meetings") else None
    items, earlier = [], []
    if last:
        from . import cmd
        from .. import roles as R
        rows = all_(conn, """SELECT i.*, m.meeting_date, u.role AS job, u.company AS unit
            FROM meeting_items i JOIN meetings m ON m.id=i.meeting_id AND m.project_id=i.project_id
            LEFT JOIN users u ON u.id=i.owner_id AND u.project_id=i.project_id
            WHERE i.project_id=? AND m.confirmed_at IS NOT NULL AND m.meeting_date<=?
            AND (m.id=? OR i.status='open') ORDER BY m.meeting_date DESC, m.id DESC, i.id""", (pid, cutoff.isoformat(), last["id"]))
        for it in rows:
            view = cmd.item_view(conn, it, today=d.isoformat())
            recent = it["meeting_id"] == last["id"]
            # 换版后仅在下方按原日期列出当期活动，不再计入上次例会或遗留待办。
            if view["recovery_readonly"] or (not recent and view["status"] == "done"):
                continue
            who = ((it["unit"] or it["owner_company"] or "") + " " + (R.role_name(it["job"]) if it["job"] else "")).strip()
            label = f"〔{it['meeting_date']} 遗留〕" if not recent else ""
            if view["finding"]:
                label += f"〔整改单 #{it['finding_id']} · {view['finding']['status_name']}〕"
            (items if recent else earlier).append({"id": it["id"], "text": label + view["text"], "who": who or "未指定",
                                                  "due": it["due_date"] or "", "status": view["status"]})
    acts = {"meeting_date": last["meeting_date"] if last else None, "title": last["title"] if last else None, "total": len(items),
            "done": sum(i["status"] == "done" for i in items), "overdue": sum(i["status"] == "overdue" for i in items),
            "open": sum(i["status"] == "open" for i in items), "items": items, "earlier": earlier}
    alerts = [{"id": a["id"], "level": {"red": "红", "orange": "橙"}[a["level"]], "code": a["activity_code"], "name": a["activity_name"], "title": a["title"],
               "status": {"open": "待确认", "confirmed": "属实"}.get(a["status"], a["status"]), "first": a["first_detected"][:10]}
              for a in all_(conn, """SELECT * FROM alerts WHERE project_id=? AND level IN ('red','orange') AND status IN ('open','confirmed')
                                     AND first_detected>=? AND first_detected<? AND COALESCE(as_of,first_detected)<?
                                     AND NOT EXISTS (SELECT 1 FROM p6_imports i WHERE i.id=alerts.import_id AND i.project_id=alerts.project_id AND i.is_current=0)
                                     AND rule<>'stale' ORDER BY CASE level WHEN 'red' THEN 0 ELSE 1 END, first_detected DESC LIMIT 15""",
                                 (pid, since, until, until))]
    hz = [{"id": f["id"], "ref": ("S" if f["agent"] == "safety" else "Q") + str(f["id"]), "agent": "安全" if f["agent"] == "safety" else "质量", "title": f["title"][:60], "due": f["due_date"] or "",
           "overdue": bool(f["due_date"] and f["due_date"] < d.isoformat()), "cat": _cat(f)}
          for f in all_(conn, f"""SELECT * FROM findings WHERE project_id=? AND agent IN ('safety','quality') AND level='high' AND confirmed_at IS NOT NULL
                                  AND kind<>'qc_reminder' AND created_at<? AND confirmed_at<?
                                  AND status IN ({','.join('?' * len(ACTIVE))}) ORDER BY due_date IS NULL, due_date, id LIMIT 15""", (pid, until, until, *ACTIVE))]
    letters = []
    if _has_table(conn, "sub_letters"):
        from . import sub_letters
        for r in all_(conn, "SELECT * FROM sub_letters WHERE project_id=? AND status<>'closed' AND issued_at<? ORDER BY due_date", (pid, until)):
            s = sub_letters.state(conn, r)
            if s["overdue"] or s["ack_late"]:
                doc = one(conn, "SELECT title FROM gongbi_docs WHERE id=?", (r["doc_id"],))
                letters.append({"id": r["id"], "company": r["company"], "area": sub_letters.AREA_NAME[r["area"]], "title": (doc or {}).get("title", "")[:60],
                                "due": r["due_date"] or "", "what": ("超期未补资料" if r["src_type"] == "docdebt_check" and r["acked_at"] else "超期未回复") if s["overdue"] else "超 24 小时未签收"})
    imp = p6.current_import(conn, pid)
    from . import recovery_tracking
    return {"recovery_changes": recovery_tracking.changes(conn, pid, since, cutoff.isoformat()),
            "project": _project(conn, pid), "period_start": start, "period_end": end, "meeting_date": d.isoformat(), "since": since,
            "data_date": imp["data_date"] if imp else None, "actions": acts, "alerts": alerts, "hazards": hz, "letters": letters[:15],
            "lookahead": _gate_gaps(conn, user, 14, d)[:15]}


def meeting_text(f: dict) -> str:
    a = f["actions"]
    L = [f"【统计事实】项目：{f['project']}；本次例会日期：{f['meeting_date']}；统计近 7 天：{f['since']} 起" + (f"；P6 数据日期：{f['data_date']}" if f["data_date"] else "")]
    if a["meeting_date"]:
        L.append(f"上次例会：{a['meeting_date']}《{a['title']}》，行动项 {a['total']} 项，已完成 {a['done']} 项，未完成 {a['open']} 项，超期 {a['overdue']} 项")
        if a.get("earlier"):
            L.append(f"另有更早例会遗留 {len(a['earlier'])} 项，不计入上次例会。")
        for i in a["items"] + a.get("earlier", []):
            L.append(f"行动项#{i['id']}（{i['who']}，期限 {i['due'] or '未定'}，{ {'done': '已完成', 'open': '未完成', 'overdue': '超期'}[i['status']] }）：{i['text']}")
    else:
        L.append("上次例会：系统里没有已确认的例会纪要")
    for r in f.get("recovery_changes", []):
        L.append(f"原例会#{r.get('meeting', '待核')} 复盘#{r['case']} 行动项#{r['item']} 当期跟踪：{r['status']}")
    L.append(f"近 7 天新的红橙预警 {len(f['alerts'])} 条")
    for w in f["alerts"]:
        L.append(f"[W{w['id']}] {w['level']}色 {_an.fmt(w['code'], w['name'])}：{w['title']}（{w['status']}）")
    L.append(f"未闭环的高风险问题 {len(f['hazards'])} 项，其中超期 {sum(h['overdue'] for h in f['hazards'])} 项")
    for h in f["hazards"]:
        L.append(f"[{h['ref']}] {h['agent']}·{h['cat']}：{h['title']}（期限 {h['due'] or '未定'}{'，已超期' if h['overdue'] else ''}）")
    L.append(f"超期或未签收的工作联系单 {len(f['letters'])} 份")
    for x in f["letters"]:
        L.append(f"联系单#{x['id']} 致{x['company']}（{x['area']}）{x['title']}：{x['what']}，期限 {x['due'] or '未定'}")
    L.append(f"未来 14 天开工作业中放行有缺项的 {len(f['lookahead'])} 项")
    for g in f["lookahead"]:
        L.append(f"{_an.fmt(g['code'], g['name'])}：计划 {g['start'] or '未知'} 开工，{g['verdict']}" + ("，关键作业" if g["critical"] else "")
                 + (f"，缺：{'、'.join(g['short'][:3])}" if g["short"] else "") + (f"，另 {g['unknown_n']} 项待现场确认" if g["unknown_n"] else ""))
    return "\n".join(L)


def meeting_rule(kind: str, f: dict) -> dict:
    a = f["actions"]
    act = (f"上次例会（{a['meeting_date']}）行动项 {a['total']} 项，已完成 {a['done']} 项，未完成 {a['open']} 项，超期 {a['overdue']} 项。"
           if a["meeting_date"] else "系统里还没有已确认的例会纪要；本次会上用顶部输入框整理纪要后，行动项会进入下次底稿。")
    if a.get("earlier"):
        act += f"另有更早例会遗留 {len(a['earlier'])} 项，请一并核对。"
    if any(r.get("readonly") for r in f.get("recovery_changes", [])):
        act += "表内另列已换版的赶工跟踪，仅供查阅，不计入本版行动项。"
    n_over = sum(h["overdue"] for h in f["hazards"])
    reds = sum(1 for w in f["alerts"] if w["level"] == "红")
    topics = []
    if a["overdue"]:
        topics.append(f"上次例会超期的 {a['overdue']} 项行动项逐项说明原因并定新期限")
    if reds:
        topics.append(f"近 7 天新增红色预警 {reds} 条，责任单位说明赶工安排")
    if n_over:
        topics.append(f"超期未闭环的高风险问题 {n_over} 项，明确整改完成时间")
    if f["letters"]:
        topics.append(f"{len(f['letters'])} 份工作联系单超期未回复或未签收，相关单位当场答复")
    if f["lookahead"]:
        topics.append(f"未来两周 {len(f['lookahead'])} 项作业放行有缺项，落实责任人与时间")
    return {
        "opening": "本周例会底稿由系统按已确认数据汇总：" + act + f"近 7 天新增红橙预警 {len(f['alerts'])} 条，未闭环高风险问题 {len(f['hazards'])} 项，"
                   f"超期或未签收联系单 {len(f['letters'])} 份，未来两周放行有缺项的作业 {len(f['lookahead'])} 项。",
        "actions": act,
        "alerts": f"近 7 天新的红橙预警 {len(f['alerts'])} 条" + (f"，其中红色 {reds} 条。" if f["alerts"] else "。"),
        "hazards": f"未闭环的高风险安全、质量问题 {len(f['hazards'])} 项" + (f"，其中超期 {n_over} 项。" if f["hazards"] else "。"),
        "letters": f"超期未回复或逾期未签收的工作联系单 {len(f['letters'])} 份。",
        "lookahead": f"未来 14 天计划开工、放行仍有缺项的作业 {len(f['lookahead'])} 项" + ("，详见下表。" if f["lookahead"] else "。"),
        "topics": topics[:5],
    }


def meeting_tables(f: dict) -> dict:
    updates = {}
    for r in f.get("recovery_changes", []):
        source = f"例会#{r['meeting']} · " if r.get("meeting") else ""
        updates[r["item"]] = f"（{source}复盘#{r['case']} · 原试算全线 {r['expected']} · {r['status']}）"
    st = {"done": "已完成", "open": "未完成", "overdue": "超期"}
    actions = []
    for i in f["actions"]["items"] + f["actions"].get("earlier", []):
        actions.append([i["id"], i["text"]+updates.pop(i["id"], ""), i["who"], i["due"] or "—", st[i["status"]]])
    # 只补本期有事件、且未进入上次例会及遗留项的原单。旧稿不重建新行。
    for r in f.get("recovery_changes", []):
        if r["item"] in updates and "activities" in r:
            title = "、".join(a["name"] for a in r["activities"])
            status = "原行动项已完成" if r.get("item_status") == "done" else "原行动项未办结"
            actions.append([r["item"], f"〔当期跟踪〕{title}"+updates.pop(r["item"]), "工程主管", r["due"],
                            "换版只读" if r["readonly"] else status])
    # 复开已确认文书时只用本版底稿保存的名称，避免接口或 Word 出口用同码新作业改写旧表。
    names = _an.build(f["alerts"] + f["lookahead"])
    return _an.enrich({
        "m_actions": {"headers": ["#", "行动项", "责任单位/岗位", "期限", "状态"], "rows": actions},
        "m_alerts": {"headers": ["编号", "等级", "作业", "预警", "状态"], "rows": [[f"W{w['id']}", w["level"], f"{w['code']} {w['name']}", w["title"], w["status"]] for w in f["alerts"]]},
        "m_hazards": {"headers": ["编号", "类别", "问题", "期限"], "rows": [[h.get("ref") or f"S{h['id']}", f"{h['agent']}·{h['cat']}", h["title"], (h["due"] or "—") + ("（超期）" if h["overdue"] else "")] for h in f["hazards"]]},
        "m_letters": {"headers": ["#", "单位", "类别", "联系单", "情况", "期限"], "rows": [[x["id"], x["company"], x["area"], x["title"], x["what"], x["due"] or "—"] for x in f["letters"]]},
        "m_look": {"headers": ["作业", "计划开工", "放行结论", "缺项", "关键"],
                   "rows": [[f"{g['code']} {g['name']}", g["start"] or "—", g["verdict"], "、".join(g["short"][:3]) or (f"{g['unknown_n']} 项待现场确认" if g["unknown_n"] else "—"), "是" if g["critical"] else ""] for g in f["lookahead"]]},
    }, names)


# ============================================================================ 三周滚动计划

def plan_facts(conn, user: dict, kind: str, ref: str | None) -> dict:
    from . import schedule
    pid = user["project_id"]
    # 选周只决定窗口，现场进度与放行均以编制日为准。周日选项不能把推演起点推到未来。
    d = date.today()
    selected = date.fromisoformat(ref) if ref else d
    start = selected - timedelta(days=selected.weekday())
    end = start + timedelta(days=20)
    imp = p6.current_import(conn, pid)
    if not imp:
        raise ValueError("还没有导入 P6 计划，无法编制三周滚动计划")
    acts = p6.range_activities(p6.current_activities(conn, pid), start.isoformat(), end.isoformat(), horizon_days=0, limit=80)
    net = schedule.build_network(conn, pid, d)
    fw = schedule.forward(net) if net else {}
    rows = []
    for a in acts:
        n = (net or {}).get("nodes", {}).get(a["code"]) or {}
        if n.get("done"):
            continue   # 周确认已到 100% 的作业不再列入滚动计划
        fs = schedule._date(d, fw[a["code"]][0]) if a["code"] in fw else None
        ff = schedule._date(d, fw[a["code"]][1]) if a["code"] in fw else None
        slip = (date.fromisoformat(ff) - date.fromisoformat(a["early_finish"][:10])).days if ff and a.get("early_finish") else None
        rows.append({"code": a["code"], "name": a["name"], "p6_start": (a.get("early_start") or "")[:10], "p6_finish": (a.get("early_finish") or "")[:10],
                     "fc_start": fs, "fc_finish": ff, "slip": slip, "pct": round(n.get("pct") or a.get("phys_pct") or 0, 1), "started": bool(n.get("started")),
                     "critical": bool(a.get("is_critical")), "float": a.get("total_float_d"), "basis": n.get("basis") or "P6原定工期",
                     "factor": n.get("productivity_factor")})
    rows.sort(key=lambda r: (r["fc_start"] or r["p6_start"] or "9999", r["code"]))
    nonwork = 0
    if net and net.get("cals"):
        cal = Counter(id(c) for c in net["cals"].values()).most_common(1)
        c0 = next(c for c in net["cals"].values() if id(c) == cal[0][0])
        nonwork = sum(1 for i in range(21) if c0.day_share(start + timedelta(days=i)) <= 0 and (start + timedelta(days=i)).weekday() < 6)
    codes = {r["code"] for r in rows}
    gaps = [g for g in _gate_gaps(conn, user, 21, d) if g["code"] in codes]
    slow = [r for r in rows if r["factor"] and r["factor"] > schedule.SLOW_FACTOR]
    return {"project": _project(conn, pid), "period_start": start.isoformat(), "period_end": end.isoformat(), "data_date": imp["data_date"],
            "p6_import_id": imp["id"], "reference_day": d.isoformat(),
            "rows": rows, "gaps": gaps[:20], "nonwork": nonwork, "calendar": bool(net and net.get("cals")),
            "counts": {"total": len(rows), "critical": sum(r["critical"] for r in rows), "started": sum(r["started"] for r in rows),
                       "late": sum(1 for r in rows if r["slip"] and r["slip"] > 0), "slow": len(slow), "gaps": len(gaps)}}


def plan_text(f: dict) -> str:
    c = f["counts"]
    L = [f"【统计事实】项目：{f['project']}；三周滚动计划：{f['period_start']} 至 {f['period_end']}；推演基准日：{f['reference_day']}；P6 数据日期：{f['data_date']}",
         f"窗口内作业 {c['total']} 项，其中关键作业 {c['critical']} 项，已开工 {c['started']} 项；按实测工效重排后预计晚于 P6 完成的 {c['late']} 项；工效偏低 {c['slow']} 项；放行有缺项 {c['gaps']} 项",
         (f"P6 日历显示窗口内另有 {f['nonwork']} 个工作日不计工（节假日、雨季等例外日）" if f["calendar"] else "P6 未提供可用日历，按工作日近似")]
    L.append("作业（代码 名称；P6 开始~完成；预计开始~完成（参考推演）；较 P6 晚天数；当前完成%；依据）：")
    for r in f["rows"]:
        L.append(f"{_an.fmt(r['code'], r['name'])}；{r['p6_start'] or '未知'}~{r['p6_finish'] or '未知'}；{r['fc_start'] or '未知'}~{r['fc_finish'] or '未知'}；"
                 f"{_g(r['slip'])}；{_g(r['pct'])}%；{r['basis']}" + ("；关键" if r["critical"] else ""))
    L.append("放行缺项：")
    for g in f["gaps"]:
        L.append(f"{_an.fmt(g['code'], g['name'])}：{g['verdict']}" + (f"，缺：{'、'.join(g['short'][:3])}" if g["short"] else "") + (f"，另 {g['unknown_n']} 项待现场确认" if g["unknown_n"] else ""))
    return "\n".join(L)


def plan_rule(kind: str, f: dict) -> dict:
    c = f["counts"]
    late = [r for r in f["rows"] if r["slip"] and r["slip"] > 0]
    crit = [r for r in f["rows"] if r["critical"]]
    return {
        "summary": f"本期滚动计划覆盖 {f['period_start']} 至 {f['period_end']}，推演基准日为 {f['reference_day']}，P6 数据日期为 {f['data_date']}。共 {c['total']} 项作业，其中关键作业 {c['critical']} 项、已开工 {c['started']} 项。"
                   + (f"按日志实测工效重排（参考推演），{c['late']} 项预计晚于 P6 完成。" if c["late"] else "按日志实测工效重排（参考推演），暂无作业预计晚于 P6 完成。"),
        "critical": "；".join(f"{r['code']} {r['name']}（预计 {r['fc_start'] or r['p6_start']} ~ {r['fc_finish'] or r['p6_finish']}）" for r in crit[:8]) + "。" if crit else "窗口内没有关键作业。",
        "risks": ("；".join(f"{r['code']} {r['name']} 预计较 P6 晚 {r['slip']} 天完成" for r in late[:6]) + "。" if late else "暂无预计晚完的作业。")
                 + (f"放行有缺项的作业 {c['gaps']} 项，见下表。" if c["gaps"] else ""),
        "weather": (f"P6 日历显示窗口内有 {f['nonwork']} 个工作日不计工（节假日、雨季等例外日），已在预计日期中考虑。" if f["calendar"] else "P6 未提供可用日历，预计日期按工作日近似。"),
        "en_summary": f"Three-week look-ahead from {f['period_start']} to {f['period_end']} as of {f['reference_day']} using the programme dated {f['data_date']}: {c['total']} activities, "
                      f"of which {c['critical']} are critical and {c['started']} have started. {c['late']} activities are forecast to finish later than programme "
                      f"based on recorded productivity (indicative only); {c['gaps']} activities have outstanding pre-start conditions.",
    }


def plan_tables(f: dict) -> dict:
    return {
        "p_rows": {"headers": ["作业", "P6 开始", "P6 完成", "预计开始", "预计完成", "较 P6 晚（天）", "完成%", "关键"],
                   "rows": [[f"{r['code']} {r['name']}", r["p6_start"] or "—", r["p6_finish"] or "—", r["fc_start"] or "—", r["fc_finish"] or "—",
                             _g(r["slip"]) if r["slip"] is not None else "—", _g(r["pct"]), "是" if r["critical"] else ""] for r in f["rows"]]},
        "p_gaps": {"headers": ["作业", "计划开工", "放行结论", "缺项"],
                   "rows": [[f"{g['code']} {g['name']}", g["start"] or "—", g["verdict"], "、".join(g["short"][:3]) or (f"{g['unknown_n']} 项待现场确认" if g["unknown_n"] else "—")] for g in f["gaps"]]},
    }


# ============================================================================ 月度复盘

def _period_findings(conn, pid: int, start: str, until: str) -> tuple[list, list]:
    """月末截点。跨月销项不能抹去上月未结，跨月重开则回查上一次销项。"""
    rows = all_(conn, """SELECT f.* FROM findings f WHERE project_id=? AND agent IN ('safety','quality')
                     AND kind<>'qc_reminder' AND created_at<? AND confirmed_at<? ORDER BY id""", (pid, until, until))
    history = {}
    for r in all_(conn, """SELECT f.id,a.action,a.created_at FROM findings f JOIN audit a
                ON a.target='finding:'||f.id WHERE f.project_id=? AND a.created_at>=f.confirmed_at
                AND a.created_at<? AND a.action IN ('finding.open','finding.rectifying','finding.rejected',
                'finding.resolved','finding.dismissed') ORDER BY a.created_at,a.id""", (pid, until)):
        history[r["id"]] = r
    closed, opened = [], []
    for f in rows:
        event = history.get(f["id"])
        state, at = f["status"], f.get("resolved_at") or f.get("feedback_at")
        if event and (not at or at >= until or event["created_at"] >= at):
            state, at = event["action"].split(".")[-1], event["created_at"]
        elif at and at >= until:
            state = "open"
        if state == "resolved" and at and start <= at < until and f["confirmed_at"] <= at:
            closed.append({**f, "resolved_at": at})
        elif state in ACTIVE and f["created_at"] >= start:
            opened.append(f)
    return closed, opened


def _period_alerts(conn, pid: int, start: str, until: str) -> list:
    # 保留原先“每条预警取最后一次处理”的口径，在月末截断，避免次月重新确认改写前月。
    latest = {}
    for r in all_(conn, """SELECT a.id,a.rule,a.first_detected,x.detail AS status,x.created_at AS feedback_at
             FROM alerts a JOIN audit x ON x.target='alert:'||a.id
             WHERE a.project_id=? AND a.rule<>'stale' AND x.action='alert.feedback'
             AND a.first_detected<=x.created_at AND x.created_at>=? AND x.created_at<? ORDER BY x.created_at,x.id""",
             (pid, start, until)):
        latest[r["id"]] = r
    for r in all_(conn, """SELECT id,rule,first_detected,status,feedback_at FROM alerts
             WHERE project_id=? AND rule<>'stale' AND first_detected<=feedback_at AND feedback_at>=? AND feedback_at<?""",
             (pid, start, until)):
        if r["feedback_at"] >= latest.get(r["id"], {}).get("feedback_at", ""):
            latest[r["id"]] = r
    return [r for r in latest.values() if r["status"] in ("confirmed", "false_alarm", "closed")]


def _review_progress(conn, batch: dict, start: str, until: str) -> dict:
    """同批次、当期、已核日志。按完成率日期取值，同日不一致时保留冲突。"""
    rows = all_(conn, """SELECT p.activity_code,p.log_date,p.pct,l.id,l.version
             FROM log_progress p JOIN logs l ON l.id=p.log_id AND l.project_id=p.project_id
             JOIN log_plan_basis b ON b.log_id=l.id
             WHERE p.project_id=? AND b.import_id=? AND p.voided_at IS NULL AND p.pct BETWEEN 0 AND 100
             AND p.log_date>=? AND p.log_date<? AND p.log_date=COALESCE(l.period_end,l.log_date)
             AND l.mode='ai' AND l.status='approved' AND l.submitted_at>=? AND l.submitted_at<=l.reviewed_at
             AND l.reviewed_at<? ORDER BY p.log_date,p.id""",
             (batch["project_id"], batch["id"], max(start, batch["data_date"] or start), until, batch["imported_at"], until))
    by_code = {}
    for r in rows:
        code, day = r["activity_code"], r["log_date"]
        if by_code.get(code, {}).get("day") != day:
            by_code[code] = {"day": day, "values": set(), "logs": []}
        by_code[code]["values"].add(r["pct"])
        by_code[code]["logs"].append(f"L{r['id']} v{r['version']}")
    return by_code


def _prior_warnings(conn, batch: dict, prev: str, start: str, until: str, actual: dict) -> list:
    pid, bid = batch["project_id"], batch["id"]
    decisions = all_(conn, """SELECT d.id,d.alert_id,d.decision,d.decided_at,d.slip_at,a.activity_code,s.plan_json
             FROM alert_decisions d JOIN alerts a ON a.id=d.alert_id AND a.project_id=d.project_id
             LEFT JOIN crash_snapshots s ON s.decision_id=d.id
             WHERE d.project_id=? AND a.import_id=? AND a.rule<>'stale' AND a.first_detected<=d.decided_at
             AND d.decided_at>=? AND d.decided_at<? ORDER BY d.decided_at DESC,d.id DESC""", (pid, bid, prev, start))
    if not decisions:
        return []
    # 按预警原单锁定决定前的首次有效作业预警。禁止用当前预警详情或最新赶工计划回填。
    first = {}
    for check in all_(conn, """SELECT id,created_at,evidence_json FROM warning_checks
             WHERE project_id=? AND import_id=? AND created_at<? AND judge_date<? ORDER BY id""", (pid, bid, start, start)):
        for r in loads(check["evidence_json"], {}).get("rows", []):
            if r.get("kind") == "activity" and r.get("predicted") and not r.get("reason"):
                for wid in r.get("alerts", []):
                    first.setdefault((wid, r["code"]), (check["id"], check["created_at"], r))
    result = []
    for d in decisions:
        code, wid = d["activity_code"], d["alert_id"]
        adopted = d["decision"] == "adopt"
        decision = f"{d['decided_at'][:10]} 决定#{d['id']} " + ("采纳赶工" if adopted else "暂不处理")
        expected = [f"当时滞后 {d['slip_at']:g} 天"] if d["slip_at"] is not None else []
        projected = None
        check = first.get((wid, code))
        if check and check[1] <= d["decided_at"]:
            cid, _, r = check
            projected = r.get("projected")
            if projected:
                expected.append(f"首报判定#{cid} 作业预计 {projected} 完成")
        if adopted:
            plan = (loads(d["plan_json"], {}) or {}).get("verified", {})
            finish = plan.get("project_finish", {}).get("after") if plan.get("import_id") == bid else None
            expected.append(f"方案预计全线 {finish} 完成" if finish else "缺同批方案快照")
        fact, next_step = "缺本月同批已核进度", "主管补核作业日志，再查原预警"
        if progress := actual.get(code):
            day = progress["day"]
            source = "、".join(dict.fromkeys(progress["logs"]))
            if len(progress["values"]) != 1:
                fact, next_step = f"{day} 同日进度冲突 {source}", "主管对照原日志复核"
            else:
                pct = next(iter(progress["values"]))
                fact = f"{day} 已核 {pct:g}% {source}"
                next_step = "经理复核干预与独立完工依据" if adopted else "经理复查预警并重评原决定"
                if projected and day >= projected and pct < 100:
                    next_step = "预计日已到，日志仍未完成。原因待核，主管核查资源与受阻记录，经理重评"
        result.append([f"{code} 预警 W{wid}", decision, "。".join(expected) or "缺事前预计", fact, next_step])
    return result


def _prior_tracking(conn, batch: dict, prev: str, start: str, until: str) -> list:
    from . import recovery_memory as memory
    pid, bid = batch["project_id"], batch["id"]
    cases = all_(conn, """SELECT c.id,c.plan,c.measures_json,t.summary_json,l.item_id,l.linked_at,l.due,l.ack_at,l.executed_at
             FROM recovery_cases c JOIN recovery_links l ON l.case_id=c.id
             JOIN recovery_trials t ON t.case_id=c.id JOIN meeting_items i ON i.id=l.item_id AND i.project_id=c.project_id
             WHERE c.project_id=? AND c.batch=? AND l.linked_at>=? AND l.linked_at<?
             AND (c.archived_at IS NULL OR c.archived_at>=?) ORDER BY l.linked_at DESC,c.id DESC""",
             (pid, bid, prev, start, until))
    result = []
    for c in cases:
        events = all_(conn, """SELECT id,code,day,kind,resource FROM recovery_experience WHERE case_id=?
                  AND created_at>=? AND created_at<? AND day<? AND (revoked_at IS NULL OR revoked_at>=?)
                  ORDER BY day DESC,id DESC""", (c["id"], c["linked_at"], until, until, until))
        trial = loads(c["summary_json"], {}).get("project", {})
        choice = f"{c['linked_at'][:10]} 选定{memory.PLANS[c['plan']]}，行动项#{c['item_id']}"
        expected = f"行动项限期 {c['due']}。全线预计完成 {trial.get('after') or '待核'}"
        if c["plan"] == "transfer":
            from . import recovery_offer
            summary = loads(c["summary_json"])
            p = summary["transfer"]["proposal"]
            proof = [e for e in recovery_offer.history(conn,c["id"]) if e["day"] < until]
            text = "。".join(e["label"] for e in proof if e["action"] in
                            ("ack","execute","absent","returned","unreturned","review"))
            if any(e["action"]=="execute" for e in proof):
                text += "。" + "、".join(memory.KINDS[e["kind"]] for e in events if e["kind"] in memory.OUTCOME)
            result.append([f"{p['milestone_code']} 复盘#{c['id']}",choice,expected,text or "待签收",
                           "按原单核对实际归还、两端交接及复评，收益另核"])
            continue
        for m in loads(c["measures_json"], []):
            code = m["activity_code"]
            fact, next_step = [], "经理核对行动项，督促签收执行"
            if c["executed_at"] and c["executed_at"] < until:
                day = c["executed_at"][:10]
                fact.append(f"{day} 登记执行" + ("，晚于限期" if day > c["due"] else ""))
                next_step = "主管补核实绩，全线收益待核"
                outcome = next((e for e in events if e["code"] == code and e["kind"] in memory.OUTCOME and e["day"] >= day), None)
                if outcome:
                    fact.append(f"{outcome['day']} E{outcome['id']} {memory.KINDS[outcome['kind']]}")
                    if outcome["kind"] == "ineffective":
                        next_step = "未达预期，原因待核。主管核查施工组织及资源，经理重新会审"
            elif c["ack_at"] and c["ack_at"] < until:
                fact.append("已签收，缺执行登记")
            resources = {}
            for e in events:
                if e["code"] == code and e["kind"] in memory.RESOURCE:
                    resources.setdefault(e["resource"], e)
            for e in resources.values():
                if e["kind"] == "missing":
                    fact.append(f"{e['day']} E{e['id']} 资源未落实")
                    next_step = "资源缺口与效果的关系待核。主管补到位凭证后，经理重新会审"
            result.append([f"{code} 复盘#{c['id']}", choice, expected, "。".join(fact) or "缺签收、执行记录", next_step])
    return result


def _month_followup(conn, pid: int, start: str, until: str) -> dict:
    prev = (date.fromisoformat(start) - timedelta(days=1)).replace(day=1).isoformat()
    batch = one(conn, "SELECT id,project_id,imported_at,data_date FROM p6_imports WHERE project_id=? AND imported_at<? ORDER BY id DESC LIMIT 1",
                (pid, until))
    if not batch:
        return {"batch": None, "rows": []}
    rows = _prior_tracking(conn, batch, prev, start, until)
    rows.extend(_prior_warnings(conn, batch, prev, start, until, _review_progress(conn, batch, start, until)))
    return {"batch": batch["id"], "rows": rows}


def review_facts(conn, user: dict, kind: str, ref: str | None) -> dict:
    pid = user["project_id"]
    start, end = reports.period_for("month", ref)
    if start > date.today().isoformat():
        raise ValueError("月份尚未开始，请选择本月或已结束月份")
    end = min(end, date.today().isoformat())
    e1 = (date.fromisoformat(end) + timedelta(days=1)).isoformat()
    fs, new_open = _period_findings(conn, pid, start, e1)
    groups: dict[tuple, list] = {}
    for f in fs:
        groups.setdefault(("安全" if f["agent"] == "safety" else "质量", _cat(f)), []).append(f)
    cats = sorted(({"area": k[0], "cat": k[1], "n": len(v), "avg_days": _avg([_days(x["confirmed_at"] or x["created_at"], x["resolved_at"]) for x in v]),
                    "high": sum(1 for x in v if x["level"] == "high"), "ids": [x["id"] for x in v][:6], "prefix": "S" if k[0] == "安全" else "Q",
                    "measures": [m for m in dict.fromkeys(current_body(x).get("measure") or "" for x in v) if m][:3]}
                   for k, v in groups.items()), key=lambda c: (-c["n"], c["cat"]))
    al = _period_alerts(conn, pid, start, e1)
    rules = Counter(a["rule"] for a in al if a["status"] != "false_alarm")
    alerts = {"handled": len(al), "confirmed": sum(a["status"] == "confirmed" for a in al), "false_alarm": sum(a["status"] == "false_alarm" for a in al),
              "closed": sum(a["status"] == "closed" for a in al), "avg_days": _avg([_days(a["first_detected"], a["feedback_at"]) for a in al]),
              "by_rule": dict(rules.most_common(5))}
    letters = {"closed": 0, "avg_days": None}
    if _has_table(conn, "sub_letters"):
        ls = all_(conn, "SELECT * FROM sub_letters WHERE project_id=? AND issued_at<=closed_at AND closed_at>=? AND closed_at<?", (pid, start, e1))
        letters = {"closed": len(ls), "avg_days": _avg([_days(x["issued_at"], x["closed_at"]) for x in ls])}
    repeat = [c for c in cats if c["n"] >= 2]
    return {"project": _project(conn, pid), "period_start": start, "period_end": end, "closed": len(fs), "cats": cats[:12], "repeat": repeat[:8],
            "followup": _month_followup(conn, pid, start, e1),
            "still_open": {"n": len(new_open), "cats": dict(Counter(_cat(f) for f in new_open).most_common(5))}, "alerts": alerts, "letters": letters}


def review_text(f: dict) -> str:
    a, lt = f["alerts"], f["letters"]
    L = [f"【统计事实】项目：{f['project']}；复盘月份：{f['period_start']} 至 {f['period_end']}",
         f"当月闭环的安全、质量问题 {f['closed']} 项；当月新发现仍未闭环 {f['still_open']['n']} 项"]
    L.append("已闭环问题按类别（领域·类别：次数；其中高风险；平均闭环天数；编号；记录的整改措施）：")
    for c in f["cats"]:
        L.append(f"{c['area']}·{c['cat']}：{c['n']} 次；高风险 {c['high']}；平均 {_g(c['avg_days'])} 天；" + "、".join(f"[{c['prefix']}{i}]" for i in c["ids"])
                 + (f"；措施：{'／'.join(c['measures'])}" if c["measures"] else ""))
    L.append("重复出现（2 次及以上）的类别：" + ("；".join(f"{c['area']}·{c['cat']} {c['n']} 次" for c in f["repeat"]) or "无"))
    L.append("当月新发现仍未闭环的类别：" + ("；".join(f"{k} {v} 项" for k, v in f["still_open"]["cats"].items()) or "无"))
    L.append(f"进度预警：当月处理 {a['handled']} 条，属实 {a['confirmed']} 条，误报 {a['false_alarm']} 条，已关闭 {a['closed']} 条，平均 {_g(a['avg_days'])} 天给出结论；"
             + "按规则：" + ("；".join(f"{k} {v} 条" for k, v in a["by_rule"].items()) or "无"))
    L.append(f"工作联系单：当月销项 {lt['closed']} 份，平均 {_g(lt['avg_days'])} 天销项")
    L.append(_follow_note(f))
    return "\n".join(L)


def _follow_note(f: dict) -> str:
    if "followup" not in f:
        return ""
    note = "按期末可追溯记录统计，缺失的历史变更待核。"
    if not f["followup"]["rows"]:
        return note + "未见同批上月预警决定或选定行动项。"
    return note + f"按计划批次 {f['followup']['batch']} 回查上月决定。采纳、执行或进度记录均不能证明赶工收益。"


def review_rule(kind: str, f: dict) -> dict:
    a = f["alerts"]
    top = f["cats"][:3]
    lessons = [f"{c['area']}·{c['cat']}本月闭环 {c['n']} 次，平均 {_g(c['avg_days'])} 天闭环" + (f"，记录的措施：{c['measures'][0]}" if c["measures"] else "") + "。"
               for c in f["repeat"][:5]]
    return {
        "summary": f"{f['period_start']} 至 {f['period_end']} 共闭环安全、质量问题 {f['closed']} 项，当月新发现仍未闭环 {f['still_open']['n']} 项；"
                   f"进度预警处理 {a['handled']} 条（属实 {a['confirmed']} 条、误报 {a['false_alarm']} 条）。" + _follow_note(f),
        "top": "；".join(f"{c['area']}·{c['cat']} {c['n']} 次（平均 {_g(c['avg_days'])} 天闭环）" for c in top) + "。" if top else "本月没有闭环的安全、质量问题。",
        "repeat": ("重复出现的类别：" + "；".join(f"{c['area']}·{c['cat']} {c['n']} 次" for c in f["repeat"]) + "。") if f["repeat"] else "本月没有重复出现 2 次及以上的问题类别。",
        "lessons": lessons,
        "next": [f"{k}类问题当月仍有 {v} 项未闭环，下月跟踪" for k, v in list(f["still_open"]["cats"].items())[:4]],
    }


def review_tables(f: dict) -> dict:
    tables = {"r_cats": {"headers": ["领域·类别", "闭环次数", "高风险", "平均闭环天数", "编号"],
                         "rows": [[f"{c['area']}·{c['cat']}", c["n"], c["high"], _g(c["avg_days"]), "、".join(f"{c.get('prefix', 'S')}{i}" for i in c["ids"])] for c in f["cats"]]}}
    if f.get("followup", {}).get("rows"):
        tables["r_follow"] = {"headers": ["风险与原单", "上月决定", "当时预计", "截至期末核实", "缺口与下一步"],
                              "rows": f["followup"]["rows"]}
    return tables


# ============================================================================ 注册

_s = reg._sec
TYPES = {
    "meeting_pack": {
        "name": "周生产例会底稿", "zh": "例会底稿", "lang": "zh", "ref": "week", "group": "例会",
        "roles": PACK_ROLES, "confirm": PACK_ROLES, "intro": "会前一键汇总：上次行动项完成情况、新红橙预警、未闭环高风险问题、超期联系单、未来两周放行缺项。会上用顶部输入框录纪要，行动项进待办。",
        "title": "{project} 周生产例会底稿",
        "sections": [
            _s("actions", "一、上次例会行动项与往期遗留", "说明上次例会行动项总数、已完成、未完成、超期数，点出超期的事项与责任单位。", table="m_actions", max_chars=260),
            _s("opening", "二、开场小结", "用 2～3 句概括本周需要会上拍板的重点，按轻重排序。", max_chars=220),
            _s("alerts", "三、近 7 天新的红橙预警", "点出红色预警对应的作业，引用[W编号]。", table="m_alerts", max_chars=220),
            _s("hazards", "四、未闭环的高风险问题", "点出超期的问题，安全引用[S编号]，质量引用[Q编号]。", table="m_hazards", max_chars=220),
            _s("letters", "五、超期工作联系单", "点出超期未回复或未签收的单位。", table="m_letters", max_chars=160),
            _s("lookahead", "六、未来两周开工作业的放行缺项", "点出关键作业和临近开工的缺项。", table="m_look", max_chars=220),
            _s("topics", "七、建议本次议题", "每条一句，按轻重排序，只来自上面的事实。", typ="list", max_items=5),
        ],
        "facts": meeting_facts, "text": meeting_text, "rule": meeting_rule, "tables": meeting_tables,
    },
    "three_week_plan": {
        "name": "三周滚动计划", "zh": "三周滚动计划", "lang": "zh", "ref": "week", "group": "例会",
        "roles": PLAN_ROLES, "confirm": PLAN_ROLES, "intro": "从当前 P6 计划取未来 3 周的作业，附按实测工效重排的预计日期（参考推演）、放行缺项与日历不计工天数；中文说明 + 英文摘要。",
        "title": "{project} 三周滚动计划",
        "sections": [
            _s("summary", "一、编制说明", "说明覆盖日期、推演基准日、P6 数据日期、作业数量和关键作业数量，注明预计日期为“参考推演”。", table="p_rows", max_chars=300),
            _s("critical", "二、关键作业安排", "逐项写关键作业的预计开始与完成日期。", max_chars=320),
            _s("risks", "三、风险与前置条件", "写预计晚于 P6 完成的作业和放行缺项。", table="p_gaps", max_chars=320),
            _s("weather", "四、日历与天气", "写 P6 日历里不计工的天数；没有日历就照实说。", max_chars=120),
            _s("en_summary", "Look-ahead Summary (English)", "Write a concise English summary for the Engineer using only numbers and dates from the facts; no names, no money.", max_chars=500),
        ],
        "facts": plan_facts, "text": plan_text, "rule": plan_rule, "tables": plan_tables,
    },
    "monthly_review": {
        "name": "月度智能复盘", "zh": "月度复盘", "lang": "zh", "ref": "month", "group": "分析",
        "roles": REVIEW_ROLES, "confirm": frozenset({"manager", "eng_sup"}), "intro": "统计当月闭环的隐患、质量问题、预警和联系单：哪类最多、平均几天闭环、哪些反复出现；AI 写经验条目，确认后可在提问时引用。",
        "title": "{project} 月度复盘",
        "sections": [
            _s("summary", "一、本月概况", "概括期末闭环、未闭环及预警处理情况，注明历史缺口。上月决定见同批原单对照，不据此认定赶工收益。", table="r_follow", max_chars=220),
            _s("top", "二、出现最多的问题", "写出现次数最多的类别和平均闭环天数，安全引用[S编号]，质量引用[Q编号]。", table="r_cats", max_chars=260),
            _s("repeat", "三、反复出现的问题", "写重复出现的类别；没有就照实说。", max_chars=200),
            _s("lessons", "四、经验条目", "每条一句，写“什么问题、怎么处理有效、下次怎么做”，措施只能取自事实里记录的整改措施，每条带一个出自事实的数字。", typ="list", max_items=6),
            _s("next", "五、下月关注", "每条一句，只来自事实。", typ="list", max_items=4),
        ],
        "facts": review_facts, "text": review_text, "rule": review_rule, "tables": review_tables,
    },
}
reg.TYPES.update(TYPES)
reg.NEW_KINDS = tuple(k for k, t in reg.TYPES.items() if not t.get("legacy"))


def lessons(conn, pid: int, limit: int = 3) -> list[str]:
    """问工笔用：已确认的月度复盘里的经验条目（最近几期）。"""
    out = []
    for r in all_(conn, "SELECT period_start, narrative_json FROM gongbi_docs WHERE project_id=? AND kind='monthly_review' AND status='confirmed' ORDER BY period_start DESC, version DESC LIMIT ?",
                  (pid, limit)):
        for x in (loads(r["narrative_json"], {}) or {}).get("lessons") or []:
            out.append(f"[月度复盘 {r['period_start'][:7]}] {x}")
    return out


from . import precontrol as _precontrol  # noqa: E402  高风险作业预控提醒（致分包文书的一种）
_precontrol.register_type()

from . import doc_debt as _doc_debt  # noqa: E402  资料补齐通知（致分包文书的一种）
from . import act_names as _an
_doc_debt.register_type()
