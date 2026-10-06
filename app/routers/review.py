"""“AI建议｜依据｜人工决定”核对记录接口（表 review_fields 在 app/db.py，逻辑在 app/services/review.py）。

- GET /api/review/fields?ref_type=log|ticket&ref_id=…   某份周确认/日志预审/小票的逐字段 AI 原值、人工最终值、决定与原因；
- GET /api/review/stats[?kind=week_progress|dq_check|ticket]   字段级采纳率/修改率（日志预审为属实率/误报率）；样本不足只给数量、不给比例。
权限：fields 沿用对应对象的可见范围（日志：本人、工程主管/项目经理按既有口径；日志预审字段仅工程主管；小票沿用小票范围）；
stats 与“应用成效”同口径（项目经理、系统管理员）。项目经理看不到日志预审（数据审核）类字段记录。
"""
from __future__ import annotations

from fastapi import HTTPException

SCHEMA = ""  # 表在 app/db.py（核心表），这里不建表


def register(app) -> None:
    from fastapi import Depends

    from .. import main as M
    from ..services import review as svc
    from ..services import tickets as tk

    @app.get("/api/review/fields")
    def review_fields(ref_type: str, ref_id: int, user=Depends(M.current_user), conn=Depends(M.db)):
        if ref_type == "log":
            row = M._log_or_404(conn, ref_id, user)
            rows = svc.fields_of(conn, "log", row["id"])
            if user["role"] != "eng_sup":  # 数据审核类字段只给工程主管；其余只给日志作者本人
                rows = [r for r in rows if r["kind"] != "dq_check"]
                if row["author_id"] != user["id"]:
                    raise HTTPException(403, "无权查看")
            return {"ref_type": "log", "ref_id": row["id"], "fields": rows}
        if ref_type == "ticket":
            if user["role"] not in tk.READ_ROLES:
                raise HTTPException(403, "无权查看")
            try:
                t = tk._row(conn, ref_id, user)
            except tk.TicketError as exc:
                raise HTTPException(exc.status, exc.msg) from None
            return {"ref_type": "ticket", "ref_id": t["id"], "fields": svc.fields_of(conn, "ticket", t["id"])}
        raise HTTPException(400, "ref_type 只能是 log 或 ticket")

    @app.get("/api/review/stats")
    def review_stats(kind: str = "", user=Depends(M.need("metrics_ops")), conn=Depends(M.db)):
        if kind and kind not in svc.KINDS:
            raise HTTPException(400, "kind 不正确")
        out = svc.stats(conn, user["project_id"], kind or None)
        if user["role"] == "manager":  # 项目经理口径：不出现日志预审（数据审核）
            out["kinds"].pop("dq_check", None)
        return out
