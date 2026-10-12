"""直接对话（RJ 10-11）：智能体页大提问栏默认和交融大模型直接对话，不先检索项目记录。

- 只带本次对话最近几轮（前端传 history，最多 8 轮、每条 ≤ 1500 字），不取库里的业务数据；
- 模型只发往交融（ai/client 的主机白名单不变），调用照常记入 ai_runs 与额度；
- 回答里不得编造本项目的数据：问到具体进度、产值、隐患等，提示用户点下面的专业智能体（会检索系统记录并标出处）。
"""

SYSTEM = (
    "你是“智眸工笔”里的通用助手，由交融大模型驱动，服务中国港湾海外公路项目的管理人员。"
    "直接、简洁地回答用户问题，可以写方案、解释规范、起草文字、做计算。"
    "你看不到本项目的系统记录：涉及本项目具体的进度、产值、隐患、日志等数据时，不要编造，"
    "提醒用户改问页面上对应的专业智能体（它们会检索系统记录并标出处）。"
    '只输出 JSON：{"answer": "回答正文"}，回答正文可用换行分段。'
)
MAX_TURNS = 8


def register(app) -> None:
    from fastapi import Depends, HTTPException
    from pydantic import BaseModel, Field

    from .. import main as M
    from ..ai.client import call_json

    class Turn(BaseModel):
        q: str = Field(max_length=1500)
        a: str = Field("", max_length=1500)

    class ChatIn(BaseModel):
        message: str = Field(min_length=1, max_length=1500)
        history: list[Turn] = Field(default_factory=list)

    def _answer(d):
        a = str((d or {}).get("answer") or "").strip()
        if not a:
            raise ValueError("缺少 answer")
        return {"answer": a[:6000]}

    @app.post("/api/chat")
    def chat(body: ChatIn, user=Depends(M.current_user), conn=Depends(M.db)):
        if user["role"] == "admin":
            raise HTTPException(403, "系统管理员不使用对话")
        hist = body.history[-MAX_TURNS:]
        convo = "\n\n".join(f"用户：{t.q}\n助手：{t.a}" for t in hist if t.q)
        prompt = (f"【此前对话】\n{convo}\n\n" if convo else "") + f"【本次问题】\n{body.message.strip()}"
        res = call_json("chat.direct", system=SYSTEM, user=prompt, prompt_version="chat-v1-20261011",
                        mock=lambda: {"answer": "（离线模拟模型）已收到：" + body.message.strip()[:200]},
                        validate=_answer, fallback=lambda t: _answer({"answer": t}),
                        project_id=user["project_id"], user_id=user["id"], max_tokens=1500, temperature=0.4)
        from . import myagents
        myagents.record_ask(conn, user, "chat", body.message.strip(), res.data["answer"], "chat", "交融大模型")
        return {"answer": res.data["answer"], "degraded": bool(res.degraded)}
