"""整改复核（T-13）：AI 复核只给建议，闭环 / 退回由人确认。

- `POST /api/findings/{id}/reverify`：重新让 AI 复核。只限安全主管、项目经理；只在 AI 复核失败，或进行中超过 10 分钟时可用，
  其余情况返回 409；写审计。这是除首次复核外唯一允许再次调用 AI 的途径。
- 整改照片拍摄时间早于派单超过 24 小时（`site_agents.RectifyPhotoError`）：凡是提交整改的接口统一返回
  422 `{"detail", "code": "photo_before_dispatch", "media_id"}`，照片仍保存在服务器上，只是不挂到这条整改。
"""
from __future__ import annotations

from fastapi import BackgroundTasks, Depends, HTTPException
from fastapi.responses import JSONResponse


def migrate(conn) -> None:
    # 同秒内可能多次退回。AI 参考意见不改变人工提交的依据和轮次。
    if "handling_version" not in {r["name"] for r in conn.execute("PRAGMA table_info(findings)")}:
        conn.execute("ALTER TABLE findings ADD COLUMN handling_version INTEGER NOT NULL DEFAULT 0")
    if "assigned_company" not in {r["name"] for r in conn.execute("PRAGMA table_info(findings)")}:
        # 不反推历史单位。旧扫码候选可按码上的原始归属核对。
        conn.execute("ALTER TABLE findings ADD COLUMN assigned_company TEXT")
        conn.execute("""UPDATE findings SET assigned_company=(
            SELECT t.company FROM quick_submissions s JOIN quick_tokens t ON t.id=s.token_id
            JOIN json_each(s.media_json) j ON j.value=findings.ref_id
            WHERE t.org='sub' AND s.project_id=findings.project_id LIMIT 1)
            WHERE ref_type='media' AND agent='safety' AND confirmed_at IS NULL""")
    for name, event in (("created", "INSERT"), ("assigned", "UPDATE OF assignee_id")):
        conn.execute(f"""CREATE TRIGGER IF NOT EXISTS finding_company_{name} AFTER {event} ON findings
            BEGIN UPDATE findings SET assigned_company=(SELECT company FROM users
                WHERE id=NEW.assignee_id AND role IN ('tech','sub_safety')) WHERE id=NEW.id; END""")
    conn.execute("""CREATE TRIGGER IF NOT EXISTS finding_handling_version
        AFTER UPDATE OF status,rectify_media_id,assignee_id,confirmed_at,due_date,level,body_json,title ON findings
        BEGIN UPDATE findings SET handling_version=OLD.handling_version+1 WHERE id=NEW.id; END""")


def register(app) -> None:
    from .. import main as M
    from ..services import site_agents as svc

    async def _photo_error(_, exc: svc.RectifyPhotoError):
        return JSONResponse({"detail": str(exc), "code": exc.code, "media_id": exc.media_id}, status_code=422)

    app.add_exception_handler(svc.RectifyPhotoError, _photo_error)

    @app.post("/api/findings/{fid}/reverify")
    def finding_reverify(fid: int, bg: BackgroundTasks, user=Depends(M.current_user), conn=Depends(M.db)):
        """重新让 AI 复核：重新入队，复核在响应发出之后执行。"""
        try:
            return svc.rectify_reverify(conn, fid, user, bg)
        except PermissionError as exc:
            raise HTTPException(403, str(exc)) from None
        except LookupError as exc:
            raise HTTPException(404, str(exc)) from None
        except svc.VerifyConflict as exc:
            raise HTTPException(409, str(exc)) from None
