"""自定义智能体（RJ 10-11）：每个人在“智能体”页的提问栏下面加自己的快捷智能体，像浏览器首页的快捷方式。

一个自定义智能体 = 名称 + 一句话说明 + 基于哪个专业智能体（决定检索哪些记录；不选则为全部记录）+ 回答要求（只影响表达方式与侧重点）。
只存在本人名下，别人看不到；基于的专业智能体必须是本岗位能提问的（qa.can_ask，项目经理另受 PM_ASK_AGENTS 限制），
提问时 /api/ask 带 custom=ID，后端按它的设置检索并把回答要求拼进提示词，出处与数字核对照旧。每人最多 12 个。
"""

SCHEMA = """
CREATE TABLE IF NOT EXISTS custom_agents (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  project_id INTEGER NOT NULL,
  user_id INTEGER NOT NULL,
  name TEXT NOT NULL,
  descr TEXT NOT NULL DEFAULT '',
  base TEXT NOT NULL DEFAULT '',
  instructions TEXT NOT NULL DEFAULT '',
  icon TEXT NOT NULL DEFAULT 'sparkles',
  created_at TEXT NOT NULL,
  deleted_at TEXT
);
CREATE INDEX IF NOT EXISTS ix_custom_agents_user ON custom_agents(user_id, project_id, deleted_at);
CREATE TABLE IF NOT EXISTS ask_history (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  project_id INTEGER NOT NULL,
  user_id INTEGER NOT NULL,
  mode TEXT NOT NULL,            -- chat 直接对话 / ask 专业智能体 / custom 自定义智能体
  agent TEXT NOT NULL DEFAULT '',
  agent_name TEXT NOT NULL DEFAULT '',
  question TEXT NOT NULL,
  answer TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL,
  deleted_at TEXT
);
CREATE INDEX IF NOT EXISTS ix_ask_history_user ON ask_history(user_id, project_id, deleted_at, id);
CREATE TABLE IF NOT EXISTS ask_context (
  history_id INTEGER PRIMARY KEY REFERENCES ask_history(id) ON DELETE CASCADE,
  query TEXT NOT NULL,
  base TEXT NOT NULL DEFAULT '',
  action_target TEXT
);
CREATE TABLE IF NOT EXISTS ask_answer_basis (
  history_id INTEGER PRIMARY KEY REFERENCES ask_history(id) ON DELETE CASCADE,
  role TEXT NOT NULL,
  basis_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS ask_node_context (
  history_id INTEGER PRIMARY KEY REFERENCES ask_context(history_id) ON DELETE CASCADE,
  import_id INTEGER NOT NULL,
  milestone_code TEXT NOT NULL,
  focus_code TEXT NOT NULL,
  slip_days INTEGER NOT NULL,
  params_json TEXT NOT NULL
);
"""


def record_ask(conn, user: dict, mode: str, question: str, answer: str, agent: str = "", agent_name: str = "") -> int:
    """问答记录（RJ 10-11）：每人只看自己的，用来在智能体页找回问过的问题与回答。"""
    from ..db import insert, now_iso
    return insert(conn, "ask_history", {"project_id": user["project_id"], "user_id": user["id"], "mode": mode, "agent": agent or "",
                                        "agent_name": agent_name or "", "question": question[:1500], "answer": (answer or "")[:8000], "created_at": now_iso()})
MAX_PER_USER = 12
ICONS = ("sparkles", "bot", "chart", "shield", "helmet", "calendar", "file", "search", "trend", "book")


def reference_basis(conn, user, refs):
    """历史与固定问答共用。只留版本指纹，原表变化后不把旧答案当成当前单据。"""
    import re
    from hashlib import sha256
    from ..db import all_, dumps
    from ..services import p6

    pid = user["project_id"]
    selected = sorted({r for r in refs if isinstance(r, str) and re.fullmatch(r"[A-Za-z]+\d{1,16}", r)})
    queries = {
        "F": "SELECT id,confirmed_at,updated_at,status,due_date,assignee_id,title FROM findings",
        "L": "SELECT id,version,status,submitted_at FROM logs",
        "W": "SELECT id,import_id,as_of,status,detail_json FROM alerts",
        "R": "SELECT id,status,created_at,facts_json,narrative_json FROM reports",
    }
    records = {}
    for prefix, sql in queries.items():
        ids = [int(r[1:]) for r in selected if r[0] == prefix and r[1:].isdigit()]
        if not ids:
            continue
        marks = ",".join("?" for _ in ids)
        records[prefix] = all_(conn, sql + f" WHERE project_id=? AND id IN ({marks}) ORDER BY id", (pid, *ids))
        if prefix == "L":
            records["qty"] = all_(conn, f"""SELECT id,qty,unit,pct,voided_at FROM log_progress
                                        WHERE project_id=? AND log_id IN ({marks}) ORDER BY id""", (pid, *ids))
    if any(not re.fullmatch(r"[FRC]\d+", r) for r in selected):
        records["batch"] = (p6.current_import(conn, pid) or {}).get("id")
    return {"refs": selected, "signature": sha256(dumps(records).encode()).hexdigest()}


def check_references(conn, user, answer, basis):
    """只处理展示副本。原问、原答及历史决定仍留存。"""
    if basis and basis != reference_basis(conn, user, basis["refs"]):
        answer["answer"] = "引用原单或计划已变化，请按当前资料重新提问。"
        if "action_target" in answer:
            answer["action_target"] = None
        if "refs" in answer:
            answer.update(refs=[], facts_count=0)


def get_mine(conn, user: dict, cid: int) -> dict | None:
    from ..db import one
    return one(conn, "SELECT * FROM custom_agents WHERE id=? AND user_id=? AND project_id=? AND deleted_at IS NULL",
               (cid, user["id"], user["project_id"]))


def _check_base(user: dict, base: str) -> str:
    from .. import roles as R
    from ..services import qa
    base = (base or "").strip()
    if not base:
        return ""
    if not qa.can_ask(user, base) or (user["role"] in R.PM_SCOPE and base not in R.PM_ASK_AGENTS):
        raise ValueError("这个专业智能体不在你的岗位可提问范围内")
    return base


def register(app) -> None:
    from fastapi import Depends, HTTPException
    from pydantic import BaseModel, Field

    from .. import main as M
    from ..db import all_, insert, now_iso, tx
    from hashlib import sha256
    import json

    class AgentIn(BaseModel):
        name: str = Field(min_length=1, max_length=20)
        descr: str = Field("", max_length=60)
        base: str = Field("", max_length=40)
        instructions: str = Field("", max_length=500)
        icon: str = Field("sparkles", max_length=20)
        revision: str | None = None

    def out(r: dict) -> dict:
        data = {k: r[k] for k in ("id", "name", "descr", "base", "instructions", "icon")}
        data["revision"] = sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()[:20]
        return data

    @app.get("/api/my-agents")
    def my_agents(user=Depends(M.viewer), conn=Depends(M.db)):
        from ..services.qa import can_ask
        rows = all_(conn, "SELECT * FROM custom_agents WHERE user_id=? AND project_id=? AND deleted_at IS NULL ORDER BY id",
                    (user["id"], user["project_id"]))
        return {"items": [out(r) for r in rows if can_ask(user, r["base"])], "max": MAX_PER_USER, "icons": list(ICONS)}

    def clean(user, body: AgentIn) -> dict:
        if not body.name.strip():
            raise HTTPException(400, "请填写智能体名称")
        try:
            base = _check_base(user, body.base)
        except ValueError as e:
            raise HTTPException(400, str(e)) from None
        return {"name": body.name.strip(), "descr": body.descr.strip(), "base": base, "instructions": body.instructions.strip(),
                "icon": body.icon if body.icon in ICONS else "sparkles"}

    @app.post("/api/my-agents")
    def my_agent_add(body: AgentIn, user=Depends(M.viewer), conn=Depends(M.db)):
        with tx(conn):
            n = conn.execute("SELECT COUNT(*) n FROM custom_agents WHERE user_id=? AND project_id=? AND deleted_at IS NULL",
                             (user["id"], user["project_id"])).fetchone()["n"]
            if n >= MAX_PER_USER:
                raise HTTPException(400, f"最多添加 {MAX_PER_USER} 个自定义智能体")
            cid = insert(conn, "custom_agents", {"project_id": user["project_id"], "user_id": user["id"], **clean(user, body), "created_at": now_iso()})
            return out(get_mine(conn, user, cid))

    @app.put("/api/my-agents/{cid}")
    def my_agent_put(cid: int, body: AgentIn, user=Depends(M.viewer), conn=Depends(M.db)):
        with tx(conn):
            current = get_mine(conn, user, cid)
            if not current:
                raise HTTPException(404, "自定义智能体不存在")
            if body.revision is not None and body.revision != out(current)["revision"]:
                raise HTTPException(409, "另一页面已修改该智能体，请刷新后重新核对")
            v = clean(user, body)
            conn.execute("UPDATE custom_agents SET name=?, descr=?, base=?, instructions=?, icon=? WHERE id=?",
                         (v["name"], v["descr"], v["base"], v["instructions"], v["icon"], cid))
            return out(get_mine(conn, user, cid))

    @app.get("/api/my-asks")
    def my_asks(limit: int = 50, history_id: int | None = None, user=Depends(M.current_user), conn=Depends(M.db)):
        from .. import roles
        from ..services.qa import can_ask
        from ..services.contract_kb import check_saved_answers
        rows = all_(conn, """SELECT h.id, h.mode, h.agent, h.agent_name, h.question, h.answer, h.created_at, c.action_target,
                    c.base,b.basis_json,
                    EXISTS(SELECT 1 FROM joint_reviews j WHERE j.history_id=h.id) AS joint
                    FROM ask_history h LEFT JOIN ask_context c ON c.history_id=h.id LEFT JOIN ask_answer_basis b ON b.history_id=h.id
                    WHERE h.user_id=? AND h.project_id=? AND (b.role IS NULL OR b.role=?)
                    AND h.deleted_at IS NULL AND (? IS NULL OR h.id=?) ORDER BY h.id DESC LIMIT ?""",
                    (user["id"], user["project_id"], user["role"], history_id, history_id, max(1, min(200, limit))))
        rows = [r for r in rows if r["mode"] == "chat" or (user["role"] in roles.VIEW_ROLES and
                can_ask(user, r["base"] if r["mode"] == "custom" else r["agent"]))]
        for row in rows:
            row.pop("base")
            basis = row.pop("basis_json")
            if basis:
                check_references(conn, user, row, json.loads(basis))
        check_saved_answers(conn, user, rows)
        return {"items": rows}

    @app.delete("/api/my-asks/{hid}")
    def my_ask_del(hid: int, user=Depends(M.current_user), conn=Depends(M.db)):
        with tx(conn):
            if conn.execute("UPDATE ask_history SET deleted_at=? WHERE id=? AND user_id=? AND project_id=?",
                            (now_iso(), hid, user["id"], user["project_id"])).rowcount:
                conn.execute("DELETE FROM ask_context WHERE history_id=?", (hid,))
                conn.execute("DELETE FROM joint_followups WHERE history_id=? OR review_id=?", (hid, hid))
                conn.execute("DELETE FROM joint_reviews WHERE history_id=?", (hid,))
        return {"ok": True}

    @app.delete("/api/my-agents/{cid}")
    def my_agent_del(cid: int, revision: str | None = None, user=Depends(M.viewer), conn=Depends(M.db)):
        with tx(conn):
            current = get_mine(conn, user, cid)
            if not current:
                raise HTTPException(404, "自定义智能体不存在")
            if revision is not None and revision != out(current)["revision"]:
                raise HTTPException(409, "另一页面已修改该智能体，请刷新后重新核对")
            conn.execute("UPDATE custom_agents SET deleted_at=? WHERE id=?", (now_iso(), cid))
        return {"ok": True}
