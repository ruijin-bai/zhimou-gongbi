"""授权的 LOT1 真实日报/产值接入；默认只预览，--apply 才写正式库。"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sqlite3
import sys
import zipfile
from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
SOURCE = ROOT.parent / "系统配置信息/试点项目配置信息/莱基疏港路LOT1"
CODE = "CHEC/NG/2025/006"


def lot_scope(text: str) -> str:
    """只承认明确 LOT1 或完整位于 0～8.7km 的桩号；合计/未注明不猜。"""
    t = (text or "").upper()
    a, b = bool(re.search(r"LOT\s*1(?!\d)", t)), bool(re.search(r"LOT\s*2(?!\d)", t))
    stations = [int(k) * 1000 + float(m) for k, m in re.findall(r"(?:CH\s*)?(\d+)\s*\+\s*(\d+(?:\.\d+)?)", t)]
    if b or any(s >= 8700 for s in stations):
        return "mixed" if a or any(s < 8700 for s in stations) else "lot2"
    return "lot1" if a or stations else "unknown"


def source_files():
    folder = next(p for p in SOURCE.iterdir() if p.is_dir() and p.name.startswith("周报"))
    for p in sorted(folder.glob("*.xlsx")):
        yield p.name, p.read_bytes()
    for p in sorted(folder.glob("*.zip")):
        with zipfile.ZipFile(p) as z:
            for n in sorted(z.namelist()):
                if n.endswith(".xlsx") and "生产日报" in n:
                    yield p.name + "::" + n, z.read(n)


def ledger_rows():
    from openpyxl import load_workbook

    f = next((SOURCE / "产值相关").glob("*台账*.xlsx"))
    w = load_workbook(f, read_only=True, data_only=True)
    ws = w["疏港路LOT1"]
    out, meta = [], {}
    for row in ws.iter_rows(values_only=True):
        for i, v in enumerate(row[:-1]):
            if v == "清单总产值":
                meta["boq_total"] = row[i + 1]
            elif isinstance(v, str) and v.startswith("合同额"):
                meta["contract_amount"] = row[i + 1]
        if not isinstance(row[1], (date, datetime)) or row[2] is None:
            continue
        reported = row[1].date() if isinstance(row[1], datetime) else row[1]
        start = reported - timedelta(days=7)
        start -= timedelta(days=start.weekday())
        if not out and reported.year == 2025:
            start = date(2025, 11, 3)  # 原台账首期为 2025 年合计，不拆成假周值
        end = reported - timedelta(days=4)
        money = lambda i: round(float(row[i]) * 10000, 2) if isinstance(row[i], (int, float)) else None
        out.append({"start": start.isoformat(), "end": end.isoformat(), "reported": reported.isoformat(),
                    "baseline": money(2), "planned": money(3), "actual": money(4),
                    "plan_pct": round(float(row[7]) * 100, 8) if isinstance(row[7], (int, float)) else None,
                    "cum": money(10), "year_actual": money(9)})
    w.close()
    return f, out, meta


def run(apply=False, weekly=False, confirm_daily=False):
    from app.ai import log_agent
    from app.ai.client import call_json
    from app.config import settings
    from app.db import all_, audit, connect, dumps, loads, now_iso, one, tx
    from app.services import logs, output, xlsx_daily

    from app import storage
    if settings.db_path.resolve() != (storage.folder("real") / "zhimou.db").resolve():
        raise RuntimeError("拒绝：运行配置没有指向本项目正式库")
    c = connect()
    p = one(c, "SELECT id,name FROM projects WHERE code=?", (CODE,))
    if not p:
        raise RuntimeError("正式库没有指定 LOT1")
    pid = p["id"]
    actor = one(c, "SELECT * FROM users WHERE username='bairuijin2' AND project_id=?", (pid,))
    if not actor or actor["role"] != "eng_sup":
        raise RuntimeError("缺少白锐金工程主管账号，拒绝代确认")
    users = {u["name"]: u for u in all_(c, "SELECT * FROM users WHERE project_id=? AND role='tech'", (pid,))}
    report = {"project": CODE, "at": now_iso(), "applied": apply, "files": [], "weekly": []}
    f, ledger, meta = ledger_rows()
    parsed = [(name, raw, xlsx_daily.parse(raw, name.split("::")[-1])) for name, raw in source_files()]
    report["ledger"] = {"file": f.name, "sha256": hashlib.sha256(f.read_bytes()).hexdigest(), "periods": len(ledger),
                         "actual_periods": sum(r["actual"] is not None for r in ledger), "latest": ledger[-1]["reported"]}
    if apply:
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        directory = settings.data_dir / "exports" / ("lot1_real_" + stamp)
        directory.mkdir(parents=True, exist_ok=False)
        backup = directory / "before.db.bak"
        target = sqlite3.connect(backup)
        c.backup(target)
        check = target.execute("PRAGMA integrity_check").fetchone()[0]
        target.close()
        if check != "ok":
            raise RuntimeError("备份完整性检查失败，未写入")
        report["backup"] = str(backup)
        # 周台账是唯一权威来源。仅更新同周期真实记录，不清库、不拆月、不更改其他项目。
        with tx(c):
            for r in ledger:
                c.execute("""INSERT INTO output_records
                    (project_id,period_start,period_end,baseline,planned,actual,currency,source,note)
                    VALUES (?,?,?,?,?,?,'USD','record',?) ON CONFLICT(project_id,period_start,source)
                    DO UPDATE SET period_end=excluded.period_end,baseline=excluded.baseline,planned=excluded.planned,
                    actual=excluded.actual,currency=excluded.currency,note=excluded.note""",
                    (pid,r["start"],r["end"],r["baseline"],r["planned"],r["actual"],
                     f"权威周产值台账 {f.name} · 记录日期 {r['reported']} · RJ授权2026-10-11"))
            cfg = loads(one(c,"SELECT config_json FROM projects WHERE id=?",(pid,))["config_json"],{})
            cfg.setdefault("output_plan",{}).update({**meta,"report_lag_days":4,"source":f"《{f.name}》LOT1页；RJ于2026-10-11指定为权威台账"})
            cfg["output_ledger"] = {"currency":"USD","sha256":report["ledger"]["sha256"],"file":f.name,
                "confirmed_by":actor["id"],"confirmed_at":now_iso(),"rows":ledger}
            c.execute("UPDATE projects SET config_json=? WHERE id=?",(dumps(cfg),pid))
            audit(c,actor["id"],"lot1.real.ledger",f"project:{pid}",dumps(report["ledger"]))
    touched = set()
    for name, raw, original in parsed:
        sha = hashlib.sha256(raw).hexdigest()
        road = "四航" in name
        owner = users.get(original["reporter"]) or users["衡建儒"]
        selected = [r for r in original["rows"] if lot_scope(r["area"] + " " + r["content"] + " " + r["location"]) == "lot1"]
        overview = [v for v in original["overview"] if lot_scope(v["group"] + " " + v["text"]) == "lot1"]
        tomorrow = [v for v in original["tomorrow"] if lot_scope(v["group"] + " " + v["text"]) == "lot1"]
        rec = {"file":name,"sha256":sha,"date":original["date"],"reporter":original["reporter"],
               "custodian":owner["username"],"lot1_rows":len(selected),"other_rows":len(original["rows"])-len(selected),
               "lot1_overview":len(overview),"positive_quantity_rows":sum((r["daily"] or 0)>0 for r in selected)}
        report["files"].append(rec)
        if not apply:
            continue
        previous = one(c,"SELECT id,log_id FROM xlsx_imports WHERE project_id=? AND sha256=? AND confirmed_at IS NOT NULL",(pid,sha))
        if previous:
            rec.update({"status":"already_imported","log_id":previous["log_id"]})
            touched.add((owner["id"],logs.week_of(original["date"])[0]))
            continue
        if not selected and not overview:
            rec["status"] = "no_unambiguous_lot1"
            continue
        v = xlsx_daily.preview(c,owner,raw,name)
        iid = v["import_id"]
        # 原始识别全文仍存导入依据。只筛选草稿输入，混合人员/设备不分摊至 LOT1。
        chosen = dict(original, overview=overview, tomorrow=tomorrow)
        c.execute("UPDATE xlsx_imports SET parsed_json=? WHERE id=?",(dumps(chosen),iid))
        decisions = [{"i":r["i"],"action":"text" if r in selected else "skip"} for r in original["rows"]]
        result = xlsx_daily.confirm(c,owner,iid,original["date"],decisions,{"staff":False,"machinery":False})
        # 恢复完整原始识别结果，以便追溯被排除的 LOT2/未定归属项。
        c.execute("UPDATE xlsx_imports SET parsed_json=? WHERE id=?",(dumps(original),iid))
        lg = logs.get_log(c,result["log_id"])
        content = loads(lg["content_json"],{})
        content["notes"] += (f"\n真实资料代录：原填报人{original['reporter']}；保管账号{owner['name']}；"
            "白锐金于2026-10-11授权Codex代录与核对。只确认原日报明确的LOT1事实；"
            "合计数量未拆到单个P6作业，未计入作业工程量；混合标段人员机械不计入LOT1。"
            "周产值以权威台账为准，不由本日报反推。")
        content["source_imports"] = list(dict.fromkeys(content.get("source_imports",[]) + [iid]))
        c.execute("UPDATE logs SET content_json=? WHERE id=?",(dumps(content),lg["id"]))
        audit(c,actor["id"],"lot1.real.daily.confirm",f"log:{lg['id']}",dumps(rec))
        rec.update({"status":"imported","log_id":lg["id"],"import_id":iid})
        touched.add((owner["id"],logs.week_of(original["date"])[0]))
        (directory / "result.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    if apply and weekly:
        from app.ai.pool import current_provider
        if current_provider() not in ("jiaorong", "deepseek"):
            raise RuntimeError("拒绝用mock确认真实周记录")
        for uid,week in sorted(touched):
            owner = one(c,"SELECT * FROM users WHERE id=?",(uid,))
            lg = logs.ensure_log(c,owner,week,"ai","week")
            if lg["status"] not in ("draft","returned"):
                report["weekly"].append({"week":week,"owner":owner["username"],"status":"already_submitted"})
                continue
            if logs._human_edited(lg):
                report["weekly"].append({"week":week,"owner":owner["username"],"status":"preserved_human_draft"})
                continue
            try:
                context = logs._week_context(c,lg,owner)
                facts = [{"ref":d["ref"],"date":d["date"],"works":d["content"].get("works",[]),
                          "tomorrow":d["content"].get("tomorrow",[])} for d in context["days"]]
                text = dumps({"week":week,"end":lg["period_end"],"days":facts})
                refs = [d["ref"] for d in facts]
                result = call_json("log.week",system=("你是现场记录Agent。只按提供的真实日报整理施工摘要，不引用P6或猜测。"
                    "只转述有来源日期的事实，不声称缺报日没施工，不计算新合计，不推导完成率、人员机械、验收结论。"
                    "不把多个部位合计量分配给单个作业。摘要不超过180字，施工内容最多8项，每项不超过100字，引用D编号。"
                    '只返回JSON：{"summary":"摘要","works":[{"part":"部位","process":"工序","desc":"原记录摘要",'
                    '"activity_code":"","sources":["D1"]}],"progress":[],"labor":[],"machinery":[],"materials":[],"issues":[],"tomorrow":[],"notes":"","uncertain":[]}'),
                    user=text,prompt_version="lot1-real-source-week-v1",mock=lambda: (_ for _ in ()).throw(RuntimeError("真实接入禁止mock")),
                    validate=lambda v:log_agent.normalize(v,refs),project_id=pid,user_id=actor["id"],max_tokens=1500,
                    input_meta={"log_id":lg["id"],"period":[week,lg["period_end"]],"source":"real_xlsx","days":len(facts)})
                if result.provider not in ("jiaorong", "deepseek"):
                    raise RuntimeError("真实日报周确认拒绝模拟模型结果")
                content = result.data
                nums = lambda s: {float(v) for v in re.findall(r"(?<![A-Za-z])\d+(?:\.\d+)?",s.replace(",", ""))}
                narrative = content.get("summary","") + "\n" + "\n".join(w.get("desc","") for w in content.get("works",[]))
                if not nums(narrative).issubset(nums(text)):
                    raise ValueError("AI文字含未提供的数字，保留草稿待核实")
                content["progress"] = []
                for key in ("labor","machinery","materials","issues"):
                    content[key] = []
                for w in content.get("works",[]):
                    w["activity_code"] = ""
                c.execute("UPDATE logs SET content_json=?,ai_draft_json=?,ai_run_id=?,drafted_at=?,version=version+1 WHERE id=?",
                          (dumps(content),dumps(content),result.run_id,now_iso(),lg["id"]))
                lg = logs.get_log(c,lg["id"])
                # AI 负责汇总文字，不允许将未拆分的表格合计推成具体作业实绩。
                verified = {k:v for k,v in context["sums"].items() if v["days"]>0}
                content["progress"] = [v for v in content.get("progress",[]) if v.get("activity_code") in verified]
                if not content.get("works") and not content.get("summary"):
                    raise ValueError("交融未返回可确认的施工内容")
                content["notes"] = (content.get("notes") or "") + "\nRJ授权代确认：依据实际导入日报；仅覆盖有来源的日期；周产值由权威台账独立提供。未分配到P6的数量不确认作业实绩。"
                lg = logs.save(c,lg,owner,content,lg["version"])
                rows = logs.week_review(c,lg,owner)["rows"]
                ds=[{"key":r["key"],"decision":"unknown","reason":"原日报没有可独立分配到该P6作业的工程量；不以产值反推"} for r in rows]
                lg = logs.submit(c,lg,owner,lg["version"],decisions=ds)
                logs.review(c,lg,actor,"approve","白锐金授权Codex代核对：真实日报来源与LOT1归属已核对；产值按权威周台账；未分配数量不计作业实绩。")
                audit(c,actor["id"],"lot1.real.week.confirm",f"log:{lg['id']}",f"依据真实日报；week={week};owner={owner['username']};交融起草")
                report["weekly"].append({"week":week,"owner":owner["username"],"log_id":lg["id"],"status":"approved"})
            except Exception as exc:
                report["weekly"].append({"week":week,"owner":owner["username"],"status":"pending","error":type(exc).__name__})
            (directory / "result.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
            print("WEEK",week,owner["username"],report["weekly"][-1]["status"],flush=True)
    if apply and confirm_daily:
        report["daily_confirmed"] = 0
        for rec in report["files"]:
            if not rec.get("log_id"):
                continue
            lg = logs.get_log(c,rec["log_id"])
            if lg["status"] == "approved":
                continue
            owner = one(c,"SELECT * FROM users WHERE id=?",(lg["author_id"],))
            if lg["status"] in ("draft","returned"):
                lg = logs.submit(c,lg,owner,lg["version"])
            if lg["status"] == "submitted":
                logs.review(c,lg,actor,"approve","RJ授权代确认：仅核对原始日报中的明确LOT1事实；未分配P6的合计工程量不核定为作业实绩；产值以权威周台账为准。")
                report["daily_confirmed"] += 1
        audit(c,actor["id"],"lot1.real.daily.batch_confirm",f"project:{pid}",dumps({"confirmed":report["daily_confirmed"],"source_files":len(report["files"])}))
    report["counts"] = dict(Counter(r.get("status","preview") for r in report["files"]))
    report["selected_rows"] = sum(r["lot1_rows"] for r in report["files"])
    report["output"] = output.report_kpis(c,pid)
    if apply:
        report["report_path"] = str(directory / "result.json")
        (directory / "result.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    c.close()
    print(json.dumps({k:v for k,v in report.items() if k not in ("files","output")},ensure_ascii=False,indent=2))
    return report


if __name__ == "__main__":
    ap=argparse.ArgumentParser()
    ap.add_argument("--apply",action="store_true")
    ap.add_argument("--weekly",action="store_true")
    ap.add_argument("--confirm-daily",action="store_true")
    args=ap.parse_args()
    run(args.apply,args.weekly,args.confirm_daily)
