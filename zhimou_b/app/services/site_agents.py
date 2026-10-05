"""现场三个 Agent：安全（照片隐患+整改复核）、质量（工序质控点提醒）、数据审核（日志预审）。"""
from __future__ import annotations

import logging
import re
from datetime import date, timedelta
from statistics import median

from .. import roles as R
from ..ai import safety_agent
from ..ai.client import AIError, call_json
from ..config import settings
from ..db import all_, dumps, loads, now_iso, one, tx
from . import findings, p6
from .media import hamming

log = logging.getLogger(__name__)


# ============================================================================ 安全 Agent

def safety_scan(conn, media_ids: list[int], user_id: int | None) -> dict:
    """识别照片隐患并派发整改。每次最多 4 张一组调用交融，失败的照片标记 failed 可重试。"""
    rows = [one(conn, "SELECT * FROM media WHERE id=?", (i,)) for i in media_ids]
    rows = [r for r in rows if r and r["purpose"] != "rectify"]
    created, failed = [], 0
    for i in range(0, len(rows), 4):
        batch = rows[i:i + 4]
        refs = [f"P{j + 1}" for j in range(len(batch))]
        photos = [{"ref": refs[j], "purpose": m["purpose"]} for j, m in enumerate(batch)]
        try:
            res = call_json(
                "safety.scan", system=safety_agent.SCAN_SYSTEM, user="请检查以下照片：" + "、".join(refs),
                prompt_version=safety_agent.PROMPT_VERSION, images=[str(settings.media_dir / m["ai_file"]) for m in batch],
                mock=lambda: safety_agent.mock_scan(photos), validate=lambda d: safety_agent.normalize_scan(d, refs),
                project_id=batch[0]["project_id"], user_id=user_id, max_tokens=1500, input_meta={"media": [m["id"] for m in batch]},
            )
        except AIError as exc:
            failed += len(batch)
            for m in batch:
                conn.execute("UPDATE media SET safety_status='failed' WHERE id=?", (m["id"],))
            log.warning("安全识别失败: %s", exc)
            continue
        by_ref = {p["photo"]: p for p in res.data}
        with tx(conn):
            for j, m in enumerate(batch):
                p = by_ref.get(refs[j], {"hazards": [], "scene": ""})
                conn.execute("UPDATE media SET safety_status=? WHERE id=?", ("hazard" if p["hazards"] else "clear", m["id"]))
                for k, h in enumerate(p["hazards"]):
                    fid = findings.create(
                        conn, m["project_id"], "safety", "hazard", h["severity"], f"{h['category']}：{h['desc']}",
                        {**h, "scene": p.get("scene"), "media_id": m["id"], "log_id": m["log_id"]},
                        ref_type="media", ref_id=m["id"], fingerprint=f"hz:{m['id']}:{k}",
                        assignee_id=m["uploader_id"], due_days=safety_agent.DUE[h["severity"]], ai_run_id=res.run_id)
                    if fid:
                        created.append(fid)
    return {"created": created, "failed": failed}


def safety_rectify(conn, finding_id: int, user: dict, media_id: int) -> dict:
    f = one(conn, "SELECT * FROM findings WHERE id=? AND project_id=? AND agent='safety'", (finding_id, user["project_id"]))
    if not f:
        raise ValueError("隐患不存在")
    if R.is_sub(user["role"]):
        from .role_views import in_scope
        if not in_scope(conn, user, f["assignee_id"]):
            raise ValueError("该隐患未派给你或你的单位")
    if f["status"] not in ("open", "rejected"):
        raise ValueError("该隐患当前不需要整改")
    after = one(conn, "SELECT * FROM media WHERE id=? AND project_id=?", (media_id, user["project_id"]))
    before = one(conn, "SELECT * FROM media WHERE id=?", (f["ref_id"],)) if f["ref_type"] == "media" else None
    if not after:
        raise ValueError("整改照片不存在")
    conn.execute("UPDATE media SET purpose='rectify' WHERE id=?", (media_id,))
    conn.execute("UPDATE findings SET status='rectifying', rectify_media_id=?, updated_at=? WHERE id=?", (media_id, now_iso(), finding_id))
    body = loads(f["body_json"], {})
    images = [str(settings.media_dir / m["ai_file"]) for m in (before, after) if m]
    try:
        res = call_json(
            "safety.verify", system=safety_agent.VERIFY_SYSTEM.replace("{hazard}", f["title"]),
            user="第一张：整改前；第二张：整改后。" if before else "仅有整改后照片，请判断是否仍存在原隐患。",
            prompt_version=safety_agent.PROMPT_VERSION, images=images, mock=lambda: {"resolved": True, "same_scene": True, "reason": "（离线模拟）"},
            validate=safety_agent.normalize_verify, project_id=f["project_id"], user_id=user["id"], max_tokens=400,
            input_meta={"finding": finding_id})
        verdict = res.data
    except AIError as exc:
        verdict = {"resolved": None, "reason": f"AI复核失败，待安全员人工复核：{exc}"}
    status = "resolved" if verdict.get("resolved") else ("rectifying" if verdict.get("resolved") is None else "rejected")
    now = now_iso()
    conn.execute("UPDATE findings SET status=?, verify_json=?, updated_at=?, resolved_at=CASE WHEN ?='resolved' THEN ? ELSE NULL END WHERE id=?",
                 (status, dumps({**verdict, "by": "safety_agent", "at": now, "body": body.get("desc")}), now, status, now, finding_id))
    return findings.view(one(conn, "SELECT * FROM findings WHERE id=?", (finding_id,)))


# ============================================================================ 质量 Agent

QC_SYSTEM = """你是中国港湾海外道路/港口/桥梁工程的质量工程师。为下列施工作业分别列出关键质量控制点（每个作业3-5条），覆盖开工前、施工中、完成后。
只写通用、可执行的检查项和需留存的记录（如“钢筋隐蔽验收记录”“混凝土试块留置”），不要编造规范条号和具体数值。
只输出JSON：{"items":[{"name":"作业名称","points":[{"stage":"开工前|施工中|完成后","item":"检查项","record":"需留存记录"}]}]}"""


def _qc_mock(names: list[str]) -> dict:
    return {"items": [{"name": n, "points": [{"stage": "开工前", "item": "（离线模拟）技术交底与材料报验", "record": "交底记录"},
                                               {"stage": "施工中", "item": "（离线模拟）工序自检", "record": "自检记录"}]} for n in names]}


def _qc_norm(data, names: list[str]) -> dict[str, list[dict]]:
    if not isinstance(data, dict) or not isinstance(data.get("items"), list):
        raise ValueError("缺少items")
    out = {}
    for it in data["items"]:
        n = str(it.get("name") or "").strip()
        pts = [{"stage": str(p.get("stage") or "施工中"), "item": str(p.get("item") or "").strip(), "record": str(p.get("record") or "").strip()}
               for p in it.get("points") or [] if isinstance(p, dict) and str(p.get("item") or "").strip()]
        match = n if n in names else next((x for x in names if x in n or n in x), None)
        if match and pts:
            out[match] = pts[:6]
    return out


def qc_points(conn, project_id: int, names: list[str], user_id: int | None) -> dict[str, list[dict]]:
    """按作业名称取质控点（按项目缓存，同名作业只问一次模型）。"""
    names = list(dict.fromkeys(n for n in names if n))
    cached = {r["key"]: loads(r["value_json"]) for r in all_(conn, "SELECT key, value_json FROM knowledge WHERE project_id=? AND kind='qc'", (project_id,))}
    missing = [n for n in names if n not in cached]
    for i in range(0, len(missing), 10):
        batch = missing[i:i + 10]
        try:
            res = call_json("quality.checklist", system=QC_SYSTEM, user="作业：\n" + "\n".join(batch), prompt_version="qc-v1-20261006",
                            mock=lambda: _qc_mock(batch), validate=lambda d: _qc_norm(d, batch), project_id=project_id,
                            user_id=user_id, max_tokens=2500, input_meta={"names": len(batch)})
        except AIError as exc:
            log.warning("质控点生成失败: %s", exc)
            continue
        for n, pts in res.data.items():
            conn.execute("INSERT OR REPLACE INTO knowledge (project_id, kind, key, value_json, ai_run_id, updated_at) VALUES (?,?,?,?,?,?)",
                         (project_id, "qc", n, dumps(pts), res.run_id, now_iso()))
            cached[n] = pts
    return {n: cached[n] for n in names if n in cached}


def quality_reminders(conn, project_id: int, day: str | None = None, user_id: int | None = None, horizon: int = 2) -> int:
    """对即将开工/正在施工的作业派发质控提醒给负责技术员。"""
    d = date.fromisoformat(day) if day else date.today()
    acts = p6.current_activities(conn, project_id)
    targets = []
    for a in acts:
        if a["act_finish"] or a["is_milestone"] or not a["early_start"]:
            continue
        es = date.fromisoformat(a["early_start"])
        if 0 <= (es - d).days <= horizon and not a["act_start"]:
            targets.append((a, "开工前"))
    targets = targets[:20]
    if not targets:
        return 0
    pts = qc_points(conn, project_id, [a["name"] for a, _ in targets], user_id)
    techs = all_(conn, "SELECT * FROM users WHERE project_id=? AND role='tech' AND active=1", (project_id,))
    n = 0
    for a, stage in targets:
        items = [p for p in pts.get(a["name"], []) if p["stage"] == stage] or pts.get(a["name"], [])[:2]
        if not items:
            continue
        owner = next((t for t in techs if t["wbs_scope"] and p6.in_scope(a, t["wbs_scope"])), None)
        fid = findings.create(conn, project_id, "quality", "qc_reminder", "info",
                              f"{a['code']} {a['name']} 计划 {a['early_start']} 开工：请完成开工前质控",
                              {"points": items, "early_start": a["early_start"]}, activity_code=a["code"],
                              fingerprint=f"qc:{a['code']}:{stage}", assignee_id=owner["id"] if owner else None, due_days=horizon)
        n += 1 if fid else 0
    return n


# ============================================================================ 数据审核 Agent

DQ_SYSTEM = """你是项目部的日志审核员。系统已对一份施工日志做了规则检查，请给出预审结论：
risk=low 表示内容完整一致、可直接通过；medium 表示有需要核实的地方；high 表示存在明显矛盾、疑似重复或虚假记录。
summary 一句话说明日志质量；focus 列出审核人最该核实的1-3点（没有则空）。只输出JSON：{"risk":"low|medium|high","summary":"","focus":[""]}"""


def _dq_checks(conn, lg: dict) -> list[dict]:
    c = loads(lg["content_json"], {})
    out = [dict(x, source="规则") for x in loads(lg["checks_json"], []) if x["level"] in ("error", "warn")]

    def add(level, msg):
        out.append({"level": level, "message": msg, "source": "审核Agent"})
    if lg["period"] == "week":
        photos = all_(conn, """SELECT m.* FROM media m JOIN logs d ON d.id=m.log_id WHERE d.project_id=? AND d.author_id=? AND d.period='day'
                               AND d.log_date BETWEEN ? AND ?""", (lg["project_id"], lg["author_id"], lg["log_date"], lg["period_end"]))
    else:
        photos = all_(conn, "SELECT * FROM media WHERE log_id=?", (lg["id"],))
    own_ids = {p["log_id"] for p in photos}
    if photos:
        others = all_(conn, """SELECT m.id, m.dhash, m.log_id, l.log_date FROM media m JOIN logs l ON l.id=m.log_id
                               WHERE m.project_id=? AND m.log_id IS NOT NULL AND m.log_id<>? AND m.dhash IS NOT NULL""",
                      (lg["project_id"], lg["id"]))
        others = [o for o in others if o["log_id"] not in own_ids]
        for p in photos:
            dup = next((o for o in others if hamming(p["dhash"], o["dhash"]) <= 4), None)
            if dup:
                add("warn", f"照片与 L{dup['log_id']}（{dup['log_date']}）中的照片高度相似，疑似重复使用")
    for pr in c.get("progress", []):
        if pr.get("qty") is None:
            continue
        hist = [r["qty"] for r in all_(conn, """SELECT lp.qty FROM log_progress lp JOIN logs l ON l.id=lp.log_id WHERE lp.project_id=?
                    AND lp.activity_code=? AND lp.unit=? AND lp.log_id<>? AND lp.qty IS NOT NULL AND l.status IN ('submitted','approved')""",
                    (lg["project_id"], pr["activity_code"], pr.get("unit") or "", lg["id"])) if r["qty"] > 0]
        if len(hist) >= 3 and pr["qty"] > 3 * median(hist):
            add("warn", f"{pr['activity_code']} 今日完成 {pr['qty']:g}{pr.get('unit') or ''}，超过历史日均中位数 {median(hist):g} 的3倍")
    if c.get("works") and not c.get("labor"):
        add("info", "记录了施工内容但没有人员投入")
    unanswered = [q for q in loads(lg["qa_json"], []) if not q.get("answer")]
    if unanswered:
        add("warn", f"AI 提出的 {len(unanswered)} 个问题未回答")
    hz = sum(one(conn, """SELECT COUNT(*) n FROM findings f WHERE f.ref_type='media' AND f.ref_id=? AND f.agent='safety'""", (p["id"],))["n"]
             for p in photos)
    if hz and not any(i.get("type") == "安全" for i in c.get("issues", [])):
        add("warn", f"安全Agent在本日志照片中发现 {hz} 项隐患，日志未记录安全问题")
    due = date.fromisoformat(lg["period_end"] or lg["log_date"]) + timedelta(days=1)
    if lg["submitted_at"] and lg["submitted_at"][:10] > due.isoformat():
        add("info", "周确认晚于下周一提交" if lg["period"] == "week" else "日志晚于次日提交")
    if lg["period"] == "week":
        recorded = one(conn, """SELECT COUNT(DISTINCT note_date) n FROM notes WHERE author_id=? AND note_date BETWEEN ? AND ?""",
                       (lg["author_id"], lg["log_date"], lg["period_end"]))["n"]
        if recorded < 3:
            add("info", f"本周只有 {recorded} 天有随手记，周确认主要依赖回忆")
    return out


def dq_review(conn, log_id: int, user_id: int | None) -> dict:
    lg = one(conn, "SELECT * FROM logs WHERE id=?", (log_id,))
    checks = _dq_checks(conn, lg)
    score = max(0, 100 - sum({"error": 30, "warn": 12, "info": 3}.get(x["level"], 0) for x in checks))
    c = loads(lg["content_json"], {})
    from .logs import summarize
    prompt = f"日志 L{lg['id']} {lg['log_date']}\n{summarize(c, 1500)}\n\n规则检查结果（{len(checks)}条）：\n" + \
             ("\n".join(f"- [{x['level']}] {x['message']}" for x in checks) or "无问题")
    mock_risk = "high" if any(x["level"] == "error" for x in checks) else ("medium" if any(x["level"] == "warn" for x in checks) else "low")
    try:
        res = call_json("dq.review", system=DQ_SYSTEM, user=prompt, prompt_version="dq-v1-20261006",
                        mock=lambda: {"risk": mock_risk, "summary": "（离线模拟）规则检查" + ("通过" if mock_risk == "low" else "发现待核实项"), "focus": [x["message"] for x in checks[:2]]},
                        validate=lambda d: {"risk": d.get("risk") if d.get("risk") in ("low", "medium", "high") else "medium",
                                            "summary": str(d.get("summary") or "")[:200], "focus": [str(x) for x in (d.get("focus") or [])][:3]},
                        project_id=lg["project_id"], user_id=user_id, max_tokens=400, input_meta={"log_id": log_id})
        ai = res.data
    except AIError as exc:
        ai = {"risk": mock_risk, "summary": f"AI预审不可用（{exc}），按规则结论", "focus": []}
    # 规则发现错误时 AI 不能降级为低风险
    if any(x["level"] == "error" for x in checks):
        ai["risk"] = "high"
    elif ai["risk"] == "low" and any(x["level"] == "warn" for x in checks):
        ai["risk"] = "medium"
    dq = {"score": score, **ai, "checks": checks, "at": now_iso()}
    conn.execute("UPDATE logs SET dq_json=? WHERE id=?", (dumps(dq), log_id))
    if ai["risk"] == "high":
        findings.create(conn, lg["project_id"], "dq", "log_risk", "medium", f"日志 L{log_id}（{lg['log_date']}）数据审核未通过：{ai['summary']}",
                        {"checks": checks[:6]}, ref_type="log", ref_id=log_id, fingerprint=f"dq:{log_id}")
    return dq


def missing_logs(conn, project_id: int, day: str) -> list[dict]:
    """当天没有任何现场记录（随手记或日志）的活跃技术员。"""
    return all_(conn, """SELECT u.id, u.name FROM users u WHERE u.project_id=? AND u.role='tech' AND u.active=1
                         AND NOT EXISTS (SELECT 1 FROM notes n WHERE n.author_id=u.id AND n.note_date=?)
                         AND NOT EXISTS (SELECT 1 FROM logs l WHERE l.author_id=u.id AND l.log_date=? AND l.mode='ai' AND l.period='day'
                                         AND (l.status IN ('submitted','approved') OR l.auto=1))""", (project_id, day, day))


def quality_from_log(conn, lg: dict) -> int:
    """日志中的质量/安全问题同步为对应 Agent 的待办（人报的问题与 AI 发现的并轨管理）。"""
    c = loads(lg["content_json"], {})
    n = 0
    for k, i in enumerate(c.get("issues", [])):
        agent = {"质量": "quality", "安全": "safety"}.get(i.get("type"))
        if not agent:
            continue
        lvl = {"高": "high", "中": "medium", "低": "low"}.get(i.get("severity"), "medium")
        fid = findings.create(conn, lg["project_id"], agent, "reported", lvl, re.sub(r"\s+", " ", i.get("desc", ""))[:120],
                              {"measure": i.get("measure"), "log_id": lg["id"]}, ref_type="log", ref_id=lg["id"],
                              activity_code=i.get("activity_code") or None, fingerprint=f"rep:{lg['id']}:{k}",
                              assignee_id=lg["author_id"], due_days=2)
        n += 1 if fid else 0
    return n
