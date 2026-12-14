"""建立独立参赛脱敏副本；不修改正式库、原照片、服务或 .env。"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LABEL = "脱敏演示数据（合成示例）"
NOTICE = "项目、客户及人员信息已替换；所有金额均为合成示例，不代表真实合同、产值或结算金额，不作为真实项目成效依据。"
MONEY = {"contract_amount", "contract", "boq_total", "unit_price", "planned", "actual", "baseline",
         "baseline_cum", "cum", "year_actual", "year_plan", "amount", "total_amount", "price", "cost", "diff"}
DROP = {"ai_settings", "ai_keys", "ai_usage", "audit", "events", "quick_tokens", "quick_submissions", "quick_idem",
        "quick_settings", "dm_threads", "dm_messages", "dm_reads", "dm_files", "voice_pending", "contract_docs",
        "contract_clauses", "xlsx_imports", "ask_pins", "notifications", "daily_jobs", "precontrol_cache",
        "digest_cache", "slowdiag_cache", "subprofile_cache", "briefs", "knowledge", "forecasts", "site_summaries"}


def scrub_text(text, aliases):
    for old, new in sorted(aliases.items(), key=lambda x: len(x[0]), reverse=True):
        if old:
            text = text.replace(old, new)
    text = re.sub(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}", "[邮箱已脱敏]", text)
    text = re.sub(r"(?<!\d)\+?\d{11,15}(?!\d)", "[联系方式或编号已脱敏]", text)
    text = re.sub(r"(?:[A-Za-z]:[\\/]|\\\\)[^\s\"<>]+", "[内部路径已脱敏]", text)
    text = re.sub(r"https?://[^\s\"<>]+", "[内部链接已脱敏]", text)
    # 叙述中的金额无法保证与表格一致，隐藏而不是保留真实财务文本。
    text = re.sub(r"(?:USD|美元|万美元|人民币|元)\s*[\d,.]+|[\d,.]+\s*(?:万美元|美元|USD|人民币|万元|亿元)",
                  "[金额已脱敏]", text, flags=re.I)
    text = re.sub(r"(?<![\w])\d{6,}(?:\.\d+)?(?![\w])", "[金额或编号已脱敏]", text)
    return text


def transform(value, aliases, factor, key=""):
    if isinstance(value, dict):
        out = {}
        for k, v in value.items():
            if k in {"role", "roles"} or k.endswith("_id"):
                out[k] = v
            elif k in {"sha256", "sha", "fp", "tail", "token", "api_key", "password", "secret"}:
                out[k] = "redacted"
            elif re.search(r"client|customer|employer|supplier|receiver|supervisor_name|owner_name|owner_company|业主|客户|address|phone|email", k, re.I) and isinstance(v, str):
                out[k] = "相关单位（脱敏）"
            elif k in {"file", "filename", "file_name", "original_name", "plan_pct_source"} and isinstance(v, str):
                out[k] = "参赛脱敏资料"
            else:
                out[k] = transform(v, aliases, factor, k)
        return out
    if isinstance(value, list):
        return [transform(v, aliases, factor, key) for v in value]
    if isinstance(value, (int, float)) and not isinstance(value, bool) and (key in MONEY or key in {"2025", "2026", "2027"}):
        return value * factor if key == "unit_price" else round(value * factor, 2)
    if isinstance(value, str):
        return scrub_text(value, aliases)
    return value


def build(destination: Path):
    destination = destination.resolve()
    import sys
    sys.path.insert(0, str(ROOT))
    from app import storage
    source = storage.require("real") if ROOT == storage.ROOT and storage.managed() else ROOT / "data"
    allowed = (source / "competition").resolve()
    if not destination.is_relative_to(allowed) or destination.exists():
        raise ValueError("副本必须是 data/competition 内一个尚不存在的目录")
    source_path = source / "zhimou.db"
    src = sqlite3.connect(source_path.as_uri() + "?mode=ro", uri=True)
    src.row_factory = sqlite3.Row
    # 原库只读，敏感原值仅在内存快照中处理；完成后才落盘脱敏副本。
    c = sqlite3.connect(":memory:")
    src.backup(c)
    src.close()
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys=OFF")
    c.execute("PRAGMA secure_delete=ON")
    aliases = {"莱基疏港路": "海外公路项目A", "莱基": "项目A", "Lekki": "Project A", "LEKKI": "PROJECT A",
               "尼日利亚": "海外区域", "Nigeria": "Overseas Region", "一航局": "施工单位A", "四航局": "施工单位B",
               "一航五": "施工单位A", "四航三": "施工单位B", "白锐金": "工程主管（脱敏）",
               "李新胜": "技术员（脱敏）", "马良": "技术员（脱敏）"}
    projects = list(c.execute("SELECT * FROM projects"))
    users = list(c.execute("SELECT * FROM users"))
    company_aliases = {}
    for u in users:
        aliases[u["name"]] = f"人员{u['id']:02d}"
        if u["username"] != "admin" and not u["username"].startswith("sim_"):
            aliases[u["username"]] = f"demo_user_{u['id']}"
        if u["company"]:
            company_aliases.setdefault(u["company"], f"施工单位{len(company_aliases)+1}")
    aliases.update(company_aliases)
    factors = {}
    for p in projects:
        aliases[p["name"]] = f"海外公路项目{p['id']}（脱敏）"
        aliases[p["code"]] = f"REDACTED-P{p['id']}"
        cfg = json.loads(p["config_json"] or "{}")
        amount = (cfg.get("output_plan") or {}).get("contract_amount")
        factors[p["id"]] = 120_000_000 / amount if amount and amount > 0 else 0.43
    tables = [r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
    for table in tables:
        columns = [r[1] for r in c.execute(f'PRAGMA table_info("{table}")')]
        for col in set(columns) & {"supplier", "receiver", "supervisor_name", "owner_name", "owner_company", "reporter_name", "vehicle"}:
            for row in c.execute(f'SELECT DISTINCT "{col}" FROM "{table}"'):
                if isinstance(row[0], str) and len(row[0]) >= 2:
                    aliases.setdefault(row[0], "相关人员或单位（脱敏）")
    for table in tables:
        if table in DROP:
            c.execute(f'DELETE FROM "{table}"')
            continue
        columns = [r[1] for r in c.execute(f'PRAGMA table_info("{table}")')]
        for row in list(c.execute(f'SELECT rowid AS _rid_, * FROM "{table}"')):
            r = dict(row)
            factor = factors.get(r.get("project_id", r.get("id") if table == "projects" else None), 0.43)
            changes = {}
            for col in columns:
                v = r[col]
                if col == "role" or col.endswith("_id"):
                    continue
                if isinstance(v, str):
                    if col.endswith("_json") or (v.lstrip().startswith(("{", "[")) and col in {"detail", "output_text"}):
                        try:
                            v = json.dumps(transform(json.loads(v), aliases, factor), ensure_ascii=False)
                        except ValueError:
                            v = scrub_text(v, aliases)
                    else:
                        v = scrub_text(v, aliases)
                if col in MONEY and isinstance(v, (int, float)):
                    v = v * factor if col == "unit_price" else round(v * factor, 2)
                if col in {"geo_lat", "geo_lon", "geo_acc"}:
                    v = None
                if col == "geo_place":
                    v = "位置已脱敏"
                if col in {"sha256", "fingerprint", "dhash"} and v:
                    v = hashlib.sha256(f"demo:{table}:{r['_rid_']}".encode()).hexdigest()
                if col in {"file_name", "original_name", "filename"} and v:
                    v = f"脱敏资料{r['_rid_']}" + Path(v).suffix
                if col == "password_hash":
                    v = "disabled-in-competition-copy"
                if table == "users" and col == "username":
                    v = f"demo_user_{r['id']}"
                if col == "email":
                    v = ""
                if table == "ai_runs" and col in {"input_meta_json", "output_text", "error"}:
                    v = "{}" if col == "input_meta_json" else "原始模型运行内容未包含在参赛副本中"
                if table == "media" and col in {"file", "ai_file", "thumb"}:
                    v = "redacted.svg"
                if v != r[col]:
                    changes[col] = v
            if changes:
                c.execute(f'UPDATE "{table}" SET ' + ",".join(f'"{k}"=?' for k in changes) + " WHERE rowid=?",
                          [*changes.values(), r["_rid_"]])
    for p in projects:
        cfg = json.loads(c.execute("SELECT config_json FROM projects WHERE id=?", (p["id"],)).fetchone()[0])
        cfg["competition_redacted"] = {"label": LABEL, "notice": NOTICE}
        plan = cfg.get("output_plan") or {}
        plan["source"] = LABEL + "；金额经过替换，仅供功能展示"
        cfg["output_plan"] = plan
        ledger = cfg.get("output_ledger") or {}
        if ledger:
            ledger["file"] = "脱敏演示周度台账"
            ledger["sha256"] = "redacted"
            cum = 0
            for row in ledger.get("rows", []):
                if row.get("actual") is not None:
                    cum += row["actual"]
                    row["cum"] = round(cum, 2)
            cfg["output_ledger"] = ledger
        c.execute("UPDATE projects SET config_json=? WHERE id=?", (json.dumps(cfg, ensure_ascii=False), p["id"]))
    # 截图工具使用的岗位别名仅在脱敏副本中设定，避免触及原账号。
    role_alias = {"eng_sup": "sim_eng", "manager": "sim_pm", "safety_sup": "sim_safety", "tech": "sim_zhao",
                  "sub_safety": "sim_safe_a", "leader": "sim_leader", "admin": "sim_admin"}
    target = next(p["id"] for p in projects if p["code"] == "CHEC/NG/2025/006")
    for role, username in role_alias.items():
        row = c.execute("SELECT id FROM users WHERE project_id=? AND role=? ORDER BY id LIMIT 1", (target, role)).fetchone()
        if row:
            c.execute("UPDATE users SET username=? WHERE id=?", (username, row[0]))
    default_user = c.execute("SELECT id FROM users WHERE username='sim_eng'").fetchone()
    default_id = default_user[0] if default_user else None
    c.commit()
    # 扫描所有文本：已识别的人名、账号、公司、项目名和编码不得残留。
    failures = []
    for table in tables:
        for row in c.execute(f'SELECT * FROM "{table}"'):
            for col, v in dict(row).items():
                if col == "role":
                    continue
                if isinstance(v, str) and any(old in v for old in aliases if len(old) >= 2):
                    failures.append(table)
    if failures:
        raise RuntimeError("脱敏扫描失败：" + ",".join(sorted(set(failures))))
    # 重建页面，避免已删除或替换的原始信息残留在 SQLite 空闲页中。
    c.execute("VACUUM")
    destination.mkdir(parents=True)
    code = destination / "code"
    code.mkdir()
    shutil.copytree(ROOT / "app", code / "app", ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    # 使用独立 Cookie 名，浏览脱敏副本不会覆盖同一主机其他服务的登录态。
    for module in (code / "app").rglob("*.py"):
        text = module.read_text(encoding="utf-8")
        module.write_text(text.replace('"zb_token"', '"zb_competition_token"').replace("'zb_token'", "'zb_competition_token'"), encoding="utf-8")
    data = destination / "data"
    (data / "media").mkdir(parents=True)
    (data / "exports").mkdir()
    out = sqlite3.connect(data / "zhimou.db")
    c.backup(out)
    assert out.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    out.close()
    c.close()
    (data / "media/redacted.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg" width="960" height="540"><rect width="100%" height="100%" fill="#eef2f6"/><text x="480" y="260" text-anchor="middle" font-size="32" fill="#405670">原始照片未纳入参赛副本</text><text x="480" y="310" text-anchor="middle" font-size="22" fill="#617185">人脸、车牌、水印与位置待逐张审核后使用</text></svg>', encoding="utf-8")
    index = code / "app/static/index.html"
    html = index.read_text(encoding="utf-8")
    if default_id:
        html = html.replace("<head>", f'<head><script>if(!localStorage.getItem("zb_dev_user"))localStorage.setItem("zb_dev_user","{default_id}");</script>')
    html = html.replace("</body>", '<div style="position:fixed;bottom:0;left:0;right:0;z-index:99999;background:#103b62;color:white;padding:8px 16px;font:13px Microsoft YaHei;text-align:center">' + LABEL + " · " + NOTICE + "</div></body>")
    index.write_text(html, encoding="utf-8")
    manager_ui = code / "app/static/mgr.js"
    if manager_ui.exists():
        text = manager_ui.read_text(encoding="utf-8")
        text = text.replace("合同额（参考，", "合同额（脱敏示例，")
        text = text.replace("清单总产值（{{", "清单总产值（脱敏示例，{{")
        manager_ui.write_text(text, encoding="utf-8")
    launcher = '''import os\nfrom pathlib import Path\nROOT=Path(__file__).resolve().parent\nos.environ.update(ZB_DATA_DIR=str(ROOT.parent/"data"),ZB_ENV_FILE=str(ROOT/"no-env-file"),ZB_AI_PROVIDER="mock",ZB_AI_API_KEY="",ZHIMOU_AI_API_KEY="",ZB_DEV_LOGIN="1",ZB_SCHEDULER="0",ZB_SECRET="",ZB_SMTP_HOST="",ZB_SMTP_PASSWORD="",ZB_WEBHOOK_URL="")\nfrom docx.document import Document\n_original_save=Document.save\ndef redacted_save(doc,path):\n    for section in doc.sections:\n        section.header.paragraphs[0].text="脱敏演示数据（合成示例）"\n        section.footer.paragraphs[0].text="金额与身份信息仅供功能展示，不代表真实合同、产值或结算金额。"\n    doc.core_properties.author="参赛展示"\n    doc.core_properties.last_modified_by="参赛展示"\n    _original_save(doc,path)\nDocument.save=redacted_save\nfrom app.main import app\nfrom fastapi.responses import JSONResponse\n@app.middleware("http")\nasync def offline_guard(request,call_next):\n    path=request.url.path\n    if request.method not in ("GET","HEAD","OPTIONS") and path not in ("/api/dev/login","/api/auth/login","/api/auth/logout"):\n        return JSONResponse({"detail":"参赛脱敏副本为只读展示；请在正式库办理业务。"},status_code=403)\n    if any(x in path for x in ("/ai-settings","/ai-keys","/contracts","/dm/","export-progress")):\n        return JSONResponse({"detail":"原始敏感资料不包含在参赛副本中"},status_code=403)\n    return await call_next(request)\nif __name__=="__main__":\n    import uvicorn\n    uvicorn.run(app,host="127.0.0.1",port=8690)\n'''
    (code / "serve_redacted.py").write_text(launcher, encoding="utf-8")
    metadata = {"label": LABEL, "notice": NOTICE, "target_project_id": target, "port": 8690,
                "identity_scan": "passed", "original_media_included": False, "formal_db_modified": False,
                "sensitive_tables_omitted": sorted(DROP)}
    (destination / "redaction.json").write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")
    return destination


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    print(build(args.out))
