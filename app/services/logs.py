"""施工日志：起草（AI/手工对照）→ 规则交叉校验 → 技术员确认提交 → 项目部审核。

计时与修改率在提交时自动记录，作为成效数据的唯一来源（口径见 metrics.py）。
"""
from __future__ import annotations

import difflib
import hashlib
import json
import math
import re
from contextlib import nullcontext
from datetime import date, datetime, timedelta

from .. import roles as R
from ..ai import log_agent
from ..ai import pool as ai_pool
from ..ai.client import AIError, call_json
from ..config import settings
from ..db import all_, audit, dumps, event, insert, loads, now_iso, one, tx
from . import p6, xlsx_evidence, log_units
from .p6ext import norm_unit
from . import review as review_svc


class LogError(ValueError):
    pass


class Conflict(LogError):
    pass


def _today() -> str:
    return date.today().isoformat()


def get_log(conn, log_id: int) -> dict | None:
    return one(conn, "SELECT * FROM logs WHERE id=?", (log_id,))


def week_of(day: str) -> tuple[str, str]:
    d = date.fromisoformat(day)
    s = d - timedelta(days=d.weekday())
    return s.isoformat(), (s + timedelta(days=6)).isoformat()


def ensure_log(conn, user: dict, log_date: str | None, mode: str = "ai", period: str = "day", auto: bool = False) -> dict:
    log_date = log_date or _today()
    date.fromisoformat(log_date)
    if mode not in ("ai", "manual"):
        raise LogError("mode 只能是 ai 或 manual")
    if period not in ("day", "week"):
        raise LogError("period 只能是 day 或 week")
    period_end = None
    if period == "week":
        log_date, period_end = week_of(log_date)
    row = one(conn, "SELECT * FROM logs WHERE project_id=? AND author_id=? AND log_date=? AND mode=? AND period=? AND unit_owner=? AND unit_role=?",
              (user["project_id"], user["id"], log_date, mode, period, *log_units.identity(user)))
    if row:
        return row
    with (nullcontext() if conn.in_transaction else tx(conn)):
        current = one(conn, "SELECT * FROM users WHERE project_id=? AND id=? AND active=1", (user["project_id"], user["id"]))
        if not current or log_units.identity(current) != log_units.identity(user):
            raise Conflict("填报身份已变化，请重新登录")
        log_id = insert(conn, "logs", {
            "project_id": user["project_id"], "author_id": user["id"], "log_date": log_date, "mode": mode,
            "content_json": dumps(log_agent.empty_content()), "started_at": now_iso(), "period": period,
            "period_end": period_end, "auto": 1 if auto else 0,
        })
        imp = p6.current_import(conn,user["project_id"])
        if imp:
            insert(conn,"log_plan_basis",{"log_id":log_id,"import_id":imp["id"]})
        event(conn, "log.start", project_id=user["project_id"], user_id=user["id"], ref_id=log_id, data={"mode": mode, "period": period})
    return get_log(conn, log_id)


def photos_of(conn, log_id: int) -> list[dict]:
    return all_(conn, "SELECT * FROM media WHERE log_id=? ORDER BY COALESCE(taken_at, uploaded_at), id", (log_id,))


def attach_photo(conn, log: dict, media_id: int, user: dict) -> None:
    _editable(log, user)
    m = one(conn, "SELECT * FROM media WHERE id=? AND project_id=?", (media_id, log["project_id"]))
    if not m or m["uploader_id"] != user["id"] or not log_units.same(m,user):
        raise LogError("照片不存在或不属于你")
    if m["log_id"] and m["log_id"] != log["id"]:
        raise LogError("照片已用于其他日志")
    with tx(conn):
        _editable(get_log(conn, log["id"]), user)
        cur = conn.execute("UPDATE media SET log_id=? WHERE id=? AND log_id IS NULL", (log["id"], media_id))
        if cur.rowcount:
            conn.execute("UPDATE logs SET version=version+1 WHERE id=?", (log["id"],))
        elif not one(conn, "SELECT id FROM media WHERE id=? AND log_id=?", (media_id, log["id"])):
            raise Conflict("照片已用于其他日志，请刷新")


def detach_photo(conn, log: dict, media_id: int, user: dict) -> None:
    _editable(log, user)
    with tx(conn):
        _editable(get_log(conn, log["id"]), user)
        if conn.execute("UPDATE media SET log_id=NULL WHERE id=? AND log_id=?", (media_id, log["id"])).rowcount:
            conn.execute("UPDATE logs SET version=version+1 WHERE id=?", (log["id"],))


def _editable(log: dict, user: dict) -> None:
    if log["author_id"] != user["id"] or not log_units.same(log,user):
        raise LogError("只能编辑自己的日志")
    if log["status"] not in ("draft", "returned"):
        raise LogError("日志已提交，不能修改；如需更正请联系审核人退回")


# ----------------------------------------------------------------------------- 进度现状

def progress_state(conn, project_id: int, import_row: dict | None, before: str | None = None,
                   *, current_batch: bool = False) -> dict[str, dict]:
    """各作业的最新累计完成%与数据日期后累计完成量（只计已提交/已审核日志，失效行不计）。

    qty 为合计（自报+核定，口径不变）；qty_self=分包自报（日志待审核），qty_approved=港湾核定（日志已审核），
    log_ids_self / log_ids_approved 为来源日志编号。
    """
    if not import_row:
        return {}
    params: list = [project_id, import_row["data_date"]]
    cond = ""
    if before:
        cond = " AND lp.log_date < ?"
        params.append(before)
    if current_batch:
        cond += " AND l.project_id=lp.project_id AND l.mode='ai' AND l.submitted_at>=? AND lp.log_date=COALESCE(l.period_end,l.log_date)"
        params.append(import_row["imported_at"])
        cond += """ AND (b.import_id=? OR (b.import_id IS NULL AND
                   (SELECT COUNT(*) FROM p6_imports WHERE project_id=lp.project_id)=1))"""
        params.append(import_row["id"])
    rows = all_(conn, f"""
        SELECT lp.activity_code, lp.log_date, lp.qty, lp.unit, lp.pct, lp.log_id, l.status
        FROM log_progress lp JOIN logs l ON l.id = lp.log_id
        LEFT JOIN log_plan_basis b ON b.log_id=l.id
        WHERE lp.project_id=? AND lp.log_date>=? AND l.status IN ('submitted','approved') AND lp.voided_at IS NULL{cond}
        ORDER BY lp.log_date, lp.id""", params)
    state: dict[str, dict] = {}
    for r in rows:
        s = state.setdefault(r["activity_code"], {"pct": None, "pct_date": None, "quantities": {},
                                                  "first_date": r["log_date"], "last_date": r["log_date"], "reports": 0,
                                                  "log_ids_self": [], "log_ids_approved": []})
        s["last_date"] = r["log_date"]
        key = "approved" if r["status"] == "approved" else "self"
        if r["log_id"] not in s[f"log_ids_{key}"]:
            s[f"log_ids_{key}"].append(r["log_id"])
            s["reports"] += 1  # 一份日志可有多段工程量，按来源日志计份数
        if r["qty"] is not None:
            bucket = s["quantities"].setdefault(norm_unit(r["unit"]), {
                "unit": r["unit"], "qty": 0.0, "qty_self": None, "qty_approved": None})
            bucket["qty"] += r["qty"]
            bucket[f"qty_{key}"] = (bucket[f"qty_{key}"] or 0) + r["qty"]
        if r["pct"] is not None:
            s["pct"], s["pct_date"] = r["pct"], r["log_date"]
            if current_batch:
                s["pct_status"] = r["status"]
                s.setdefault("_daily", {}).setdefault(r["log_date"], set()).add(r["pct"])
    for s in state.values():
        by_date = s.pop("_daily", {})
        if len(by_date.get(s["pct_date"], ())) > 1:
            s.update(pct=None, pct_conflict=True)
        groups = list(s["quantities"].values())
        s["quantities"] = groups
        # P6 的单值字段无法表达多单位，保留分项和完成率，不拼成一个总量。
        s.update(groups[0] if len(groups) == 1 else dict(unit="", qty=None, qty_self=None, qty_approved=None))
    return state


def trust_label(st: dict) -> str:
    """某作业进度的可信分级文字（依据 progress_state 的来源日志）：全部核定 / 全部自报 / 部分核定。"""
    has_s, has_a = bool(st.get("log_ids_self")), bool(st.get("log_ids_approved"))
    if has_a and not has_s:
        return "港湾核定"
    if has_s and not has_a:
        return "分包自报"
    if has_s and has_a:
        return "部分核定"
    return ""


def progress_rows_of(conn, log_id: int) -> dict:
    """某份日志的工程量记录：当前有效行 + 已失效（退回）的行及原因，供详情页显示。"""
    rows = all_(conn, "SELECT activity_code, qty, unit, pct, voided_at, void_reason FROM log_progress WHERE log_id=? ORDER BY id", (log_id,))
    return {"active": [r for r in rows if not r["voided_at"]], "voided": [r for r in rows if r["voided_at"]]}


def _excel_refs(conn, log: dict, days: list[dict]) -> dict[tuple[int, str], list[str]]:
    return xlsx_evidence.references(conn, log, days)


def _excel_trace(conn, log: dict, content: dict) -> dict[str, list[str]]:
    """提交时冻结已采纳作业的来源。重新提交覆盖当前依据，旧事件仍可追溯。"""
    if log["period"] == "week":
        days = _week_logs(conn, log)
    else:
        days = [log]
    kept = {row.get("activity_code") for row in content.get("progress", [])}
    trace = {}
    for d in days:
        for p in loads(d["content_json"], {}).get("progress", []):
            if p.get("activity_code") in kept and "X" in (p.get("sources") or []):
                trace.setdefault((d["id"], p["activity_code"]), d["log_date"])
    if not trace:
        return {}
    refs = _excel_refs(conn, log, days)
    result = {}
    for key, day in trace.items():
        for ref in refs.get(key, []):
            result.setdefault(key[1], []).append(f"{day} 日报 L{key[0]}，{ref}")
    return result


def _freeze_excel(conn, log, content):
    """日模式逐入账行绑定，周模式每条作业合计绑定该作业实际来源。"""
    trace = _excel_trace(conn, log, content)
    indexed = {}
    if trace:
        lines = [p for p in content.get("progress", []) if p.get("activity_code")]
        rows = all_(conn, "SELECT id FROM log_progress WHERE log_id=? AND voided_at IS NULL ORDER BY id", (log["id"],))
        remaining = {code: list(values) for code, values in trace.items()}
        for p, r in zip(lines, rows):
            refs = remaining.get(p["activity_code"])
            if not refs:
                continue
            if log["period"] == "week":
                indexed[str(r["id"])] = refs
            elif "X" in (p.get("sources") or []):
                indexed[str(r["id"])] = [refs.pop(0)]
    return {"excel_rows": trace, "excel_sources": indexed}


def progress_sources(conn, project_id: int, data_date: str) -> dict[str, list[str]]:
    """工程主管导出时仅使用本次有效自报或核定行，不能从当前日报反推历史。"""
    rows = all_(conn, """WITH latest AS (
                            SELECT ref_id,MAX(id) eid FROM events WHERE project_id=? AND kind='log.submit' GROUP BY ref_id
                         )
                         SELECT lp.id,lp.log_id,lp.activity_code,lp.qty,lp.unit,lp.pct,l.status,l.period,l.unit_company,l.unit_source,l.unit_version,e.data_json
                         FROM log_progress lp JOIN logs l ON l.id=lp.log_id AND l.project_id=lp.project_id
                         LEFT JOIN latest ON latest.ref_id=lp.log_id LEFT JOIN events e ON e.id=latest.eid
                         JOIN log_plan_basis b ON b.log_id=l.id
                         JOIN p6_imports i ON i.id=b.import_id AND i.is_current=1 AND i.project_id=l.project_id
                         WHERE lp.project_id=? AND lp.log_date>=? AND lp.voided_at IS NULL
                         AND l.status IN ('submitted','approved') ORDER BY lp.log_date,lp.id""", (project_id, project_id, data_date))
    result = {}
    for r in rows:
        code = r["activity_code"]
        frozen = loads(r["data_json"], {})
        evidence = (frozen["excel_sources"].get(str(r["id"])) if "excel_sources" in frozen
                    else frozen.get("excel_rows", {}).get(code))
        label = "周确认" if r["period"] == "week" else "日报"
        status = "核定" if r["status"] == "approved" else "自报"
        qty = "未报量" if r["qty"] is None else f"{r['qty']:g}{r['unit']}"
        pct = "完成率未填" if r["pct"] is None else f"累计完成 {r['pct']:g}%"
        result.setdefault(code, []).append(f"{label} L{r['log_id']}，{status} {qty}，{pct}")
        ver = f" v{r['unit_version']}" if r["unit_version"] else ""
        result[code].append(f"施工单位 {log_units.label(r)} · {r['unit_source'] or '旧版缺证'}{ver}")
        result[code].extend(evidence or [])
    return result


def void_progress(conn, log_id: int, reason: str) -> int:
    """把某份日志的有效工程量标记失效（保留原数量与原因，统计一律排除）。"""
    return conn.execute("UPDATE log_progress SET voided_at=?, void_reason=? WHERE log_id=? AND voided_at IS NULL",
                        (now_iso(), (reason or "")[:300], log_id)).rowcount


def _context(conn, log: dict, author: dict, *, photos=None) -> dict:
    project = one(conn, "SELECT * FROM projects WHERE id=?", (log["project_id"],))
    imp = p6.current_import(conn, log["project_id"])
    acts = p6.current_activities(conn, log["project_id"])
    window = p6.window_activities(acts, log["log_date"], author.get("wbs_scope", ""))
    state = progress_state(conn, log["project_id"], imp, before=log["log_date"])
    for a in window:
        st = state.get(a["code"])
        a["cur_pct"] = st["pct"] if st and st["pct"] is not None else a.get("phys_pct")
    prev = one(conn, """SELECT * FROM logs WHERE project_id=? AND author_id=? AND log_date<? AND period=? AND mode='ai'
                        AND unit_owner IS ? AND unit_role IS ? AND (status IN ('submitted','approved') OR (status='draft' AND auto=1)) ORDER BY log_date DESC LIMIT 1""",
               (log["project_id"], log["author_id"], log["log_date"], log.get("period") or "day", *log_units.original(log)))
    if photos is None:
        photos = photos_of(conn, log["id"])
    return {
        "log_date": log["log_date"], "project_name": project["name"] if project else "", "author": author["name"],
        "scope": author.get("wbs_scope", ""), "weather": log["weather"], "voice_text": log["voice_text"],
        "photos": [{"ref": f"P{i + 1}", "id": m["id"], "taken_at": m["taken_at"], "ai_file": m["ai_file"]}
                   for i, m in enumerate(photos[: ai_pool.max_images()])],
        "activities": window, "all_codes": {a["code"]: a for a in acts},
        "yesterday": summarize(loads(prev["content_json"], {})) if prev else "",
        "yesterday_content": loads(prev["content_json"], {}) if prev else {},
        "qa": loads(log.get("qa_json"), []),
        "yesterday_date": prev["log_date"] if prev else None,
        "data_date": imp["data_date"] if imp else None, "p6_import_id": imp["id"] if imp else None,
        "period": log.get("period") or "day",
    }


def summarize(content: dict, limit: int = 900) -> str:
    parts = []
    if content.get("summary"):
        parts.append(content["summary"])
    for w in content.get("works", [])[:8]:
        parts.append(f"- {w.get('part', '')}{w.get('process', '')}：{w.get('desc', '')}[{w.get('activity_code', '')}]")
    for p in content.get("progress", [])[:10]:
        qty = f"{p['qty']}{p.get('unit', '')}" if p.get("qty") is not None else "未填"
        pct = f"{p['pct']}%" if p.get("pct") is not None else "未填"
        parts.append(f"- 进度 {p.get('activity_code')} 量{qty} 累计{pct}")
    for i in content.get("issues", [])[:5]:
        parts.append(f"- 问题({i.get('type')}): {i.get('desc')}")
    for t in content.get("tomorrow", [])[:5]:
        parts.append(f"- 计划: {t.get('desc')}")
    return "\n".join(parts)[:limit]


# ----------------------------------------------------------------------------- AI 起草

def _ground_progress(content: dict, ctx: dict) -> None:
    """V/P/D 是模型给的标签。逐项与原文字句、每日合计交叉核验；原始模型输出留在 ai_runs。"""
    spoken = log_agent.spoken_progress(ctx)
    week = ctx.get("period") == "week"
    source = "\n".join([ctx["voice_text"] or ""] + [q["answer"] for q in ctx["qa"] if q.get("answer")])
    if week:
        source += "\n" + "\n".join(d["summary"] for d in ctx["days"])
    checked, used = [], set()
    changed = False
    for row in content.get("progress", []):
        code = row["activity_code"]
        if week and code in used:
            changed = True
            continue
        sm = ctx.get("sums", {}).get(code, {})
        match = next((s for s in spoken if "V" in row.get("sources", []) and s["activity_code"] == code
                      and (row["qty"] is None or (s["qty"] == row["qty"] and norm_unit(s["unit"]) == norm_unit(row["unit"])))), None)
        if match:
            spoken.remove(match)  # 同一证据不能被多行重复使用
        before = row["qty"], row["unit"], row["pct"]
        if sm.get("unit_conflict") or not match:
            row.update(qty=sm.get("qty"), unit=sm.get("unit") or "", sources=sm.get("refs") or [])
        elif row["qty"] is not None:
            row["unit"] = match["unit"]
        pct_ok = _spoken_week_pct(row, ctx) if week else (match and row["pct"] == match["pct"])
        if not pct_ok:
            row["pct"] = sm.get("last_pct")
        if before != (row["qty"], row["unit"], row["pct"]):
            changed = True
            row["note"] = ""
        if row["qty"] is not None or row["pct"] is not None or sm.get("unit_conflict"):
            checked.append(row)
            used.add(code)
    content["progress"] = checked
    log_agent.check_numeric_text(content, source, checked, photo_only=not week and not source.strip())
    if changed or (not week and not checked and (ctx.get("photos") or content.get("works"))):
        question = log_agent.VERIFY_QUESTION if checked else log_agent.QUANTITY_QUESTION
        content["uncertain"].insert(0, {"field": "quantity_check", "question": question, "options": []})


def draft(conn, log: dict, user: dict, voice_text: str | None = None, weather: str | None = None, *, note_ids=None) -> dict:
    _editable(log, user)
    if log["mode"] != "ai":
        raise LogError("手工对照日志不使用 AI")
    if log.get("period") == "week":
        return draft_week(conn, log, user, voice_text)
    if _imported(conn, log):
        raise Conflict("这份日报已导入 Excel，请从原表修订数量、在日志中补充文字，不能整份覆盖")
    # 先构造本次输入，模型失败或并发改稿时不得留下半份口述、天气或照片。
    if voice_text is not None:
        log = {**log, "voice_text": voice_text}
    if weather is not None:
        log = {**log, "weather": weather}
    notes = notes_of(conn, log["project_id"], log["author_id"], log["log_date"])
    attached = photos_of(conn, log["id"])
    photos = list(attached)
    organizing = note_ids is not None
    if organizing:
        if note_ids != [n["id"] for n in notes] or voice_text != "\n".join(_note_line(n) for n in notes if n["text"]):
            raise Conflict("随手记已更新，请刷新后重试")
        ids = {mid for n in notes for mid in loads(n["media_json"], [])}
        if ids:
            photos.extend(all_(conn, f"""SELECT * FROM media WHERE project_id=? AND uploader_id=? AND log_id IS NULL
                                          AND id IN ({','.join('?' for _ in ids)})""", (log["project_id"], user["id"], *ids)))
            photos.sort(key=lambda p: (p["taken_at"] or p["uploaded_at"], p["id"]))
    else:
        ids = {p["id"] for p in photos}
        previous = _prior_note_ids(conn, log)
        note_ids = [n["id"] for n in notes if n["id"] in previous or _has_note(log["voice_text"], n)
                    or ids.intersection(loads(n["media_json"], []))]
    ctx = _context(conn, log, user, photos=photos)
    if not ctx["photos"] and not (ctx["voice_text"] or "").strip():
        raise LogError("请至少上传一张照片或输入现场记录")
    refs = [p["ref"] for p in ctx["photos"]]
    result = call_json(
        "log.draft", system=log_agent.SYSTEM, user=log_agent.build_user_prompt(ctx),
        prompt_version=log_agent.PROMPT_VERSION, images=[str(settings.media_dir / p["ai_file"]) for p in ctx["photos"]],
        mock=lambda: log_agent.mock_draft(ctx), validate=lambda d: log_agent.normalize(d, refs),
        project_id=log["project_id"], user_id=user["id"], max_tokens=4000,
        input_meta={"log_id": log["id"], "activities": len(ctx["activities"]), "voice_chars": len(ctx["voice_text"] or ""),
                    "has_yesterday": bool(ctx["yesterday"]), "note_ids": note_ids or [],
                    "media_ids": [p["id"] for p in ctx["photos"]]},
    )
    content = log_agent.scrub_inferred(result.data, ctx["voice_text"] or "")  # “没记录”不得写成“没施工”
    _ground_progress(content, ctx)
    checks = run_checks(content, ctx)
    # 已回答的问题保留；新问题追加（技术员只需点选）
    qa = [q for q in ctx["qa"] if q.get("answer")]
    asked = {q["question"] for q in qa}
    qa += [{"field": u["field"], "question": u["question"], "options": u.get("options", []), "answer": None}
           for u in content.get("uncertain", []) if u["question"] not in asked]
    with tx(conn):
        if (notes != notes_of(conn, log["project_id"], log["author_id"], log["log_date"])
                or [p["id"] for p in attached] != [p["id"] for p in photos_of(conn, log["id"])]
                or (p6.current_import(conn, log["project_id"]) or {}).get("id") != ctx["p6_import_id"]):
            raise Conflict("随手记、照片或计划已更新，请刷新后重试")
        for m in photos:
            if m["log_id"] is None:
                if not conn.execute("UPDATE media SET log_id=? WHERE id=? AND log_id IS NULL", (log["id"], m["id"])).rowcount:
                    raise Conflict("照片已更新，请刷新后重试")
        cur = conn.execute("""UPDATE logs SET content_json=?, ai_draft_json=?, checks_json=?, ai_run_id=?, drafted_at=?, qa_json=?,
                              voice_text=?, weather=?, version=version+1
                              WHERE id=? AND version=? AND status IN ('draft','returned')""",
                           (dumps(content), dumps(content), dumps(checks), result.run_id, now_iso(), dumps(qa),
                            log["voice_text"], log["weather"], log["id"], log["version"]))
        if not cur.rowcount:
            raise Conflict("日志已更新，请刷新后重试")
        event(conn, "log.draft", project_id=log["project_id"], user_id=user["id"], ref_id=log["id"], value=result.latency_ms,
              data={"provider": result.provider, "model": result.model, "photos": len(refs)})
    return get_log(conn, log["id"])


# ----------------------------------------------------------------------------- 规则交叉校验

def run_checks(content: dict, ctx: dict) -> list[dict]:
    """确定性校验：把需要人看的地方挑出来。level: error 必须处理 / warn 建议核实 / info 提醒。"""
    checks: list[dict] = []
    codes = ctx.get("all_codes") or {}
    window = {a["code"]: a for a in ctx.get("activities") or []}
    week = ctx.get("period") == "week"
    log_day = date.fromisoformat(ctx.get("week_end") or ctx["log_date"])
    when = "本周" if week else "今天"

    def add(level, section, idx, msg):
        checks.append({"level": level, "section": section, "index": idx, "message": msg})

    for sec in ("works", "progress", "labor", "machinery", "materials", "issues"):
        for i, row in enumerate(content.get(sec, [])):
            if not row.get("sources"):
                add("warn", sec, i, "没有标注依据（照片/记录/计划），请确认是否属实")
    for i, row in enumerate(content.get("progress", [])):
        code = row.get("activity_code")
        act = codes.get(code)
        if codes and not act:
            add("error", "progress", i, f"作业代码 {code} 不在当前 P6 计划中")
            continue
        if act and act.get("act_finish"):
            add("warn", "progress", i, f"{code} 在 P6 中已完成，仍有进度填报")
        if act and code not in window and act.get("early_start") and date.fromisoformat(act["early_start"]) > log_day + timedelta(days=7):
            add("warn", "progress", i, f"{code} 计划 {act['early_start']} 才开始，请确认是否提前施工")
        pct = row.get("pct")
        if pct is not None:
            if not 0 <= pct <= 100:
                add("error", "progress", i, "累计完成百分比应在 0~100 之间")
            prev = window.get(code, {}).get("cur_pct") if code in window else (act or {}).get("phys_pct")
            if prev is not None and pct + 0.01 < prev:
                add("error", "progress", i, f"累计完成 {pct}% 低于此前记录 {prev}%")
        if week:
            sm = (ctx.get("sums") or {}).get(code)
            if row.get("qty") is not None and sm and sm["qty"] is not None and abs(row["qty"] - sm["qty"]) > 1e-6 and "V" not in row.get("sources", []):
                add("warn", "progress", i, f"本周工程量 {row['qty']:g} 与每日记录合计 {sm['qty']:g}{sm['unit']} 不一致")
            if row.get("qty") is not None and (not sm or sm["qty"] is None) and "V" not in row.get("sources", []):
                add("warn", "progress", i, "每日记录中没有该作业的数量，请核实")
        elif row.get("qty") is not None and not ({"V", "X"} & set(row.get("sources", []))):  # X：技术员确认过的 Excel 日报数量
            add("warn", "progress", i, "工程量缺少原始记录依据，请核实数量")
        if row.get("qty") is None and pct is None:
            add("warn", "progress", i, "没有填写完成量或累计百分比")
    for i, row in enumerate(content.get("works", [])):
        if codes and row.get("activity_code") and row["activity_code"] not in codes:
            add("error", "works", i, f"作业代码 {row['activity_code']} 不在 P6 计划中")
        elif codes and not row.get("activity_code"):
            add("info", "works", i, "未挂接 P6 作业，进度不会计入预警模型")
    reported = {r.get("activity_code") for r in content.get("progress", [])} | {r.get("activity_code") for r in content.get("works", [])}
    for code, a in window.items():
        started = a.get("act_start") or (a.get("cur_pct") or 0) > 0
        es = a.get("early_start")
        due = es and date.fromisoformat(es) <= log_day
        if a.get("is_critical") and (started or due) and code not in reported:
            checks.append({"level": "info", "section": "progress", "index": None,
                           "message": f"关键作业 {code}「{a['name']}」{when}没有进度记录，是否停工？如停工请写明原因"})
    for p in ([] if week else ctx.get("photos") or []):
        if p.get("taken_at") and p["taken_at"][:10] != ctx["log_date"]:
            checks.append({"level": "warn", "section": "photos", "index": p["ref"],
                           "message": f"照片 {p['ref']} 拍摄于 {p['taken_at'][:10]}，不是日志当天"})
    return checks


def answer(conn, log: dict, user: dict, index: int, value: str) -> dict:
    """技术员回答 AI 的提问（点选或一句话）。全部回答后由前端触发重新起草。"""
    _editable(log, user)
    qa = loads(log["qa_json"], [])
    if not 0 <= index < len(qa):
        raise LogError("问题不存在")
    value = (value or "").strip()[:200]
    if not value:
        raise LogError("回答不能为空")
    qa[index]["answer"] = value
    if not conn.execute("""UPDATE logs SET qa_json=?, version=version+1
                           WHERE id=? AND version=? AND status IN ('draft','returned')""",
                        (dumps(qa), log["id"], log["version"])).rowcount:
        raise Conflict("日志已更新，请刷新后重试")
    return get_log(conn, log["id"])


def carry_over(conn, log: dict, user: dict) -> dict:
    """“同昨日”：一键沿用昨日人员与机械配置（来源标注 Y）。"""
    _editable(log, user)
    prev = one(conn, """SELECT content_json FROM logs WHERE project_id=? AND author_id=? AND log_date<? AND status IN ('submitted','approved')
                        AND unit_owner IS ? AND unit_role IS ? ORDER BY log_date DESC LIMIT 1""", (log["project_id"], log["author_id"], log["log_date"], *log_units.original(log)))
    if not prev:
        raise LogError("没有可沿用的昨日日志")
    y = loads(prev["content_json"], {})
    c = loads(log["content_json"], {})
    c["labor"] = [dict(x, sources=["Y"]) for x in y.get("labor", [])]
    c["machinery"] = [dict(x, sources=["Y"]) for x in y.get("machinery", [])]
    if not conn.execute("""UPDATE logs SET content_json=?, version=version+1
                           WHERE id=? AND version=? AND status IN ('draft','returned')""",
                        (dumps(c), log["id"], log["version"])).rowcount:
        raise Conflict("日志已更新，请刷新后重试")
    return get_log(conn, log["id"])


# ----------------------------------------------------------------------------- 保存 / 提交 / 审核

def save(conn, log: dict, user: dict, content: dict, version: int, weather: str | None = None, voice_text: str | None = None) -> dict:
    _editable(log, user)
    if version != log["version"]:
        raise Conflict("日志已在其他页面更新，请刷新后再改")
    clean = _clean_content(content)
    if log.get("period") == "day":
        _sync_excel_descriptions(loads(log["content_json"], {}), clean)
    with tx(conn):
        if log["period"] == "day":
            xlsx_evidence.check_content(conn, log, [log], clean, saving=True)
        cur = conn.execute("""UPDATE logs SET content_json=?, weather=COALESCE(?, weather), voice_text=COALESCE(?, voice_text),
                              version=version+1 WHERE id=? AND version=?""",
                           (dumps(clean), weather, voice_text, log["id"], version))
        if cur.rowcount != 1:
            raise Conflict("日志已在其他页面更新，请刷新后再改")
    return get_log(conn, log["id"])


def _sync_excel_descriptions(previous: dict, current: dict) -> None:
    """只联动由导入生成且未手改的配套数量文字，保留原始概况、自由文本和多义行。"""
    def imported(c, section, code):
        return [x for x in c.get(section, []) if x.get("sources") == ["X"] and x.get("activity_code") == code]

    for code in {p.get("activity_code") for p in previous.get("progress", []) if p.get("sources") == ["X"]}:
        old, new = imported(previous, "progress", code), imported(current, "progress", code)
        before, after = imported(previous, "works", code), imported(current, "works", code)
        if len(old) != 1 or len(new) != 1 or len(before) != 1 or len(after) != 1:
            continue
        if old[0].get("qty") is None or before[0].get("desc") != after[0].get("desc"):
            continue
        suffix = f"，当日完成 {old[0]['qty']:g}{old[0].get('unit') or ''}"
        desc = before[0].get("desc") or ""
        if desc.endswith(suffix):
            value = new[0].get("qty")
            replacement = "" if value is None else f"，当日完成 {value:g}{new[0].get('unit') or ''}"
            after[0]["desc"] = desc[:-len(suffix)] + replacement


def _clean_content(content: dict) -> dict:
    base = log_agent.empty_content()
    if not isinstance(content, dict):
        raise LogError("内容格式错误")
    for k in base:
        if k in content:
            base[k] = content[k]
    for p in base["progress"]:
        for key in ("qty", "pct"):
            v = p.get(key)
            if v in (None, ""):
                p[key] = None
            else:
                p[key] = review_svc._num(v)
                if p[key] is None:
                    raise LogError("工程量和累计完成百分比须为有效数字")
    return base


def _flatten(content: dict | None) -> str:
    if not content:
        return ""
    keep = {k: content.get(k) for k in ("summary", "works", "progress", "labor", "machinery", "materials", "issues", "tomorrow", "notes")}

    def strip(obj):
        if isinstance(obj, dict):
            return {k: strip(v) for k, v in obj.items() if k != "sources"}
        if isinstance(obj, list):
            return [strip(v) for v in obj]
        return obj
    return json.dumps(strip(keep), ensure_ascii=False, sort_keys=True)


def edit_ratio(ai_draft: dict | None, final: dict) -> float | None:
    """1 - 相似度：0 表示 AI 草稿原样采用，1 表示全部重写。"""
    if not ai_draft:
        return None
    a, b = _flatten(ai_draft), _flatten(final)
    return round(1 - difflib.SequenceMatcher(None, a, b, autojunk=False).ratio(), 4)


def _reset_review(conn, log: dict) -> None:
    """重提沿用日志编号，上一轮的核对结果留作历史，不作为本次决定。由提交事务调用。"""
    if log.get("reviewed_at") or log.get("dq_json"):
        previous = review_svc.fields_of(conn, "log", log["id"], "dq_check")
        event(conn, "log.review_history", project_id=log["project_id"], user_id=log["reviewed_by"], ref_id=log["id"],
              data={"at": log["reviewed_at"], "note": log["review_note"], "version": log["version"], "decisions": previous,
                    "week_progress": review_svc.fields_of(conn, "log", log["id"], "week_progress")})
        if previous:
            review_svc.save_rows(conn, log["project_id"], "dq_check", "log", log["id"], [], None)


def submit(conn, log: dict, user: dict, version: int, active_seconds: float | None = None, decisions: list | None = None) -> dict:
    """提交日志。周进度确认可带逐行 decisions（界面 ReviewTable）：给出就必须覆盖本周每个作业（否则不予提交并提示剩余数），
    “不采纳/无法判断”的作业不入 log_progress（不补零）；不给 decisions 时沿用原口径（API 兼容）。"""
    _editable(log, user)
    if version != log["version"]:
        raise Conflict("日志已在其他页面更新，请刷新后再提交")
    content = loads(log["content_json"], {})
    review_rows = None
    if log.get("period") == "week" and (log["mode"] != "ai" or not weekly_mode(conn, log["project_id"])):
        raise LogError("当前记录不适用周确认，请按日提交，避免重复计量")
    if decisions is None and log.get("period") == "week":
        sums = _week_context(conn, log, user)["sums"]
        for p in content.get("progress", []):
            if p.get("qty") is not None and sums.get(p.get("activity_code"), {}).get("unit_conflict"):
                raise LogError("每日记录工程量单位不一致，请先核对再提交")
    if decisions is not None:
        if log["mode"] != "ai" or log.get("period") != "week":
            raise LogError("只有周进度确认需要逐项决定")
        wrows = week_review(conn, log, user)["rows"]
        try:
            chosen = review_svc.check_decisions([r["key"] for r in wrows], decisions, "adopt", {r["key"]: r["label"] for r in wrows}, numeric=True)
        except review_svc.ReviewError as exc:
            raise LogError(str(exc)) from None
        content, review_rows = _apply_week_decisions(content, wrows, chosen)
    if not (content.get("works") or content.get("summary")):
        raise LogError("施工内容为空，不能提交")
    imp = p6.current_import(conn, log["project_id"])
    codes = {a["code"] for a in p6.current_activities(conn, log["project_id"])} if imp else set()
    bad = [str(p.get("activity_code") or "未选作业") for p in content.get("progress", []) if codes and p.get("activity_code") not in codes]
    if bad:
        raise LogError(f"以下作业代码不在 P6 计划中：{', '.join(bad)}")
    for p in content.get("progress", []):
        if p.get("qty") is not None and (not math.isfinite(p["qty"]) or p["qty"] < 0):
            raise LogError("工程量须为非负有限数字")
        if p.get("pct") is not None and not 0 <= p["pct"] <= 100:
            raise LogError("累计完成百分比应在 0~100 之间")
    now = now_iso()
    wall = (datetime.fromisoformat(now) - datetime.fromisoformat(log["started_at"])).total_seconds()
    seconds = float(active_seconds) if active_seconds and 0 < float(active_seconds) <= wall + 5 else wall
    ratio = edit_ratio(loads(log["ai_draft_json"]), content) if log["mode"] == "ai" else None
    with tx(conn):
        if log.get("period") == "week":
            basis = (loads(log["ai_draft_json"], {}) or {}).get("_week_basis")
            if basis:
                _check_week_basis(conn, log, basis)
        xlsx_evidence.check_content(conn, log, _week_logs(conn, log) if log["period"] == "week" else [log], content)
        log_units.freeze(conn, log, user)
        _reset_review(conn, log)
        cur = conn.execute("""UPDATE logs SET status='submitted', submitted_at=?, edit_seconds=?, edit_ratio=?, version=version+1,
                              reviewed_by=NULL, reviewed_at=NULL, review_note='', dq_json=NULL
                              WHERE id=? AND version=? AND status IN ('draft','returned')""",
                           (now, round(seconds, 1), ratio, log["id"], version))
        if cur.rowcount != 1:
            raise Conflict("日志状态已变化，请刷新")
        void_progress(conn, log["id"], "重新提交，旧数量作废")  # 理论上草稿/退回态无有效行；防重复计数
        if review_rows is not None:
            conn.execute("UPDATE logs SET content_json=? WHERE id=?", (dumps(content), log["id"]))
            review_svc.save_rows(conn, log["project_id"], "week_progress", "log", log["id"], review_rows, user["id"])
        # 正式进度只来自“周确认”（避免日/周重复计量）；未启用周确认的项目由日志直接计入
        counts = log["mode"] == "ai" and (log.get("period") == "week" or not weekly_mode(conn, log["project_id"]))
        plan_id = (p6.current_import(conn, log["project_id"]) or {}).get("id", 0)
        conn.execute("INSERT OR IGNORE INTO log_plan_basis(log_id,import_id) VALUES (?,?)", (log["id"], plan_id))
        if counts:
            if log.get("period") == "week":
                overlap = one(conn, """SELECT 1 FROM log_progress p JOIN logs l ON l.id=p.log_id
                                       WHERE l.project_id=? AND l.author_id=? AND l.period='day' AND l.status IN ('submitted','approved')
                                       AND l.log_date BETWEEN ? AND ? AND l.unit_owner IS ? AND l.unit_role IS ? AND p.voided_at IS NULL""",
                              (log["project_id"], log["author_id"], log["log_date"], log["period_end"], *log_units.original(log)))
            else:
                overlap = one(conn, """SELECT 1 FROM logs WHERE project_id=? AND author_id=? AND period='week' AND mode='ai'
                                       AND status IN ('submitted','approved') AND unit_owner IS ? AND unit_role IS ? AND ? BETWEEN log_date AND period_end""",
                              (log["project_id"], log["author_id"], *log_units.original(log), log["log_date"]))
            if overlap:
                raise LogError("本期已有其他周期的有效进度，不能重复计量，请核对原记录")
            pdate = min(log.get("period_end") or log["log_date"], now[:10]) if log.get("period") == "week" else log["log_date"]
            conn.executemany(
                "INSERT INTO log_progress (log_id, project_id, log_date, activity_code, qty, unit, pct, note) VALUES (?,?,?,?,?,?,?,?)",
                [(log["id"], log["project_id"], pdate, p["activity_code"], p.get("qty"), p.get("unit") or "",
                  p.get("pct"), p.get("note") or "") for p in content.get("progress", []) if p.get("activity_code")])
        if log.get("period") == "week":
            # 周确认即对本周每日日志的确认（技术员不必逐日提交）
            scope = """project_id=? AND author_id=? AND period='day' AND mode='ai'
                       AND log_date BETWEEN ? AND ? AND unit_owner IS ? AND unit_role IS ? AND status IN ('draft','returned')"""
            params = (log["project_id"], log["author_id"], log["log_date"], log["period_end"], *log_units.original(log))
            if plan_id:
                conn.execute(f"""INSERT OR IGNORE INTO log_plan_basis(log_id,import_id)
                                 SELECT id,? FROM logs WHERE {scope} AND started_at>?""",
                             (plan_id, *params, p6.current_import(conn, log["project_id"])["imported_at"]))
            for day in all_(conn, f"SELECT * FROM logs WHERE {scope}", params):
                log_units.freeze(conn, day, user, via_week=True)
                if day["reviewed_at"] or day["dq_json"]:
                    _reset_review(conn, day)
            conn.execute(f"""UPDATE logs SET status='submitted', submitted_at=?, version=version+1,
                             reviewed_by=NULL, reviewed_at=NULL, review_note='', dq_json=NULL WHERE {scope}""", (now, *params))
        event(conn, "log.submit", project_id=log["project_id"], user_id=user["id"], ref_id=log["id"], value=round(seconds, 1),
              data={"mode": log["mode"], "edit_ratio": ratio, "wall_seconds": round(wall, 1),
                    **(_freeze_excel(conn, log, content) if counts else {}),
                    **({"decisions": {k: sum(1 for r in review_rows if r["decision"] == k) for k in review_svc.ADOPT}} if review_rows is not None else {})})
        audit(conn, user["id"], "log.submit", f"log:{log['id']}")
    return get_log(conn, log["id"])


def check_review_version(conn, log: dict, version: int | None) -> None:
    # 兼容从未退回的旧客户端。重报仍用同一 ID，旧客户端缺少版本时不得代审新版。
    if version is not None:
        stale = version != log["version"]
    else:
        stale = log["status"] == "submitted" and one(conn, """SELECT 1 FROM events
            WHERE project_id=? AND ref_id=? AND kind IN ('log.review_history','log.return') LIMIT 1""",
            (log["project_id"], log["id"]))
    if stale:
        raise Conflict("原单已更新，请刷新并核对本次提交后再审核")


def review(conn, log: dict, user: dict, action: str, note: str = "", decisions: list | None = None) -> dict:
    if not R.can(user["role"], "log_review"):
        raise LogError("日志由工程主管审核，当前岗位没有审核权限")
    if log["author_id"] == user["id"]:
        raise LogError("不能审核自己编写的日志")
    if log["status"] != "submitted":
        raise LogError("只有已提交的日志可以审核")
    if not log.get("unit_role"):
        raise LogError("旧版原件缺少提交身份，仅供查阅")
    if action not in ("approve", "return"):
        raise LogError("未知操作")
    if action == "return" and not note.strip():
        raise LogError("退回需填写原因")
    dq_rows = None
    if decisions is not None:  # 日志预审：数据审核Agent 的每条检查结论逐条核对（属实/误报，误报必填原因），全部决定后才能通过或退回
        rows = dq_review_rows(conn, log)
        try:
            chosen = review_svc.check_decisions([r["key"] for r in rows], decisions, "verify", {r["key"]: r["ai_value"] for r in rows})
        except review_svc.ReviewError as exc:
            raise LogError(str(exc)) from None
        dq_rows = [{"key": r["key"], "label": r["label"], "ai": r["ai_value"], "final": r["ai_value"] if chosen[r["key"]]["decision"] == "true" else None,
                    "decision": chosen[r["key"]]["decision"], "reason": chosen[r["key"]]["reason"]} for r in rows]
    with tx(conn):
        if action == "approve":
            days = _week_logs(conn, log) if log["period"] == "week" else [log]
            xlsx_evidence.check_content(conn, log, days, loads(log["content_json"], {}))
        cur = conn.execute("""UPDATE logs SET status=?, reviewed_by=?, reviewed_at=?, review_note=?, version=version+1
                              WHERE id=? AND status='submitted' AND version=? AND dq_json IS ?""",
                           ("approved" if action == "approve" else "returned", user["id"], now_iso(), note.strip(),
                            log["id"], log["version"], log.get("dq_json")))
        if cur.rowcount != 1:
            raise Conflict("日志状态已变化，请刷新")
        if dq_rows is not None:
            review_svc.save_rows(conn, log["project_id"], "dq_check", "log", log["id"], dq_rows, user["id"])
        if action == "return":
            void_progress(conn, log["id"], f"项目部退回：{note.strip()}")  # 留痕不删除；统计排除
            # 周确认模式下日报自身没有进度行。退回其依据时同步退回待审周确认，防止旧数量继续参与预测和报表。
            if log["period"] == "day" and log["mode"] == "ai":
                week = one(conn, """SELECT id FROM logs WHERE project_id=? AND author_id=? AND mode='ai' AND period='week'
                                    AND status='submitted' AND unit_owner IS ? AND unit_role IS ? AND ? BETWEEN log_date AND period_end""",
                           (log["project_id"], log["author_id"], *log_units.original(log), log["log_date"]))
                if week:
                    reason = f"{log['log_date']} 日报退回：{note.strip()}"
                    conn.execute("""UPDATE logs SET status='returned', reviewed_by=?, reviewed_at=?, review_note=?, version=version+1
                                    WHERE id=?""", (user["id"], now_iso(), reason, week["id"]))
                    void_progress(conn, week["id"], reason)
                    event(conn, "log.return", project_id=log["project_id"], user_id=user["id"], ref_id=week["id"],
                          data={"day_log_id": log["id"]})
                    audit(conn, user["id"], "log.return", f"log:{week['id']}", reason[:200])
        if log.get("period") == "week":
            if action == "return":
                # 明确退回有分段的日报，保留原因。普通周确认的其他日仍按原约定回草稿。
                for x, _, choices in xlsx_evidence.batches(conn, log, _week_logs(conn, log)):
                    if any(d["action"] == "split" for d in choices):
                        conn.execute("""UPDATE logs SET status='returned',reviewed_by=?,reviewed_at=?,review_note=?,
                                      version=version+1 WHERE id=? AND status='submitted'""",
                                     (user["id"], now_iso(), note.strip(), x["log_id"]))
            conn.execute("""UPDATE logs SET status=?, reviewed_by=?, reviewed_at=?, version=version+1 WHERE project_id=? AND author_id=?
                            AND period='day' AND mode='ai' AND log_date BETWEEN ? AND ? AND unit_owner IS ? AND unit_role IS ? AND status='submitted'""",
                         ("approved" if action == "approve" else "draft", user["id"], now_iso(), log["project_id"], log["author_id"],
                          log["log_date"], log["period_end"], *log_units.original(log)))
        event(conn, f"log.{action}", project_id=log["project_id"], user_id=user["id"], ref_id=log["id"])
        audit(conn, user["id"], f"log.{action}", f"log:{log['id']}", note[:200])
    return get_log(conn, log["id"])


def recheck(conn, log: dict, user: dict) -> list[dict]:
    """技术员修改后重新跑规则校验（不调用模型）。"""
    author = user if user["id"] == log["author_id"] else one(conn, "SELECT * FROM users WHERE id=?", (log["author_id"],))
    ctx = _week_context(conn, log, author) if log.get("period") == "week" else _context(conn, log, author)
    checks = run_checks(loads(log["content_json"], {}), ctx)
    conn.execute("UPDATE logs SET checks_json=? WHERE id=?", (dumps(checks), log["id"]))
    return checks


def weekly_mode(conn, project_id: int) -> bool:
    """项目是否采用“随手记 + 按周确认”（默认是）。"""
    p = one(conn, "SELECT config_json FROM projects WHERE id=?", (project_id,))
    return cadence_of(loads(p["config_json"], {}) if p else {}) == "week"


def cadence_of(cfg: dict) -> str:
    """记录节奏：只有明确写 day 才是“每日提交日志”，其余（含旧写法 weekly、未设置）都是按周确认；与前端 tech.js 的 weeklyMode 同一判断。"""
    return "day" if (cfg or {}).get("cadence") == "day" else "week"


def daily_log_required(conn, project_id: int) -> bool:
    p = one(conn, "SELECT config_json FROM projects WHERE id=?", (project_id,))
    return (loads(p["config_json"], {}) if p else {}).get("daily_log", True)


# ----------------------------------------------------------------------------- 随手记

def add_note(conn, user: dict, text: str, media_ids: list[int], seconds: float | None, source: str, note_date: str | None = None,
             geo: dict | None = None) -> dict:
    text = (text or "").strip()[:2000]
    media_ids = [int(m) for m in media_ids or []][:9]
    if not text and not media_ids:
        raise LogError("请说一句或拍一张")
    photo_geo = None
    for mid in media_ids:
        m = one(conn, "SELECT uploader_id, unit_company, unit_role, geo_lat, geo_lon, geo_acc, geo_place FROM media WHERE id=? AND project_id=?", (mid, user["project_id"]))
        if not m or m["uploader_id"] != user["id"] or not log_units.same(m,user):
            raise LogError("照片不存在或不属于你")
        if photo_geo is None and m["geo_lat"] is not None:
            photo_geo = {"lat": m["geo_lat"], "lon": m["geo_lon"], "acc": m["geo_acc"], "place": m["geo_place"]}
    # 随手记自带定位优先；只有照片带定位时沿用照片的
    if not geo or geo["lat"] is None:
        geo = photo_geo or geo
    d = note_date or _today()
    date.fromisoformat(d)
    nid = insert(conn, "notes", {"project_id": user["project_id"], "author_id": user["id"], "note_date": d, "text": text,
                                 "media_json": dumps(media_ids), "source": source if source in ("voice", "text", "photo") else "text",
                                 "seconds": round(float(seconds), 1) if seconds and 0 < float(seconds) < 1800 else None, "created_at": now_iso(),
                                 "geo_lat": geo["lat"] if geo else None, "geo_lon": geo["lon"] if geo else None,
                                 "geo_acc": geo["acc"] if geo else None, "geo_place": geo["place"] if geo else ""})
    event(conn, "note.add", project_id=user["project_id"], user_id=user["id"], ref_id=nid, value=seconds,
          data={"source": source, "typed": bool(text) and source in ("photo", "text")})
    return one(conn, "SELECT * FROM notes WHERE id=?", (nid,))


def notes_of(conn, project_id: int, author_id: int, start: str, end: str | None = None, *, log=None) -> list[dict]:
    if log is not None:
        unit = log_units.original(log)
    else:
        user = one(conn, "SELECT company,role FROM users WHERE id=? AND project_id=?", (author_id,project_id))
        if not user:
            return []
        unit = log_units.identity(user)
    return all_(conn, """SELECT * FROM notes WHERE project_id=? AND author_id=? AND note_date BETWEEN ? AND ?
                         AND unit_company IS ? AND unit_role IS ? ORDER BY created_at""",
                (project_id, author_id, start, end or start, *unit))


def delete_note(conn, user: dict, note_id: int) -> dict:
    n = one(conn, "SELECT * FROM notes WHERE id=? AND author_id=?", (note_id, user["id"]))
    if not log_units.same(n,user):
        raise LogError("记录不存在")
    day = one(conn, "SELECT status FROM logs WHERE project_id=? AND author_id=? AND log_date=? AND period='day' AND mode='ai' AND unit_owner IS ? AND unit_role IS ?",
              (n["project_id"], n["author_id"], n["note_date"], *log_units.original(n)))
    if day and day["status"] in ("submitted", "approved"):
        raise LogError("当日日志已确认，不能删除")
    event(conn, "note.retired", project_id=n["project_id"], user_id=user["id"], ref_id=note_id)
    conn.execute("DELETE FROM notes WHERE id=?", (note_id,))
    return _reset_day_after_delete(conn, n)


def _note_line(n: dict) -> str:
    """随手记在整理依据（voice_text）里的那一行，与 organize_day 的拼法一致。"""
    return f"[{n['created_at'][11:16]}] {n['text']}"


def _has_note(voice_text: str, n: dict) -> bool:
    """整行匹配：该条随手记是否是这份日志的整理依据之一（不用子串，避免“桩基”误中“3#墩桩基施工”）。"""
    if not n["text"]:
        return False
    lines = (voice_text or "").split("\n")
    entry = _note_line(n).split("\n")
    return any(lines[i:i + len(entry)] == entry for i in range(len(lines) - len(entry) + 1))


def pending_notes(conn, lg: dict) -> int:
    """当日自动草稿被人工改过后，还没并入草稿（不在整理依据里）的随手记条数；其余情况为 0。"""
    imported = _imported(conn, lg)   # Excel 导入新建的当日日志 auto=0，也要提示之后补到的随手记
    if lg["period"] != "day" or lg["status"] not in ("draft", "returned") or not (_human_edited(lg) or imported):
        return 0
    return _missing_notes(conn, lg, notes_of(conn, lg["project_id"], lg["author_id"], lg["log_date"], log=lg))


def _prior_note_ids(conn, lg: dict) -> set[int]:
    run = one(conn, "SELECT input_meta_json FROM ai_runs WHERE id=?", (lg["ai_run_id"],))
    return set((loads(run["input_meta_json"], {}) if run else {}).get("note_ids") or [])


def record_sources(conn, log: dict, notes: list[dict], photos: list[dict]) -> dict:
    """V 是本次送入模型的文字材料。只按本稿实际关联的原件确定采集渠道。"""
    if log["period"] != "day":
        return {"label": "补充说明", "v": "补充说明"}
    raw = (log.get("voice_text") or "").strip()
    kinds = set()
    if raw:
        ids = _prior_note_ids(conn, log)
        included = [n for n in notes if n["id"] in ids and n["text"]]
        # 不凭字数、时长或账号推断。旧稿缺记录、录音迟到改写随手记、手改原文均保留待核。
        if not included or raw != "\n".join(_note_line(n) for n in included):
            kinds.add("来源待核")
        else:
            rows = all_(conn, """SELECT n.id, e.data_json, v.id recording
                FROM notes n LEFT JOIN events e ON e.ref_id=n.id AND e.kind='note.add'
                    AND e.project_id=n.project_id AND e.user_id=n.author_id
                LEFT JOIN voice_pending v ON v.note_id=n.id AND v.status='done' AND v.audio_file<>''
                    AND v.project_id=n.project_id AND v.user_id=n.author_id
                    AND v.unit_company IS n.unit_company AND v.unit_role IS n.unit_role
                WHERE n.project_id=? AND n.author_id=? AND n.note_date=?""",
                (log["project_id"], log["author_id"], log["log_date"]))
            evidence = {r["id"]: r for r in rows}
            for n in included:
                row = evidence.get(n["id"], {})
                event_data = loads(row.get("data_json"), {}) or {}
                if row.get("recording"):
                    kinds.add("录音转写")
                # 照片随手记可先输入文字，之后转写又合入同一条。仅用原始保存时的标志判断。
                if n["source"] in ("photo", "text") and event_data.get("typed"):
                    kinds.add("文字")
                elif not row.get("recording") or (n["source"] == "photo" and "typed" not in event_data):
                    kinds.add("来源待核")
    labels = [s for s in ("文字", "录音转写", "来源待核") if s in kinds]
    return {"v": "、".join(labels) or "来源待核",
            "label": "、".join(labels + (["照片"] if photos else [])) or "来源待核"}


def _missing_notes(conn, lg: dict, notes: list[dict]) -> int:
    """按原单与附件关联判断。同一秒的两张纯照片或同一分钟的两条同文随手记均需保留。"""
    attached = {m["id"] for m in photos_of(conn, lg["id"])}
    ids = _prior_note_ids(conn, lg)
    return sum(1 for n in notes if (ids and n["id"] not in ids)
               or (n["text"] and not _has_note(lg["voice_text"], n))
               or not attached.issuperset(loads(n["media_json"], [])))


def _human_edited(lg: dict) -> bool:
    """草稿有人工修改痕迹：当前内容与 AI 起草的原稿不同（AI 起草时两者写入同一份内容）。"""
    if not lg["ai_draft_json"]:
        return False
    return loads(lg["content_json"], {}) != loads(lg["ai_draft_json"], {})


def _imported(conn, lg: dict) -> bool:
    """当天日志的内容已由 Excel 日报导入（技术员逐行确认过）：后台整理不覆盖，与人工修改同样对待。"""
    return bool(one(conn, "SELECT 1 FROM xlsx_imports WHERE log_id=? AND confirmed_at IS NOT NULL LIMIT 1", (lg["id"],)))


def _reset_day_after_delete(conn, n: dict) -> dict:
    """删掉随手记后，当日由随手记整理的日志草稿不能还留着已删内容（否则会写出“未进行实际作业”并带进周确认）：
    先清空草稿并解除该条随手记的照片；当天还有其他随手记时返回 reorganize=True，由调用方（后台）按剩余记录重新整理。
    技术员已在草稿上做过修改时不清空、不重整（否则抹掉人工修改），只去掉依据里的这条随手记并返回提示。"""
    out = {"day": n["note_date"], "reorganize": False}
    lg = one(conn, "SELECT * FROM logs WHERE project_id=? AND author_id=? AND log_date=? AND period='day' AND mode='ai' AND unit_owner IS ? AND unit_role IS ? AND status IN ('draft','returned')",
             (n["project_id"], n["author_id"], n["note_date"], *log_units.original(n)))
    if not lg or not (lg["auto"] or _has_note(lg["voice_text"], n)):
        return out  # 不是由随手记整理的日志（技术员自己口述起草的），不动
    mids = [int(m) for m in loads(n["media_json"], [])]
    with tx(conn):
        if mids:
            conn.execute(f"UPDATE media SET log_id=NULL WHERE log_id=? AND id IN ({','.join('?' for _ in mids)})", (lg["id"], *mids))
        if _human_edited(lg) or _imported(conn, lg):
            lines, entry = (lg["voice_text"] or "").split("\n"), _note_line(n).split("\n")
            for i in range(len(lines) - len(entry) + 1):
                if lines[i:i + len(entry)] == entry:
                    del lines[i:i + len(entry)]
                    break
            conn.execute("UPDATE logs SET voice_text=?, version=version+1 WHERE id=?", ("\n".join(lines), lg["id"]))
            out["hint"] = "当日日志草稿有你的修改，未自动清空；请在日志里核对并删去这条随手记对应的内容"
            return out
        conn.execute("""UPDATE logs SET content_json=?, ai_draft_json=NULL, checks_json='[]', qa_json='[]', voice_text='', drafted_at=NULL,
                        ai_run_id=NULL, version=version+1 WHERE id=?""", (dumps(log_agent.empty_content()), lg["id"]))
    out["reorganize"] = bool(notes_of(conn, n["project_id"], n["author_id"], n["note_date"], log=n))
    return out


def week_choices(conn, log: dict) -> dict:
    """工程主管对照用，仅返回本次提交时逐作业作出的决定。"""
    if log["period"] != "week" or log["status"] not in ("submitted", "approved"):
        return {}
    return {row["key"]: {"ai": row["ai_value"], "final": row["final_value"], "decision": row["decision"],
                         "correction_reason": row["reason"]}
            for row in review_svc.fields_of(conn, "log", log["id"], "week_progress")}


def protected_draft(conn, lg: dict) -> bool:
    return lg["status"] in ("draft", "returned") and (_human_edited(lg) or _imported(conn, lg))


def organize_day(conn, author: dict, day: str, force: bool = False, *, version: int | None = None) -> dict | None:
    """现场记录Agent：把当天随手记整理成每日施工日志（技术员不必单独写日志）。"""
    notes = notes_of(conn, author["project_id"], author["id"], day)
    if not notes:
        return None
    lg = ensure_log(conn, author, day, "ai", "day", auto=True)
    if version is not None and version != lg["version"]:
        raise Conflict("日志已在其他页面更新，请刷新后再改")
    if lg["status"] not in ("draft", "returned"):
        return lg
    if not force and lg["drafted_at"] and not _missing_notes(conn, lg, notes):
        return lg
    if _imported(conn, lg) or (not force and protected_draft(conn, lg)):
        # 新随手记保留待并入。带原表的日报即使主动重整也不得整体覆盖。
        return lg
    text = "\n".join(_note_line(n) for n in notes if n["text"])
    return draft(conn, lg, author, voice_text=text, note_ids=[n["id"] for n in notes])


# ----------------------------------------------------------------------------- 周确认

def _week_basis(conn, log, import_id, days, notes, voice) -> str:
    """只绑定业务输入。提交、退回和审核本身也会动日志版本，不能误判为工程量更正。"""
    evidence = [(d["id"], d["voice_text"], d["weather"], [p["id"] for p in photos_of(conn, d["id"])])
                for d in _week_logs(conn, log)]
    originals = [(n["id"], n["media_json"]) for n in notes_of(
        conn, log["project_id"], log["author_id"], log["log_date"], log["period_end"], log=log)]
    data = [import_id, [(d["id"], d["date"], d["content"]) for d in days], notes, voice or "", evidence, originals]
    excel = [(x["id"], src["confirmed_version"]) for x, src, _ in xlsx_evidence.batches(conn, log, days)
             if src.get("source_key")]
    if excel:
        data.append(excel)
    return hashlib.sha256(json.dumps(data, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def _week_notes(conn, log: dict) -> list[dict]:
    return [{"date": n["note_date"], "time": n["created_at"][11:16], "text": n["text"]}
            for n in notes_of(conn, log["project_id"], log["author_id"], log["log_date"], log["period_end"], log=log) if n["text"]]


def _week_logs(conn, log: dict) -> list[dict]:
    return all_(conn, """SELECT id,log_date,status,content_json,voice_text,weather FROM logs WHERE project_id=? AND author_id=?
                         AND period='day' AND mode='ai' AND log_date BETWEEN ? AND ? AND unit_owner IS ? AND unit_role IS ? ORDER BY log_date""",
                (log["project_id"], log["author_id"], log["log_date"], log["period_end"], *log_units.original(log)))


def _check_week_basis(conn, log: dict, expected: str) -> None:
    """在写事务内重读，覆盖等待模型以及人工核对期间的改动。"""
    imp = p6.current_import(conn, log["project_id"]) or {}
    days = [{"id": d["id"], "date": d["log_date"], "content": loads(d["content_json"], {})} for d in _week_logs(conn, log)]
    if _week_basis(conn, log, imp.get("id"), days, _week_notes(conn, log), log["voice_text"]) != expected:
        raise Conflict("本周日报、补充说明或 P6 计划已变化，请重新汇总后逐项核对")


def _week_context(conn, log: dict, author: dict) -> dict:
    ctx = _context(conn, log, author)
    ws, we = log["log_date"], log["period_end"]
    acts = list(ctx["all_codes"].values())
    window = p6.range_activities(acts, ws, we, author.get("wbs_scope", ""))
    imp = p6.current_import(conn, log["project_id"])
    state = progress_state(conn, log["project_id"], imp, before=ws)
    for a in window:
        st = state.get(a["code"])
        a["cur_pct"] = st["pct"] if st and st["pct"] is not None else a.get("phys_pct")
    days = _week_logs(conn, log)
    dlist, sums, labor, mach = [], {}, {}, {}
    for i, d in enumerate(days):
        c = loads(d["content_json"], {})
        ref = f"D{i + 1}"
        dlist.append({"ref": ref, "id": d["id"], "date": d["log_date"], "status": d["status"], "summary": summarize(c, 600), "content": c})
        for pr in c.get("progress", []):
            code = pr.get("activity_code")
            if not code:
                continue
            sm = sums.setdefault(code, {"qty": None, "unit": "", "unit_conflict": False, "last_pct": None, "days": 0, "refs": []})   # 没有数量就是 None，不补零
            if pr.get("qty") is not None and not sm["unit_conflict"]:
                unit = pr.get("unit") or ""
                if sm["qty"] is not None and norm_unit(sm["unit"]) != norm_unit(unit):
                    sm.update(unit_conflict=True, qty=None, unit="")
                else:
                    sm["unit"] = sm["unit"] or unit
                    sm["qty"] = (sm["qty"] or 0.0) + pr["qty"]
            if pr.get("pct") is not None:
                sm["last_pct"] = pr["pct"]
            sm["days"] += 1
            sm["refs"].append(ref)
        for x in c.get("labor", []):
            if x.get("count") is not None:
                labor.setdefault(x["trade"], []).append(x["count"])
        for x in c.get("machinery", []):
            if x.get("count") is not None:
                mach.setdefault(x["name"], []).append(x["count"])
    for v in sums.values():
        v["qty"] = round(v["qty"], 3) if v["qty"] is not None else None
    notes = _week_notes(conn, log)
    ctx.update({"week_start": ws, "week_end": we, "activities": window, "days": dlist, "sums": sums, "notes": notes,
                "labor_avg": {k: round(sum(v) / len(v), 1) for k, v in labor.items()},
                "mach_avg": {k: round(sum(v) / len(v), 1) for k, v in mach.items()}, "period": "week", "photos": []})
    return ctx


def _spoken_week_pct(row: dict, ctx: dict) -> bool:
    """周补充说明须明确提到该作业和完成率。仅有模型的 V 标签不足以替代原文。"""
    if row.get("pct") is None or "V" not in row.get("sources", []):
        return False
    code = row.get("activity_code") or ""
    name = ctx["all_codes"].get(code, {}).get("name")
    values = []
    for clause in re.split(r"[。；;\n]", ctx.get("voice_text") or ""):
        if not ((name and name in clause) or (code and re.search(rf"(?<![A-Za-z0-9_.-]){re.escape(code)}(?![A-Za-z0-9_.-])", clause, re.I))):
            continue
        # 同一句混有其他作业时，百分数归属不明确。
        if any(c != code and (c in clause or (a.get("name") and a["name"] in clause))
               for c, a in ctx["all_codes"].items()):
            continue
        rates = re.findall(r"(?:完成率|累计完成|进度|完成|progress|completion)\s*(?:为|达|至|[:：])?\s*(\d+(?:\.\d+)?)\s*[%％]",
                           clause, re.I)
        values.extend(float(v) for v in rates)
    return values == [row["pct"]]


def draft_week(conn, log: dict, user: dict, voice_text: str | None = None) -> dict:
    if voice_text is not None:
        log = {**log, "voice_text": voice_text}
    ctx = _week_context(conn, log, user)
    basis = _week_basis(conn, log, ctx["p6_import_id"], ctx["days"], ctx["notes"], ctx["voice_text"])
    if not ctx["days"] and not (ctx["voice_text"] or "").strip():
        raise LogError("本周还没有随手记或每日日志；请先随手记，或在补充说明里口述本周情况")
    refs = [d["ref"] for d in ctx["days"]] + ["N"]
    try:
        result = call_json(
            "log.week", system=log_agent.WEEK_SYSTEM, user=log_agent.build_week_prompt(ctx), prompt_version=log_agent.WEEK_PROMPT_VERSION,
            mock=lambda: log_agent.mock_week(ctx), validate=lambda d: log_agent.normalize(d, refs), project_id=log["project_id"],
            user_id=user["id"], max_tokens=4000, input_meta={"log_id": log["id"], "days": len(ctx["days"]), "notes": len(ctx["notes"]),
                "day_ids": [d["id"] for d in ctx["days"]],
                "note_ids": [n["id"] for n in notes_of(conn, log["project_id"], log["author_id"], log["log_date"], log["period_end"], log=log) if n["text"]]})
        data, run_id, provider, latency = result.data, result.run_id, result.provider, result.latency_ms
    except AIError as exc:
        # 周进度确认是一线唯一必做的环节，AI 暂停或调用失败时不能堵死：按每日记录合计出规则汇总，照常逐项人工核对后提交（不补零、不推断）
        if not ctx["days"]:
            raise
        data, run_id, provider, latency = log_agent.normalize(log_agent.rule_week(ctx, str(exc)), refs), None, "rule", 0
    content = log_agent.scrub_inferred(data, " ".join([ctx["voice_text"] or ""] + [n["text"] for n in ctx["notes"]] + [d["summary"] for d in ctx["days"]]))
    _ground_progress(content, ctx)
    checks = run_checks(content, ctx)
    qa = [q for q in ctx["qa"] if q.get("answer")]
    asked = {q["question"] for q in qa}
    qa += [{"field": u["field"], "question": u["question"], "options": u.get("options", []), "answer": None}
           for u in content.get("uncertain", []) if u["question"] not in asked]
    with tx(conn):
        _check_week_basis(conn, log, basis)
        previous = loads(log["ai_draft_json"], {}) or {}
        cur = conn.execute("""UPDATE logs SET content_json=?, ai_draft_json=?, checks_json=?, ai_run_id=?, drafted_at=?, qa_json=?, voice_text=?, version=version+1
                              WHERE id=? AND version=? AND status IN ('draft','returned')""",
                           (dumps(content), dumps({**content, "_week_basis": basis}), dumps(checks), run_id, now_iso(),
                            dumps(qa), log["voice_text"], log["id"], log["version"]))
        if not cur.rowcount:
            raise Conflict("周确认已更新，请刷新后重试")
        if previous.get("_week_basis") != basis or previous.get("progress") != content.get("progress"):
            saved = review_svc.fields_of(conn, "log", log["id"], "week_progress")
            if saved:
                event(conn, "log.week_history", project_id=log["project_id"], user_id=user["id"], ref_id=log["id"],
                      data={"version": log["version"], "decisions": saved})
                review_svc.save_rows(conn, log["project_id"], "week_progress", "log", log["id"], [], None)
        event(conn, "log.draft", project_id=log["project_id"], user_id=user["id"], ref_id=log["id"], value=latency,
              data={"provider": provider, "period": "week", "days": len(ctx["days"])})
    return get_log(conn, log["id"])


def _day_summary(content: dict) -> str:
    """Excel 和手改日报可只有明细。让既有周条与汇总入口识别有内容的日期，空草稿仍为空。"""
    if (content.get("summary") or "").strip():
        return content["summary"]
    progress = sum(1 for p in content.get("progress", []) if p.get("qty") is not None or p.get("pct") is not None)
    works = sum(1 for w in content.get("works", []) if any(w.get(k) for k in ("desc", "process", "part")))
    if progress or works:
        return "，".join(s for s in (f"施工内容 {works} 条" if works else "", f"作业进度 {progress} 条" if progress else "") if s)
    if any(content.get(k) for k in ("labor", "machinery", "materials", "issues", "tomorrow")):
        return "已填写施工明细"
    return ""


def week_days(conn, log: dict) -> list[dict]:
    rows = all_(conn, """SELECT id, log_date, status, auto, content_json, (SELECT COUNT(*) FROM media m WHERE m.log_id=logs.id) photos FROM logs
                         WHERE project_id=? AND author_id=? AND period='day' AND mode='ai' AND log_date BETWEEN ? AND ? AND unit_owner IS ? AND unit_role IS ? ORDER BY log_date""",
                (log["project_id"], log["author_id"], log["log_date"], log["period_end"], *log_units.original(log)))
    notes = all_(conn, """SELECT note_date, COUNT(*) n FROM notes WHERE project_id=? AND author_id=? AND note_date BETWEEN ? AND ? AND unit_company IS ? AND unit_role IS ? GROUP BY note_date""",
                 (log["project_id"], log["author_id"], log["log_date"], log["period_end"], *log_units.original(log)))
    nmap = {n["note_date"]: n["n"] for n in notes}
    by_day = {r["log_date"]: r for r in rows}
    out = []
    d = date.fromisoformat(log["log_date"])
    for i in range(7):
        k = (d + timedelta(days=i)).isoformat()
        r = by_day.get(k)
        out.append({"date": k, "log_id": r["id"] if r else None, "status": r["status"] if r else None, "notes": nmap.get(k, 0),
                    "photos": r["photos"] if r else 0, "summary": _day_summary(loads(r["content_json"], {})) if r else ""})
    return out


# ----------------------------------------------------------------------------- “AI建议｜依据｜人工决定”核对行

_WEEKDAY = "一二三四五六日"
_SEC_NAME = {"works": "施工内容", "progress": "工程量", "labor": "人员", "machinery": "机械", "materials": "材料", "issues": "问题", "photos": "照片"}
_LV_NAME = {"error": "错误", "warn": "待核实", "info": "提示"}


def week_review(conn, log: dict, author: dict) -> dict:
    """周进度确认的核对行：每个 P6 作业一行 = AI 汇总的本周工程量｜依据（每日日志哪几天哪条）｜人工决定。
    AI 原值取 AI 草稿（ai_draft_json）；每日记录合计单列为“依据”，两者不一致时给出提示（保留，不自动改）。没有数量就是 None，不补零。"""
    ai_draft = loads(log["ai_draft_json"], None)
    if log.get("period") != "week" or not ai_draft:
        return {"rows": [], "decided": False}
    ctx = _week_context(conn, log, author)
    content = loads(log["content_json"], {})
    ai_rows: dict[str, dict] = {}
    for r in ai_draft.get("progress", []):
        if r.get("activity_code") and r["activity_code"] not in ai_rows:
            ai_rows[r["activity_code"]] = r
    cur_rows: dict[str, dict] = {}
    for r in content.get("progress", []):
        if r.get("activity_code") and r["activity_code"] not in cur_rows:
            cur_rows[r["activity_code"]] = r
    daily: dict[str, list[dict]] = {}
    refs = _excel_refs(conn, log, ctx["days"])
    for d in ctx["days"]:
        wd = _WEEKDAY[date.fromisoformat(d["date"]).weekday()]
        for pr in d["content"].get("progress", []):
            code = pr.get("activity_code")
            if not code:
                continue
            bits = []
            if pr.get("qty") is not None:
                bits.append(f"完成 {pr['qty']:g}{pr.get('unit') or ''}")
            if pr.get("pct") is not None:
                bits.append(f"累计 {pr['pct']:g}%")
            if "X" in (pr.get("sources") or []):
                lines = refs.get((d["id"], code), [])
                if lines:
                    bits.append(lines.pop(0))
            daily.setdefault(code, []).append({"type": "log", "ref": d["ref"], "log_id": d["id"], "date": d["date"], "qty": pr.get("qty"), "unit": pr.get("unit") or "",
                                               "text": f"周{wd} {d['date'][5:]}（{d['ref']}）" + ("，".join(bits) or "有记录，无数量")})
    codes = list(dict.fromkeys([*ai_rows, *cur_rows, *daily]))
    saved = review_svc.saved_map(conn, "log", log["id"], "week_progress")
    acts = ctx["all_codes"]
    rows = []
    for code in codes:
        ai = ai_rows.get(code)
        ai_qty = ai.get("qty") if ai else None
        ev = [{k: v for k, v in e.items() if k not in ("qty", "unit")} for e in daily.get(code, [])]
        sm = ctx["sums"].get(code, {})
        dsum = sm.get("qty")
        unit = sm.get("unit") or (cur_rows.get(code) or {}).get("unit") or (ai or {}).get("unit") or ""
        conflict = sm.get("unit_conflict", False) or any(
            p and p.get("qty") is not None and p.get("unit") and norm_unit(p["unit"]) != norm_unit(unit)
            for p in (ai, cur_rows.get(code)))
        flag = ""
        verbal = bool(ai and "V" in (ai.get("sources") or []) and (ctx["voice_text"] or "").strip())
        if conflict:
            flag = "工程量单位不一致，不能合计，请核对每日记录后重新汇总或选“无法判断”"
        elif ai is None and dsum is not None:
            flag = f"AI 草稿没有汇总该作业；每日记录合计 {dsum:g}{unit}"
        elif ai_qty is not None and dsum is not None and abs(ai_qty - dsum) > 1e-6 and not verbal:
            flag = f"AI 汇总 {ai_qty:g}{unit} 与每日记录合计 {dsum:g}{unit} 不一致，请核对"
        elif ai_qty is not None and dsum is None and not verbal:
            flag = "每日记录里没有该作业的数量（来自口述或补充），请核实"
        if not ev:
            ev = [{"type": "text", "ref": "", "text": "每日日志里没有该作业的记录"}]
        name = (acts.get(code) or {}).get("name", "")
        sv = saved.get(code)
        rows.append({"key": code, "code": code, "name": name, "label": f"{code} {name}".strip(), "unit": unit, "ai_value": ai_qty,
                     "pct": (ai or cur_rows.get(code) or {}).get("pct"), "daily_sum": dsum, "cur_value": (cur_rows.get(code) or {}).get("qty"),
                     "evidence": ev, "flag": flag, "unit_conflict": conflict,
                     "saved": {"decision": sv["decision"], "final": sv["final_value"], "reason": sv["reason"]} if sv else None})
    return {"rows": rows, "decided": bool(saved)}


def _apply_week_decisions(content: dict, rows: list[dict], chosen: dict[str, dict]) -> tuple[dict, list[dict]]:
    """把逐行决定落到周确认内容：确认=采用 AI 数量，修改=人工数量，不采纳/无法判断=该作业不提交数量（行直接去掉，不补零）。
    返回（新内容，逐字段记录：AI 原值与最终值）。"""
    progress = content.get("progress", [])
    first: dict[str, dict] = {}
    for p in progress:
        if p.get("activity_code") and p["activity_code"] not in first:
            first[p["activity_code"]] = p
    new, recs = [], []
    for r in rows:
        d = chosen[r["key"]]
        dec = d["decision"]
        if r.get("unit_conflict") and dec in ("confirm", "modify"):
            raise LogError(f"{r['code']}：{r['flag']}")
        base = first.get(r["code"])
        if dec == "confirm":
            qty = r["ai_value"] if r["ai_value"] is not None else (base.get("qty") if base else None)
        elif dec == "modify":
            qty = d["final"]
        else:
            qty = None
        recs.append({"key": r["key"], "label": r["label"], "ai": r["ai_value"], "final": qty, "decision": dec, "reason": d["reason"]})
        if dec in ("reject", "unknown"):
            continue
        row = dict(base) if base else {"activity_code": r["code"], "unit": r["unit"], "pct": r["pct"], "note": "",
                                       "sources": [e["ref"] for e in r["evidence"] if e.get("ref")]}
        row["qty"] = qty
        if not row.get("unit") and r["unit"]:
            row["unit"] = r["unit"]
        if row["qty"] is None and row.get("pct") is None:
            continue
        new.append(row)
    out = dict(content)
    out["progress"] = new + [p for p in progress if not p.get("activity_code")]
    return out, recs


def dq_review_rows(conn, log: dict) -> list[dict]:
    """日志预审的核对行：数据审核Agent 的每条检查结论一行，人工决定 属实/误报（误报必填原因）。"""
    dq = loads(log.get("dq_json"), None) or {}
    saved = {} if log["status"] == "submitted" else review_svc.saved_map(conn, "log", log["id"], "dq_check")
    rows = []
    for i, c in enumerate(dq.get("checks") or []):
        msg = str(c.get("message") or "")
        src = c.get("source") or ""
        lv = _LV_NAME.get(c.get("level"), "提示")
        where = _SEC_NAME.get(c.get("section") or "", "")
        nth = f" 第{c['index'] + 1}条" if isinstance(c.get("index"), int) else ""
        ev = [{"type": "text", "ref": src, "text": f"{src or '检查'}：{lv}" + (f"（{where}{nth}）" if where else "")}]
        for lid in dict.fromkeys(re.findall(r"L(\d+)", msg)):
            ev.append({"type": "log", "ref": f"L{lid}", "log_id": int(lid), "text": f"相关日志 L{lid}"})
        key = f"c{i}"
        sv = saved.get(key)
        rows.append({"key": key, "label": f"{lv}·{src}" if src else lv, "ai_value": msg, "level": c.get("level"), "evidence": ev,
                     "flag": "error" if c.get("level") == "error" else "",
                     "saved": {"decision": sv["decision"], "final": sv["final_value"], "reason": sv["reason"]} if sv else None})
    return rows


__all__ = ["AIError", "LogError", "Conflict"]
