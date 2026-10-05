"""智眸工笔 B 版：单进程 Web 服务（API + 前端静态页）。"""
from __future__ import annotations

import io
import logging
import os
import threading
import time
from contextlib import asynccontextmanager
from datetime import date, datetime
from pathlib import Path
from typing import Any

from fastapi import BackgroundTasks, Depends, FastAPI, File, Form, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .ai.client import AIError, call_json, provider_status
from .config import ROOT, settings
from .db import all_, audit, connect, dumps, event, init_db, insert, loads, now_iso, one, tx
from .security import hash_password, issue_token, read_token, verify_password
from .services import alerts as alert_svc
from .services import logs as log_svc
from .services import media as media_svc
from .services import metrics as metrics_svc
from .services import p6 as p6_svc
from .services import progress as prog_svc
from .services import qa as qa_svc
from .services import reports as report_svc

log = logging.getLogger("zhimou")
STATIC = Path(__file__).resolve().parent / "static"
VERSION = "B-1.0.0"

@asynccontextmanager
async def lifespan(_app):
    init_db()
    if os.environ.get("ZB_SCHEDULER", "1") != "0":
        threading.Thread(target=_scheduler, daemon=True, name="detect-scheduler").start()
    yield


app = FastAPI(title="智眸工笔", version=VERSION, docs_url=None, redoc_url=None, lifespan=lifespan)


# ----------------------------------------------------------------------------- 基础设施

def db():
    conn = connect()
    try:
        yield conn
    finally:
        conn.close()


@app.middleware("http")
async def guard(request: Request, call_next):
    # 防 CSRF：所有写操作必须带自定义请求头（浏览器跨站表单无法附加）
    if request.url.path.startswith("/api/") and request.method not in ("GET", "HEAD", "OPTIONS") and request.headers.get("x-zb") != "1":
        return JSONResponse({"detail": "缺少请求头"}, status_code=403)
    resp = await call_next(request)
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["Referrer-Policy"] = "same-origin"
    return resp


@app.exception_handler(log_svc.Conflict)
async def _conflict(_, exc):
    return JSONResponse({"detail": str(exc)}, status_code=409)


@app.exception_handler(AIError)
async def _ai(_, exc):
    return JSONResponse({"detail": f"AI 调用失败：{exc}"}, status_code=502)


@app.exception_handler(ValueError)
async def _value(_, exc):
    return JSONResponse({"detail": str(exc)}, status_code=400)


def current_user(request: Request, conn=Depends(db)) -> dict:
    token = request.cookies.get("zb_token") or ""
    payload = read_token(token) if token else None
    if not payload:
        raise HTTPException(401, "请先登录")
    user = one(conn, "SELECT * FROM users WHERE id=? AND active=1", (payload["u"],))
    if not user or user["password_hash"][-12:] != payload.get("p"):
        raise HTTPException(401, "登录已失效")
    return user


def manager(user=Depends(current_user)) -> dict:
    if user["role"] not in ("manager", "admin"):
        raise HTTPException(403, "需要项目部权限")
    return user


def admin(user=Depends(current_user)) -> dict:
    if user["role"] != "admin":
        raise HTTPException(403, "需要管理员权限")
    return user


def public_user(u: dict) -> dict:
    return {k: u[k] for k in ("id", "username", "name", "role", "project_id", "wbs_scope", "email", "active")}


def _log_or_404(conn, log_id: int, user: dict) -> dict:
    row = log_svc.get_log(conn, log_id)
    if not row or row["project_id"] != user["project_id"]:
        raise HTTPException(404, "日志不存在")
    if user["role"] == "tech" and row["author_id"] != user["id"]:
        raise HTTPException(403, "只能查看自己的日志")
    return row


# ----------------------------------------------------------------------------- 账号

class LoginIn(BaseModel):
    username: str
    password: str


@app.post("/api/login")
def login(body: LoginIn, response: Response, conn=Depends(db)):
    u = one(conn, "SELECT * FROM users WHERE username=? AND active=1", (body.username.strip(),))
    if not u or not verify_password(body.password, u["password_hash"]):
        time.sleep(0.5)
        raise HTTPException(401, "用户名或密码错误")
    response.set_cookie("zb_token", issue_token(u["id"], u["password_hash"]), httponly=True, samesite="lax", max_age=14 * 86400)
    audit(conn, u["id"], "login")
    return public_user(u)


@app.post("/api/logout")
def logout(response: Response):
    response.delete_cookie("zb_token")
    return {"ok": True}


@app.get("/api/me")
def me(user=Depends(current_user), conn=Depends(db)):
    project = one(conn, "SELECT id, name, code, config_json FROM projects WHERE id=?", (user["project_id"],))
    unread = one(conn, "SELECT COUNT(*) n FROM notifications WHERE user_id=? AND read_at IS NULL", (user["id"],))["n"]
    imp = p6_svc.current_import(conn, user["project_id"])
    return {"user": public_user(user), "project": {**project, "config": loads(project["config_json"], {})} if project else None,
            "ai": provider_status(), "unread": unread, "version": VERSION, "today": date.today().isoformat(),
            "p6": {"file": imp["file_name"], "data_date": imp["data_date"], "activities": imp["activity_count"]} if imp else None}


class PasswordIn(BaseModel):
    old: str
    new: str = Field(min_length=6)


@app.put("/api/me/password")
def change_password(body: PasswordIn, response: Response, user=Depends(current_user), conn=Depends(db)):
    if not verify_password(body.old, user["password_hash"]):
        raise HTTPException(400, "原密码错误")
    h = hash_password(body.new)
    conn.execute("UPDATE users SET password_hash=? WHERE id=?", (h, user["id"]))
    response.set_cookie("zb_token", issue_token(user["id"], h), httponly=True, samesite="lax", max_age=14 * 86400)
    return {"ok": True}


class UserIn(BaseModel):
    username: str = Field(min_length=2, max_length=40)
    name: str = Field(min_length=1, max_length=40)
    role: str
    password: str | None = None
    wbs_scope: str = ""
    email: str = ""
    active: bool = True


@app.get("/api/users")
def list_users(user=Depends(manager), conn=Depends(db)):
    return [public_user(u) for u in all_(conn, "SELECT * FROM users WHERE project_id=? ORDER BY role, id", (user["project_id"],))]


@app.post("/api/users")
def create_user(body: UserIn, user=Depends(admin), conn=Depends(db)):
    if body.role not in ("tech", "manager", "admin"):
        raise HTTPException(400, "角色无效")
    if not body.password or len(body.password) < 6:
        raise HTTPException(400, "初始密码至少6位")
    if one(conn, "SELECT 1 FROM users WHERE username=?", (body.username,)):
        raise HTTPException(400, "用户名已存在")
    uid = insert(conn, "users", {"username": body.username.strip(), "name": body.name.strip(), "role": body.role,
                                 "password_hash": hash_password(body.password), "project_id": user["project_id"],
                                 "wbs_scope": body.wbs_scope.strip(), "email": body.email.strip(), "active": 1, "created_at": now_iso()})
    audit(conn, user["id"], "user.create", f"user:{uid}", body.role)
    return public_user(one(conn, "SELECT * FROM users WHERE id=?", (uid,)))


@app.put("/api/users/{uid}")
def update_user(uid: int, body: UserIn, user=Depends(admin), conn=Depends(db)):
    target = one(conn, "SELECT * FROM users WHERE id=? AND project_id=?", (uid, user["project_id"]))
    if not target:
        raise HTTPException(404, "用户不存在")
    if body.role not in ("tech", "manager", "admin"):
        raise HTTPException(400, "角色无效")
    if uid == user["id"] and (body.role != "admin" or not body.active):
        raise HTTPException(400, "不能降低或停用自己的管理员账号")
    ph = hash_password(body.password) if body.password else target["password_hash"]
    conn.execute("UPDATE users SET name=?, role=?, wbs_scope=?, email=?, active=?, password_hash=? WHERE id=?",
                 (body.name, body.role, body.wbs_scope, body.email, 1 if body.active else 0, ph, uid))
    audit(conn, user["id"], "user.update", f"user:{uid}")
    return public_user(one(conn, "SELECT * FROM users WHERE id=?", (uid,)))


class ProjectIn(BaseModel):
    name: str
    thresholds: dict[str, float] = {}


@app.put("/api/project")
def update_project(body: ProjectIn, user=Depends(admin), conn=Depends(db)):
    p = one(conn, "SELECT * FROM projects WHERE id=?", (user["project_id"],))
    cfg = loads(p["config_json"], {})
    cfg["thresholds"] = {k: float(v) for k, v in body.thresholds.items() if k in prog_svc.DEFAULT_THRESHOLDS}
    conn.execute("UPDATE projects SET name=?, config_json=? WHERE id=?", (body.name.strip() or p["name"], dumps(cfg), p["id"]))
    audit(conn, user["id"], "project.update", f"project:{p['id']}", dumps(cfg))
    return {"ok": True, "thresholds": prog_svc.thresholds(conn, p["id"])}


@app.get("/api/project/thresholds")
def get_thresholds(user=Depends(current_user), conn=Depends(db)):
    return {"values": prog_svc.thresholds(conn, user["project_id"]), "defaults": prog_svc.DEFAULT_THRESHOLDS}


@app.post("/api/ai/test")
def ai_test(user=Depends(admin)):
    res = call_json("ai.test", system="只输出JSON。", user='请输出 {"ok": true, "model": "你的模型名称"}', prompt_version="test",
                    mock=lambda: {"ok": True, "model": "mock"}, project_id=user["project_id"], user_id=user["id"], max_tokens=60)
    return {"ok": True, "latency_ms": res.latency_ms, "provider": res.provider, "model": res.model, "reply": res.data}


# ----------------------------------------------------------------------------- 照片

@app.post("/api/media")
def upload_media(files: list[UploadFile] = File(...), log_id: int | None = Form(None), user=Depends(current_user), conn=Depends(db)):
    if len(files) > 20:
        raise HTTPException(400, "一次最多上传20张")
    lg = _log_or_404(conn, log_id, user) if log_id else None
    out = []
    for f in files:
        raw = f.file.read(media_svc.MAX_UPLOAD + 1)
        try:
            m = media_svc.save_photo(conn, user["project_id"], user["id"], f.filename or "", raw)
        except media_svc.MediaError as exc:
            raise HTTPException(400, f"{f.filename}: {exc}") from None
        if lg:
            log_svc.attach_photo(conn, lg, m["id"], user)
            m = one(conn, "SELECT * FROM media WHERE id=?", (m["id"],))
        out.append(media_svc.public(m))
    return out


def _media_file(conn, mid: int, user: dict, field: str):
    m = one(conn, "SELECT * FROM media WHERE id=? AND project_id=?", (mid, user["project_id"]))
    if not m:
        raise HTTPException(404, "照片不存在")
    if user["role"] == "tech" and m["uploader_id"] != user["id"]:
        raise HTTPException(403, "无权查看")
    path = (settings.media_dir / m[field]).resolve()
    if settings.media_dir.resolve() not in path.parents or not path.is_file():
        raise HTTPException(404, "文件缺失")
    return FileResponse(path, headers={"Cache-Control": "private, max-age=86400"})


@app.get("/api/media/{mid}/thumb")
def media_thumb(mid: int, user=Depends(current_user), conn=Depends(db)):
    return _media_file(conn, mid, user, "thumb")


@app.get("/api/media/{mid}/file")
def media_full(mid: int, user=Depends(current_user), conn=Depends(db)):
    return _media_file(conn, mid, user, "ai_file")


# ----------------------------------------------------------------------------- 日志

class LogCreate(BaseModel):
    log_date: str | None = None
    mode: str = "ai"


def log_view(conn, row: dict, viewer: dict) -> dict:
    author = one(conn, "SELECT * FROM users WHERE id=?", (row["author_id"],))
    reviewer = one(conn, "SELECT name FROM users WHERE id=?", (row["reviewed_by"],)) if row["reviewed_by"] else None
    run = one(conn, "SELECT provider, model, latency_ms, prompt_version FROM ai_runs WHERE id=?", (row["ai_run_id"],)) if row["ai_run_id"] else None
    photos = [media_svc.public(m) for m in log_svc.photos_of(conn, row["id"])]
    acts = p6_svc.current_activities(conn, row["project_id"])
    window = p6_svc.window_activities(acts, row["log_date"], author.get("wbs_scope", ""), limit=80)
    return {
        **{k: row[k] for k in ("id", "log_date", "mode", "status", "weather", "voice_text", "started_at", "drafted_at", "submitted_at",
                               "edit_seconds", "edit_ratio", "reviewed_at", "review_note", "version")},
        "author": {"id": author["id"], "name": author["name"]}, "reviewer": reviewer["name"] if reviewer else None,
        "content": loads(row["content_json"], {}), "has_ai_draft": bool(row["ai_draft_json"]),
        "checks": loads(row["checks_json"], []), "ai_run": run, "photos": photos,
        "activities": [{"code": a["code"], "name": a["name"], "wbs_path": a["wbs_path"], "is_critical": a["is_critical"],
                        "early_start": a["early_start"], "early_finish": a["early_finish"]} for a in window],
        "editable": row["author_id"] == viewer["id"] and row["status"] in ("draft", "returned"),
        "reviewable": viewer["role"] in ("manager", "admin") and row["author_id"] != viewer["id"] and row["status"] == "submitted",
    }


@app.get("/api/logs")
def list_logs(status: str | None = None, date_from: str | None = None, date_to: str | None = None, mode: str = "ai",
              author_id: int | None = None, user=Depends(current_user), conn=Depends(db)):
    q = """SELECT l.id, l.log_date, l.mode, l.status, l.submitted_at, l.edit_seconds, l.edit_ratio, l.content_json, l.checks_json,
                  u.name author, u.id author_id, (SELECT COUNT(*) FROM media m WHERE m.log_id=l.id) photos
           FROM logs l JOIN users u ON u.id=l.author_id WHERE l.project_id=?"""
    params: list[Any] = [user["project_id"]]
    if mode in ("ai", "manual"):
        q += " AND l.mode=?"
        params.append(mode)
    if user["role"] == "tech":
        q += " AND l.author_id=?"
        params.append(user["id"])
    elif author_id:
        q += " AND l.author_id=?"
        params.append(author_id)
    for col, val, op in (("l.status", status, "="), ("l.log_date", date_from, ">="), ("l.log_date", date_to, "<=")):
        if val:
            q += f" AND {col}{op}?"
            params.append(val)
    q += " ORDER BY l.log_date DESC, l.id DESC LIMIT 300"
    out = []
    for r in all_(conn, q, params):
        c = loads(r.pop("content_json"), {})
        checks = loads(r.pop("checks_json"), [])
        out.append({**r, "summary": c.get("summary", ""), "issues": len(c.get("issues", [])),
                    "flags": sum(1 for x in checks if x["level"] in ("error", "warn"))})
    return out


@app.post("/api/logs")
def create_log(body: LogCreate, user=Depends(current_user), conn=Depends(db)):
    row = log_svc.ensure_log(conn, user, body.log_date, body.mode)
    return log_view(conn, row, user)


@app.get("/api/logs/{log_id}")
def get_log(log_id: int, user=Depends(current_user), conn=Depends(db)):
    return log_view(conn, _log_or_404(conn, log_id, user), user)


class PhotoIds(BaseModel):
    media_ids: list[int]


@app.post("/api/logs/{log_id}/photos")
def attach(log_id: int, body: PhotoIds, user=Depends(current_user), conn=Depends(db)):
    row = _log_or_404(conn, log_id, user)
    for mid in body.media_ids:
        log_svc.attach_photo(conn, row, mid, user)
    return log_view(conn, log_svc.get_log(conn, log_id), user)


@app.delete("/api/logs/{log_id}/photos/{mid}")
def detach(log_id: int, mid: int, user=Depends(current_user), conn=Depends(db)):
    row = _log_or_404(conn, log_id, user)
    log_svc.detach_photo(conn, row, mid, user)
    return log_view(conn, log_svc.get_log(conn, log_id), user)


class DraftIn(BaseModel):
    voice_text: str | None = Field(None, max_length=4000)
    weather: str | None = Field(None, max_length=100)


@app.post("/api/logs/{log_id}/draft")
def draft(log_id: int, body: DraftIn, user=Depends(current_user), conn=Depends(db)):
    row = _log_or_404(conn, log_id, user)
    return log_view(conn, log_svc.draft(conn, row, user, body.voice_text, body.weather), user)


class LogSave(BaseModel):
    content: dict
    version: int
    weather: str | None = None
    voice_text: str | None = None


@app.put("/api/logs/{log_id}")
def save_log(log_id: int, body: LogSave, user=Depends(current_user), conn=Depends(db)):
    row = _log_or_404(conn, log_id, user)
    saved = log_svc.save(conn, row, user, body.content, body.version, body.weather, body.voice_text)
    if saved["mode"] == "ai":
        log_svc.recheck(conn, saved, user)
    return log_view(conn, log_svc.get_log(conn, log_id), user)


class SubmitIn(BaseModel):
    version: int
    active_seconds: float | None = None


def _detect_bg(project_id: int, user_id: int | None) -> None:
    conn = connect()
    try:
        res = prog_svc.detect(conn, project_id)
        if res["new"] or res["escalated"]:
            alert_svc.process_new(conn, res["new"] + res["escalated"], user_id)
        event(conn, "detect.auto", project_id=project_id, user_id=user_id,
              data={"new": len(res["new"]), "escalated": len(res["escalated"]), "cleared": res["cleared"]})
    except Exception:  # noqa: BLE001 — 后台判定失败不影响日志提交
        log.exception("后台预警判定失败")
    finally:
        conn.close()


@app.post("/api/logs/{log_id}/submit")
def submit_log(log_id: int, body: SubmitIn, bg: BackgroundTasks, user=Depends(current_user), conn=Depends(db)):
    row = _log_or_404(conn, log_id, user)
    saved = log_svc.submit(conn, row, user, body.version, body.active_seconds)
    if saved["mode"] == "ai":
        bg.add_task(_detect_bg, user["project_id"], user["id"])
    return log_view(conn, saved, user)


class ReviewIn(BaseModel):
    action: str
    note: str = ""


@app.post("/api/logs/{log_id}/review")
def review_log(log_id: int, body: ReviewIn, user=Depends(manager), conn=Depends(db)):
    row = _log_or_404(conn, log_id, user)
    return log_view(conn, log_svc.review(conn, row, user, body.action, body.note), user)


@app.get("/api/dashboard")
def dashboard(day: str | None = None, user=Depends(current_user), conn=Depends(db)):
    day = day or date.today().isoformat()
    pid = user["project_id"]
    techs = all_(conn, "SELECT id, name, wbs_scope FROM users WHERE project_id=? AND role='tech' AND active=1 ORDER BY id", (pid,))
    logs = {r["author_id"]: r for r in all_(conn, "SELECT * FROM logs WHERE project_id=? AND log_date=? AND mode='ai'", (pid, day))}
    roster = [{"id": t["id"], "name": t["name"], "scope": t["wbs_scope"], "log_id": logs[t["id"]]["id"] if t["id"] in logs else None,
               "status": logs[t["id"]]["status"] if t["id"] in logs else "none",
               "submitted_at": logs[t["id"]]["submitted_at"] if t["id"] in logs else None} for t in techs]
    alerts = all_(conn, "SELECT level, COUNT(*) n FROM alerts WHERE project_id=? AND status='open' GROUP BY level", (pid,))
    pending = one(conn, "SELECT COUNT(*) n FROM logs WHERE project_id=? AND status='submitted' AND mode='ai'", (pid,))["n"]
    imp = p6_svc.current_import(conn, pid)
    ev = prog_svc.evaluate(conn, pid, day) if imp else {"results": [], "monitored": 0}
    top = [{"code": r["activity"]["code"], "name": r["activity"]["name"], "level": r["level"], "rule": prog_svc.RULE_TITLES.get(r["rule"], r["rule"]),
            "slip": r["facts"].get("slip_days"), "float": r["facts"].get("total_float_d")} for r in ev["results"][:8]]
    week = all_(conn, """SELECT log_date, COUNT(*) n, SUM(status IN ('submitted','approved')) done FROM logs WHERE project_id=? AND mode='ai'
                         AND log_date>=date(?, '-13 day') AND log_date<=? GROUP BY log_date ORDER BY log_date""", (pid, day, day))
    return {"day": day, "roster": roster, "alerts": {a["level"]: a["n"] for a in alerts}, "pending_review": pending,
            "p6": {"data_date": imp["data_date"], "file": imp["file_name"], "monitored": ev["monitored"]} if imp else None,
            "watch": top, "trend": week, "tech_count": len(techs)}


# ----------------------------------------------------------------------------- P6

@app.post("/api/p6/import")
def p6_import(bg: BackgroundTasks, file: UploadFile = File(...), data_date: str | None = Form(None),
                    user=Depends(manager), conn=Depends(db)):
    raw = file.file.read(60 * 1024 * 1024 + 1)
    if data_date:
        date.fromisoformat(data_date)
    res = p6_svc.import_schedule(conn, user["project_id"], user["id"], file.filename or "schedule", raw, data_date or None)
    bg.add_task(_detect_bg, user["project_id"], user["id"])
    return res


@app.get("/api/p6/imports")
def p6_imports(user=Depends(current_user), conn=Depends(db)):
    return all_(conn, """SELECT i.id, i.file_name, i.proj_name, i.data_date, i.activity_count, i.relation_count, i.is_current, i.imported_at,
                         u.name imported_by FROM p6_imports i LEFT JOIN users u ON u.id=i.imported_by WHERE i.project_id=? ORDER BY i.id DESC""",
                (user["project_id"],))


@app.get("/api/p6/activities")
def p6_activities(q: str = "", only: str = "", user=Depends(current_user), conn=Depends(db)):
    pid = user["project_id"]
    imp = p6_svc.current_import(conn, pid)
    if not imp:
        return {"import": None, "items": []}
    acts = p6_svc.current_activities(conn, pid)
    state = log_svc.progress_state(conn, pid, imp)
    ev = {r["activity"]["code"]: r for r in prog_svc.evaluate(conn, pid)["results"]}
    today, dd = date.today(), date.fromisoformat(imp["data_date"])
    items = []
    for a in acts:
        if q and q not in a["code"] and q not in a["name"] and q not in (a["wbs_path"] or ""):
            continue
        if only == "critical" and not a["is_critical"]:
            continue
        if only == "alert" and a["code"] not in ev:
            continue
        if only == "active" and (a["act_finish"] or not (a["act_start"] or a["code"] in state)):
            continue
        st = state.get(a["code"]) or {}
        r = ev.get(a["code"])
        plan = prog_svc.planned_pct(a, today, dd)
        items.append({**{k: a[k] for k in ("code", "name", "wbs_path", "status", "early_start", "early_finish", "act_start", "act_finish",
                                           "total_float_d", "phys_pct", "is_critical", "is_milestone", "orig_dur_d")},
                      "log_pct": st.get("pct"), "log_pct_date": st.get("pct_date"), "log_qty": round(st["qty"], 2) if st.get("qty") else None,
                      "log_unit": st.get("unit"), "reports": st.get("reports", 0), "plan_pct": round(plan, 1) if plan is not None else None,
                      "level": r["level"] if r else None, "slip": r["facts"].get("slip_days") if r else None})
        if len(items) >= 800:
            break
    return {"import": imp, "items": items}


@app.get("/api/p6/export-progress")
def p6_export(user=Depends(manager), conn=Depends(db)):
    """导出日报确认的进度，供计划工程师在 P6 中更新（不直接写 P6 库）。"""
    from openpyxl import Workbook

    pid = user["project_id"]
    imp = p6_svc.current_import(conn, pid)
    if not imp:
        raise HTTPException(400, "尚未导入 P6 计划")
    state = log_svc.progress_state(conn, pid, imp)
    acts = {a["code"]: a for a in p6_svc.current_activities(conn, pid)}
    wb = Workbook()
    ws = wb.active
    ws.title = "TASK"
    ws.append(["task_code", "task_name", "act_start_date", "act_end_date", "phys_complete_pct", "日报最新日期", "数据日期后累计量", "单位", "依据日报数"])
    ws.append(["作业代码", "作业名称", "实际开始", "实际完成", "实物完成%", "日报最新日期", "累计量", "单位", "日报份数"])
    for code, st in sorted(state.items()):
        a = acts.get(code)
        if not a:
            continue
        act_start = a["act_start"] or st["first_date"]
        act_end = st["pct_date"] if st.get("pct") is not None and st["pct"] >= 100 else None
        ws.append([code, a["name"], act_start, act_end, st.get("pct"), st["last_date"], round(st["qty"], 2) if st["qty"] else None,
                   st["unit"], st["reports"]])
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    audit(conn, user["id"], "p6.export", f"import:{imp['id']}")
    return StreamingResponse(buf, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                             headers={"Content-Disposition": f"attachment; filename=p6_progress_{date.today().isoformat()}.xlsx"})


@app.post("/api/p6/backtest")
def p6_backtest(files: list[UploadFile] = File(...), tolerance_days: float = Form(0.0), user=Depends(manager), conn=Depends(db)):
    snaps = []
    for f in files:
        raw = f.file.read(60 * 1024 * 1024 + 1)
        if not (f.filename or "").lower().endswith(".xer"):
            raise HTTPException(400, "回测需要 P6 导出的 .xer 更新文件")
        meta, acts, rels = p6_svc.activities_from_xer(p6_svc.decode(raw))
        if not meta.get("data_date"):
            raise HTTPException(400, f"{f.filename} 未读取到数据日期")
        meta["file"] = f.filename
        snaps.append((meta, acts, rels))
    res = prog_svc.backtest(snaps, prog_svc.thresholds(conn, user["project_id"]), tolerance_days)
    res["files"] = [{"file": s[0]["file"], "data_date": s[0]["data_date"], "activities": len(s[1])} for s in sorted(snaps, key=lambda s: s[0]["data_date"])]
    summary = {k: res[k] for k in ("mode", "samples", "tp", "fp", "fn", "tn", "accuracy", "precision", "recall", "files", "definitions", "note")}
    event(conn, "backtest", project_id=user["project_id"], user_id=user["id"], data=summary)
    return res


# ----------------------------------------------------------------------------- 预警

class DetectIn(BaseModel):
    as_of: str | None = None


@app.post("/api/alerts/detect")
def run_detect(body: DetectIn, bg: BackgroundTasks, user=Depends(manager), conn=Depends(db)):
    res = prog_svc.detect(conn, user["project_id"], body.as_of)
    ids = res["new"] + res["escalated"]
    if ids:
        def work():
            c = connect()
            try:
                alert_svc.process_new(c, ids, user["id"])
            finally:
                c.close()
        bg.add_task(work)
    event(conn, "detect.manual", project_id=user["project_id"], user_id=user["id"], data={"new": len(res["new"])})
    return {"as_of": res["as_of"], "monitored": res.get("monitored", 0), "triggered": len(res["results"]), "new": len(res["new"]),
            "escalated": len(res["escalated"]), "cleared": res["cleared"], "ai_pending": len(ids)}


@app.get("/api/alerts")
def list_alerts(status: str = "", user=Depends(current_user), conn=Depends(db)):
    q, params = "SELECT * FROM alerts WHERE project_id=?", [user["project_id"]]
    if status:
        q += " AND status=?"
        params.append(status)
    q += " ORDER BY CASE status WHEN 'open' THEN 0 ELSE 1 END, CASE level WHEN 'red' THEN 0 WHEN 'orange' THEN 1 ELSE 2 END, last_detected DESC LIMIT 300"
    return [prog_svc.serialize_alert(a) for a in all_(conn, q, params)]


@app.get("/api/alerts/stats")
def alert_stats(user=Depends(current_user), conn=Depends(db)):
    return prog_svc.feedback_stats(conn, user["project_id"])


@app.get("/api/alerts/{aid}")
def get_alert(aid: int, user=Depends(current_user), conn=Depends(db)):
    a = one(conn, "SELECT * FROM alerts WHERE id=? AND project_id=?", (aid, user["project_id"]))
    if not a:
        raise HTTPException(404, "预警不存在")
    out = prog_svc.serialize_alert(a)
    out["logs"] = prog_svc.related_logs(conn, a["project_id"], a["activity_code"], a["as_of"])
    out["notifications"] = all_(conn, """SELECT n.created_at, n.channels_json, u.name FROM notifications n JOIN users u ON u.id=n.user_id
                                          WHERE n.alert_id=? ORDER BY n.id""", (aid,))
    return out


@app.post("/api/alerts/{aid}/explain")
def explain_alert(aid: int, user=Depends(manager), conn=Depends(db)):
    if not one(conn, "SELECT 1 FROM alerts WHERE id=? AND project_id=?", (aid, user["project_id"])):
        raise HTTPException(404, "预警不存在")
    return alert_svc.explain(conn, aid, user["id"])


@app.post("/api/alerts/{aid}/notify")
def renotify(aid: int, user=Depends(manager), conn=Depends(db)):
    if not one(conn, "SELECT 1 FROM alerts WHERE id=? AND project_id=?", (aid, user["project_id"])):
        raise HTTPException(404, "预警不存在")
    return alert_svc.notify(conn, aid)


class FeedbackIn(BaseModel):
    status: str
    note: str = ""


@app.post("/api/alerts/{aid}/feedback")
def alert_feedback(aid: int, body: FeedbackIn, user=Depends(manager), conn=Depends(db)):
    return alert_svc.feedback(conn, aid, user, body.status, body.note)


@app.get("/api/notifications")
def notifications(user=Depends(current_user), conn=Depends(db)):
    return all_(conn, "SELECT id, alert_id, title, body, created_at, read_at FROM notifications WHERE user_id=? ORDER BY id DESC LIMIT 100",
                (user["id"],))


@app.post("/api/notifications/read")
def read_all(user=Depends(current_user), conn=Depends(db)):
    conn.execute("UPDATE notifications SET read_at=? WHERE user_id=? AND read_at IS NULL", (now_iso(), user["id"]))
    return {"ok": True}


# ----------------------------------------------------------------------------- 报表

class ReportIn(BaseModel):
    kind: str
    ref_date: str | None = None


def report_view(r: dict) -> dict:
    return {**{k: r[k] for k in ("id", "kind", "period_start", "period_end", "status", "created_at", "gen_seconds", "ai_run_id")},
            "facts": loads(r["facts_json"]), "narrative": loads(r["narrative_json"], {}), "number_check": loads(r["number_check_json"], [])}


@app.post("/api/reports")
def create_report(body: ReportIn, user=Depends(manager), conn=Depends(db)):
    if body.kind not in ("week", "month"):
        raise HTTPException(400, "kind 只能是 week 或 month")
    return report_view(report_svc.generate(conn, user["project_id"], user, body.kind, body.ref_date))


@app.get("/api/reports")
def list_reports(user=Depends(current_user), conn=Depends(db)):
    rows = all_(conn, "SELECT * FROM reports WHERE project_id=? ORDER BY id DESC LIMIT 100", (user["project_id"],))
    return [{k: r[k] for k in ("id", "kind", "period_start", "period_end", "status", "created_at", "gen_seconds")} |
            {"warnings": len(loads(r["number_check_json"], []))} for r in rows]


@app.get("/api/reports/{rid}")
def get_report(rid: int, user=Depends(current_user), conn=Depends(db)):
    r = one(conn, "SELECT * FROM reports WHERE id=? AND project_id=?", (rid, user["project_id"]))
    if not r:
        raise HTTPException(404, "报表不存在")
    return report_view(r)


class ReportEdit(BaseModel):
    narrative: dict
    status: str = "draft"


@app.put("/api/reports/{rid}")
def edit_report(rid: int, body: ReportEdit, user=Depends(manager), conn=Depends(db)):
    r = one(conn, "SELECT * FROM reports WHERE id=? AND project_id=?", (rid, user["project_id"]))
    if not r:
        raise HTTPException(404, "报表不存在")
    if r["status"] == "published":
        raise HTTPException(400, "已发布的报表不能修改，请重新生成")
    from .ai import report_agent
    nar = {k: str(body.narrative.get(k) or "") for k in report_agent.FIELDS}
    nar["coordination"] = [str(c) for c in body.narrative.get("coordination") or []]
    guard = report_agent.number_guard(nar, report_agent.build_prompt(loads(r["facts_json"])))
    status = "published" if body.status == "published" else "draft"
    conn.execute("UPDATE reports SET narrative_json=?, number_check_json=?, status=? WHERE id=?", (dumps(nar), dumps(guard), status, rid))
    audit(conn, user["id"], f"report.{status}", f"report:{rid}")
    return report_view(one(conn, "SELECT * FROM reports WHERE id=?", (rid,)))


@app.get("/api/reports/{rid}/docx")
def report_docx(rid: int, user=Depends(current_user), conn=Depends(db)):
    r = one(conn, "SELECT * FROM reports WHERE id=? AND project_id=?", (rid, user["project_id"]))
    if not r:
        raise HTTPException(404, "报表不存在")
    path = report_svc.to_docx(r)
    name = f"{'周报' if r['kind'] == 'week' else '月报'}_{r['period_start']}_{r['period_end']}.docx"
    return FileResponse(path, filename=name)


# ----------------------------------------------------------------------------- 问答与成效

class AskIn(BaseModel):
    question: str


@app.post("/api/ask")
def ask(body: AskIn, user=Depends(current_user), conn=Depends(db)):
    t0 = time.monotonic()
    res = qa_svc.ask(conn, user, body.question)
    event(conn, "qa.ask", project_id=user["project_id"], user_id=user["id"], value=round(time.monotonic() - t0, 1))
    return res


@app.get("/api/metrics")
def metrics(user=Depends(manager), conn=Depends(db)):
    return metrics_svc.summary(conn, user["project_id"])


class BaselineIn(BaseModel):
    kind: str
    minutes: float = Field(gt=0, lt=24 * 60)
    note: str = Field("", max_length=300)
    who: str = Field("", max_length=40)
    sample_date: str | None = None


@app.post("/api/metrics/baseline")
def add_baseline(body: BaselineIn, user=Depends(manager), conn=Depends(db)):
    if body.kind not in ("report_week", "report_month", "log_collect", "p6_update"):
        raise HTTPException(400, "类型无效")
    event(conn, f"baseline.{body.kind}", project_id=user["project_id"], user_id=user["id"], value=body.minutes,
          data={"note": body.note, "who": body.who, "sample_date": body.sample_date, "recorded_by": user["name"]})
    return {"ok": True}


@app.get("/api/ai/runs")
def ai_runs(user=Depends(manager), conn=Depends(db)):
    return all_(conn, """SELECT id, kind, provider, model, prompt_version, ok, latency_ms, error, created_at, input_meta_json
                         FROM ai_runs WHERE project_id=? ORDER BY id DESC LIMIT 100""", (user["project_id"],))


# ----------------------------------------------------------------------------- 定时判定 + 静态页

def _scheduler() -> None:
    """每天 7 点后对每个项目自动判定一次（服务常驻即生效）。"""
    while True:
        try:
            now = datetime.now()
            if now.hour >= 7:
                conn = connect()
                try:
                    for p in all_(conn, "SELECT id FROM projects"):
                        done = one(conn, "SELECT 1 FROM events WHERE project_id=? AND kind='detect.daily' AND substr(created_at,1,10)=?",
                                   (p["id"], now.date().isoformat()))
                        if not done and p6_svc.current_import(conn, p["id"]):
                            event(conn, "detect.daily", project_id=p["id"])
                            _detect_bg(p["id"], None)
                finally:
                    conn.close()
        except Exception:  # noqa: BLE001
            log.exception("定时判定失败")
        time.sleep(600)


app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-cache"})


@app.get("/healthz")
def health():
    return {"ok": True, "version": VERSION}
