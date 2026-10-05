"""Value report renderers. All numeric inputs come from this report's frozen snapshot."""
import io
import json
import math
from decimal import Decimal, InvalidOperation
from xml.sax.saxutils import escape


def decimal_text(value):
    if value is None:
        return "未知"
    try:
        number = Decimal(str(value))
        return format(number, ",f") if number.is_finite() else "未知"
    except (InvalidOperation, ValueError):
        return "未知"


def amount_rows(value, weekly):
    labels = [("period", "本周已完成" if weekly else "本月已完成"),
        ("annual", f"{value['scope']['as_of'][:4]}年度已完成"), ("cumulative", "项目开累")]
    result = []
    for metric, label in labels:
        amounts = value[metric]["amounts"]
        if not amounts:
            result.append([label, "未提供", "未知", "未知", "没有已批准产值记录；无记录不等于零"])
        for row in amounts:
            result.append([label, row["currency"], decimal_text(row["amount"]),
                decimal_text(row["known_subtotal"]), "完整金额未知；未拆分或存在缺价" if row["amount"] is None else "完整金额可算"])
    return result


def notes(report, weekly):
    return [("管理说明", report.progress), ("下期事项", report.next_week_plan if weekly else report.next_month_plan)]


def limitations(value):
    result = ["内部产值；成本、支付和业主认证未接入。产值进度分母未配置，比例未知。",
        "物理进度独立计算；权重未配置不阻断产值主报。"]
    if value.get("opening_cutoff_date"):
        result.append(f"本版截至早于接入期初 {value['opening_cutoff_date']}；开累采用已有原期间汇总，未拆成逐日工程量。"
            if value['scope']['as_of'] < value['opening_cutoff_date'] else f"接入期初截至 {value['opening_cutoff_date']}；开累 = 期初 + 截点后净增量。")
    if value.get("overlap_entry_ids"):
        result.append(f"{len(value['overlap_entry_ids'])} 笔截点前实绩已单列，不重复加入期初。")
    history = value["period"].get("historical") or {}
    if history.get("overlapping_periods"):
        result.append(f"{len(history['overlapping_periods'])} 条原汇总跨过本次期间边界，未均摊；完整本期金额未知。")
    if history.get("source_conflicts"):
        result.append(f"{len(history['source_conflicts'])} 条原本期与开累差量存在冲突，原数保留，完整本期金额未知。")
    if value["period"].get("entries_without_price"):
        result.append(f"本期 {value['period']['entries_without_price']} 笔缺价或币种；已知小计与完整金额分开。")
    if value.get("data_gaps") or history.get("data_gaps"):
        result.append("原期间覆盖、年度分配或任务期初量存在缺口；未知未补零。")
    return result


def frozen_context(snapshot, current):
    """New versions use compilation-time names; legacy reports retain their old renderer."""
    frozen=(snapshot.get('value_report') or {}).get('report_context')
    if frozen is None: return current
    return {**current, **{key:frozen.get(key) or '' for key in ('project_name','project_code','workpoint_name')}}


def context_note(value):
    context=value.get('report_context')
    if context is None: return None
    return f"时区 {context.get('timezone') or '未配置'} · 来源环境 {context.get('source_mode') or '未知'} · 模板 {context['template_version']} · 计算 {context['metric_version']}"


def build_workbook(report, weekly, context):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter
    snapshot = report.ledger_snapshot
    value = snapshot["value_report"]
    context = frozen_context(snapshot, context)
    wb = Workbook()
    ws = wb.active
    ws.title = "产值主报"
    ws.append(["产值周报" if weekly else "产值月报"])
    ws.append(["项目", context["project_name"], "范围", context["workpoint_name"] or "项目汇总"])
    ws.append(["发生日期范围", value["scope"]["start_date"], "截至", value["scope"]["as_of"]])
    ws.append(["事实截点 UTC", value["scope"]["fact_cutoff"], "版本", report.revision_number])
    ws.append(["报告编号", str(report.id), "状态", report.status.value if hasattr(report.status, "value") else str(report.status)])
    ws.append([])
    ws.append(["统计项", "币种", "完整金额", "已知小计", "口径"])
    for row in amount_rows(value, weekly):
        ws.append(row)
    ws.append([])
    for label, body in notes(report, weekly):
        ws.append([label, body or "未填写（可选）"])
        ws.merge_cells(start_row=ws.max_row, start_column=2, end_row=ws.max_row, end_column=5)
    ws.append([])
    for text in limitations(value):
        ws.append(["口径说明", text]); ws.merge_cells(start_row=ws.max_row, start_column=2, end_row=ws.max_row, end_column=5)
    if context_note(value):
        ws.append(['编制时口径',context_note(value)]);ws.merge_cells(start_row=ws.max_row,start_column=2,end_row=ws.max_row,end_column=5)
    # Secondary material remains separate from the short value report.
    secondary = wb.create_sheet("期间对账")
    secondary.append(["统计窗", "开始", "截至", "币种", "完整金额", "已知小计"])
    for key, label in [("period", "本期"), ("previous_period", "前一等长日期窗（参考）")]:
        stats = value[key]
        for row in stats["amounts"]:
            secondary.append([label, stats["start_date"], stats["end_date"], row["currency"], row["amount"] if row["amount"] is not None else "未知", row["known_subtotal"]])
        history = stats.get("historical") or {}
        for kind in ("overlapping_periods", "source_conflicts", "data_gaps"):
            for row in history.get(kind, []):
                secondary.append([label, kind, json.dumps(row, ensure_ascii=False, sort_keys=True)])
    quantity = wb.create_sheet("工程量明细")
    quantity.append(["范围", "任务", "指标", "单位", "本期净量", "期初量", "截点后净增", "开累量", "来源"])
    for row in value["period"].get("actuals", []):
        quantity.append(["本期", row.get("work_task_name") or row["work_task_id"], row["metric_code"], row["unit"], row["net_quantity"], None, None, None, row["source_kind"]])
    for row in (value.get("opening") or {}).get("quantity_totals", []):
        actual_only = (value.get("opening") or {}).get("basis") == "actual_entries"
        quantity.append(["开累", row["work_task_id"], row["metric_code"], row["unit"], None,
            row.get("opening_quantity") if row.get("opening_quantity") is not None else "未知",
            row.get("net_increment", row.get("net_quantity")), row.get("net_quantity") if actual_only else row.get("cumulative_quantity") if row.get("cumulative_quantity") is not None else "未知", row.get("source_kind")])
    physical = wb.create_sheet("物理进度")
    physical.append(["口径", "值"])
    progress = snapshot.get("physical_progress") or {}
    for key, label in [("as_of", "实际发生截至"), ("actual_percent", "实际%"), ("coverage_percent", "权重覆盖%"),
        ("comparison_as_of", "同日比较截至"), ("comparison_actual_percent", "同日实际%"), ("planned_percent", "同日计划%"), ("gap_pp", "偏差百分点")]:
        physical.append([label, progress.get(key) if progress.get(key) is not None else "未知"])
    physical.append(["权重版本", json.dumps(progress.get("basis"), ensure_ascii=False)])
    physical.append(["限制", "缺权重不影响产值主报；不以价格作为物理权重。"])
    resources = wb.create_sheet("可选资源观察")
    resources.append(["日期", "日报来源", "作者", "版本", "观察人数", "人员原文", "观察台数", "机械原文", "材料原文"])
    observations = snapshot.get("resource_observations") or {}
    for row in observations.get("records", []):
        resources.append([row["date"], row["daily_log_id"], row.get("author_id"), row.get("version"),
            row["personnel_count"] if row["personnel_count"] is not None else "未提供", row["personnel_text"],
            row["machinery_count"] if row["machinery_count"] is not None else "未提供", row["machinery_text"], row["materials_text"]])
    resources.append(["口径", observations.get("basis") or "资源未提供；未知不补零。"])
    optional = wb.create_sheet("补充说明")
    for key, label in [("personnel_summary", "人员"), ("machinery_summary", "机械"), ("materials_summary", "材料"), ("issues_summary", "问题")]:
        if getattr(report, key, None):
            optional.append([label, getattr(report, key)])
    field_notes = snapshot.get('field_notes') or {}
    if any(field_notes.get(group) for group in FIELD_NOTE_LABELS):
        field = wb.create_sheet('现场文字与线索')
        field.append(['分类', '发生日/检查受理日', '人员文字/模型待核观察', '来源性质', '原记录/运行', '冻结版本/决策', '已登记问题', '办理说明'])
        field.append(['口径', field_notes.get('basis')])
        for group, label in FIELD_NOTE_LABELS.items():
            for row in field_notes.get(group, []):
                field.append([label, row.get('occurrence_date') or row.get('received_date'), row['text'], row.get('source_kind'),
                    row.get('record_id') or row.get('run_id'), row.get('capture_revision_id') or row.get('decision_id'),
                    row.get('issue_id'), json.dumps(row.get('disposition'), ensure_ascii=False) if row.get('disposition') else row.get('reason')])
    sources = wb.create_sheet("冻结来源")
    sources.append(["来源类型", "来源编号", "冻结SHA256", "完整数据"])
    for row in snapshot.get("records", []):
        sources.append([row["source_kind"], row["source_id"], row["content_sha256"], "ZIP内sources.json / ledger.json"])
    sources.append(["报告快照SHA256", snapshot.get("content_sha256")])
    sources.append(["产值快照SHA256", value.get("content_sha256")])
    thin = Side(style="thin", color="D0D7DE")
    for sheet in wb:
        sheet.freeze_panes = "A2" if sheet != ws else "A8"
        sheet.sheet_properties.pageSetUpPr.fitToPage = True
        sheet.page_setup.orientation = "landscape" if sheet != ws else "portrait"
        sheet.page_setup.paperSize = sheet.PAPERSIZE_A4
        sheet.page_setup.fitToWidth = 1; sheet.page_setup.fitToHeight = 0
        for col in range(1, sheet.max_column + 1):
            sheet.column_dimensions[get_column_letter(col)].width = (38 if col > 2 else 22) if sheet != ws else [22, 24, 22, 22, 40][col - 1]
        for row in sheet:
            max_lines = 1
            for cell in row:
                if isinstance(cell.value, str):
                    cell.data_type = "s"  # source/user text must never become an Excel formula
                    max_lines = max(max_lines, sum(max(1, math.ceil(len(line) / 42)) for line in cell.value.splitlines()))
                cell.font = Font(name="Microsoft YaHei", size=10)
                cell.alignment = Alignment(vertical="top", wrap_text=True)
                cell.border = Border(bottom=thin)
            sheet.row_dimensions[row[0].row].height = min(409, max(22, max_lines * 15))
        for row_number in ([1, 7] if sheet == ws else [1]):
            for cell in sheet[row_number]:
                cell.font = Font(name="Microsoft YaHei", size=11, bold=True, color="FFFFFF")
                cell.fill = PatternFill("solid", fgColor="1565A0")
    output = io.BytesIO(); wb.save(output)
    return output.getvalue()


def build_pdf(report, weekly, context, font_name):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
    value = report.ledger_snapshot["value_report"]
    context = frozen_context(report.ledger_snapshot, context)
    output = io.BytesIO()
    doc = SimpleDocTemplate(output, pagesize=A4, leftMargin=18*mm, rightMargin=18*mm, topMargin=16*mm, bottomMargin=16*mm)
    body = ParagraphStyle("ValueBody", fontName=font_name, fontSize=10, leading=15, wordWrap="CJK", spaceAfter=6)
    title = ParagraphStyle("ValueTitle", parent=body, fontSize=16, leading=23, spaceAfter=12)
    small = ParagraphStyle("ValueSmall", parent=body, fontSize=8, leading=12)
    p = lambda text, style=body: Paragraph(escape(str(text)).replace("\n", "<br/>"), style)
    elements = [p("产值周报" if weekly else "产值月报", title), p(context["project_name"]),
        p(f"范围：{context['workpoint_name'] or '项目汇总'} · 发生日期 {value['scope']['start_date']} 至 {value['scope']['as_of']}"),
        p(f"事实截点：{value['scope']['fact_cutoff']} UTC · 版本 {report.revision_number}", small)]
    rows = [["统计项", "币种", "完整金额", "已知小计"]] + [row[:4] for row in amount_rows(value, weekly)]
    table = Table([[p(cell, small) for cell in row] for row in rows], colWidths=[47*mm, 24*mm, 49*mm, 49*mm], repeatRows=1, hAlign="LEFT")
    table.setStyle(TableStyle([("BACKGROUND", (0,0), (-1,0), colors.HexColor("#EAF2F9")),
        ("BOX", (0,0), (-1,-1), .5, colors.HexColor("#D0D7DE")), ("INNERGRID", (0,0), (-1,-1), .4, colors.HexColor("#D0D7DE")),
        ("VALIGN", (0,0), (-1,-1), "TOP"), ("TOPPADDING", (0,0), (-1,-1), 7), ("BOTTOMPADDING", (0,0), (-1,-1), 7)]))
    elements += [table, Spacer(1, 10)]
    for label, text in notes(report, weekly):
        if text:
            elements += [p(label), p(text)]
    elements += [Spacer(1, 5), p("统计口径", body)]
    elements += [p(text, small) for text in limitations(value)]
    if context_note(value): elements.append(p(context_note(value),small))
    elements += [p("工程量、物理进度、可选资源、现场文字与待核线索及逐条冻结来源可在同版本Excel或ZIP中下钻。照片可选；未提供照片不阻断交付。", small),
        p(f"报告编号：{report.id}\n产值快照 SHA256：{value.get('content_sha256', '未提供')}", small)]
    def footer(canvas, document):
        canvas.setFont(font_name, 8)
        canvas.drawString(18*mm, 10*mm, f"内部产值 · 版本 {report.revision_number}")
        canvas.drawRightString(192*mm, 10*mm, f"第 {document.page} 页")
    doc.build(elements, onFirstPage=footer, onLaterPages=footer)
    return output.getvalue()


FIELD_NOTE_LABELS = {'activity_notes': '已受理人员文字（非批准工程量）',
    'pending_text_clues': '待核文字线索（未登记问题）', 'registered_text_clues': '已人工登记的文字线索（非销项结论）',
    'not_registered_text_clues': '人工不登记的文字线索（非安全结论）', 'pending_image_clues': '待核图像观察（非安全结论）',
    'registered_image_clues': '已人工登记的图像线索（非销项结论）', 'not_registered_image_clues': '人工不登记的图像观察（非安全结论）'}
