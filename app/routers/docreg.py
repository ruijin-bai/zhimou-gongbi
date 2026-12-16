"""收发文登记（RJ 10-11）：项目总经理部收发文清单（OA 导出的 CSV / xls）导入后在“函件”分区展示。

- 只登记文件元数据（标题、编号、收发单位、日期、方式），不存正文、不对外发送；
- 导入时按规则甄别：与本项目无关的公司行政类通知（人事任免、考勤、放假、投标合规、论文征集等）不录入，同一文件重发的只留一条；
- 按标题关键词归类（进度设备、设计图纸、质量试验、安全、合同商务、技术管理、综合），并标“需办理 / 需审核 / 需配合 / 阅知 / 已发出”，
  这只是登记提示，办理结论仍由人确认；
- 分包岗位（技术员、分包安全员）只看与本单位有关的：本单位发来或发给本单位的，以及发给全部分包（SC）的。
"""

import csv
import io
import re

SCHEMA = """
CREATE TABLE IF NOT EXISTS doc_register (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  project_id INTEGER NOT NULL,
  direction TEXT NOT NULL,          -- in 收文 / out 发文
  doc_type TEXT NOT NULL DEFAULT '',
  title TEXT NOT NULL,
  code TEXT NOT NULL,
  sender_ref TEXT NOT NULL DEFAULT '',
  from_unit TEXT NOT NULL DEFAULT '',
  to_unit TEXT NOT NULL DEFAULT '',
  dept TEXT NOT NULL DEFAULT '',
  author TEXT NOT NULL DEFAULT '',
  doc_date TEXT,
  channel TEXT NOT NULL DEFAULT '',
  registrar TEXT NOT NULL DEFAULT '',
  category TEXT NOT NULL DEFAULT '综合',
  action TEXT NOT NULL DEFAULT '阅知',
  created_at TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_doc_register ON doc_register(project_id, code);
CREATE TABLE IF NOT EXISTS doc_followups (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  project_id INTEGER NOT NULL,
  doc_id INTEGER NOT NULL REFERENCES doc_register(id),
  version INTEGER NOT NULL,
  state TEXT NOT NULL CHECK(state IN ('assigned','reported','filed')),
  actor_id INTEGER NOT NULL,
  issuer_id INTEGER NOT NULL,
  owner_id INTEGER,
  task TEXT NOT NULL,
  due_date TEXT,
  result TEXT NOT NULL,
  created_at TEXT NOT NULL,
  UNIQUE(project_id,doc_id,version)
);
"""

UNITS = {
    "CHEC": "中国港湾（项目总经理部）", "CA": "中国港湾中部非洲区域公司", "FHEC": "中交四航局三公司（道路标）",
    "FHB": "中交一航局五公司（桥梁标）", "FHCC": "设计单位（FHCC）", "SC": "各分包单位", "TDC": "TDC（外部单位）", "OTH": "其他单位",
}
# 分包账号所属单位 → 登记里的单位代码
COMPANY_UNIT = (("四航", "FHEC"), ("一航局五", "FHB"))

SKIP = re.compile(r"人任发|职务职级|考勤|自聘|入职培训|放假|专利奖|科技交流论文|模块化业务|新签合同|不考核费用|投标合规|合规披露|合规管理指引|合规审查清单|联营项目管理|污染土壤")
CATS = (("安全", r"安全|高风险国别"), ("设计图纸", r"图纸|施工图|设计图"), ("合同商务", r"预付款|币种|补款|承诺函|合同|工资|清欠|甲供|供应不足"),
        ("质量试验", r"试验|检测|试拌|质量月|用砂|砂场"), ("进度设备", r"设备|进场|倒排|施工计划|进度"),
        ("技术管理", r"巡查|审计|技术方案|勘察设计|合作方|项目管理|涵洞施工现场检查"), ("综合", r"."))


def _cat(title: str) -> str:
    return next(c for c, p in CATS if re.search(p, title))


def _action(direction: str, title: str, from_unit: str) -> str:
    if direction == "out":
        return "已发出"
    if re.search(r"恳请|申请|承诺函|补款|供应不足|审批", title):
        return "需办理"
    if from_unit in ("FHEC", "FHB", "FHCC") and re.search(r"上报|报送|提交|回复", title):
        return "需审核"
    if re.search(r"巡查|审计|检查|排查|质量月", title):
        return "需配合"
    return "阅知"


def _na(v: str) -> str:
    v = (v or "").strip()
    return "" if v.upper() == "N/A" else v


def parse(text: str) -> tuple[list[dict], list[dict]]:
    """CSV 文本 → (要录入的行, 跳过的行及原因)。表头按 OA 导出：收发文, 类型, 标题, 文档编码, 发信方编码, 收文单位, 发文单位, 发文部门, 发文人, 发文日期, 发送时间, 发送方式, 登记人, 收文日期。"""
    rows = list(csv.DictReader(io.StringIO(text.lstrip("﻿"))))
    keep, skip, seen = [], [], set()
    for r in rows:
        title, code = _na(r.get("标题")), _na(r.get("文档编码")).replace(" ", "")
        if not title or not code:
            continue
        label = (r.get("收发文") or "").strip()
        if label not in ("收文", "发文"):
            raise ValueError(f"文档编码 {code} 未标明收文或发文，请更正清单后重新导入。")
        direction = "out" if label == "发文" else "in"
        from_u, to_u = _na(r.get("发文单位")), _na(r.get("收文单位"))
        if direction == "in" and from_u in ("CA", "CHEC") and SKIP.search(title):
            skip.append({"title": title, "code": code, "why": "公司行政类通知，与项目执行无关"})
            continue
        # 分发给不同单位的同名文件须分别保留。没有发信方编号时按文档编码区分。
        ref = re.sub(r"[-－]\d{4}$", "", _na(r.get("发信方编码")))
        key = (direction, from_u, to_u, ref or code, title)
        if key in seen:
            skip.append({"title": title, "code": code, "why": "同一文件重发"})
            continue
        seen.add(key)
        date = _na(r.get("发文日期")) if direction == "out" else _na(r.get("收文日期"))
        keep.append({"direction": direction, "doc_type": _na(r.get("类型")), "title": title, "code": code, "sender_ref": _na(r.get("发信方编码")),
                     "from_unit": from_u, "to_unit": to_u, "dept": _na(r.get("发文部门")), "author": _na(r.get("发文人")), "doc_date": date or None,
                     "channel": _na(r.get("发送方式")), "registrar": _na(r.get("登记人")), "category": _cat(title), "action": _action(direction, title, from_u)})
    return keep, skip


def import_rows(conn, project_id: int, rows: list[dict]) -> int:
    from ..db import tx
    with tx(conn):
        return _upsert_rows(conn, project_id, rows)


def _upsert_rows(conn, project_id: int, rows: list[dict]) -> int:
    from ..db import now_iso
    n = 0
    for x in rows:
        # 未交办时也可能已有窗口打开原件。相同编码不得覆盖另一文件。
        bound = conn.execute("SELECT * FROM doc_register WHERE project_id=? AND code=?",
                            (project_id, x["code"])).fetchone()
        # 已发文在后续批次可以更正接收方，重新按当前收件单位过滤。
        # 收文的办理链绑定双方，不能沿用旧交办替换收件单位。
        identity = ("direction", "title", "from_unit", "sender_ref", "doc_date")
        if x["direction"] == "in":
            identity += ("to_unit",)
        if bound and any(bound[k] != x[k] for k in identity):
            raise ValueError(f"文档编码 {x['code']} 已登记，本次文件信息不一致。请先核对编码，本批未导入。")
        cur = conn.execute("""INSERT INTO doc_register (project_id, direction, doc_type, title, code, sender_ref, from_unit, to_unit, dept, author, doc_date, channel,
                              registrar, category, action, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                              ON CONFLICT(project_id, code) DO UPDATE SET direction=excluded.direction, doc_type=excluded.doc_type,
                              title=excluded.title, sender_ref=excluded.sender_ref, from_unit=excluded.from_unit, to_unit=excluded.to_unit,
                              dept=excluded.dept, author=excluded.author, doc_date=excluded.doc_date, channel=excluded.channel,
                              registrar=excluded.registrar, category=excluded.category, action=excluded.action""",
                           (project_id, x["direction"], x["doc_type"], x["title"], x["code"], x["sender_ref"], x["from_unit"], x["to_unit"], x["dept"], x["author"],
                            x["doc_date"], x["channel"], x["registrar"], x["category"], x["action"], now_iso()))
        n += cur.rowcount or 0
    return n


def unit_of(user: dict):
    co = (user.get("company") or "").strip()
    if co in ("FHB", "FHEC"):
        return co
    if not co or co.upper() in UNITS:
        return None
    matches = {u for k, u in COMPANY_UNIT if k in co}
    return next(iter(matches)) if len(matches) == 1 else None


VIEW_ROLES = {"manager", "eng_sup", "safety_sup", "leader", "tech", "sub_safety"}
IMPORT_ROLES = {"manager", "eng_sup"}


def register(app) -> None:
    from fastapi import Depends, File, HTTPException, UploadFile

    from .. import main as M
    from ..db import all_, tx
    from ..services import correspondence as flow

    @app.post("/api/doc-register/{doc_id}/followup")
    def handle(doc_id: int, body: dict, user=Depends(M.current_user), conn=Depends(M.db)):
        try:
            with tx(conn):
                return flow.record(conn, user, doc_id, body)
        except PermissionError as e:
            raise HTTPException(403, str(e)) from None
        except LookupError as e:
            raise HTTPException(409, str(e)) from None
        except ValueError as e:
            raise HTTPException(400, str(e)) from None

    @app.get("/api/doc-register")
    def doc_register(user=Depends(M.current_user), conn=Depends(M.db)):
        if user["role"] not in VIEW_ROLES:
            raise HTTPException(403, "当前岗位不看收发文登记")
        rows = all_(conn, "SELECT * FROM doc_register WHERE project_id=? ORDER BY doc_date DESC, id DESC", (user["project_id"],))
        if user["role"] in ("tech", "sub_safety"):
            u = unit_of(user)
            # 对缺少 OA 代码的本单位全称只允许精确匹配，保留各分包公共件。禁止把港湾等保留代码当作分包名称。
            company = (user.get("company") or "").strip()
            allowed = {u} if u else set()
            if company and company.upper() not in UNITS and company not in UNITS.values():
                allowed.add(company)
            rows = [r for r in rows if r["to_unit"] == "SC" or r["from_unit"] in allowed or r["to_unit"] in allowed]
        internal = user["role"] in flow.INTERNAL
        history = flow.history(conn, user["project_id"]) if internal else {}
        for r in rows:
            if internal and r["direction"] == "in":
                r["history"] = history.get(r["id"], [])
                r["follow"] = r["history"][0] if r["history"] else None
                r["can_report"] = bool(r["follow"] and r["follow"]["state"] == "assigned" and r["follow"]["owner_id"] == user["id"])
            r["from_name"], r["to_name"] = UNITS.get(r["from_unit"], r["from_unit"]), UNITS.get(r["to_unit"], r["to_unit"])
        return {"items": rows, "units": UNITS, "internal": internal,
                "handlers": flow.handlers(conn, user["project_id"]) if user["role"] in IMPORT_ROLES else [], "can_import": user["role"] in IMPORT_ROLES,
                "note": "登记信息取自项目收发文清单（OA 导出），只记文件元数据，不含正文；“需办理 / 需审核 / 需配合”是按标题给出的登记提示，以实际办理为准。"}

    @app.post("/api/doc-register/import")
    async def doc_register_import(file: UploadFile = File(...), user=Depends(M.current_user), conn=Depends(M.db)):
        if user["role"] not in IMPORT_ROLES:
            raise HTTPException(403, "只有项目经理、工程主管可以导入收发文清单")
        raw = await file.read()
        if len(raw) > 5 * 1048576:
            raise HTTPException(400, "文件超过 5 MB")
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = raw.decode("gb18030", errors="replace")
        try:
            keep, skip = parse(text)
        except ValueError as e:
            raise HTTPException(400, str(e)) from None
        if not keep and not skip:
            raise HTTPException(400, "没有读到收发文记录：请用 OA 导出的收发文清单（CSV 格式）")
        try:
            n = import_rows(conn, user["project_id"], keep)
        except ValueError as e:
            raise HTTPException(409, str(e)) from None
        return {"imported": n, "kept": len(keep), "skipped": skip}
