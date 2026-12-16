"""日报批次、原表行与日志数量的对照。旧记录只查原有依据，不据当前计划重新配段。"""
from collections import Counter, defaultdict
from decimal import Decimal

from ..db import all_, loads, one
from . import p6


def batches(conn, log, days):
    ids = [d["id"] for d in days]
    if not ids:
        return
    for x in all_(conn, f"""SELECT id,log_id,filename,parsed_json,decisions_json FROM xlsx_imports
                           WHERE project_id=? AND user_id=? AND confirmed_at IS NOT NULL
                           AND log_id IN ({','.join('?' for _ in ids)}) ORDER BY confirmed_at,id""",
                  (log["project_id"], log["author_id"], *ids)):
        src = loads(x["parsed_json"], {})
        if not src.get("superseded_by"):
            yield x, src, loads(x["decisions_json"], [])


def _key(p):
    return p.get("activity_code"), p.get("note"), p.get("unit"), p.get("qty")


def _label(x, src, row, choice, n):
    raw, unit = row.get("raw_daily"), row["unit"]
    if row["daily"] is not None:
        value = (raw or f"{row['daily']:g}") + unit
    else:
        value = (f"「{raw}」（非数字，{unit or '未标单位'}）" if raw else f"未填（{unit or '未标单位'}）")
    label = (f"Excel #{x['id']} 第{row['excel_row']}行，原表当日量 {value} · "
             f"{x['filename']} / {src.get('sheet', '')} · {row['area']} {row['content']} {row['location']}")
    if row.get("unit_inherited"):
        label += " · 原行单位空白，展示上行单位供核对"
    if src.get("source_key"):
        label += f" · 日报 v{src['confirmed_version']} · 计划 #{src.get('p6_import_id') or '无'}"
    if choice["action"] == "split":
        s = choice["segments"][n]
        label += (f" · 段{n+1} {s['activity_code']} {s['location']} {s['qty']:g}{unit}"
                  f" · 凭据 {s['evidence']} · 原行待核 {choice['pending']:g}{unit}")
    elif choice["action"] == "p6":
        if choice.get("qty") is not None:
            label += f" · 导入确认 {choice['qty']:g}{unit}"
    else:
        label += " · 主动跳过，未计量" if choice["action"] == "skip" else " · 仅作文字，未计量"
    if choice.get("reason"):
        label += " · " + choice["reason"]
    return label


def references(conn, log, days):
    # 精确配对后再按日志项目顺序输出；不按作业号覆盖其他表、其他行。
    refs, records = {}, []
    for x, src, decisions in batches(conn, log, days):
        legacy = {}
        for d in decisions:
            row = src["rows"][int(d["i"])]
            if not src.get("source_key"):
                if d["action"] == "p6":
                    legacy.setdefault((x["log_id"], d["activity_code"]), []).append(_label(x, src, row, d, 0))
                continue
            if not d["progress"]:
                refs.setdefault((x["log_id"], "未计量"), []).append(_label(x, src, row, d, 0))
            for n, p in enumerate(d["progress"]):
                records.append((x["log_id"], _key(p), _label(x, src, row, d, n)))
        refs.update(legacy)
    for day in days:
        content = day.get("content") or loads(day.get("content_json"), {}) or {}
        for p in content.get("progress", []):
            if "X" not in (p.get("sources") or []):
                continue
            code = p.get("activity_code")
            exact = [(i, text) for i, (lid, k, text) in enumerate(records) if lid == day["id"] and k == _key(p)]
            if not exact:  # 单笔日报后续手工更正数量，原表值仍保留
                exact = [(i, text) for i, (lid, k, text) in enumerate(records)
                         if lid == day["id"] and k[:3] == _key(p)[:3]]
            if exact:
                i, text = exact[0]
                records.pop(i)
                refs.setdefault((day["id"], code), []).append(text)
    return refs


def check_content(conn, log, days, content, *, saving=False):
    """分段和零的量只能由原表修订。周确认可整项不采用，不得另填无凭据的余量。"""
    from .logs import Conflict, LogError
    if log.get("mode") != "ai":
        return
    active = list(batches(conn, log, days))
    if not active:
        return
    week = log["period"] == "week"
    protected, imported = set(), defaultdict(list)
    locked_days = set()
    for x, src, choices in active:
        if not src.get("source_key"):
            continue
        for d in choices:
            imported[x["log_id"]].extend(d["progress"])
            if d["action"] == "split" or d.get("qty") == 0:
                protected.update(p["activity_code"] for p in d["progress"])
                locked_days.add(x["log_id"])
    for day in days:
        if day["id"] not in imported:
            continue
        daily = loads(day["content_json"], {}) if week else content
        actual = [p for p in daily.get("progress", []) if "X" in (p.get("sources") or [])]
        if day["id"] in locked_days:
            if Counter(map(_key, actual)) != Counter(map(_key, imported[day["id"]])):
                raise LogError("分段或零量日报请从原表修订，不能直接改挂、删行或补量")
            if saving:
                previous = loads(day["content_json"], {})
                if Counter(map(_key, daily["progress"])) != Counter(map(_key, previous["progress"])):
                    raise LogError("分段或零量日报请从原表修订，不能另加未核量")
        elif Counter(_key(p)[:3] for p in actual) != Counter(_key(p)[:3] for p in imported[day["id"]]):
            raise LogError("Excel 作业、部位与单位须从原表修订")
    if saving:
        return
    owner = one(conn, "SELECT wbs_scope FROM users WHERE project_id=? AND id=?", (log["project_id"], log["author_id"]))
    if log["status"] == "submitted":
        owner = {"wbs_scope": log["unit_scope"]} if log.get("unit_scope") is not None else None
    acts = {a["code"]: a for a in p6.current_activities(conn, log["project_id"])}
    current = (p6.current_import(conn, log["project_id"]) or {}).get("id")
    for x, src, choices in active:
        if not src.get("source_key"):
            continue
        if any(d["progress"] for d in choices) and src.get("p6_import_id") != current:
            raise Conflict("原表核量使用的计划已更新，请重新核对")
        for d in choices:
            for p in d["progress"]:
                act = acts.get(p["activity_code"])
                if not owner or not act or act["is_milestone"] or not p6.in_scope(act, owner["wbs_scope"]):
                    raise LogError("原表有作业已不在负责范围内，请核对")
    if week and protected:
        sums, units = defaultdict(Decimal), defaultdict(set)
        for day in days:
            for p in loads(day["content_json"], {}).get("progress", []):
                if p.get("qty") is not None:
                    code = p.get("activity_code")
                    sums[code] += Decimal(str(p["qty"]))
                    units[code].add(p.get("unit"))
        seen = set()
        for p in content.get("progress", []):
            code = p.get("activity_code")
            if code in protected:
                if code in seen or units[code] != {p.get("unit")} or p.get("qty") is None or abs(
                        sums[code] - Decimal(str(p["qty"]))) > Decimal("0.000000001"):
                    raise LogError(f"{code} 请按已核日量确认，改量须先修订 Excel 原行并重新汇总")
                seen.add(code)
            elif code not in sums and p.get("qty") is not None:
                raise LogError("本周含分段或明示零，请先在日报核实新增数量")


def pending_inputs(conn, project_id, start, end):
    """整表人机无分段归属时，部分计量不得吸收待核段的投入。"""
    return {r["log_id"] for r in all_(conn, """SELECT DISTINCT x.log_id FROM xlsx_imports x
            JOIN logs l ON l.id=x.log_id AND l.project_id=x.project_id AND l.author_id=x.user_id
            WHERE x.project_id=? AND l.log_date BETWEEN ? AND ? AND x.confirmed_at IS NOT NULL
            AND json_extract(x.parsed_json,'$.superseded_by') IS NULL
            AND EXISTS (SELECT 1 FROM json_each(x.decisions_json) d
                        WHERE json_extract(d.value,'$.pending')>0)""", (project_id, start, end))}
