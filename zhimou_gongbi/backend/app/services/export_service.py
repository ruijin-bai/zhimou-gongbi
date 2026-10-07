"""ExportService — PDF/Excel/ZIP 导出"""
import io
import os
import zipfile
import json
import logging
from typing import Optional
from datetime import date, datetime, time
from xml.sax.saxutils import escape as xml_escape

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.exceptions import NotFoundException
from app.core.upload_paths import upload_reference_path
from app.models.daily_log import DailyLog, DailyLogImage
from app.models.report import WeeklyReport, MonthlyReport
from app.models.image import SiteImage
from app.models.issue import Issue

logger = logging.getLogger(__name__)


def _report_number(value):
    return "未知" if value is None else f"{value:,.2f}"


def _report_currency(report):
    amounts = (report.ledger_snapshot or {}).get("period", {}).get("amounts", [])
    return amounts[0]["currency"] if len(amounts) == 1 else "币种分组见明细" if amounts else "币种未记录"


class ExportService:
    """导出服务"""

    @staticmethod
    async def export_daily_log_excel(log_id: str, db: AsyncSession) -> bytes:
        """导出日报为 Excel"""
        from openpyxl import Workbook

        result = await db.execute(
            select(DailyLog)
            .options(selectinload(DailyLog.images).selectinload(DailyLogImage.image))
            .where(DailyLog.id == log_id)
        )
        log = result.scalar_one_or_none()
        if not log:
            raise NotFoundException("日报不存在")

        wb = Workbook()
        ws = wb.active
        ws.title = "施工日报"

        # 标题行
        ws.append(["施工日报", f"日期: {log.date}"])
        ws.append([])

        # 8 栏目
        sections = [
            ("天气", log.weather or ""),
            ("施工部位", log.construction_part or ""),
            ("工序内容", log.process or ""),
            ("人员投入", log.personnel or ""),
            ("机械投入", log.machinery or ""),
            ("材料使用", log.materials or ""),
            ("完成情况", log.completion or ""),
            ("现场问题", log.issues or ""),
            ("次日计划", log.next_day_plan or ""),
        ]

        for label, value in sections:
            ws.append([label, value])

        ws.append([])
        ws.append(["绑定影像"])
        ws.append(["序号", "文件名", "采集时间", "识别状态"])
        for idx, assoc in enumerate(log.images, 1):
            img = assoc.image
            ws.append([
                idx,
                img.original_filename or "",
                img.capture_time.isoformat() if img.capture_time else "",
                img.recognition_status.value if img.recognition_status else "pending",
            ])

        # 保存到字节流
        output = io.BytesIO()
        wb.save(output)
        return output.getvalue()

    @staticmethod
    async def export_daily_log_pdf(log_id: str, db: AsyncSession) -> bytes:
        """导出日报为 PDF"""
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
        from reportlab.lib.units import mm
        from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
        from reportlab.lib import colors

        font_name = ExportService._resolve_chinese_font()

        result = await db.execute(
            select(DailyLog)
            .options(selectinload(DailyLog.images).selectinload(DailyLogImage.image))
            .where(DailyLog.id == log_id)
        )
        log = result.scalar_one_or_none()
        if not log:
            raise NotFoundException("日报不存在")

        output = io.BytesIO()
        doc = SimpleDocTemplate(output, pagesize=A4, topMargin=18*mm, bottomMargin=18*mm)
        styles = getSampleStyleSheet()
        section_style = ParagraphStyle("Section", parent=styles["Normal"], fontName=font_name, fontSize=12, spaceAfter=6)
        content_style = ParagraphStyle("Content", parent=styles["Normal"], fontName=font_name, fontSize=10, spaceAfter=10, leftIndent=10)

        ctx = await _get_report_context(db, log.project_id, log.workpoint_id)

        elements = []
        _add_doc_header(elements, f"施 工 日 报", f"日期：{log.date}", ctx, styles, font_name)

        # 结构化关键数据（技术员填写的数字，交工资料需要）
        if any([log.personnel_count, log.machinery_count, log.quantity_done, log.daily_output_value]):
            _add_summary_table(elements, [
                ["现场人数", f"{log.personnel_count or 0} 人", "机械台数", f"{log.machinery_count or 0} 台"],
                ["完成工程量", f"{log.quantity_done or 0} {log.quantity_unit or ''}", "当日产值", f"{log.daily_output_value or 0} 元"],
            ], styles, font_name)

        sections = [
            ("天气", log.weather),
            ("施工部位", log.construction_part),
            ("工序内容", log.process),
            ("人员投入", log.personnel),
            ("机械投入", log.machinery),
            ("材料使用", log.materials),
            ("完成情况", log.completion),
            ("现场问题", log.issues),
            ("次日计划", log.next_day_plan),
        ]

        for label, value in sections:
            # 安全防护：所有动态文本经 XML 转义，避免 reportlab 解析注入/DoS
            elements.append(Paragraph(f"<b>{xml_escape(label)}:</b> {xml_escape(value or '-')}", section_style))

        # 签字栏（编制/复核/批准 三级签名，尽量填真实姓名）
        from app.models.user import User
        uid_map = [u for u in (await db.execute(select(User).where(User.id.in_([u for u in [log.created_by, log.submitted_by, log.approved_by] if u])))).scalars().all()]
        name_of = {str(u.id): (u.full_name or u.username) for u in uid_map}
        _add_signatures(elements, styles, font_name, names={
            "compiler": name_of.get(str(log.created_by), ""),
            "reviewer": name_of.get(str(log.submitted_by), "") if log.submitted_by else "",
            "approver": name_of.get(str(log.approved_by), "") if log.approved_by else "",
        })

        doc.build(elements)
        return output.getvalue()

    @staticmethod
    async def export_weekly_report_excel(report_id: str, db: AsyncSession) -> bytes:
        """导出周报为 Excel（多页签：报表正文 / 分项明细 / 问题台账 / 影像证据）"""
        report = (await db.execute(select(WeeklyReport).where(WeeklyReport.id == report_id))).scalar_one_or_none()
        if not report:
            raise NotFoundException("周报不存在")
        return await ExportService._build_report_workbook(report, True, db)

    @staticmethod
    async def export_monthly_report_excel(report_id: str, db: AsyncSession) -> bytes:
        """导出月报为 Excel（结构同周报）"""
        report = (await db.execute(select(MonthlyReport).where(MonthlyReport.id == report_id))).scalar_one_or_none()
        if not report:
            raise NotFoundException("月报不存在")
        return await ExportService._build_report_workbook(report, False, db)

    @staticmethod
    async def _build_report_workbook(report, is_weekly: bool, db: AsyncSession) -> bytes:
        """按新报表结构生成 Excel。

        旧导出只是一份日报流水账 + 空签字栏，资料员交不出去：没有计划对照、没有指标口径、
        没有缺报预警、没有问题清单、与影像完全脱钩。这里按报表页签逐项落纸。
        """
        from openpyxl import Workbook
        from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
        from openpyxl.utils import get_column_letter

        ctx = await _get_report_context(db, report.project_id, report.workpoint_id)
        period_label = "本周" if is_weekly else "本月"
        period_text = (
            f"{report.week_start} ~ {report.week_end}" if is_weekly else f"{report.month}"
        )

        title_font = Font(bold=True, size=14)
        head_font = Font(bold=True, size=11, color="FFFFFFFF")
        head_fill = PatternFill("solid", fgColor="FF1565A0")
        warn_font = Font(bold=True, color="FFC62828")
        thin = Side(style="thin", color="FFD0D7DE")
        border = Border(left=thin, right=thin, top=thin, bottom=thin)
        wrap = Alignment(wrap_text=True, vertical="top")

        wb = Workbook()

        # --- 页签1：报表正文 ---
        ws = wb.active
        ws.title = "报表"
        ws.append([f"施 工 {'周' if is_weekly else '月'} 报"])
        ws["A1"].font = title_font
        ws.append([f"工程名称：{ctx['project_name']}", f"项目编号：{ctx['project_code']}"])
        scope = ctx["workpoint_name"] or "项目级汇总（全部分项）"
        ws.append([f"统计范围：{scope}", f"周期：{period_text}"])
        ws.append([])

        def section(title: str):
            ws.append([title])
            row = ws.max_row
            ws.cell(row=row, column=1).font = head_font
            ws.cell(row=row, column=1).fill = head_fill
            for col in range(2, 5):
                ws.cell(row=row, column=col).fill = head_fill

        # 数据完整性
        section("一、数据完整性")
        missing = report.missing_dates or "[]"
        try:
            missing_list = json.loads(missing) if isinstance(missing, str) else list(missing or [])
        except (TypeError, ValueError):
            missing_list = []
        ws.append(["应报天数", report.expected_days or 0, "实报天数", report.reported_days or 0])
        ws.append([
            "缺报天数", len(missing_list),
            "缺报日期", "、".join(missing_list) if missing_list else "无缺报",
        ])
        if missing_list:
            ws.cell(row=ws.max_row, column=4).font = warn_font
        ws.append(["说明", "缺报日期无日报，据此汇总的工程量、产值与完成度均不完整，须补报后再行上报或计量"])
        ws.append([])

        # 分项明细（项目级指标口径需要用到）
        breakdown = report.workpoint_breakdown
        try:
            breakdown = json.loads(breakdown) if isinstance(breakdown, str) else (breakdown or {})
        except (TypeError, ValueError):
            breakdown = {}

        # 核心指标
        section("二、核心指标（本期 / 累计 / 参照系）")
        start_pct, end_pct = report.completion_percent_start, report.completion_percent
        delta = None if start_pct is None or end_pct is None else end_pct - start_pct
        ws.append([
            "形象进度",
            f"{start_pct}% → {end_pct}%" if start_pct is not None and end_pct is not None else (f"{end_pct}%" if end_pct is not None else "-"),
            f"{period_label}推进", f"{'+' if (delta or 0) >= 0 else ''}{delta} pt" if delta is not None else "期初无日报记录，无法计算",
        ])
        unit = report.quantity_unit or ""
        is_project_level = not report.workpoint_id
        # 项目级量按单位分列（m³/根/m² 相加没有意义），且不计算占合同量/额比例
        if is_project_level:
            per_unit = {}
            for it in (breakdown.get("items") or []):
                if it.get("quantity") is None:
                    continue
                key = (it.get("unit") or "未标单位").strip()
                per_unit[key] = per_unit.get(key, 0.0) + float(it["quantity"])
            qty_text = " / ".join(f"{u} {v:,.2f}" for u, v in sorted(per_unit.items(), key=lambda kv: -kv[1])) or "-"
            if report.ledger_snapshot:
                qty_text = " / ".join(f"任务 {item['work_task_id']} / {item['source_kind']}：{item['net_quantity']} {item['unit']}"
                    for item in report.ledger_snapshot["period"]["actuals"]) or "未知"
            ws.append(["工程量", f"{period_label} {qty_text}", "口径", "多单位分列，不作跨单位合计"])
        else:
            ws.append([
                "工程量",
                f"{period_label} {report.total_quantity if report.total_quantity is not None else '-'} {unit}".strip(),
                "累计", f"{report.cumulative_quantity if report.cumulative_quantity is not None else '-'} {unit}".strip(),
            ])
        contract_qty = float(report.contract_quantity) if report.contract_quantity else None
        ws.append([
            "工程量占比",
            (f"{float(report.cumulative_quantity) / contract_qty * 100:.1f}%" if contract_qty and report.cumulative_quantity else "合同量未录入")
            if not is_project_level else "项目级不计算占比（各分项单位不同）",
            "合同工程量", (f"{contract_qty:,.2f} {unit}".strip() if contract_qty else "-") if not is_project_level else "-",
        ])
        ws.append([
            "产值",
            f"{period_label} {_report_number(report.total_output_value)} {_report_currency(report)}",
            "累计", f"{_report_number(report.cumulative_output_value)}（币种/来源见明细）",
        ])
        contract_value = float(report.contract_value) if report.contract_value else None
        ws.append([
            "产值占比",
            (f"{float(report.cumulative_output_value) / contract_value * 100:.1f}%" if contract_value and report.cumulative_output_value else "合同额未录入")
            if not is_project_level else "项目级不计算占比（合同额口径常不完整）",
            "合同产值", (f"¥{contract_value:,.2f}" if contract_value else "-") if not is_project_level else "-",
        ])
        ws.append(["人员投入合计", f"{report.total_person_days or 0} 人天", "机械台班合计", f"{report.total_machinery_days or 0} 个"])
        ws.append([])

        # 计划兑现
        section("三、计划兑现（计划 vs 实际）")
        if report.plan_status == "no_plan":
            ws.append(["未录入本期计划，无法评估完成情况（请先在「数据资产 → 计划兑现」录入计划量与计划产值）"])
        else:
            ws.append([
                "工程量计划完成率",
                f"{report.plan_quantity_rate}%" if report.plan_quantity_rate is not None else "-",
                "产值计划完成率",
                f"{report.plan_output_rate}%" if report.plan_output_rate is not None else "-",
            ])
            ws.append(["工序 / 分项", "计划量", "实际量", "完成率"])
            for col in range(1, 5):
                ws.cell(row=ws.max_row, column=col).font = head_font
                ws.cell(row=ws.max_row, column=col).fill = head_fill
            plan_items = report.plan_comparison
            try:
                plan_items = json.loads(plan_items) if isinstance(plan_items, str) else (plan_items or [])
            except (TypeError, ValueError):
                plan_items = []
            status_label = {"on_track": "达标", "at_risk": "预警", "behind": "滞后", "no_data": "无实际"}
            for item in plan_items:
                ws.append([
                    f"{item.get('task_name')}（{item.get('workpoint_name')}）",
                    f"{item.get('planned_quantity')} {item.get('unit') or ''}".strip(),
                    f"{item.get('actual_quantity')}" if item.get("actual_quantity") is not None else "-",
                    f"{item.get('completion_rate')}% {status_label.get(item.get('status'), '')}".strip()
                    if item.get("completion_rate") is not None else "-",
                ])
                ws.append([
                    "　偏差 / 责任人",
                    f"{item.get('variance_quantity')}",
                    "",
                    f"{item.get('owner_name') or '责任人未指定'}",
                ])
        ws.append([])

        # 影像证据
        section("四、影像证据")
        evidence = report.evidence
        try:
            evidence = json.loads(evidence) if isinstance(evidence, str) else (evidence or {})
        except (TypeError, ValueError):
            evidence = {}
        ws.append([
            "本期影像", f"{evidence.get('total_images', 0)} 张",
            "覆盖分项", f"{evidence.get('workpoint_count', 0)} 个",
        ])
        if evidence.get("missing_files"):
            ws.append(["注意", f"另有 {evidence['missing_files']} 条影像记录文件缺失，未能作为溯源证据"])
        for item in (evidence.get("items") or [])[:20]:
            ws.append([
                item.get("workpoint_name"),
                f"共 {item.get('count')} 张",
                f"首张 {item.get('first', {}).get('date') or '-'}",
                f"末张 {item.get('last', {}).get('date') or '-'}",
            ])
        ws.append(["影像文件", "见同目录影像包 ZIP 的 images/<分项>/ 目录，命名规则 <序号>_<拍摄日期>"])
        ws.append([])

        # 栏目正文
        section("五、报表正文")
        narrative = report.ai_narrative
        try:
            narrative = json.loads(narrative) if isinstance(narrative, str) else (narrative or {})
        except (TypeError, ValueError):
            narrative = {}
        if narrative.get("summary"):
            ws.append([f"AI {period_label}综述（模型生成，需人工核对）", narrative["summary"]])
        for label, value in [
            (f"{period_label}进度", report.progress),
            ("人员投入", report.personnel_summary),
            ("机械投入", report.machinery_summary),
            ("材料使用" if report.materials_kind != "quantity" else "工程量（日报「材料使用」栏填报）", report.materials_summary),
            ("问题汇总", report.issues_summary),
            ("下期计划", report.next_week_plan if is_weekly else report.next_month_plan),
        ]:
            ws.append([label, value or "-"])
            ws.cell(row=ws.max_row, column=2).alignment = wrap
        if narrative.get("risks"):
            ws.append(["AI 风险提示", "\n".join(f"· {r}" for r in narrative["risks"])])
            ws.cell(row=ws.max_row, column=2).alignment = wrap
        ws.append([])
        ws.append(["编制人：", "复核人：", "批准人："])
        ws.append(["日期：    年   月   日", "日期：    年   月   日", "日期：    年   月   日"])

        ws.column_dimensions["A"].width = 26
        ws.column_dimensions["B"].width = 52
        ws.column_dimensions["C"].width = 22
        ws.column_dimensions["D"].width = 34

        # --- 页签2：分项明细（项目级） ---
        items = breakdown.get("items") or []
        if items:
            ws2 = wb.create_sheet("分项明细")
            headers = ["分项", "状态", "日报天数", "人天", "台班", "本期工程量", "本期产值", "形象进度", "计划完成率", "责任人"]
            ws2.append(headers)
            for col in range(1, len(headers) + 1):
                ws2.cell(row=1, column=col).font = head_font
                ws2.cell(row=1, column=col).fill = head_fill
                ws2.cell(row=1, column=col).border = border
            sl = {"on_track": "达标", "at_risk": "预警", "behind": "滞后", "no_data": "无实际", "no_plan": "无计划"}
            for it in items:
                ws2.append([
                    it.get("name"), sl.get(it.get("status"), it.get("status")), it.get("log_days"),
                    it.get("person_days"), it.get("machinery_shifts"),
                    (f"{it.get('quantity')} {it.get('unit') or ''}".strip() if it.get("quantity") is not None else "-"),
                    it.get("output_value"),
                    f"{it.get('completion_percent')}%" if it.get("completion_percent") is not None else "-",
                    f"{it.get('plan_rate')}%" if it.get("plan_rate") is not None else "-",
                    it.get("owner_name") or "-",
                ])
                if it.get("status") in ("behind", "at_risk"):
                    ws2.cell(row=ws2.max_row, column=2).font = warn_font
            for col, width in zip("ABCDEFGHIJ", [28, 10, 10, 8, 8, 16, 14, 10, 12, 14]):
                ws2.column_dimensions[col].width = width

        # --- 页签3：问题台账 ---
        issues = report.issue_stats
        try:
            issues = json.loads(issues) if isinstance(issues, str) else (issues or {})
        except (TypeError, ValueError):
            issues = {}
        if issues:
            ws3 = wb.create_sheet("问题台账")
            ws3.append([
                f"本期新增 {issues.get('new_count', 0)} / 本期销项 {issues.get('closed_count', 0)} / "
                f"期末遗留 {issues.get('open_count', 0)}（逾期 {issues.get('overdue_count', 0)}）"
            ])
            ws3.append(["遗留问题", "风险等级", "责任单位", "状态", "已挂天数", "整改期限", "逾期天数"])
            for col in range(1, 8):
                ws3.cell(row=2, column=col).font = head_font
                ws3.cell(row=2, column=col).fill = head_fill
            for it in issues.get("items") or []:
                ws3.append([
                    it.get("title"), it.get("risk_level"), it.get("responsibility"),
                    it.get("status_label"), it.get("age_days"), it.get("deadline"), it.get("overdue_days") or 0,
                ])
            for col, width in zip("ABCDEFG", [42, 12, 16, 14, 10, 14, 10]):
                ws3.column_dimensions[col].width = width

        # --- 页签4：影像证据 ---
        if evidence.get("items"):
            ws4 = wb.create_sheet("影像证据")
            ws4.append(["分项", "张数", "首张日期", "首张文件", "末张日期", "末张文件"])
            for col in range(1, 7):
                ws4.cell(row=1, column=col).font = head_font
                ws4.cell(row=1, column=col).fill = head_fill
            for item in evidence["items"]:
                ws4.append([
                    item.get("workpoint_name"), item.get("count"),
                    item.get("first", {}).get("date"), item.get("first", {}).get("filename"),
                    item.get("last", {}).get("date"), item.get("last", {}).get("filename"),
                ])
            for col, width in zip("ABCDEF", [26, 8, 12, 32, 12, 32]):
                ws4.column_dimensions[col].width = width

        if report.ledger_snapshot:
            ledger_sheet = wb.create_sheet("账本分组")
            ledger_sheet.append(["口径", "施工任务", "计量项", "来源类型", "净数量", "单位", "币种", "金额", "缺价笔数"])
            for label, key in (("本期", "period"), ("累计", "cumulative"), ("上期", "previous_period")):
                stats = report.ledger_snapshot[key]
                for item in stats["actuals"]:
                    ledger_sheet.append([label, item["work_task_id"], item["metric_code"], item["source_kind"], item["net_quantity"], item["unit"]])
                for item in stats["amounts"]:
                    ledger_sheet.append([label, None, None, item["source_kind"], None, None, item["currency"], item["amount"], stats["entries_without_price"]])
            ledger_sheet.append(["发生日期截点", report.ledger_snapshot["scope"]["as_of"], "已知事实截点", report.ledger_snapshot["scope"]["fact_cutoff"]])
            source_sheet = wb.create_sheet("来源摘要")
            source_sheet.append(["来源对象类型", "记录ID", "完整内容SHA256", "内容位置"])
            for item in report.ledger_snapshot["records"]:
                source_sheet.append([item["source_kind"], item["source_id"], item["content_sha256"], "证据包 sources.json / ledger.json"])
            source_sheet.append(["历史批准未入账", json.dumps(report.ledger_snapshot["period"].get("approved_logs_without_ledger", []), ensure_ascii=False)])

        output = io.BytesIO()
        wb.save(output)
        return output.getvalue()

    @staticmethod
    async def export_report_package(report_id: str, kind: str, db: AsyncSession) -> bytes:
        """所有报告ZIP均按该版冻结来源导出，不把后来上传的周期影像冒充引用证据。"""
        import hashlib
        from pathlib import Path
        from app.config import settings
        from app.core.exceptions import ValidationException
        from app.services.report_source_service import ReportSourceService
        from app.services.report_ledger_service import content_digest
        if kind not in ("weekly", "monthly"):
            raise ValidationException("报告类型只能是 weekly 或 monthly")
        model = WeeklyReport if kind == "weekly" else MonthlyReport
        report = (await db.execute(select(model).where(model.id == report_id))).scalar_one_or_none()
        if report is None:
            raise NotFoundException("报表不存在")
        manifest = await ReportSourceService.package_manifest(db, report_kind=kind, report=report)
        output, root = io.BytesIO(), Path(settings.UPLOAD_DIR).resolve()
        with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as zf:
            payloads = {"report.xlsx": await ExportService._build_report_workbook(report, kind == "weekly", db),
                        "report.json": json.dumps(manifest["report"], ensure_ascii=False, indent=2).encode("utf-8"),
                        "sources.json": json.dumps(manifest["sources"], ensure_ascii=False, indent=2).encode("utf-8"),
                        "ledger.json": json.dumps(manifest["ledger_snapshot"], ensure_ascii=False, indent=2).encode("utf-8")}
            for arcname, payload in payloads.items():
                zf.writestr(arcname, payload)
                manifest["file_mapping"].append({"archive_path": arcname, "packaged": True,
                    "sha256": hashlib.sha256(payload).hexdigest(), "byte_length": len(payload)})
            for item in manifest["sources"]:
                if item["source_kind"] != "image":
                    continue
                mapping = {"source_id": item["source_id"], "source_path": item["file_path"],
                           "expected_sha256": item["content_sha256"], "packaged": False}
                try:
                    if not item["record_exists"]:
                        raise ValueError("来源影像记录不存在")
                    if not item["file_path"]:
                        raise ValueError("原件路径不可取得")
                    located = upload_reference_path(item["file_path"])
                    if not located:
                        raise ValueError("路径越出允许影像副本范围，未读取原件")
                    path = Path(located).resolve()
                    if not path.is_relative_to(root):
                        raise ValueError("路径越出允许影像根目录，未读取原件")
                    if not item["content_sha256"]:
                        raise ValueError("冻结时无文件摘要，未将当前原件当作可验证证据")
                    payload = path.read_bytes()
                    digest = hashlib.sha256(payload).hexdigest()
                    if digest != item["content_sha256"]:
                        raise ValueError("原件字节与冻结摘要不同，未打包替换后的文件")
                    arcname = f"images/{item['source_id']}{path.suffix or '.bin'}"
                    zf.writestr(arcname, payload)
                    mapping.update({"archive_path": arcname, "packaged": True, "sha256": digest, "byte_length": len(payload)})
                except (OSError, ValueError) as exc:
                    mapping["reason"] = str(exc)
                    manifest["missing"].append({"source_kind": "image", "source_id": item["source_id"], "reason": str(exc)})
                manifest["file_mapping"].append(mapping)
            if manifest["missing"] and manifest["integrity"]["verdict"] == "intact":
                manifest["integrity"]["verdict"] = "unverifiable"
            manifest["content_sha256"] = content_digest(manifest)
            zf.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
        return output.getvalue()


    async def export_weekly_report_pdf(report_id: str, db: AsyncSession) -> bytes:
        """导出周报为 PDF（复用日报 PDF 渲染管线）"""
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
        from reportlab.lib.units import mm
        from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.ttfonts import TTFont

        font_name = ExportService._resolve_chinese_font()

        result = await db.execute(select(WeeklyReport).where(WeeklyReport.id == report_id))
        report = result.scalar_one_or_none()
        if not report:
            raise NotFoundException("周报不存在")

        output = io.BytesIO()
        doc = SimpleDocTemplate(output, pagesize=A4, topMargin=18*mm, bottomMargin=18*mm)
        styles = getSampleStyleSheet()
        section_style = ParagraphStyle("Section", parent=styles["Normal"], fontName=font_name, fontSize=12, spaceAfter=6)

        ctx = await _get_report_context(db, report.project_id, report.workpoint_id)

        elements = []
        _add_doc_header(elements, "施 工 周 报", f"周期：{report.week_start} ~ {report.week_end}", ctx, styles, font_name)

        # 结构化汇总表（从日报汇总）
        _add_summary_table(elements, [
            ["总人天", f"{report.total_person_days or 0}", "总机械台班", f"{report.total_machinery_days or 0}"],
            ["累计工程量", f"{_report_number(report.total_quantity)} {report.quantity_unit or ''}", "累计产值", f"{_report_number(report.total_output_value)} {_report_currency(report)}"],
            ["完成度", f"{report.completion_percent or '-'}%", "", ""],
        ], styles, font_name)

        for label, value in [
            ("本周进度", report.progress),
            ("人员投入", report.personnel_summary),
            ("机械投入", report.machinery_summary),
            ("材料使用", report.materials_summary),
            ("问题汇总", report.issues_summary),
            ("下周计划", report.next_week_plan),
        ]:
            elements.append(Paragraph(f"<b>{xml_escape(label)}:</b> {xml_escape(value or '-')}", section_style))

        _add_signatures(elements, styles, font_name)

        doc.build(elements)
        return output.getvalue()

    @staticmethod
    async def export_monthly_report_pdf(report_id: str, db: AsyncSession) -> bytes:
        """导出月报为 PDF"""
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
        from reportlab.lib.units import mm
        from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer

        font_name = ExportService._resolve_chinese_font()

        result = await db.execute(select(MonthlyReport).where(MonthlyReport.id == report_id))
        report = result.scalar_one_or_none()
        if not report:
            raise NotFoundException("月报不存在")

        output = io.BytesIO()
        doc = SimpleDocTemplate(output, pagesize=A4, topMargin=18*mm, bottomMargin=18*mm)
        styles = getSampleStyleSheet()
        section_style = ParagraphStyle("Section", parent=styles["Normal"], fontName=font_name, fontSize=12, spaceAfter=6)

        ctx = await _get_report_context(db, report.project_id, report.workpoint_id)

        elements = []
        _add_doc_header(elements, "施 工 月 报", f"月份：{report.month}", ctx, styles, font_name)

        _add_summary_table(elements, [
            ["总人天", f"{report.total_person_days or 0}", "总机械台班", f"{report.total_machinery_days or 0}"],
            ["累计工程量", f"{_report_number(report.total_quantity)} {report.quantity_unit or ''}", "累计产值", f"{_report_number(report.total_output_value)} {_report_currency(report)}"],
            ["完成度", f"{report.completion_percent or '-'}%", "", ""],
        ], styles, font_name)

        for label, value in [
            ("本月进度", report.progress),
            ("人员投入", report.personnel_summary),
            ("机械投入", report.machinery_summary),
            ("材料使用", report.materials_summary),
            ("问题汇总", report.issues_summary),
            ("下月计划", report.next_month_plan),
        ]:
            elements.append(Paragraph(f"<b>{xml_escape(label)}:</b> {xml_escape(value or '-')}", section_style))

        _add_signatures(elements, styles, font_name)

        doc.build(elements)
        return output.getvalue()

    @staticmethod
    def _resolve_chinese_font() -> str:
        """解析中文字体（Linux DejaVu / Windows 系统字 / 兜底 Helvetica）"""
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.ttfonts import TTFont
        # Linux
        for fp in ["/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
                   "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc"]:
            if os.path.exists(fp):
                try:
                    pdfmetrics.registerFont(TTFont("Chinese", fp))
                    return "Chinese"
                except Exception:
                    pass
        # Windows（CJK 系统字）
        for fp in [r"C:\Windows\Fonts\msyh.ttc", r"C:\Windows\Fonts\simsun.ttc", r"C:\Windows\Fonts\simhei.ttf"]:
            if os.path.exists(fp):
                try:
                    pdfmetrics.registerFont(TTFont("Chinese", fp))
                    return "Chinese"
                except Exception:
                    pass
        return "Helvetica"

    @staticmethod
    async def export_image_package(log_id: str, db: AsyncSession) -> bytes:
        """导出关联影像包 ZIP（含元数据 JSON）"""
        result = await db.execute(
            select(DailyLog)
            .options(selectinload(DailyLog.images).selectinload(DailyLogImage.image))
            .where(DailyLog.id == log_id)
        )
        log = result.scalar_one_or_none()
        if not log:
            raise NotFoundException("日报不存在")

        output = io.BytesIO()
        with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as zf:
            # 添加元数据 JSON
            metadata = {
                "log_id": str(log.id),
                "date": log.date.isoformat(),
                "workpoint_id": str(log.workpoint_id),
                "status": log.status.value if log.status else "draft",
                "images": [],
            }

            for idx, assoc in enumerate(log.images, 1):
                img = assoc.image
                metadata["images"].append({
                    "index": idx,
                    "id": str(img.id),
                    "filename": img.original_filename,
                    "capture_time": img.capture_time.isoformat() if img.capture_time else None,
                    "capture_method": img.capture_method.value if img.capture_method else "phone",
                    "recognition_status": img.recognition_status.value if img.recognition_status else "pending",
                    "exif_data": img.exif_data,
                })

                # 添加图片文件
                located = upload_reference_path(img.file_path)
                if located and os.path.exists(located):
                    zf.write(located, f"images/{idx}_{img.original_filename or 'image.jpg'}")

            zf.writestr("metadata.json", json.dumps(metadata, ensure_ascii=False, indent=2))

        return output.getvalue()

    @staticmethod
    async def export_evidence_package(
        project_id: str, db: AsyncSession, workpoint_id: Optional[str] = None,
        date_from: Optional[date] = None, date_to: Optional[date] = None,
        *, record_scope: str = 'project_records', fact_cutoff: Optional[datetime] = None,
    ) -> bytes:
        """导出当前资料副本；已审核范围与台账过滤一致，不冒充冻结报告。"""
        import hashlib
        from app.models.daily_log import DailyLogStatus
        from app.core.ids import normalize_uuid
        from app.core.exceptions import ValidationException
        from app.services.report_ledger_service import record_payload
        if record_scope not in ('project_records', 'approved_records'):
            raise ValidationException('未知资料范围')
        if fact_cutoff and record_scope != 'approved_records':
            raise ValidationException('已知事实截点仅适用于已审核记录范围')
        if date_from and date_to and date_from > date_to:
            raise ValidationException('开始日期不能晚于结束日期')
        log_query = select(DailyLog).options(selectinload(DailyLog.images).selectinload(DailyLogImage.image)).where(DailyLog.project_id == project_id)
        issue_query = select(Issue).where(Issue.project_id == project_id)
        if workpoint_id:
            log_query = log_query.where(DailyLog.workpoint_id == workpoint_id)
            issue_query = issue_query.where(Issue.workpoint_id == workpoint_id)
        if date_from:
            log_query = log_query.where(DailyLog.date >= date_from)
        if date_to:
            log_query = log_query.where(DailyLog.date <= date_to)
        if record_scope == 'approved_records':
            log_query = log_query.where(DailyLog.status == DailyLogStatus.submitted)
            if fact_cutoff:
                log_query = log_query.where(DailyLog.output_value_published_at <= fact_cutoff)
        logs = (await db.execute(log_query)).scalars().all()
        issues = (await db.execute(issue_query)).scalars().all() if record_scope == 'project_records' else []
        image_ids = {str(assoc.image_id) for log in logs for assoc in log.images}
        image_ids.update(str(i) for issue in issues for i in [issue.discovery_image_id, issue.rectification_image_id, issue.review_image_id] if i)
        images = []
        if image_ids:
            images = (await db.execute(select(SiteImage).where(SiteImage.id.in_(image_ids)))).scalars().all()
        manifest = {
            "schema_version": 2, "record_scope": record_scope,
            "fact_cutoff": fact_cutoff.isoformat() if fact_cutoff else None,
            "frozen": False, "package_kind": "current_record_copies",
            "limits": ["本包是当前记录副本，不是已提交报告冻结版本或工程真实性认证。", "已知事实截点筛选日报发布时间，不重建历史正文。", "project_records中的问题按项目/分项筛选，不使用日报日期范围；approved_records不混入问题与草稿。"],
            "file_mapping": [], "missing": [],
            "project_id": project_id, "workpoint_id": workpoint_id, "date_from": date_from.isoformat() if date_from else None,
            "date_to": date_to.isoformat() if date_to else None,
            "daily_logs": [{"id": str(l.id), "date": l.date.isoformat(), "workpoint_id": str(l.workpoint_id), "status": l.status.value} for l in logs],
            "issues": [{"id": str(i.id), "title": i.title, "status": i.status.value, "risk_level": i.risk_level, "deadline": i.deadline.isoformat() if i.deadline else None,
                        "evidence": {"discovery": i.discovery_image_id, "rectification": i.rectification_image_id, "review": i.review_image_id}} for i in issues],
        }
        output = io.BytesIO()
        with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as zf:
            for log in logs:
                payload = json.dumps(record_payload(log), ensure_ascii=False, indent=2).encode('utf-8')
                path = f'records/{log.id}.json'
                zf.writestr(path, payload)
                manifest['file_mapping'].append({'source_id': str(log.id), 'archive_path': path, 'packaged': True, 'sha256': hashlib.sha256(payload).hexdigest()})
            found = {str(image.id) for image in images}
            for missing_id in sorted(image_ids - found):
                manifest['missing'].append({'source_id': missing_id, 'reason': '影像记录不存在'})
            for image in images:
                mapping = {'source_id': str(image.id), 'packaged': False, 'expected_sha256': image.content_sha256}
                try:
                    if normalize_uuid(image.project_id) != normalize_uuid(project_id):
                        raise ValueError('影像不属于所选项目')
                    located = upload_reference_path(image.file_path)
                    if not located or not os.path.isfile(located):
                        raise ValueError('影像原件不存在或路径不可用')
                    with open(located, 'rb') as source:
                        payload = source.read()
                    digest = hashlib.sha256(payload).hexdigest()
                    if image.content_sha256 and digest != image.content_sha256:
                        raise ValueError('文件字节与保存摘要不一致，未打包替换文件')
                    safe_name = os.path.basename(image.original_filename or image.file_path).replace("..", "_")
                    path = f"images/{image.id}_{safe_name}"
                    zf.writestr(path, payload)
                    mapping.update({'archive_path': path, 'packaged': True, 'sha256': digest, 'byte_length': len(payload), 'verification': 'matches_stored_hash' if image.content_sha256 else 'current_bytes_only'})
                except (OSError, ValueError) as exc:
                    mapping['reason'] = str(exc)
                    manifest['missing'].append({'source_id': str(image.id), 'reason': str(exc)})
                manifest['file_mapping'].append(mapping)
            zf.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
        return output.getvalue()


# ===== 交工资料 PDF 辅助：工程表头 / 结构化汇总 / 签字栏 =====

async def _get_report_context(db: AsyncSession, project_id, workpoint_id) -> dict:
    """加载工程上下文（工程名称/编号/分项/施工单位）用于文档表头"""
    from app.models.project import Project
    from app.models.workpoint import Workpoint
    ctx = {"project_name": "", "project_code": "", "workpoint_name": "", "contractor": ""}
    if project_id:
        r = await db.execute(select(Project).where(Project.id == project_id))
        p = r.scalar_one_or_none()
        if p:
            ctx["project_name"] = p.name or ""
            ctx["project_code"] = p.code or ""
    if workpoint_id:
        r = await db.execute(select(Workpoint).where(Workpoint.id == workpoint_id))
        w = r.scalar_one_or_none()
        if w:
            ctx["workpoint_name"] = w.name or ""
    return ctx


def _add_doc_header(elements, title: str, subtitle: str, ctx: dict, styles, font_name) -> None:
    """标题 + 工程信息表头"""
    from reportlab.lib.units import mm
    from reportlab.lib import colors
    from reportlab.platypus import Paragraph, Spacer, Table, TableStyle
    from reportlab.lib.styles import ParagraphStyle

    title_style = ParagraphStyle("DocTitle", parent=styles["Normal"], fontName=font_name, fontSize=16, alignment=1, spaceAfter=4)
    sub_style = ParagraphStyle("DocSub", parent=styles["Normal"], fontName=font_name, fontSize=10, alignment=1, textColor=colors.HexColor("#555555"), spaceAfter=8)
    elements.append(Paragraph(xml_escape(title), title_style))
    if subtitle:
        elements.append(Paragraph(xml_escape(subtitle), sub_style))
    info = Table(
        [
            ["工程名称", ctx["project_name"], "标段/编号", ctx["project_code"]],
            ["分项", ctx["workpoint_name"], "施工单位", ctx["contractor"] or "（填施工单位）"],
        ],
        colWidths=[22 * mm, 72 * mm, 22 * mm, 72 * mm],
    )
    info.setStyle(TableStyle([
        ("FONTNAME", (0, 0), (-1, -1), font_name),
        ("FONTSIZE", (0, 0), (-1, -1), 9),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#aaaaaa")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
    ]))
    elements.append(info)
    elements.append(Spacer(1, 6 * mm))


def _add_summary_table(elements, rows: list, styles, font_name) -> None:
    """结构化汇总表（rows: [[label, value, label, value], ...]）"""
    from reportlab.lib.units import mm
    from reportlab.lib import colors
    from reportlab.platypus import Table, TableStyle, Spacer

    t = Table(rows, colWidths=[32 * mm, 62 * mm, 32 * mm, 62 * mm])
    t.setStyle(TableStyle([
        ("FONTNAME", (0, 0), (-1, -1), font_name),
        ("FONTSIZE", (0, 0), (-1, -1), 9),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#cccccc")),
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#f4f6f9")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
    ]))
    elements.append(t)
    elements.append(Spacer(1, 6 * mm))


def _add_signatures(elements, styles, font_name, names: Optional[dict] = None) -> None:
    """编制 / 复核 / 批准 签字栏（交工资料必备；names 可带 compiler/reviewer/approver）"""
    from reportlab.lib.units import mm
    from reportlab.lib import colors
    from reportlab.platypus import Table, TableStyle, Spacer

    names = names or {}
    elements.append(Spacer(1, 14 * mm))
    rows = [
        [f"编制人：{names.get('compiler') or ''}", f"复核人：{names.get('reviewer') or ''}", f"批准人：{names.get('approver') or ''}"],
        ["日期：    年   月   日", "日期：    年   月   日", "日期：    年   月   日"],
    ]
    t = Table(rows, colWidths=[62 * mm, 62 * mm, 62 * mm])
    t.setStyle(TableStyle([
        ("FONTNAME", (0, 0), (-1, -1), font_name),
        ("FONTSIZE", (0, 0), (-1, -1), 10),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 16),
        ("LINEABOVE", (0, 0), (-1, -1), 0.5, colors.HexColor("#999999")),
    ]))
    elements.append(t)


async def _report_evidence_files(db: AsyncSession, project_id, workpoint_id, start_date, end_date):
    """报表周期的影像打包清单：([(zip内相对路径, 磁盘路径)], 文件缺失条数)。

    只打包磁盘上真实存在的文件——记录存在但文件丢了不能算证据，缺失条数如实返回。
    """
    from sqlalchemy import and_, func

    effective_time = func.coalesce(SiteImage.capture_time, SiteImage.created_at)
    where = [
        SiteImage.project_id == project_id,
        effective_time >= datetime.combine(start_date, time.min),
        effective_time <= datetime.combine(end_date, time.max),
    ]
    if workpoint_id:
        where.append(SiteImage.workpoint_id == workpoint_id)
    rows = (
        await db.execute(select(SiteImage).where(and_(*where)).order_by(effective_time))
    ).scalars().all()

    wp_ids = list({r.workpoint_id for r in rows if r.workpoint_id})
    names = {}
    if wp_ids:
        from app.models.workpoint import Workpoint

        names = {
            str(w.id): w.name
            for w in (await db.execute(select(Workpoint).where(Workpoint.id.in_(wp_ids)))).scalars().all()
        }

    entries = []
    counters = {}
    missing = 0
    for image in rows:
        path = upload_reference_path(image.file_path)
        if not path or not os.path.isfile(path):
            missing += 1
            continue
        folder = _safe_folder(names.get(str(image.workpoint_id), "未关联分项"))
        seq = counters.get(folder, 0) + 1
        counters[folder] = seq
        stamp = image.capture_time or image.created_at
        day = stamp.date().isoformat() if stamp else "unknown"
        ext = os.path.splitext(path)[1] or ".jpg"
        entries.append((f"{folder}/{seq:03d}_{day}{ext}", path))
    return entries, missing


def _safe_folder(name: str) -> str:
    """目录名安全化（分项名常含「·」「/」等非法字符）。"""
    import re

    return (re.sub(r'[\\/:*?"<>|\r\n\t]', "_", (name or "").strip()) or "未命名")[:80]
