"""项目资料（RJ 10-11）：按项目全周期分好的文件夹，像网盘一样浏览、上传、下载。

每个文件夹里两类条目：
- 系统归档：系统里已有的成果按文件夹自动列出（P6 计划批次、周报月报、例会纪要、工笔文书、合同条款库、索赔证据包、
  施工日志与现场照片按月），不复制文件，点开回到原页面或调用原有的 Word 导出接口；只给港湾岗位，可见范围沿用原接口
  （领导只看已发布的报表）。分包岗位不列系统归档。
- 上传文件：所有登录人员都可上传到任意文件夹（单个文件 ≤ 50 MB），存在数据目录 drive/<项目>/ 下，不进 Git。
  港湾岗位看全部上传；分包岗位只看本单位人员上传的。删除：上传人删自己的，项目经理可删任何人的（软删除，文件保留在磁盘）。
下载一律按附件返回（Content-Disposition: attachment），图片、PDF 才允许 ?inline=1 在浏览器里预览，避免上传的网页文件在站内执行。
"""

import hashlib
import json
import mimetypes
import re
import uuid
from datetime import date
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS drive_files (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  project_id INTEGER NOT NULL,
  folder TEXT NOT NULL,
  name TEXT NOT NULL,
  path TEXT NOT NULL,
  size INTEGER NOT NULL DEFAULT 0,
  mime TEXT NOT NULL DEFAULT '',
  uploaded_by INTEGER NOT NULL,
  company TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL,
  deleted_at TEXT
);
CREATE INDEX IF NOT EXISTS ix_drive_files_folder ON drive_files(project_id, folder, deleted_at);
CREATE TABLE IF NOT EXISTS drive_upload_batches (
  project_id INTEGER NOT NULL,
  uploaded_by INTEGER NOT NULL,
  client_id TEXT NOT NULL,
  fingerprint TEXT NOT NULL,
  file_ids TEXT NOT NULL,
  PRIMARY KEY (project_id, uploaded_by, client_id)
);
"""

# 项目全周期文件夹（编号决定顺序）
FOLDERS = [
    ("01", "项目策划与前期", "中标文件、实施策划、开工准备"),
    ("02", "合同与商务", "合同文件、条款库、计量与产值、索赔"),
    ("03", "设计与技术", "图纸、施工方案、技术交底、变更"),
    ("04", "进度计划", "P6 计划批次、进度预测与赶工"),
    ("05", "质量管理", "检验验收、隐蔽验收、材料试验"),
    ("06", "安全环保", "安全检查、隐患整改、环保"),
    ("07", "现场记录", "施工日志、现场照片"),
    ("08", "报表与会议", "周报、月报、例会纪要"),
    ("09", "往来函件", "来函、发函、致分包文书"),
    ("10", "竣工与移交", "验收、竣工资料、移交"),
]
FOLDER_IDS = {f[0] for f in FOLDERS}
# RJ 10-11：分包岗位按专业只开放部分文件夹（看、上传、下载都按这个范围）；港湾岗位全部可见
ROLE_FOLDERS = {"tech": {"03", "04", "05", "07"},          # 技术员：施工图纸与方案、施工计划、质量、现场记录
                "sub_safety": {"06", "07"}}                 # 安全员：安全环保、现场记录


def folders_for(role: str) -> set[str]:
    return ROLE_FOLDERS.get(role, FOLDER_IDS)
MAX_UPLOAD = 50 * 1024 * 1024
INLINE_OK = ("image/", "application/pdf")


def _safe_name(name: str) -> str:
    name = Path(name or "").name.strip().replace("\x00", "")
    name = re.sub(r'[\\/:*?"<>|\r\n\t]', "_", name)[:120]
    return name or "未命名文件"


def system_items(conn, user: dict, folder: str) -> list[dict]:
    """系统归档条目：只读，取自现有业务表；没有对应权限的岗位不列。"""
    from .. import roles as roles_mod
    from ..db import all_
    role, pid = user["role"], user["project_id"]
    if roles_mod.is_sub(role):
        return []
    out: list[dict] = []
    add = lambda **k: out.append({"src": "system", **k})  # noqa: E731
    if folder == "02":
        for r in all_(conn, "SELECT id, title, kind, clauses, created_at FROM contract_docs WHERE project_id=? ORDER BY id DESC", (pid,)):
            add(key=f"contract:{r['id']}", name=r["title"], kind="合同条款", note=f"{r['clauses']} 条", at=r["created_at"],
                **({} if role == "leader" else {"route": {"name": "contract", "params": {"doc": r["id"]}}}))
        for r in all_(conn, "SELECT id, title, status, created_at FROM claim_packs WHERE project_id=? ORDER BY id DESC", (pid,)):
            add(key=f"claim:{r['id']}", name=r["title"] or f"索赔证据包 {r['id']}", kind="索赔证据包", note=r["status"], at=r["created_at"],
                **({} if role == "leader" else {"download": f"/api/claims/packs/{r['id']}/docx", "ext": "docx"}))   # 领导只读，证据包不能导出
    elif folder == "04":
        for r in all_(conn, "SELECT id, file_name, data_date, activity_count, is_current, imported_at FROM p6_imports WHERE project_id=? ORDER BY id DESC", (pid,)):
            add(key=f"p6:{r['id']}", name=r["file_name"], kind="P6 计划", ext=(Path(r["file_name"]).suffix[1:] or "xer"),
                note=f"数据日期 {r['data_date']} · {r['activity_count']} 项作业" + (" · 当前" if r["is_current"] else ""), at=r["imported_at"],
                **({"route": {"name": "progress", "params": {"tab": "plan"}}} if r["is_current"] and role in ("manager", "eng_sup") else {}))
    elif folder == "07":
        for r in ([] if role == "manager" else all_(conn, """SELECT substr(log_date, 1, 7) m, COUNT(*) n FROM logs WHERE project_id=? AND status IN ('submitted','approved')
                               GROUP BY m ORDER BY m DESC""", (pid,))):   # 项目经理不看施工日志（与导航一致）
            add(key=f"logs:{r['m']}", name=f"{r['m']} 施工日志", kind="施工日志", note=f"{r['n']} 份", at=r["m"] + "-01", folderish=True,
                **({"route": {"name": "logs", "params": {"month": r["m"]}}} if role == "eng_sup" else {}))
        for r in all_(conn, """SELECT substr(COALESCE(taken_at, uploaded_at), 1, 7) m, COUNT(*) n FROM media WHERE project_id=?
                               GROUP BY m ORDER BY m DESC""", (pid,)):
            if r["m"]:
                add(key=f"photos:{r['m']}", name=f"{r['m']} 现场照片", kind="现场照片", note=f"{r['n']} 张", at=r["m"] + "-01", folderish=True,
                    photos=r["m"])
    elif folder == "08":
        q = "SELECT id, kind, period_start, period_end, status, created_at FROM reports WHERE project_id=?"
        if role == "leader":
            q += " AND status='published'"
        for r in all_(conn, q + " ORDER BY period_start DESC, id DESC", (pid,)):
            # 使用成稿标题和同一 ISO 周次，允许按“施工周报 第41周 已发布”查找。
            weekly = r["kind"] == "week"
            label = "施工周报" if weekly else "施工月报"
            try:
                start = date.fromisoformat(r["period_start"])
                year, week, _ = start.isocalendar()
                label += f" · {year}年第{week}周" if weekly else f" · {start.year}年{start.month}月"
            except (TypeError, ValueError):
                pass
            nm = label + f" · {r['period_start']}～{r['period_end']} · R{r['id']}"
            add(key=f"report:{r['id']}", name=nm, kind="周报" if r["kind"] == "week" else "月报", ext="docx",
                note="已发布" if r["status"] == "published" else "草稿", at=r["created_at"],
                download=f"/api/reports/{r['id']}/docx", route={"name": "report", "params": {"id": r["id"]}})
        for r in all_(conn, """SELECT id,title,meeting_date,confirmed_at,created_at FROM meetings
                           WHERE project_id=? AND (?<>'leader' OR confirmed_at IS NOT NULL) ORDER BY meeting_date DESC""",
                      (pid, role)):
            add(key=f"meeting:{r['id']}", name=r["title"] or f"例会 {r['meeting_date']}", kind="例会纪要", note=r["meeting_date"] or "",
                at=r["created_at"], **({"route": {"name": "meetings", "params": {"id": r["id"]}}} if role in ("manager", "eng_sup") else {}))
    elif folder == "09":
        q = "SELECT id, kind, title, status, created_at FROM gongbi_docs WHERE project_id=?" + (" AND status='confirmed'" if role == "leader" else "")   # 领导只看已确认的文书
        for r in all_(conn, q + " ORDER BY id DESC", (pid,)):
            add(key=f"doc:{r['id']}", name=r["title"] or f"文书 {r['id']}", kind="工笔文书", ext="docx", note={"confirmed": "已确认", "draft": "草稿"}.get(r["status"], r["status"] or ""),
                at=r["created_at"], download=f"/api/gongbi/docs/{r['id']}/docx", route={"name": "reports", "params": {"kind": r["kind"], "doc": r["id"]}})
    return out


def _visible_uploads_sql(user: dict, alias: str = "") -> tuple[str, tuple]:
    from .. import roles as roles_mod
    if roles_mod.is_sub(user["role"]):
        if not (user.get("company") or "").strip():
            return f" AND {alias}uploaded_by=?", (user["id"],)
        return f" AND {alias}company=?", (user["company"],)
    return "", ()


def register(app) -> None:
    from fastapi import Depends, File, Form, HTTPException, UploadFile
    from fastapi.responses import FileResponse

    from .. import main as M
    from ..config import settings
    from ..db import all_, insert, now_iso, one, tx

    def member(user: dict = Depends(M.current_user)) -> dict:
        if user["role"] == "admin":
            raise HTTPException(403, "系统管理员不参与项目资料")
        return user

    def uploads(conn, user: dict, folder: str | None = None) -> list[dict]:
        extra, args = _visible_uploads_sql(user, "f.")
        where = "f.project_id=? AND f.deleted_at IS NULL" + (" AND f.folder=?" if folder else "") + extra
        rows = all_(conn, f"""SELECT f.*, u.name AS uploader FROM drive_files f LEFT JOIN users u ON u.id=f.uploaded_by
                              WHERE {where} ORDER BY f.created_at DESC, f.id DESC""", (user["project_id"], *((folder,) if folder else ()), *args))
        return [{"src": "upload", "key": f"file:{r['id']}", "id": r["id"], "name": r["name"], "size": r["size"], "mime": r["mime"],
                 "ext": Path(r["name"]).suffix[1:].lower(), "at": r["created_at"], "by": r["uploader"] or "",
                 "note": f"附件 #{r['id']} · {r['company'] or '项目部'}",
                 "can_delete": user["role"] != "leader" and (r["uploaded_by"] == user["id"] or user["role"] == "manager"),
                 "download": f"/api/drive/files/{r['id']}"} for r in rows]

    @app.get("/api/drive/folders")
    def drive_folders(user=Depends(member), conn=Depends(M.db)):
        extra, args = _visible_uploads_sql(user)
        counts = {r["folder"]: r["n"] for r in all_(conn, f"SELECT folder, COUNT(*) n FROM drive_files WHERE project_id=? AND deleted_at IS NULL{extra} GROUP BY folder",
                                                     (user["project_id"], *args))}
        out = []
        allowed = folders_for(user["role"])
        for fid, name, desc in FOLDERS:
            if fid not in allowed:
                continue
            sys_n = len(system_items(conn, user, fid))
            out.append({"id": fid, "name": name, "desc": desc, "uploads": counts.get(fid, 0), "system": sys_n})
        return {"folders": out, "max_mb": MAX_UPLOAD // 1024 // 1024}

    @app.get("/api/drive/search")
    def drive_search(q: str, user=Depends(member), conn=Depends(M.db)):
        """跨目录查找，与打开文件夹使用同一套可见范围和业务入口。"""
        terms = q.casefold().split()
        if not terms:
            return {"items": []}
        allowed = folders_for(user["role"])
        found = []
        for fid, name, _ in FOLDERS:
            if fid not in allowed:
                continue
            for item in uploads(conn, user, fid) + system_items(conn, user, fid):
                if item["key"].startswith("report:") and any(
                        re.fullmatch(r"r\d+", word) and word != "r" + item["key"].split(":")[1] for word in terms):
                    continue
                text = " ".join([name, *(str(item.get(k) or "") for k in ("name", "kind", "note", "by", "at", "ext"))]).casefold()
                if all(word in text for word in terms):
                    found.append({**item, "folder": fid, "folder_name": name})
        found.sort(key=lambda item: item.get("at") or "", reverse=True)
        return {"items": found}

    @app.get("/api/drive/folders/{folder}")
    def drive_folder(folder: str, user=Depends(member), conn=Depends(M.db)):
        if folder not in folders_for(user["role"]):
            raise HTTPException(404, "文件夹不存在")
        f = next(x for x in FOLDERS if x[0] == folder)
        return {"id": folder, "name": f[1], "desc": f[2], "items": uploads(conn, user, folder) + system_items(conn, user, folder)}

    @app.get("/api/drive/photos/{month}")
    def drive_photos(month: str, user=Depends(member), conn=Depends(M.db)):
        from .. import roles as roles_mod
        if roles_mod.is_sub(user["role"]) or not re.fullmatch(r"\d{4}-\d{2}", month):
            raise HTTPException(404, "没有这个月的照片")
        rows = all_(conn, """SELECT id, original_name, COALESCE(taken_at, uploaded_at) t, geo_place FROM media WHERE project_id=?
                             AND substr(COALESCE(taken_at, uploaded_at), 1, 7)=? ORDER BY t DESC LIMIT 400""", (user["project_id"], month))
        return [{"id": r["id"], "name": r["original_name"] or f"照片 {r['id']}", "at": r["t"], "place": r["geo_place"] or "",
                 "thumb": f"/api/media/{r['id']}/thumb", "url": f"/api/media/{r['id']}/file"} for r in rows]

    @app.post("/api/drive/folders/{folder}/files")
    def drive_upload(folder: str, files: list[UploadFile] = File(...), client_id: str = Form(""),
                     expected_user: int | None = Form(None), expected_project: int | None = Form(None),
                     expected_team: str = Form(""), user=Depends(member), conn=Depends(M.db)):
        if folder not in folders_for(user["role"]):
            raise HTTPException(404, "文件夹不存在")
        if user["role"] == "leader":
            raise HTTPException(403, "公司领导只读，不能上传项目资料")
        if len(files) > 20:
            raise HTTPException(400, "一次最多上传 20 个文件")
        if client_id:
            if not re.fullmatch(r"[A-Za-z0-9_-]{12,80}", client_id):
                raise HTTPException(400, "上传编号无效，请重新选择文件")
            if (expected_user, expected_project, expected_team) != (user["id"], user["project_id"], user.get("company") or ""):
                raise HTTPException(409, "账号、项目或单位已变更，请刷新并重新核对文件")
        base = settings.data_dir / "drive" / str(user["project_id"])
        base.mkdir(parents=True, exist_ok=True)
        # 先校验全批再落盘。每次只读取一件，失败只卸下本次创建的临时文件。
        batch = []
        for f in files:
            f.file.seek(0, 2)
            size = f.file.tell()
            f.file.seek(0)
            if not size or size > MAX_UPLOAD:
                issue = "是空文件" if not size else f"超过 {MAX_UPLOAD // 1024 // 1024} MB"
                raise HTTPException(400, f"「{f.filename}」{issue}")
        # 回执丢失时只重放同一批内容。主动再选同名文件是新批次。
        committed = False
        signatures = []
        try:
            for f in files:
                name = _safe_name(f.filename)
                path = base / f"{uuid.uuid4().hex}{Path(name).suffix.lower()[:12]}"
                data = f.file.read(MAX_UPLOAD + 1)
                batch.append((name, path, len(data)))
                if client_id:
                    signatures.append((name, hashlib.sha256(data).hexdigest()))
                path.write_bytes(data)
            with tx(conn):
                if client_id:
                    key = (user["project_id"], user["id"], client_id)
                    fingerprint = hashlib.sha256(json.dumps([folder, expected_team, signatures]).encode()).hexdigest()
                    prior = one(conn, """SELECT fingerprint,file_ids FROM drive_upload_batches
                                      WHERE project_id=? AND uploaded_by=? AND client_id=?""", key)
                    if prior:
                        if prior["fingerprint"] != fingerprint:
                            raise HTTPException(409, "上传批次的文件或目录已变更，请重新核对")
                        repeated = []
                        for fid in json.loads(prior["file_ids"]):
                            item = _file(conn, user, fid)
                            if not (settings.data_dir / item["path"]).is_file():
                                raise HTTPException(409, "原件已不可用，请重新核对")
                            repeated.append({"id": fid, "name": item["name"]})
                        return {"saved": repeated}
                saved = []
                for name, path, size in batch:
                    mime = mimetypes.guess_type(name)[0] or "application/octet-stream"
                    fid = insert(conn, "drive_files", {"project_id": user["project_id"], "folder": folder, "name": name,
                             "path": str(path.relative_to(settings.data_dir)), "size": size, "mime": mime,
                             "uploaded_by": user["id"], "company": user.get("company") or "", "created_at": now_iso()})
                    saved.append({"id": fid, "name": name})
                if client_id:
                    conn.execute("""INSERT INTO drive_upload_batches(project_id,uploaded_by,client_id,fingerprint,file_ids)
                                    VALUES(?,?,?,?,?)""", (*key, fingerprint, json.dumps([x["id"] for x in saved])))
            committed = True
        finally:
            if not committed:
                for _, path, _ in batch:
                    path.unlink(missing_ok=True)
        return {"saved": saved}

    def _file(conn, user, fid: int) -> dict:
        extra, args = _visible_uploads_sql(user)
        r = one(conn, f"SELECT * FROM drive_files WHERE id=? AND project_id=? AND deleted_at IS NULL{extra}", (fid, user["project_id"], *args))
        if not r or r["folder"] not in folders_for(user["role"]):
            raise HTTPException(404, "文件不存在")
        return r

    @app.get("/api/drive/files/{fid}")
    def drive_download(fid: int, inline: int = 0, user=Depends(member), conn=Depends(M.db)):
        r = _file(conn, user, fid)
        path = (settings.data_dir / r["path"]).resolve()
        if not path.is_file() or settings.data_dir.resolve() not in path.parents:
            raise HTTPException(404, "文件不存在")
        show = inline and r["mime"].startswith(INLINE_OK)
        return FileResponse(path, media_type=r["mime"] if show else "application/octet-stream", filename=r["name"],
                            content_disposition_type="inline" if show else "attachment", headers={"Cache-Control": "private, no-store"})

    @app.delete("/api/drive/files/{fid}")
    def drive_delete(fid: int, user=Depends(member), conn=Depends(M.db)):
        r = _file(conn, user, fid)
        if user["role"] == "leader" or (r["uploaded_by"] != user["id"] and user["role"] != "manager"):
            raise HTTPException(403, "只能删除自己上传的文件")
        conn.execute("UPDATE drive_files SET deleted_at=? WHERE id=?", (now_iso(), fid))
        return {"ok": True}
