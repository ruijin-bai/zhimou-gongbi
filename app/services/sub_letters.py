"""致分包文书（工笔文书方案 2026-10-08 一.3）：工作联系单 work_contact、致分包函 letter_to_sub。

定位：已有派单的正式书面形式，不是新流程。
- 必须挂一条已有记录：已确认的安全隐患（候选不行）、质量问题、已确认属实的进度预警；致分包函挂“某单位 + 某类问题”；
- 签发：安全类由安全主管，进度、质量类由工程主管；致分包函由主管起草、项目经理确认后才算正式；
- 接收：安全类 → 该单位分包安全员；进度、质量类 → 该单位负责该作业的技术员（按 WBS 范围匹配，匹配不到发给该单位所有技术员）；
  进度类不发给分包安全员（D9）；致分包函抄送该单位全部账号；
- 确认下发 = 文书冻结 + 在分包账号的待办和消息里出现。系统不对外自动发送；需要纸质版的导出 Word 盖章；
- 分包签收（acked_at）→ 回复：安全、质量类沿用整改照片 + 复核闭环；进度类填“措施 + 预计完成日期”，工程主管接受或退回（退回必须填原因）。
  接受回复只代表收到措施，不改任何进度数据；
- 未签收超过 24 小时、或进度类过了回复期限，进入催办链（services/nudge.py，进度类止于工程主管）；
- 不写罚款、扣款金额和处罚结论。
"""
from __future__ import annotations

from hashlib import sha256
from datetime import date, datetime, timedelta

from .. import roles as R
from .findings import current_body
from ..db import all_, audit, dumps, insert, loads, now_iso, one, tx

SCHEMA = """
CREATE TABLE IF NOT EXISTS sub_letters (
    id INTEGER PRIMARY KEY,
    project_id INTEGER NOT NULL,
    doc_id INTEGER NOT NULL,
    kind TEXT NOT NULL,
    area TEXT NOT NULL,
    src_type TEXT NOT NULL,
    src_id INTEGER,
    company TEXT NOT NULL DEFAULT '',
    to_user_ids TEXT NOT NULL DEFAULT '[]',
    cc_user_ids TEXT NOT NULL DEFAULT '[]',
    due_date TEXT,
    issued_by INTEGER,
    issued_at TEXT,
    acked_by INTEGER,
    acked_at TEXT,
    reply_text TEXT,
    reply_date TEXT,
    reply_by INTEGER,
    reply_at TEXT,
    closed_by INTEGER,
    closed_at TEXT,
    return_reason TEXT,
    status TEXT NOT NULL DEFAULT 'issued' CHECK (status IN ('issued','acked','replied','returned','closed'))
);
CREATE TABLE IF NOT EXISTS letter_responses (
    id INTEGER PRIMARY KEY,
    letter_id INTEGER NOT NULL REFERENCES sub_letters(id),
    actor_id INTEGER NOT NULL,
    action TEXT NOT NULL,
    text TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_letter_responses ON letter_responses(letter_id,id);
CREATE TABLE IF NOT EXISTS letter_receipts (
    response_id INTEGER PRIMARY KEY REFERENCES letter_responses(id),
    file_id INTEGER NOT NULL REFERENCES drive_files(id)
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_sub_letters_doc ON sub_letters(doc_id);
CREATE INDEX IF NOT EXISTS ix_sub_letters ON sub_letters(project_id, status);
"""

AREA_NAME = {"safety": "安全", "quality": "质量", "progress": "进度"}
ISSUER = {"safety": frozenset({"safety_sup"}), "quality": frozenset({"eng_sup"}), "progress": frozenset({"eng_sup"})}
BASIS = {"safety": "依据：项目安全管理规定", "quality": "依据：项目质量管理规定", "progress": "依据：项目进度计划（P6）及分包合同进度要求"}
PROGRESS_REPLY_DAYS = 3
ACK_HOURS = 24
STATUS_NAME = {"issued": "待签收", "acked": "已签收", "replied": "已回复", "returned": "回复被退回", "closed": "已销项"}
REPEAT_DAYS = 30


def basis(conn, pid: int, area: str) -> str:
    """依据条款名：项目在知识库里配置了（kind='letter_basis' key=area）就用，否则写通用依据，不编条款号。"""
    row = one(conn, "SELECT value_json FROM knowledge WHERE project_id=? AND kind='letter_basis' AND key=?", (pid, area))
    v = (loads(row["value_json"], {}) or {}).get("text") if row else None
    return f"依据：{v}" if v else BASIS[area]


def _users(conn, pid: int) -> list[dict]:
    return all_(conn, "SELECT id, name, role, company, wbs_scope, active FROM users WHERE project_id=? AND active=1", (pid,))


def recipients(conn, pid: int, area: str, company: str, activity_code: str | None) -> list[dict]:
    us = [u for u in _users(conn, pid) if (u["company"] or "") == company]
    if area == "safety":
        return [u for u in us if u["role"] == "sub_safety"]
    techs = [u for u in us if u["role"] == "tech"]
    if activity_code:
        from . import p6
        imp = p6.current_import(conn, pid)
        act = one(conn, "SELECT * FROM activities WHERE import_id=? AND code=?", (imp["id"], activity_code)) if imp else None
        hit = [u for u in techs if act and (u["wbs_scope"] or "").strip() and p6.in_scope(act, u["wbs_scope"])]
        if hit:
            return hit
    return techs


def _photos(f: dict, body: dict) -> list[int]:
    ids = [body.get("media_id")] if body.get("media_id") else []
    if f.get("ref_type") == "media" and f.get("ref_id"):
        ids.append(f["ref_id"])
    return sorted({int(i) for i in ids if i})


def _company_of(conn, uid: int | None) -> str:
    u = one(conn, "SELECT company FROM users WHERE id=?", (uid,)) if uid else None
    return (u or {}).get("company") or ""


def source_facts(conn, pid: int, ref: str) -> dict:
    """工作联系单的事实：ref = 'finding:<id>' 或 'alert:<id>'（可附 '|单位'，进度预警匹配不到单位时指定）。"""
    typ, _, rest = ref.partition(":")
    sid, _, company_hint = rest.partition("|")
    if not sid.isdigit():
        raise ValueError("请选择一条隐患、质量问题或进度预警")
    project = one(conn, "SELECT name FROM projects WHERE id=?", (pid,))["name"]
    if typ == "finding":
        f = one(conn, "SELECT * FROM findings WHERE id=? AND project_id=?", (int(sid), pid))
        if not f or f["agent"] not in ("safety", "quality") or f["kind"] == "qc_reminder":
            raise LookupError("隐患或质量问题不存在")
        if not f["confirmed_at"]:
            raise ValueError("AI 候选隐患尚未确认，不能下发工作联系单")
        if f["status"] in ("resolved", "dismissed"):
            raise ValueError("该问题已闭环，无需下发")
        body = current_body(f)
        area = f["agent"]
        company = _company_of(conn, f["assignee_id"])
        if f.get("assigned_company") not in (None, company):
            raise ValueError("责任人所属单位已变化，请先重新派单")
        if not company:
            raise ValueError("该问题还没有派给分包单位，请先派单")
        req = body.get("measure") or body.get("suggestion") or "请按整改要求落实整改，上传整改照片"
        return {"project": project, "src_type": "finding", "src_id": f["id"], "area": area, "area_name": AREA_NAME[area], "company": company,
                "title": f["title"], "level": f["level"], "category": body.get("category") or "", "desc": body.get("desc") or f["title"], "scene": body.get("scene") or "",
                "date": f["created_at"][:10], "activity_code": f["activity_code"] or "", "photos": _photos(f, body), "log_id": body.get("log_id"),
                "requirement": req, "due_date": f["due_date"][:10] if f["due_date"] else None, "ref_tag": f"S{f['id']}" if area == "safety" else f"Q{f['id']}",
                "basis": basis(conn, pid, area)}
    if typ == "alert":
        a = one(conn, "SELECT * FROM alerts WHERE id=? AND project_id=?", (int(sid), pid))
        if not a:
            raise LookupError("进度预警不存在")
        if a["rule"] == "stale":
            raise ValueError("数据缺口不能作为滞后预警下发")
        if a["status"] != "confirmed":
            raise ValueError("进度预警须先由工程主管确认属实，才能下发工作联系单")
        d = loads(a["detail_json"], {}) or {}
        techs = [u for u in _users(conn, pid) if u["role"] == "tech"]
        from . import p6
        imp = p6.current_import(conn, pid)
        act = one(conn, "SELECT * FROM activities WHERE import_id=? AND code=?", (imp["id"], a["activity_code"])) if imp else None
        cos = sorted({u["company"] for u in techs if u["company"] and act and (u["wbs_scope"] or "").strip() and p6.in_scope(act, u["wbs_scope"])})
        if cos and company_hint and company_hint not in cos:
            raise ValueError("该单位不负责这个作业")
        company = company_hint or (cos[0] if len(cos) == 1 else "")
        if not company:
            raise ValueError("未能按 WBS 范围确定负责该作业的分包单位，请指定单位" if not cos else "该作业涉及多个分包单位，请指定单位：" + "、".join(cos))
        due = (date.today() + timedelta(days=PROGRESS_REPLY_DAYS)).isoformat()
        from . import facts as facts_svc
        cur = facts_svc.activity_facts(conn, pid, a["activity_code"])
        cur_pct, cur_src = (cur.get("pct_log"), f"截至 {cur.get('pct_log_date')} 日志累计") if cur.get("pct_log") is not None else \
            (cur.get("pct_p6"), f"P6 数据日期 {cur.get('p6_data_date')} 记录") if cur.get("pct_p6") is not None else (None, "")
        return {"project": project, "src_type": "alert", "src_id": a["id"], "area": "progress", "area_name": "进度", "company": company,
                "title": a["title"], "level": a["level"], "activity_code": a["activity_code"], "activity_name": a["activity_name"],
                "planned_pct": d.get("planned_pct"), "actual_pct": d.get("actual_pct"), "slip_days": d.get("slip_days"), "early_finish": d.get("early_finish"),
                "forecast_finish": d.get("forecast_finish"), "date": (a.get("as_of") or a["first_detected"])[:10], "as_of": (a.get("as_of") or "")[:10],
                "cur_pct": cur_pct, "cur_src": cur_src, "photos": [],
                "requirement": f"请于 {due} 前书面回复赶工措施及预计完成日期", "due_date": due, "ref_tag": f"W{a['id']}", "basis": basis(conn, pid, "progress")}
    raise ValueError("请选择一条隐患、质量问题或进度预警")


def company_facts(conn, pid: int, ref: str) -> dict:
    """致分包函的事实：ref = '<单位>|<safety|quality|progress>'。近 30 天该单位同类问题 + 超期未回复的联系单。"""
    company, _, area = ref.partition("|")
    if area not in AREA_NAME or not company:
        raise ValueError("请选择分包单位与问题类别")
    project = one(conn, "SELECT name FROM projects WHERE id=?", (pid,))["name"]
    since = (date.today() - timedelta(days=REPEAT_DAYS)).isoformat()
    probs = []
    if area in ("safety", "quality"):
        for f in all_(conn, """SELECT f.* FROM findings f JOIN users u ON u.id=f.assignee_id WHERE f.project_id=? AND f.agent=? AND f.kind<>'qc_reminder'
                               AND f.confirmed_at IS NOT NULL AND f.status<>'dismissed' AND u.company=? AND (f.assigned_company IS NULL OR f.assigned_company=u.company)
                               AND substr(f.created_at,1,10)>=? ORDER BY f.id""", (pid, area, company, since)):
            body = current_body(f)
            probs.append({"ref": ("S" if area == "safety" else "Q") + str(f["id"]), "date": f["created_at"][:10], "title": f["title"], "category": body.get("category") or "",
                          "status": {"resolved": "已闭环", "dismissed": "已忽略"}.get(f["status"], "未闭环")})
    letters = [x for x in all_(conn, "SELECT * FROM sub_letters WHERE project_id=? AND company=? AND area=? AND kind='work_contact'", (pid, company, area))
               if state(conn, x)["overdue"]]
    if not probs and not letters:
        raise ValueError(f"近 {REPEAT_DAYS} 天{company}没有{AREA_NAME[area]}类问题记录，也没有超期未回复的联系单")
    cats: dict[str, int] = {}
    for p in probs:
        cats[p["category"] or p["title"][:12]] = cats.get(p["category"] or p["title"][:12], 0) + 1
    due = (date.today() + timedelta(days=PROGRESS_REPLY_DAYS)).isoformat()
    return {"project": project, "src_type": "company", "src_id": None, "area": area, "area_name": AREA_NAME[area], "company": company, "since": since, "days": REPEAT_DAYS,
            "problems": probs, "n_problems": len(probs), "repeat": {k: v for k, v in cats.items() if v >= 2}, "n_open": sum(1 for p in probs if p["status"] == "未闭环"),
            "overdue_letters": [{"doc_id": x["doc_id"], "issued": (x["issued_at"] or "")[:10], "due": x["due_date"], "status": STATUS_NAME[x["status"]]} for x in letters],
            "requirement": f"请于 {due} 前书面回复整改措施与防止再次发生的安排", "due_date": due, "basis": basis(conn, pid, area)}


# ----------------------------------------------------------------------------- 下发、签收、回复、销项

def issue(conn, user: dict, doc: dict, facts: dict) -> dict:
    """文书确认时调用：建 sub_letters 记录并给接收人发站内消息（不对外发送）。"""
    pid = user["project_id"]
    area, company = facts["area"], facts["company"]
    to = recipients(conn, pid, area, company, facts.get("activity_code"))
    if not to:
        raise ValueError(f"{company}没有可接收的{'分包安全员' if area == 'safety' else '技术员'}账号")
    cc = [u for u in _users(conn, pid) if (u["company"] or "") == company and R.is_sub(u["role"]) and u["id"] not in {x["id"] for x in to}] \
        if doc["kind"] == "letter_to_sub" else []
    if area == "progress":
        cc = [u for u in cc if u["role"] != "sub_safety"]   # D9：进度类不发给分包安全员
    # 新通知有落实要求。旧版签收制保留原语义，不追溯派发历史待办。
    src = {"precontrol": "precontrol_check", "docdebt": "docdebt_check"}.get(facts["src_type"], facts["src_type"])
    if src == "company" and area in ("safety", "quality"):
        src = "company_" + area
    if src in ("precontrol_check", "docdebt_check"):
        latest = one(conn, """SELECT s.* FROM sub_letters s JOIN gongbi_docs d ON d.id=s.doc_id
                      WHERE s.project_id=? AND d.kind=? AND d.ref=? AND s.src_type=? ORDER BY s.id DESC LIMIT 1""",
                     (pid, doc["kind"], doc["ref"], src))
        if latest and state(conn, latest)["status"] != "closed":
            raise ValueError("该作业、该单位已有在办通知，请在原件跟进")
    lid = insert(conn, "sub_letters", {"project_id": pid, "doc_id": doc["id"], "kind": doc["kind"], "area": area, "src_type": src, "src_id": facts.get("src_id"),
                                       "company": company, "to_user_ids": dumps([u["id"] for u in to]), "cc_user_ids": dumps([u["id"] for u in cc]),
                                       "due_date": facts.get("due_date"), "issued_by": user["id"], "issued_at": now_iso(), "status": "issued"})
    name = "工作联系单" if doc["kind"] == "work_contact" else "项目部函件"
    for u in to + cc:
        copy_only = src in ("company_safety", "company_quality") and u in cc
        insert(conn, "notifications", {"project_id": pid, "user_id": u["id"], "alert_id": None, "title": f"收到{name}：{doc['title']}",
                                       "body": "本函抄送给你查阅，由主送人签收并回复。" if copy_only else f"请打开查看并签收。{facts.get('requirement') or ''}"[:200], "channels_json": dumps({"inapp": "sent"}),
                                       "created_at": now_iso(), "link_json": dumps({"route": "letters", "params": {"id": lid}})})
    audit(conn, user["id"], "letter.issue", f"letter:{lid}", f"{doc['kind']} {company} {area}")
    return one(conn, "SELECT * FROM sub_letters WHERE id=?", (lid,))


def _addressed(row: dict, uid: int) -> bool:
    return uid in loads(row["to_user_ids"], []) or uid in loads(row["cc_user_ids"], [])


def addressed(row, user):
    """发出时名单和当前归属都满足，账号调岗不能沿用原单位的签收权。"""
    if not _addressed(row, user["id"]) or not row["company"] or user.get("company") != row["company"]:
        return False
    if user["id"] in loads(row["to_user_ids"], []):
        return user["role"] == ("sub_safety" if row["area"] == "safety" else "tech")
    return user["role"] != "sub_safety" or row["area"] != "progress"


def _main_recipients(conn, row):
    to = loads(row["to_user_ids"], [])
    return [u["id"] for u in _users(conn, row["project_id"]) if u["id"] in to and addressed(row, u)]


def _history(conn, row):
    return all_(conn, """SELECT id, actor_id, action, text, created_at FROM letter_responses
                         WHERE letter_id=? ORDER BY id""", (row["id"],))


def _receipts(conn, row, user, fid=None):
    """综合函仅引用同专业、本单位已有文件。原件的查阅仍按项目文件夹权限。"""
    from ..routers.drive import folders_for
    folder = {"safety": "06", "quality": "05"}.get(row["area"])
    if not company_feedback(row) or not row["company"] or user["role"] == "admin" or folder not in folders_for(user["role"]):
        return []
    if R.is_sub(user["role"]) and not addressed(row, user):
        return []
    sql = """SELECT id,name,created_at FROM drive_files WHERE project_id=? AND folder=?
             AND company=? AND deleted_at IS NULL"""
    args = [row["project_id"], folder, row["company"]]
    if fid is not None:
        sql += " AND id=?"
        args.append(fid)
    return all_(conn, sql + " ORDER BY id DESC", args)


def _with_receipts(conn, row, user, history):
    current = None
    for entry in history:
        if entry["action"] != "reply":
            continue
        entry["receipt"] = current = None
        link = one(conn, "SELECT file_id FROM letter_receipts WHERE response_id=?", (entry["id"],))
        if link:
            files = _receipts(conn, row, user, link["file_id"])
            entry["receipt"] = current = files[0] if files else {"unavailable": True}
    return current


def _record(conn, row, user, action, text, receipt_id=None):
    response_id = insert(conn, "letter_responses", dict(letter_id=row["id"], actor_id=user["id"],
                         action=action, text=text, created_at=now_iso()))
    if receipt_id is not None:
        insert(conn, "letter_receipts", dict(response_id=response_id, file_id=receipt_id))


def _revision(row, history):
    # 秒级时间相同、回复内容相同，仍按提交轮次区分。
    return sha256(dumps([row, history[-1]["id"] if history else 0]).encode()).hexdigest()


def _check_revision(conn, row, expected):
    if (expected is not None or requires_feedback(row)) and expected != _revision(row, _history(conn, row)):
        from .gongbi_docs import DraftChanged
        raise DraftChanged("这份函件已有新回复或已处理，请刷新后核对当前内容")


def _letter(conn, user: dict, lid: int) -> dict:
    if user["role"] == "admin":
        raise PermissionError("当前岗位不能查阅函件回执")
    row = one(conn, """SELECT s.* FROM sub_letters s JOIN gongbi_docs d ON d.id=s.doc_id AND d.project_id=s.project_id
                     WHERE s.id=? AND s.project_id=? AND d.status='confirmed'""", (lid, user["project_id"]))
    if not row:
        raise LookupError("联系单不存在")
    if R.is_sub(user["role"]) and not addressed(row, user):
        raise LookupError("联系单不存在")
    return row


def ack(conn, user: dict, lid: int) -> dict:
    row = _letter(conn, user, lid)
    if not R.is_sub(user["role"]):
        raise PermissionError("只有接收人可以签收")
    if company_feedback(row) and user["id"] not in loads(row["to_user_ids"], []):
        raise PermissionError("抄送人可查阅，签收和回复由主送人办理")
    if user["id"] not in loads(row["to_user_ids"], []) + loads(row["cc_user_ids"], []):
        raise PermissionError("只有接收人可以签收")
    if not row["acked_at"]:
        changed = conn.execute("UPDATE sub_letters SET acked_by=?, acked_at=?, status=CASE WHEN status='issued' THEN 'acked' ELSE status END WHERE id=? AND acked_at IS NULL", (user["id"], now_iso(), lid))
        if changed.rowcount:
            audit(conn, user["id"], "letter.ack", f"letter:{lid}")
    return view(conn, user, lid)


COMPANY_REVIEW = {"safety": "safety_sup", "quality": "eng_sup"}
FOLLOW = {"precontrol_check": "safety_sup", "docdebt_check": "eng_sup",
          **{"company_" + area: role for area, role in COMPANY_REVIEW.items()}}


def company_feedback(row):
    """综合函没有单一原整改单。旧函允许主送人从原件补办，不追派存量签收件。"""
    return row["area"] in COMPANY_REVIEW and row["src_type"] in ("company", "company_" + row["area"])


def requires_feedback(row):
    return row["src_type"] in FOLLOW or company_feedback(row)


def _notify(conn, row, uid, title, body):
    if uid:
        insert(conn, "notifications", dict(project_id=row["project_id"],user_id=uid,title=title,body=body,
                channels_json=dumps({"inapp":"sent"}), created_at=now_iso(),
                link_json=dumps({"route":"letters","params":{"id":row["id"]}})))


def reviewer(row):
    if company_feedback(row):
        return COMPANY_REVIEW[row["area"]]
    return FOLLOW.get(row["src_type"]) or ("eng_sup" if row["area"] == "progress" else None)


def reply(conn, user: dict, lid: int, text: str, finish_date: str, expected_revision=None, receipt_id=None) -> dict:
    with tx(conn):
        return _reply(conn, user, lid, text, finish_date, expected_revision, receipt_id)


def _reply(conn, user: dict, lid: int, text: str, finish_date: str, expected_revision, receipt_id) -> dict:
    row = _letter(conn, user, lid)
    if not R.is_sub(user["role"]) or user["id"] not in loads(row["to_user_ids"], []):
        raise PermissionError("只有接收人可以回复")
    if not reviewer(row):
        raise ValueError("安全、质量类请在整改单上传整改照片并说明，按整改复核闭环")
    if state(conn, row)["status"] == "closed":
        raise ValueError("联系单已销项")
    if requires_feedback(row) and row["status"] not in ("acked", "returned"):
        raise ValueError("请先签收，已回复的请等待主管核对")
    if row["status"] == "replied" and row["reply_by"] and row["reply_by"] != user["id"]:
        raise ValueError("已由其他接收人回复，等待项目部审阅；如需补充请在退回后再回复")
    text = (text or "").strip()
    if len(text) < 4:
        raise ValueError("请写明落实情况或说明依据" if requires_feedback(row) else "请写明赶工措施")
    _check_revision(conn, row, expected_revision)
    if receipt_id is not None and not _receipts(conn, row, user, receipt_id):
        raise ValueError("凭证不属于本单位、本专业或已撤下，请重新选择")
    if requires_feedback(row):
        finish_date = date.today().isoformat()
    else:
        date.fromisoformat(finish_date)
    conn.execute("UPDATE sub_letters SET reply_text=?, reply_date=?, reply_by=?, reply_at=?, acked_by=COALESCE(acked_by, ?), acked_at=COALESCE(acked_at, ?), "
                 "status='replied', return_reason=NULL WHERE id=?", (text[:600], finish_date, user["id"], now_iso(), user["id"], now_iso(), lid))
    if company_feedback(row):
        for u in _users(conn, row["project_id"]):
            if u["role"] == reviewer(row):
                _notify(conn, row, u["id"], "分包函待核对", f"{row['company']}已反馈，请核对整改措施和防止再次发生的安排。")
    elif requires_feedback(row):
        _notify(conn, row, row["issued_by"], "分包已反馈", "请核对原通知、回复内容与办理依据。")
    _record(conn, row, user, "reply", text[:600], receipt_id)
    audit(conn, user["id"], "letter.reply", f"letter:{lid}", text[:120])
    return view(conn, user, lid)


def review(conn, user: dict, lid: int, accept: bool, reason: str = "", expected_revision=None) -> dict:
    with tx(conn):
        return _review(conn, user, lid, accept, reason, expected_revision)


def _review(conn, user: dict, lid: int, accept: bool, reason: str, expected_revision) -> dict:
    """按事项交工程或安全主管核对。接受不改变进度、验收或复试实绩。"""
    row = _letter(conn, user, lid)
    if user["role"] != reviewer(row):
        raise PermissionError("请由该事项的主管岗位核对回复")
    if state(conn, row)["status"] != "replied":
        raise ValueError("当前没有待处理的回复")
    if not accept and not (reason or "").strip():
        raise ValueError("退回须填写原因")
    _check_revision(conn, row, expected_revision)
    if accept:
        if (_with_receipts(conn, row, user, _history(conn, row)) or {}).get("unavailable"):
            raise ValueError("本轮凭证已撤下，请退回并要求补交")
        conn.execute("UPDATE sub_letters SET status='closed', closed_by=?, closed_at=? WHERE id=?", (user["id"], now_iso(), lid))
    else:
        conn.execute("UPDATE sub_letters SET status='returned', return_reason=? WHERE id=?", (reason.strip()[:300], lid))
        for uid in _main_recipients(conn, row):
            insert(conn, "notifications", {"project_id": row["project_id"], "user_id": uid, "alert_id": None, "title": "联系单回复被退回",
                                           "body": f"退回原因：{reason.strip()[:120]}", "channels_json": dumps({"inapp": "sent"}), "created_at": now_iso(),
                                           "link_json": dumps({"route": "letters", "params": {"id": lid}})})
    if accept and company_feedback(row):
        for uid in set(_main_recipients(conn, row) + [row["issued_by"]]):
            _notify(conn, row, uid, "分包函回复已接受", "函件已销项，现场整改单仍须逐项核实和复查。")
    elif accept and requires_feedback(row):
        for uid in _main_recipients(conn, row):
            _notify(conn, row, uid, "主管已接受回复", "本次通知已处理。验收、复试和开工条件以原记录为准。")
    _record(conn, row, user, "accept" if accept else "return", "接受回复" if accept else reason.strip()[:300])
    audit(conn, user["id"], "letter.accept" if accept else "letter.return", f"letter:{lid}", reason[:120])
    return view(conn, user, lid)


def state(conn, row: dict) -> dict:
    """安全、质量类的销项看整改单：整改单闭环即销项（沿用复核闭环）。"""
    st = row["status"]
    fin = None
    if row["src_type"] == "finding" and row["src_id"]:
        fin = one(conn, "SELECT id, status, rectify_media_id, resolved_at FROM findings WHERE id=?", (row["src_id"],))
        if fin and fin["status"] in ("resolved", "dismissed"):
            st = "closed"
        elif fin and fin["status"] == "rectifying" and st in ("issued", "acked"):
            st = "replied"
    if row["src_type"] in ("precontrol", "docdebt") and row["acked_at"] and st != "closed":
        st = "closed"   # 预控提醒、资料补齐通知：签收即销项（落实情况由放行清单、资料欠账清单本身跟进）
    if row["src_type"] == "docdebt_check" and row["acked_at"] and st != "closed":
        from . import doc_debt
        if not doc_debt.outstanding(conn, row):
            st = "closed"
    overdue = bool(row["due_date"] and row["due_date"] < date.today().isoformat() and st in ("issued", "acked", "returned"))
    ack_late = st != "closed" and not row["acked_at"] and row["issued_at"] and datetime.fromisoformat(row["issued_at"][:19]) < datetime.now() - timedelta(hours=ACK_HOURS)
    label = STATUS_NAME[st]
    if requires_feedback(row):
        if st == "acked":
            label = "待书面回复" if company_feedback(row) else ("待补资料" if row["src_type"] == "docdebt_check" else "待反馈落实情况")
        if st == "closed" and row["src_type"] == "docdebt_check":
            label = "说明已接受" if row["closed_at"] else "资料已补齐"
    return {"status": st, "status_name": label, "overdue": overdue, "ack_late": bool(ack_late), "finding": fin}


def view(conn, user: dict, lid: int) -> dict:
    row = _letter(conn, user, lid)
    from . import gongbi_docs
    doc = one(conn, "SELECT * FROM gongbi_docs WHERE project_id=? AND id=?", (row["project_id"], row["doc_id"]))
    if not doc:
        raise LookupError("原函不存在")
    d = gongbi_docs.view(conn, doc, user["role"])
    history = _history(conn, row)
    problems = []
    if company_feedback(row):
        from .findings import STATUS_NAME as finding_names, in_scope
        for item in (loads(doc["facts_json"], {}) or {}).get("problems", []):
            tag = item.get("ref", "")
            if tag[:1] != ("S" if row["area"] == "safety" else "Q") or not tag[1:].isdigit():
                continue
            f = one(conn, "SELECT id,status,assignee_id,assigned_company FROM findings WHERE project_id=? AND agent=? AND id=?",
                    (row["project_id"], row["area"], int(tag[1:])))
            if f and in_scope(conn, user, f):
                problems.append({"id": f["id"], "status": f["status"], "ref": tag,
                                 "title": item["title"], "label": finding_names.get(f["status"], "待核")})
    names = {u["id"]: u for u in all_(conn, "SELECT id, name, role FROM users WHERE project_id=?", (user["project_id"],))}
    st = state(conn, row)
    mine = R.is_sub(user["role"]) and user["id"] in loads(row["to_user_ids"], [])
    outstanding = []
    if row["src_type"] == "docdebt_check" and st["status"] != "closed":
        from . import doc_debt
        outstanding = doc_debt.outstanding(conn, row, user)
    can_open = False
    if row["src_type"] == "finding" and row["src_id"]:
        from .findings import in_scope
        target = one(conn, "SELECT assignee_id,assigned_company FROM findings WHERE id=? AND project_id=?", (row["src_id"],row["project_id"]))
        can_open = bool(target and in_scope(conn, user, target))
    if not can_open and R.is_sub(user["role"]):
        st["finding"] = None
    can_reply = bool(mine and reviewer(row) and (st["status"] in ("acked", "returned") or (row["area"] == "progress" and st["status"] == "issued")))
    return {"revision": _revision(row, history), "history": history, "problems": problems,
            "receipts": _receipts(conn, row, user) if can_reply else [],
            "latest_receipt": _with_receipts(conn, row, user, history),
            "id": row["id"], "doc": d, "can_open_finding": can_open, "kind": row["kind"], "area": row["area"], "area_name": AREA_NAME[row["area"]], "company": row["company"], "due_date": row["due_date"],
            "issued_at": row["issued_at"], "acked_at": row["acked_at"], "reply_text": row["reply_text"], "reply_date": row["reply_date"], "reply_at": row["reply_at"],
            "return_reason": row["return_reason"], "closed_at": row["closed_at"], **st,
            "to": [R.role_name(names[i]["role"]) + " " + names[i]["name"] for i in loads(row["to_user_ids"], []) if i in names],
            "cc": len(loads(row["cc_user_ids"], [])), "src_type": row["src_type"], "src_id": row["src_id"],
            "company_feedback": company_feedback(row), "copy_only": _addressed(row, user["id"]) and not mine,
            "can_ack": R.is_sub(user["role"]) and (mine if company_feedback(row) else _addressed(row, user["id"])) and not row["acked_at"], "outstanding": outstanding,
            "can_reply": can_reply,
            "can_review": user["role"] == reviewer(row) and st["status"] == "replied"}


def listing(conn, user: dict) -> list[dict]:
    # 先按接收人过滤。其他单位的新函件不能把本人未办件挤出可见列表。
    rows = all_(conn, """SELECT s.* FROM sub_letters s JOIN gongbi_docs d ON d.id=s.doc_id AND d.project_id=s.project_id
                        WHERE s.project_id=? AND d.status='confirmed' ORDER BY s.id DESC""", (user["project_id"],))
    if R.is_sub(user["role"]):
        rows = [r for r in rows if addressed(r, user)]
        if user["role"] == "sub_safety":
            rows = [r for r in rows if r["area"] != "progress"]
    elif user["role"] not in ("manager", "eng_sup", "safety_sup", "leader"):
        return []
    docs = {d["id"]: d for d in all_(conn, """SELECT d.id,d.title,d.version FROM gongbi_docs d
                JOIN sub_letters s ON d.id=s.doc_id AND d.project_id=s.project_id WHERE d.project_id=?""", (user["project_id"],))}
    out = []
    for r in rows:
        st = state(conn, r)
        out.append({"id": r["id"], "doc_id": r["doc_id"], "title": (docs.get(r["doc_id"]) or {}).get("title", ""), "kind": r["kind"], "area": r["area"],
                    "area_name": AREA_NAME[r["area"]], "company": r["company"], "issued_at": r["issued_at"], "due_date": r["due_date"], "acked_at": r["acked_at"], **{k: st[k] for k in ("status", "status_name", "overdue", "ack_late")}})
    return out


def pending_for(conn, user: dict) -> list[dict]:
    """待办用：分包看“待签收 / 待回复”；工程主管看“进度类回复待接受”，签发人看“超 24 小时未签收”。"""
    out = []
    for r in all_(conn, "SELECT * FROM sub_letters WHERE project_id=? AND status<>'closed' ORDER BY id", (user["project_id"],)):
        st = state(conn, r)
        if st["status"] == "closed":
            continue
        if R.is_sub(user["role"]) and addressed(r, user) and user["id"] in loads(r["to_user_ids"], []):
            if not r["acked_at"]:
                out.append({**r, **st, "todo": "ack"})
            elif r["src_type"] == "company" and company_feedback(r) and st["status"] == "acked":
                continue  # 旧版签收函允许从原件补办，避免升级即批量新增历史待办。
            elif reviewer(r) and st["status"] in ("acked", "returned"):
                out.append({**r, **st, "todo": "reply"})
        elif user["role"] == reviewer(r) and st["status"] == "replied":
            out.append({**r, **st, "todo": "review"})
        elif r["issued_by"] == user["id"] and st["ack_late"]:
            out.append({**r, **st, "todo": "ack_late"})
    return out


def nudge_targets(conn, pid: int, today: date) -> list[dict]:
    """催办链用：未签收超过 24 小时，或进度类过了回复期限仍未回复的联系单。责任人取第一位接收人。"""
    out = []
    for r in all_(conn, "SELECT * FROM sub_letters WHERE project_id=? AND status IN ('issued','acked','returned')", (pid,)):
        st = state(conn, r)
        to = _main_recipients(conn, r)
        if st["status"] == "closed" or not to:
            continue
        if not r["acked_at"]:
            due = date.fromisoformat(r["issued_at"][:10]) + timedelta(days=1)
            what = "未签收"
        elif (r["area"] == "progress" or r["src_type"] in ("company_safety", "company_quality")) and r["due_date"]:
            due = date.fromisoformat(r["due_date"])
            what = "未回复"
        else:
            continue   # 安全、质量类签收后由整改单本身催办
        if today < due:
            continue
        lvl = (one(conn, "SELECT level FROM findings WHERE id=?", (r["src_id"],)) or {}).get("level") if r["src_type"] == "finding" else None
        subject = "致分包函" if r["kind"] == "letter_to_sub" else "工作联系单"
        out.append({"key": str(r["id"]), "area": "letter_progress" if r["area"] == "progress" else r["area"], "level": lvl, "subject": f"{subject}{what}（{r['company']}）",
                    "due": due, "owner_id": to[0], "link": f"letters?id={r['id']}", "ref_id": r["id"]})
    return out
