"""周产值对账服务 —— 每周 BOQ 产值核算的自动化。

## 为什么单独做一个服务

项目经理（用户本人）**每周的真实工作**是对着日报核算本周产值：
每个分项本周干了多少 × 合同单价 = 本周产值，再叠上累计完成 vs 合同量看形象进度，
最后按章节（BILL）/分包汇总给例会。此前系统只有"合同产值 + 已完成产值"两个静态数，
**做不了按周对账** —— 这块活就还得手工干，系统只是"记录工具"。

## 口径（必须与全系统一致）

- **只认已审核（submitted）的日报** —— 与驾驶舱、数据资产同一口径，
  未复核的数据绝不入产值账（宁可少算，不可虚增）。
- 本周产值 = Σ(日报 daily_output_value)。日报创建时该值已按 工程量×单价 写入，
  这里直接汇总，**不重复用单价再乘一遍**（避免数量 × 单价与日报值不一致时的两套账）。
- 累计完成 = 全部时间已审核日报之和；合同口径取分项上的合同量/合同产值。
- 达成率分母是**本周计划**（weekly_plan_tasks），无计划的分项如实标"无计划"，
  不拿 0 当分母装出 0% 的达成率。
"""
from datetime import date as date_type, timedelta
from typing import Optional

from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.daily_log import DailyLog
from app.models.production_plan import WeeklyPlanTask
from app.models.workpoint import Workpoint


async def weekly_value_summary(
    db: AsyncSession,
    project_id: str,
    week_start: date_type,
) -> dict:
    """一周产值对账：分项明细 + 章节汇总 + 总计。"""
    week_end = week_start + timedelta(days=6)

    # ---- 1) 本周完成量/产值（按分项聚合，只认已审核）----
    week_rows = (await db.execute(
        select(
            DailyLog.workpoint_id,
            func.sum(DailyLog.quantity_done).label("qty"),
            func.sum(DailyLog.daily_output_value).label("value"),
            func.count(DailyLog.id).label("logs"),
        )
        .where(
            DailyLog.project_id == project_id,
            # ⚠️ 口径必须与全系统一致：产值只认 output_value_published_at（审批通过时自动写入）。
            # 驾驶舱/看板/报表/产值页全部用它；这里若改用 status==submitted，
            # 遇到"状态已到但无发布标记"的历史数据就会算出两套账 —— 演示时数字对不上是致命的。
            DailyLog.output_value_published_at.isnot(None),
            DailyLog.date >= week_start,
            DailyLog.date <= week_end,
            DailyLog.quantity_done.isnot(None),
        )
        .group_by(DailyLog.workpoint_id)
    )).all()
    week_map = {str(r.workpoint_id): r for r in week_rows}

    # ---- 2) 累计完成量/产值（全部时间，已审核）----
    total_rows = (await db.execute(
        select(
            DailyLog.workpoint_id,
            func.sum(DailyLog.quantity_done).label("qty"),
            func.sum(DailyLog.daily_output_value).label("value"),
        )
        .where(
            DailyLog.project_id == project_id,
            DailyLog.output_value_published_at.isnot(None),
            DailyLog.quantity_done.isnot(None),
        )
        .group_by(DailyLog.workpoint_id)
    )).all()
    total_map = {str(r.workpoint_id): r for r in total_rows}

    # ---- 3) 本周计划（按分项聚合）----
    plan_rows = (await db.execute(
        select(
            WeeklyPlanTask.workpoint_id,
            func.sum(WeeklyPlanTask.target_quantity).label("planned_qty"),
            func.sum(WeeklyPlanTask.target_output_value).label("planned_value"),
        )
        .where(
            WeeklyPlanTask.project_id == project_id,
            WeeklyPlanTask.week_start == week_start,
        )
        .group_by(WeeklyPlanTask.workpoint_id)
    )).all()
    plan_map = {str(r.workpoint_id): r for r in plan_rows}

    # ---- 4) 分项 + 章节归属（parent 链向上找根；BOQ 树只有 2~3 层，内存映射足够）----
    wp_rows = (await db.execute(
        select(Workpoint.id, Workpoint.name, Workpoint.parent_id,
               Workpoint.quantity_value, Workpoint.quantity_unit,
               Workpoint.unit_price, Workpoint.output_value)
        .where(Workpoint.project_id == project_id)
    )).all()
    wp_info = {str(r.id): r for r in wp_rows}

    def root_name(wp_id: str) -> Optional[str]:
        """所属章节（顶层节点名，如 BILL NO.5）。独立分项无章节。"""
        seen = set()
        current = wp_info.get(wp_id)
        parent_id = current.parent_id if current else None
        while parent_id:
            key = str(parent_id)
            if key in seen:
                break
            seen.add(key)
            node = wp_info.get(key)
            if not node:
                break
            if node.parent_id is None:
                return node.name
            parent_id = node.parent_id
        return None

    items = []
    # wp_rows 是 Row 列表（.all()），wp_info 才是映射 —— 这里逐行迭代
    for info in wp_rows:
        key = str(info.id)
        if info.unit_price is None and info.output_value is None and key not in week_map and key not in plan_map:
            # 与产值无关的节点（无单价、本周无量、无计划）不进对账单，避免 602 行清单噪音
            continue
        w = week_map.get(key)
        t = total_map.get(key)
        p = plan_map.get(key)
        week_qty = float(w.qty) if w and w.qty is not None else None
        week_value = float(w.value) if w and w.value is not None else 0.0
        total_qty = float(t.qty) if t and t.qty is not None else None
        total_value = float(t.value) if t and t.value is not None else 0.0
        contract_qty = float(info.quantity_value) if info.quantity_value is not None else None
        contract_value = float(info.output_value) if info.output_value is not None else None
        planned_qty = float(p.planned_qty) if p and p.planned_qty is not None else None
        planned_value = float(p.planned_value) if p and p.planned_value is not None else None

        # 累计完成占合同：两个口径都有才算，缺一边就如实置空，不造 0%
        percent = round(total_value / contract_value * 100, 1) \
            if contract_value and contract_value > 0 and total_value is not None else None

        items.append({
            "workpoint_id": key,
            "name": info.name,
            "chapter": root_name(key),
            "unit": info.quantity_unit,
            "unit_price": float(info.unit_price) if info.unit_price is not None else None,
            "week_planned_qty": planned_qty,
            "week_planned_value": planned_value,
            "week_qty": week_qty,
            "week_value": week_value,
            "total_qty": total_qty,
            "total_value": total_value,
            "contract_qty": contract_qty,
            "contract_value": contract_value,
            "percent": percent,
            "daily_log_count": int(w.logs) if w else 0,
        })

    # 本周有量或有计划的排前，其余按合同产值降序 —— 对账单要一眼看到"本周在干的"
    items.sort(key=lambda x: (
        -(1 if (x["week_qty"] or x["week_planned_qty"]) else 0),
        -(x["contract_value"] or 0),
    ))

    # ---- 5) 章节汇总 ----
    chapters: dict = {}
    for it in items:
        ch = it["chapter"] or "（未归章节）"
        agg = chapters.setdefault(ch, {"week_value": 0.0, "total_value": 0.0, "contract_value": 0.0, "has_contract": False})
        agg["week_value"] += it["week_value"] or 0
        agg["total_value"] += it["total_value"] or 0
        if it["contract_value"]:
            agg["contract_value"] += it["contract_value"]
            agg["has_contract"] = True
    chapter_list = []
    for name, agg in chapters.items():
        chapter_list.append({
            "name": name,
            "week_value": round(agg["week_value"], 2),
            "total_value": round(agg["total_value"], 2),
            "contract_value": round(agg["contract_value"], 2) if agg["has_contract"] else None,
            "percent": round(agg["total_value"] / agg["contract_value"] * 100, 1)
            if agg["has_contract"] and agg["contract_value"] > 0 else None,
        })
    chapter_list.sort(key=lambda x: -x["week_value"])

    totals = {
        "week_planned_value": round(sum(i["week_planned_value"] or 0 for i in items), 2),
        "week_value": round(sum(i["week_value"] or 0 for i in items), 2),
        "total_value": round(sum(i["total_value"] or 0 for i in items), 2),
        "contract_value": round(sum(i["contract_value"] or 0 for i in items if i["contract_value"]), 2),
        "item_count": len(items),
        "log_count": sum(i["daily_log_count"] for i in items),
    }
    totals["week_rate"] = round(totals["week_value"] / totals["week_planned_value"] * 100, 1) \
        if totals["week_planned_value"] > 0 else None
    totals["percent"] = round(totals["total_value"] / totals["contract_value"] * 100, 1) \
        if totals["contract_value"] > 0 else None

    return {
        "week_start": week_start.isoformat(),
        "week_end": week_end.isoformat(),
        "items": items,
        "chapters": chapter_list,
        "totals": totals,
    }


def export_weekly_value_excel(data: dict) -> bytes:
    """周产值对账单 Excel —— 活表：产值列与合计行均为公式驱动。

    项目经理每周拿这张表去例会对账：现场可能微调某个完成量，
    公式驱动让改完量、产值与合计立刻重算，而不是一串死数字。
    """
    import io as _io
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    wb = Workbook()
    ws = wb.active
    ws.title = "周产值对账"

    head_fill = PatternFill("solid", fgColor="1565A0")
    head_font = Font(color="FFFFFF", bold=True, size=10)
    total_fill = PatternFill("solid", fgColor="EAF2F9")
    thin = Side(style="thin", color="D0D7DE")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    center = Alignment(horizontal="center", vertical="center", wrap_text=True)

    ws.merge_cells("A1:M1")
    ws["A1"] = f"周产值对账单（{data['week_start']} ~ {data['week_end']}）"
    ws["A1"].font = Font(bold=True, size=14)
    ws["A1"].alignment = Alignment(horizontal="center")
    ws.row_dimensions[1].height = 26

    headers = ["序号", "章节", "分项名称", "单位", "单价",
               "本周计划量", "本周完成量", "本周产值", "累计完成量",
               "累计产值", "合同量", "合同产值", "累计占合同"]
    for col, h in enumerate(headers, 1):
        cell = ws.cell(row=2, column=col, value=h)
        cell.fill, cell.font, cell.alignment, cell.border = head_fill, head_font, center, border
    ws.freeze_panes = "A3"

    r = 3
    first = r
    for idx, it in enumerate(data["items"], 1):
        vals = [idx, it["chapter"] or "", it["name"], it["unit"], it["unit_price"],
                it["week_planned_qty"], it["week_qty"], None,
                it["total_qty"], it["total_value"], it["contract_qty"], it["contract_value"], None]
        for col, v in enumerate(vals, 1):
            cell = ws.cell(row=r, column=col, value=v)
            cell.border = border
        # 活表核心：有量有价就给公式 =ROUND(量*单价,2)，现场改量即重算；
        # 缺单价（无价分项）如实回退系统汇总值，不装公式
        if it["week_qty"] is not None and it["unit_price"] is not None:
            ws.cell(row=r, column=8, value=f"=ROUND(G{r}*E{r},2)")
        else:
            ws.cell(row=r, column=8, value=it["week_value"] or 0)
        ws.cell(row=r, column=8).border = border
        pc = ws.cell(row=r, column=13, value=it["percent"] / 100 if it["percent"] is not None else None)
        pc.number_format = "0.0%"
        pc.border = border
        r += 1

    last = r - 1
    name_cell = ws.cell(row=r, column=3, value="合计")
    name_cell.font = Font(bold=True)
    for col in (6, 7, 8, 9, 10, 11, 12):
        letter = get_column_letter(col)
        cell = ws.cell(row=r, column=col, value=f"=SUM({letter}{first}:{letter}{last})")
        cell.font = Font(bold=True)
        cell.fill = total_fill
        cell.border = border
    tp = ws.cell(row=r, column=13, value=f"=IF(L{r}=0,\"\",J{r}/L{r})")
    tp.number_format = "0.0%"
    tp.font = Font(bold=True)
    tp.fill = total_fill
    tp.border = border
    for i, w in enumerate([5, 22, 40, 7, 9, 11, 11, 12, 11, 12, 11, 12, 11], 1):
        ws.column_dimensions[get_column_letter(i)].width = w

    ws2 = wb.create_sheet("章节汇总")
    for col, h in enumerate(["章节（BILL）", "本周产值", "累计产值", "合同产值", "累计占合同"], 1):
        cell = ws2.cell(row=1, column=col, value=h)
        cell.fill, cell.font, cell.alignment, cell.border = head_fill, head_font, center, border
    for ri, ch in enumerate(data["chapters"], 2):
        ws2.cell(row=ri, column=1, value=ch["name"]).border = border
        ws2.cell(row=ri, column=2, value=ch["week_value"]).border = border
        ws2.cell(row=ri, column=3, value=ch["total_value"]).border = border
        ws2.cell(row=ri, column=4, value=ch["contract_value"]).border = border
        pc = ws2.cell(row=ri, column=5, value=ch["percent"] / 100 if ch["percent"] is not None else None)
        pc.number_format = "0.0%"
        pc.border = border
    for i, w in enumerate([34, 14, 14, 14, 12], 1):
        ws2.column_dimensions[get_column_letter(i)].width = w

    output = _io.BytesIO()
    wb.save(output)
    return output.getvalue()
