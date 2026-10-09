"""莱基疏港路 LOT1 资料回填（2026-10-09，可重复执行，只对 LOT1 项目生效）。

先用现有真实资料回填，没有现成资料的才让系统里的 Agent 生成，生成物一律是“待核实”的草稿/提醒：
1. 产值计划（真实资料）：合同额与两周基准/更新产值计划，取自《莱基疏港路项目最新周报》LOT1 部分；
2. 工序验收（质量Agent 生成）：未来 14 天将开工作业的开工前质控提醒 + 正在施工作业的施工中质控提醒；
3. 隐蔽验收（资料Agent 起草）：只挑技术员随手记里已有现场照片、能对上工序的部位（涵洞基坑、钢筋、模板等），起草验收记录草稿，
   引用这些照片、附随手记原文，让资料Agent归类照片；实测值、设计值、监理意见一律留空待现场补录，标题带“AI样例·待核实”。
不生成：例会纪要、材料批次与复试、浇筑与试块、合同条款、周报（LOT1 没有已提交日志）——没有现成资料，生成即编造。

用法（先在库副本上跑，确认后再由 RJ 授权对正式库执行）：
    ZB_DATA_DIR=<数据目录> python tools/lot1_backfill.py [--skip-ai]
--skip-ai：只做第 1 步（不调用模型）。
"""
from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.db import all_, connect, init_db, insert, loads, one  # noqa: E402
from app.services import conceal, findings, p6, site_agents  # noqa: E402
from app.services import output  # noqa: E402

CODE_P = "CHEC/NG/2025/006"
REPORT = "《莱基疏港路项目最新周报》（系统配置信息/试点项目配置信息/莱基疏港路LOT1，LOT1 部分）"
CONTRACT_USD = 249_000_000            # 周报 4.9.1：LOT1 项目合同额 2.49 亿美元
# 周报 4.9.2/4.9.3：上周基准 202.95 万、更新 45 万；本周基准 174.8 万、更新 55 万。
# 周报未写日期；正文“预计 9.30 到莱基港”为将来时，推断“上周”= 09-21～09-27、“本周”= 09-28～10-04（待 RJ 核实）。
WEEK_PLANS = [("2026-09-21", 2_029_500, 450_000), ("2026-09-28", 1_748_000, 550_000)]
PLAN_NOTE = "基准/更新产值计划取自项目周报；周次按正文推断，待核实"
PLAN_SOURCE = f"合同额与 09-21、09-28 两周基准/更新产值计划取自{REPORT}；周次按正文“预计9.30到莱基港”推断，待核实"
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
DRAFTER = "bairuijin2"   # 以 RJ 本人的工程主管账号起草（不挂在没做这件事的同事名下）
TAG = "【AI样例·待核实】"
MAX_PHOTOS = 6


def backfill_plan(conn, pid: int, uid: int) -> list[str]:
    out = []
    output.save_plan_config(conn, pid, uid, CONTRACT_USD, source=PLAN_SOURCE)
    out.append(f"合同额 {CONTRACT_USD:,} USD")
    for wk, base, plan in WEEK_PLANS:
        n = conn.execute("UPDATE output_records SET baseline=?, planned=?, note=? WHERE project_id=? AND period_start=? AND source='record'",
                         (base, plan, PLAN_NOTE, pid, wk)).rowcount
        if not n:
            end = date.fromordinal(date.fromisoformat(wk).toordinal() + 6).isoformat()
            insert(conn, "output_records", {"project_id": pid, "period_start": wk, "period_end": end, "baseline": base, "planned": plan,
                                            "actual": None, "currency": "USD", "source": "record", "note": PLAN_NOTE})
        out.append(f"{wk} 周 基准 {base:,} / 更新 {plan:,}")
    return out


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
    args = ap.parse_args()
    init_db()
    conn = connect()
    proj = one(conn, "SELECT id FROM projects WHERE code=?", (CODE_P,))
    if not proj:
        sys.exit("库里没有 LOT1 项目，未做任何改动")
    pid = proj["id"]
    eng = one(conn, "SELECT * FROM users WHERE project_id=? AND username='liuchang' AND role='eng_sup'", (pid,))
    if not eng:
        sys.exit("找不到 LOT1 工程主管账号 liuchang，未做任何改动")
    eng = dict(eng)
    drafter = one(conn, "SELECT * FROM users WHERE project_id=? AND username=? AND role IN ('eng_sup','manager') AND active=1", (pid, DRAFTER))
    print("一、产值计划（真实资料，取自项目周报）")
    for line in backfill_plan(conn, pid, eng["id"]):
        print("  ", line)
    if args.skip_ai:
        print("已按 --skip-ai 跳过 AI 生成部分")
        return
    print("二、工序验收（质量Agent 生成质控提醒）")
    print("   开工前（未来 14 天开工）新增", site_agents.quality_reminders(conn, pid, user_id=eng["id"], horizon=14), "条")
    print("   施工中（正在施工）新增", qc_in_progress(conn, pid, eng["id"]), "条")
    print("三、隐蔽验收（资料Agent 起草，草稿待核实）")
    if not drafter:
        print("   跳过：找不到起草账号", DRAFTER)
        return
    for line in conceal_samples(conn, pid, dict(drafter), ai=True):
        print("  ", line)


if __name__ == "__main__":
    main()
