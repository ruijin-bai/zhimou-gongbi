"""ExportService — PDF/Excel/ZIP 导出"""
import io
import os
import zipfile
import json
import logging
from typing import Optional
from datetime import date
from xml.sax.saxutils import escape as xml_escape

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.exceptions import NotFoundException
from app.models.daily_log import DailyLog, DailyLogImage
from app.models.report import WeeklyReport, MonthlyReport
from app.models.image import SiteImage
from app.models.issue import Issue

logger = logging.getLogger(__name__)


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
        """导出周报为 Excel"""
        from openpyxl import Workbook

        result = await db.execute(select(WeeklyReport).where(WeeklyReport.id == report_id))
        report = result.scalar_one_or_none()
        if not report:
            raise NotFoundException("周报不存在")

        wb = Workbook()
        ws = wb.active
        ws.title = "周报"

        ctx = await _get_report_context(db, report.project_id, report.workpoint_id)
        ws.append(["施 工 周 报"])
        ws.append([f"工程名称：{ctx['project_name']}", f"标段/编号：{ctx['project_code']}"])
        ws.append([f"分部分项：{ctx['workpoint_name']}", f"周期：{report.week_start} ~ {report.week_end}"])
        ws.append([])

        # 结构化汇总
        ws.append(["结构化汇总（从日报汇集）"])
        ws.append(["总人天", report.total_person_days or 0, "总机械台班", report.total_machinery_days or 0])
        ws.append(["累计工程量", f"{report.total_quantity or 0} {report.quantity_unit or ''}", "累计产值", f"{report.total_output_value or 0} 元"])
        ws.append(["完成度", f"{report.completion_percent or '-'}%", "", ""])
        ws.append([])

        sections = [
            ("本周进度", report.progress or ""),
            ("人员投入", report.personnel_summary or ""),
            ("机械投入", report.machinery_summary or ""),
            ("材料使用", report.materials_summary or ""),
            ("问题汇总", report.issues_summary or ""),
            ("下周计划", report.next_week_plan or ""),
        ]
        for label, value in sections:
            ws.append([label, value])

        ws.append([])
        ws.append(["编制人：", "复核人：", "批准人："])

        output = io.BytesIO()
        wb.save(output)
        return output.getvalue()

    @staticmethod
    async def export_monthly_report_excel(report_id: str, db: AsyncSession) -> bytes:
        """导出月报为 Excel"""
        from openpyxl import Workbook

        result = await db.execute(select(MonthlyReport).where(MonthlyReport.id == report_id))
        report = result.scalar_one_or_none()
        if not report:
            raise NotFoundException("月报不存在")

        wb = Workbook()
        ws = wb.active
        ws.title = "月报"

        ctx = await _get_report_context(db, report.project_id, report.workpoint_id)
        ws.append(["施 工 月 报"])
        ws.append([f"工程名称：{ctx['project_name']}", f"标段/编号：{ctx['project_code']}"])
        ws.append([f"分部分项：{ctx['workpoint_name']}", f"月份：{report.month}"])
        ws.append([])

        ws.append(["结构化汇总（从日报汇集）"])
        ws.append(["总人天", report.total_person_days or 0, "总机械台班", report.total_machinery_days or 0])
        ws.append(["累计工程量", f"{report.total_quantity or 0} {report.quantity_unit or ''}", "累计产值", f"{report.total_output_value or 0} 元"])
        ws.append(["完成度", f"{report.completion_percent or '-'}%", "", ""])
        ws.append([])

        sections = [
            ("本月进度", report.progress or ""),
            ("人员投入", report.personnel_summary or ""),
            ("机械投入", report.machinery_summary or ""),
            ("材料使用", report.materials_summary or ""),
            ("问题汇总", report.issues_summary or ""),
            ("下月计划", report.next_month_plan or ""),
        ]
        for label, value in sections:
            ws.append([label, value])

        ws.append([])
        ws.append(["编制人：", "复核人：", "批准人："])

        output = io.BytesIO()
        wb.save(output)
        return output.getvalue()

    @staticmethod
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
            ["累计工程量", f"{report.total_quantity or 0} {report.quantity_unit or ''}", "累计产值", f"{report.total_output_value or 0} 元"],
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
            ["累计工程量", f"{report.total_quantity or 0} {report.quantity_unit or ''}", "累计产值", f"{report.total_output_value or 0} 元"],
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
                if os.path.exists(img.file_path):
                    zf.write(img.file_path, f"images/{idx}_{img.original_filename or 'image.jpg'}")

            zf.writestr("metadata.json", json.dumps(metadata, ensure_ascii=False, indent=2))

        return output.getvalue()

    @staticmethod
    async def export_evidence_package(
        project_id: str, db: AsyncSession, workpoint_id: Optional[str] = None,
        date_from: Optional[date] = None, date_to: Optional[date] = None,
    ) -> bytes:
        """按项目/工点/时间导出日报、问题及其多媒体证据，供审计或交工归档。"""
        log_query = select(DailyLog).options(selectinload(DailyLog.images).selectinload(DailyLogImage.image)).where(DailyLog.project_id == project_id)
        issue_query = select(Issue).where(Issue.project_id == project_id)
        if workpoint_id:
            log_query = log_query.where(DailyLog.workpoint_id == workpoint_id)
            issue_query = issue_query.where(Issue.workpoint_id == workpoint_id)
        if date_from:
            log_query = log_query.where(DailyLog.date >= date_from)
        if date_to:
            log_query = log_query.where(DailyLog.date <= date_to)
        logs = (await db.execute(log_query)).scalars().all()
        issues = (await db.execute(issue_query)).scalars().all()
        image_ids = {str(assoc.image_id) for log in logs for assoc in log.images}
        image_ids.update(str(i) for issue in issues for i in [issue.discovery_image_id, issue.rectification_image_id, issue.review_image_id] if i)
        images = []
        if image_ids:
            images = (await db.execute(select(SiteImage).where(SiteImage.id.in_(image_ids)))).scalars().all()
        manifest = {
            "project_id": project_id, "workpoint_id": workpoint_id, "date_from": date_from.isoformat() if date_from else None,
            "date_to": date_to.isoformat() if date_to else None,
            "daily_logs": [{"id": str(l.id), "date": l.date.isoformat(), "workpoint_id": str(l.workpoint_id), "status": l.status.value} for l in logs],
            "issues": [{"id": str(i.id), "title": i.title, "status": i.status.value, "risk_level": i.risk_level, "deadline": i.deadline.isoformat() if i.deadline else None,
                        "evidence": {"discovery": i.discovery_image_id, "rectification": i.rectification_image_id, "review": i.review_image_id}} for i in issues],
        }
        output = io.BytesIO()
        with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
            for image in images:
                if image.file_path and os.path.isfile(image.file_path):
                    safe_name = os.path.basename(image.original_filename or image.file_path).replace("..", "_")
                    zf.write(image.file_path, f"images/{image.id}_{safe_name}")
        return output.getvalue()


# ===== 交工资料 PDF 辅助：工程表头 / 结构化汇总 / 签字栏 =====

async def _get_report_context(db: AsyncSession, project_id, workpoint_id) -> dict:
    """加载工程上下文（工程名称/编号/分部分项/施工单位）用于文档表头"""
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
            ["分部分项", ctx["workpoint_name"], "施工单位", ctx["contractor"] or "（填施工单位）"],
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
