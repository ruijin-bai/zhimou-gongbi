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
"""


def record_ask(conn, user: dict, mode: str, question: str, answer: str, agent: str = "", agent_name: str = "") -> int:
    """问答记录（RJ 10-11）：每人只看自己的，用来在智能体页找回问过的问题与回答。"""
    from ..db import insert, now_iso
    return insert(conn, "ask_history", {"project_id": user["project_id"], "user_id": user["id"], "mode": mode, "agent": agent or "",
                                        "agent_name": agent_name or "", "question": question[:1500], "answer": (answer or "")[:8000], "created_at": now_iso()})
MAX_PER_USER = 12
ICONS = ("sparkles", "bot", "chart", "shield", "helmet", "calendar", "file", "search", "trend", "book")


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
    if base not in qa.SCOPES or not qa.can_ask(user, base) or (user["role"] in R.PM_SCOPE and base not in R.PM_ASK_AGENTS):
        raise ValueError("这个专业智能体不在你的岗位可提问范围内")
    return base


def register(app) -> None:
    from fastapi import Depends, HTTPException
    from pydantic import BaseModel, Field

    from .. import main as M
    from ..db import all_, insert, now_iso

    class AgentIn(BaseModel):
        name: str = Field(min_length=1, max_length=20)
        descr: str = Field("", max_length=60)
        base: str = Field("", max_length=40)
        instructions: str = Field("", max_length=500)
        icon: str = Field("sparkles", max_length=20)

    def out(r: dict) -> dict:
        return {k: r[k] for k in ("id", "name", "descr", "base", "instructions", "icon")}

    @app.get("/api/my-agents")
    def my_agents(user=Depends(M.viewer), conn=Depends(M.db)):
        rows = all_(conn, "SELECT * FROM custom_agents WHERE user_id=? AND project_id=? AND deleted_at IS NULL ORDER BY id",
                    (user["id"], user["project_id"]))
        return {"items": [out(r) for r in rows], "max": MAX_PER_USER, "icons": list(ICONS)}

    def clean(user, body: AgentIn) -> dict:
        try:
            base = _check_base(user, body.base)
        except ValueError as e:
            raise HTTPException(400, str(e)) from None
        return {"name": body.name.strip(), "descr": body.descr.strip(), "base": base, "instructions": body.instructions.strip(),
                "icon": body.icon if body.icon in ICONS else "sparkles"}

    @app.post("/api/my-agents")
    def my_agent_add(body: AgentIn, user=Depends(M.viewer), conn=Depends(M.db)):
        n = conn.execute("SELECT COUNT(*) FROM custom_agents WHERE user_id=? AND project_id=? AND deleted_at IS NULL",
                         (user["id"], user["project_id"])).fetchone()
        if list(n.values())[0] >= MAX_PER_USER:
            raise HTTPException(400, f"最多添加 {MAX_PER_USER} 个自定义智能体")
        cid = insert(conn, "custom_agents", {"project_id": user["project_id"], "user_id": user["id"], **clean(user, body), "created_at": now_iso()})
        return out(get_mine(conn, user, cid))

    @app.put("/api/my-agents/{cid}")
    def my_agent_put(cid: int, body: AgentIn, user=Depends(M.viewer), conn=Depends(M.db)):
        if not get_mine(conn, user, cid):
            raise HTTPException(404, "自定义智能体不存在")
        v = clean(user, body)
        conn.execute("UPDATE custom_agents SET name=?, descr=?, base=?, instructions=?, icon=? WHERE id=?",
                     (v["name"], v["descr"], v["base"], v["instructions"], v["icon"], cid))
        return out(get_mine(conn, user, cid))

    @app.get("/api/my-asks")
    def my_asks(limit: int = 50, user=Depends(M.current_user), conn=Depends(M.db)):
        rows = all_(conn, "SELECT id, mode, agent, agent_name, question, answer, created_at FROM ask_history WHERE user_id=? AND project_id=? AND deleted_at IS NULL ORDER BY id DESC LIMIT ?",
                    (user["id"], user["project_id"], max(1, min(200, limit))))
        return {"items": rows}

    @app.delete("/api/my-asks/{hid}")
    def my_ask_del(hid: int, user=Depends(M.current_user), conn=Depends(M.db)):
        conn.execute("UPDATE ask_history SET deleted_at=? WHERE id=? AND user_id=? AND project_id=?", (now_iso(), hid, user["id"], user["project_id"]))
        return {"ok": True}

    @app.delete("/api/my-agents/{cid}")
    def my_agent_del(cid: int, user=Depends(M.viewer), conn=Depends(M.db)):
        if not get_mine(conn, user, cid):
            raise HTTPException(404, "自定义智能体不存在")
        conn.execute("UPDATE custom_agents SET deleted_at=? WHERE id=?", (now_iso(), cid))
        return {"ok": True}
