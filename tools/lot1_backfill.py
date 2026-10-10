"""莱基疏港路 LOT1 资料回填（2026-10-09，可重复执行，只对 LOT1 项目生效）。

先用现有真实资料回填，没有现成资料的才让系统里的 Agent 生成，生成物一律是“待核实”的草稿/提醒：
1. 产值（真实资料）：《疏港路产值台账》LOT1 逐周的基准/更新产值计划与完成产值（替换原先按约束拆分的估算周产值），
   合同额、清单总产值取自台账，2026 年度计划产值取自《疏港路2026年产值计划明细表》LOT1 汇总行；
2. 工序验收（真实资料）：一航五、四航三各期生产周报“七、现场验收情况”——本周完成验收的记为“监理通过”（注明据周报回填、
   签认单未入系统），最近一期的“下周计划报检”记为“已齐待报验”；“九、质量问题及整改情况”记为质量问题（整改中）；
3. 工序验收（质量Agent 生成）：未来 14 天将开工作业的开工前质控提醒 + 正在施工作业的施工中质控提醒；
4. 隐蔽验收（资料Agent 起草）：只挑技术员随手记里已有现场照片、能对上工序的部位（涵洞基坑、钢筋、模板等），起草验收记录草稿，
   引用这些照片、附随手记原文，让资料Agent归类照片；实测值、设计值、监理意见一律留空待现场补录，标题带“AI样例·待核实”。
不生成：例会纪要、材料批次与复试、浇筑与试块、合同条款——没有现成资料，生成即编造。
分包生产日报（周报包里的日报 xlsx）不在这里导入，交给“Excel 日报导入”功能。

用法（先在库副本上跑，确认后再由 RJ 授权对正式库执行）：
    ZB_DATA_DIR=<数据目录> python tools/lot1_backfill.py --weekly-dir <周报包解压目录> [--skip-ai]
--skip-ai：只做 1、2 两步（不调用模型）。--weekly-dir 缺省时跳过第 2 步。
"""
from __future__ import annotations

import argparse
import glob
import os
import re
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.db import all_, connect, init_db, insert, loads, one  # noqa: E402
from app.services import conceal, findings, p6, site_agents  # noqa: E402
from app.services import output  # noqa: E402

CODE_P = "CHEC/NG/2025/006"
CFG_DIR = ROOT.parent / "系统配置信息" / "试点项目配置信息" / "莱基疏港路LOT1" / "产值相关"
LEDGER = CFG_DIR / "疏港路产值台账_半年更正后10.9.xlsx"
PLAN_TABLE = CFG_DIR / "疏港路2026年产值计划明细表.xlsx"
WAN = 10_000
# 台账“记录日期”是周四，报的是前一周：周产值记到“记录日期前 7 天所在的周（周一起）”，年度按记录日期归属（周末 + 4 天）
REPORT_LAG_DAYS = 4

# 隐蔽验收样例：只用技术员已拍的现场照片（随手记，含照片与文字描述）能对上工序的部位；(部位, P6 作业, 模板, 随手记 id, 随手记开头)
# 随手记 id 与开头文字双重核对，对不上就跳过；验收日期取随手记日期（照片须在验收日期前后 1 天内）
CONCEAL_SAMPLES = [
    ("CH4+800 箱涵", "CON-1380", "foundation_pit", [(265, "CH4+800 涵洞基础开挖"), (267, "CH4+800 涵洞基础开挖")]),
    ("CH4+800 箱涵", "CON-1380", "rebar", [(311, "CH4+800 箱涵钢筋安装")]),
    ("CH4+440 盖板涵", None, "foundation_pit", [(201, "CH4+440 涵洞基坑"), (202, "CH4+440 盖板涵基坑"), (203, "CH4+440 盖板涵基坑开挖")]),
    ("CH4+440 涵洞基础", None, "rebar", [(246, "CH4+440 涵洞基础")]),
    ("CH4+440 涵洞基础", None, "formwork", [(262, "CH4+440 涵洞基础")]),
    ("CH4+440 涵洞墙身", None, "rebar", [(295, "CH4+440 涵洞墙身")]),
    ("CH4+440 涵洞墙身", None, "formwork", [(300, "CH4+440 涵洞")]),
    ("CH4+458 基础", None, "rebar", [(319, "CH4+458 基础钢筋绑扎")]),
    ("CH1+500 基础", None, "formwork", [(324, "CH1+500 基础浇筑")]),
]
DRAFTER = "bairuijin2"   # 以 RJ 本人的工程主管账号起草/回填（不挂在没做这件事的同事名下）
TAG = "【AI样例·待核实】"
MAX_PHOTOS = 6
# 周报回填用的验收模板：照片、数据项都不是必填（周报里只有验收事项，没有照片和实测值）
PROCESS_TPL = ("process_wr", {
    "name": "工序验收（周报回填）", "group": "工序验收", "keywords": [],
    "shots": [{"key": "scene", "label": "验收部位全貌", "hint": "补拍或引用现场照片", "required": False},
              {"key": "sign", "label": "验收签认单", "hint": "监理签认后拍照留存", "required": False}],
    "items": [{"key": "content", "label": "验收内容", "type": "text", "required": False}],
    "roles": ["施工单位", "监理"]})


# ----------------------------------------------------------------------------- 1. 产值（台账）

def _d(v) -> date | None:
    return v.date() if isinstance(v, datetime) else v if isinstance(v, date) else None


def read_ledger(path: Path) -> tuple[list[dict], dict]:
    from openpyxl import load_workbook
    ws = load_workbook(path, data_only=True)["疏港路LOT1"]
    rows = list(ws.iter_rows(values_only=True))
    meta = {}
    for r in rows[:12]:   # 右侧参数区：清单总产值、合同额税前（含措施费）
        for i, v in enumerate(r):
            if v == "清单总产值" and i + 1 < len(r):
                meta["boq_total"] = float(r[i + 1])
            if isinstance(v, str) and v.startswith("合同额") and i + 1 < len(r):
                meta["contract"] = float(r[i + 1])
    out = []
    for r in rows[1:]:
        d = _d(r[1])
        if not d or r[2] is None:
            continue
        out.append({"date": d, "baseline": r[2], "planned": r[3], "actual": r[4]})
    return out, meta


def read_year_plan(path: Path) -> float:
    """计划明细表 LOT1 页“汇总”行的“合计”列（2026 年 1-6 月已完成 + 7-12 月计划）。"""
    from openpyxl import load_workbook
    ws = load_workbook(path, data_only=True)["LOT1"]
    rows = list(ws.iter_rows(values_only=True))
    col = next(i for i, v in enumerate(rows[0]) if v == "合计")
    total = next(r for r in rows if r[0] == "汇总")
    # 表头“合计”与数据列错一格（每月两列：数量、产值），取汇总行里“合计”列附近最后一个数
    vals = [v for v in total[col:] if isinstance(v, (int, float))]
    return float(vals[-1])


def backfill_output(conn, pid: int, uid: int) -> list[str]:
    ledger, meta = read_ledger(LEDGER)
    year_plan = read_year_plan(PLAN_TABLE)
    src = f"《{LEDGER.name}》LOT1 页（逐周计划与完成、合同额、清单总产值）；2026 年度计划取自《{PLAN_TABLE.name}》LOT1 汇总行"
    output.save_plan_config(conn, pid, uid, meta["contract"], "2026", year_plan, source=src, boq_total=meta["boq_total"],
                            report_lag_days=REPORT_LAG_DAYS)
    # 台账是 LOT1 周产值的唯一来源：先清掉原来的周记录（含按约束拆分的估算周），再按台账写入
    n_old = conn.execute("DELETE FROM output_records WHERE project_id=? AND source='record'", (pid,)).rowcount
    n_act = n_plan = 0
    for i, r in enumerate(ledger):
        rep = r["date"]
        start = rep - timedelta(days=7)
        start -= timedelta(days=start.weekday())
        end = start + timedelta(days=6)
        note = f"产值台账 记录日期 {rep.isoformat()}"
        if i == 0 and rep.year == 2025:   # 台账首行是 2025 年合计（开工至年底），单独一条，不拆周
            start, note = date(2025, 11, 3), note + "（2025 年合计）"
        num = lambda v: round(float(v) * WAN, 2) if isinstance(v, (int, float)) else None  # noqa: E731
        insert(conn, "output_records", {"project_id": pid, "period_start": start.isoformat(), "period_end": end.isoformat(),
                                        "baseline": num(r["baseline"]), "planned": num(r["planned"]), "actual": num(r["actual"]),
                                        "currency": "USD", "source": "record", "note": note})
        n_act += r["actual"] is not None
        n_plan += r["actual"] is None
    return [f"合同额 {meta['contract']:,.2f} USD，清单总产值 {meta['boq_total']:,.2f} USD，2026 年度计划 {year_plan:,.2f} USD",
            f"删除原周记录 {n_old} 条，写入台账 {n_act} 期完成 + {n_plan} 期仅计划（到 {ledger[-1]['date']}）"]


# ----------------------------------------------------------------------------- 2. 工序验收与质量问题（分包周报）

def _cells(row) -> list[str]:
    out = []
    for c in row.cells:
        x = c.text.strip()
        if not out or out[-1] != x:
            out.append(x)
    return out


def read_weekly(path: str) -> dict:
    import docx
    d = docx.Document(path)
    text = "\n".join(p.text for p in d.paragraphs)
    m = re.search(r"日\s*期[:：]\s*(\d{4})年(\d{1,2})月(\d{1,2})日", text)
    wk = re.search(r"第(\d+)周", os.path.basename(path))
    out = {"file": os.path.basename(path).strip(), "date": date(int(m[1]), int(m[2]), int(m[3])) if m else None,
           "week": int(wk[1]) if wk else None, "sub": "一航五" if "一航五" in path else "四航三" if "四航三" in path else "",
           "done": [], "planned": [], "issues": []}
    for t in d.tables:
        rows = [_cells(r) for r in t.rows]
        head = " ".join(" ".join(r) for r in rows[:2])
        if "本周完成验收" in head:
            for r in rows:
                if r and r[0].isdigit():
                    if len(r) > 1 and r[1] and r[1] != "无":
                        out["done"].append(r[1])
                    if len(r) > 2 and r[2] and r[2] != "无":
                        out["planned"].append(r[2])
        elif "存在问题" in head:
            for r in rows:
                if r and r[0].isdigit() and len(r) > 1 and r[1] and r[1] != "无":
                    out["issues"].append((r[1], r[2] if len(r) > 2 else ""))
    if not out["date"]:   # 部分周报日期写在页眉：按周次推（第 25 周 = 2026-08-27，每周四）
        out["date"] = date(2026, 8, 27) + timedelta(weeks=(out["week"] or 25) - 25)
    return out


def part_of(item: str) -> str:
    m = re.search(r"(\d+)-\d+桩基", item)
    if m:
        return f"{m[1]}#墩"
    if "营区" in item and "涵管" in item:
        return "LOT1营区涵管预制"
    m = re.search(r"CH\d+\+\d+(?:\s*[~～\-－]\s*CH\d+\+\d+)?", item)
    if m:
        kind = "涵洞" if "涵" in item else "路基" if "路基" in item else ""
        return (m[0].replace(" ", "") + kind)[:40]
    return item[:20]


def _quiet(fn, *a, **k):
    """回填历史验收时不发站内消息（这些事早已发生），其余照常走服务层（留审计与历史）。"""
    ns, nr = conceal._notify_submitted, conceal._notify_result
    conceal._notify_submitted = conceal._notify_result = lambda *x, **y: None
    try:
        return fn(*a, **k)
    finally:
        conceal._notify_submitted, conceal._notify_result = ns, nr


def backfill_weekly(conn, pid: int, user: dict, root: str) -> list[str]:
    key, body = PROCESS_TPL
    if not conceal.get_template(conn, pid, key):
        conceal.save_template(conn, user, key, body)
    files = sorted(glob.glob(os.path.join(root, "**", "*周报*.docx"), recursive=True))
    reps = sorted((read_weekly(f) for f in files), key=lambda r: (r["date"], r["sub"]))
    latest = {}
    for r in reps:
        latest[r["sub"]] = r
    made = {"passed": 0, "ready": 0, "issue": 0, "skip": 0}
    get = lambda rid: one(conn, "SELECT * FROM conceal_records WHERE id=?", (rid,))  # noqa: E731
    for r in reps:
        src = f"据{r['sub']}第{r['week']}周生产周报（{r['date']}）“七、现场验收情况”"
        todo = [(x, "passed") for x in r["done"]]
        if r is latest.get(r["sub"]):
            todo += [(x, "ready") for x in r["planned"]]
        for item, state in todo:
            title = f"{'【周报回填】' if state == 'passed' else '【计划报检】'}{item}"[:60]
            if one(conn, "SELECT id FROM conceal_records WHERE project_id=? AND title=? AND inspection_date=?", (pid, title, r["date"].isoformat())):
                made["skip"] += 1
                continue
            v = conceal.create(conn, user, part_of(item), key, None, r["date"].isoformat(), title)
            conceal.set_fields(conn, user, get(v["id"]), {"content": {"value": item}})
            conceal.update_meta(conn, user, get(v["id"]), narration=f"{src}{'·本周完成验收' if state == 'passed' else '·下周计划报检'}：{item}")
            conceal.set_ready(conn, user, get(v["id"]), "")
            if state == "passed":
                _quiet(conceal.submit, conn, user, get(v["id"]), "")
                _quiet(conceal.record_result, conn, user, get(v["id"]), "passed",
                       f"{src}回填：本周完成验收。现场照片与监理签认单未入系统，待补。", r["date"].isoformat())
            made[state] += 1
        for prob, fix in r["issues"]:
            fid = findings.create(conn, pid, "quality", "reported", "medium", f"{prob}（{r['sub']}周报）",
                                  {"desc": prob, "rectify": fix, "source": f"{r['sub']}第{r['week']}周生产周报“九、质量问题及整改情况”",
                                   "reported_on": r["date"].isoformat()},
                                  fingerprint=f"wr-quality:{r['sub']}:{prob}", confirmed_by=user["id"])
            if fid:
                conn.execute("UPDATE findings SET status='rectifying', feedback_note=?, created_at=?, updated_at=? WHERE id=?",
                             (fix[:200], f"{r['date'].isoformat()}T18:00:00+01:00", f"{r['date'].isoformat()}T18:00:00+01:00", fid))
                made["issue"] += 1
    return [f"读周报 {len(reps)} 份（{reps[0]['date']}～{reps[-1]['date']}）" if reps else "没有找到周报",
            f"工序验收：本周完成验收 {made['passed']} 项（记为监理通过）、计划报检 {made['ready']} 项（已齐待报验），已有跳过 {made['skip']} 项",
            f"质量问题：{made['issue']} 条（整改中）"]


# ----------------------------------------------------------------------------- 3. 质控提醒（质量Agent）

def _owner(techs: list[dict], act: dict) -> dict | None:
    return next((t for t in techs if t["wbs_scope"] and p6.in_scope(act, t["wbs_scope"])), None)


def qc_in_progress(conn, pid: int, uid: int, limit: int = 20) -> int:
    """正在施工的施工类作业：派“施工中”质控提醒（与开工前提醒同一套质控点缓存，按指纹去重）。"""
    acts = [a for a in p6.current_activities(conn, pid)
            if a["code"].startswith("CON-") and not a["is_milestone"] and a["act_start"] and not a["act_finish"]][:limit]
    if not acts:
        return 0
    pts = site_agents.qc_points(conn, pid, [a["name"] for a in acts], uid)
    techs = all_(conn, "SELECT * FROM users WHERE project_id=? AND role='tech' AND active=1", (pid,))
    n = 0
    for a in acts:
        items = [p for p in pts.get(a["name"], []) if p["stage"] == "施工中"]
        if not items:
            continue
        owner = _owner(techs, a)
        fid = findings.create(conn, pid, "quality", "qc_reminder", "info", f"{a['code']} {a['name']} 正在施工：请按施工中质控点检查并留存记录",
                              {"points": items, "act_start": a["act_start"], "stage": "施工中"}, activity_code=a["code"],
                              fingerprint=f"qc:{a['code']}:施工中", assignee_id=owner["id"] if owner else None, due_days=7)
        n += 1 if fid else 0
    return n


# ----------------------------------------------------------------------------- 4. 隐蔽验收样例（资料Agent）

def conceal_samples(conn, pid: int, user: dict, ai: bool) -> list[str]:
    out = []
    for part, code, key, refs in CONCEAL_SAMPLES:
        tpl = conceal.get_template(conn, pid, key)
        title = f"{TAG}{part} {tpl['name']}"
        if one(conn, "SELECT id FROM conceal_records WHERE project_id=? AND part=? AND template_key=?", (pid, part, key)):
            out.append(f"{part} {tpl['name']} 已有记录，跳过")
            continue
        notes = []
        for nid, head in refs:
            n = one(conn, "SELECT id, note_date, text, media_json FROM notes WHERE id=? AND project_id=?", (nid, pid))
            if n and n["text"].startswith(head):
                notes.append(n)
        if not notes:
            out.append(f"{part} {tpl['name']} 跳过：随手记对不上")
            continue
        day = max(n["note_date"] for n in notes)
        mids = [m for n in notes for m in loads(n["media_json"], [])][:MAX_PHOTOS]
        if code and not conceal._act(conn, pid, code):
            code = None
        v = conceal.create(conn, user, part, key, code, day, title)
        row = one(conn, "SELECT * FROM conceal_records WHERE id=?", (v["id"],))
        narr = "随手记原文（技术员拍照时的描述）：" + "；".join(f"{n['note_date']} {n['text']}" for n in notes)
        conceal.update_meta(conn, user, row, narration=narr)
        got = 0
        if mids:
            try:
                got = len(conceal.attach_existing(conn, user, one(conn, "SELECT * FROM conceal_records WHERE id=?", (row["id"],)), mids, None)["photos"])
            except conceal.ConcealError as exc:
                out.append(f"   照片未引用：{exc.msg}")
        if ai:
            try:
                conceal.analyze(conn, user, one(conn, "SELECT * FROM conceal_records WHERE id=?", (row["id"],)))
            except conceal.ConcealError as exc:
                out.append(f"   资料Agent 未整理：{exc.msg}")
        out.append(f"{part} → {tpl['name']}（草稿 #{v['id']}{'，关联 ' + code if code else ''}，验收日期 {day}，引用照片 {got} 张{'，资料Agent已归类' if ai else ''}）")
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--skip-ai", action="store_true", help="只回填真实资料，不调用模型")
    ap.add_argument("--weekly-dir", default="", help="一航五、四航三生产周报包的解压目录")
    args = ap.parse_args()
    init_db()
    conn = connect()
    proj = one(conn, "SELECT id FROM projects WHERE code=?", (CODE_P,))
    if not proj:
        sys.exit("库里没有 LOT1 项目，未做任何改动")
    pid = proj["id"]
    drafter = one(conn, "SELECT * FROM users WHERE project_id=? AND username=? AND role IN ('eng_sup','manager') AND active=1", (pid, DRAFTER))
    if not drafter:
        sys.exit(f"找不到回填账号 {DRAFTER}，未做任何改动")
    drafter = dict(drafter)
    print("一、产值（产值台账与年度计划表）")
    for line in backfill_output(conn, pid, drafter["id"]):
        print("  ", line)
    print("二、工序验收与质量问题（分包生产周报）")
    if args.weekly_dir:
        for line in backfill_weekly(conn, pid, drafter, args.weekly_dir):
            print("  ", line)
    else:
        print("   未给 --weekly-dir，跳过")
    if args.skip_ai:
        print("已按 --skip-ai 跳过 AI 生成部分")
        return
    print("三、工序质控提醒（质量Agent 生成）")
    print("   开工前（未来 14 天开工）新增", site_agents.quality_reminders(conn, pid, user_id=drafter["id"], horizon=14), "条")
    print("   施工中（正在施工）新增", qc_in_progress(conn, pid, drafter["id"]), "条")
    print("四、隐蔽验收样例（资料Agent 起草，草稿待核实）")
    for line in conceal_samples(conn, pid, drafter, ai=True):
        print("  ", line)


if __name__ == "__main__":
    main()
