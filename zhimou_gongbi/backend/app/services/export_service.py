"""ExportService — PDF/Excel/ZIP 导出"""
import io
import os
import zipfile
import json
import logging
from typing import Optional
from xml.sax.saxutils import escape as xml_escape

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.exceptions import NotFoundException
from app.models.daily_log import DailyLog, DailyLogImage
from app.models.report import WeeklyReport, MonthlyReport
from app.models.image import SiteImage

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
        doc = SimpleDocTemplate(output, pagesize=A4, topMargin=20*mm, bottomMargin=20*mm)
        styles = getSampleStyleSheet()
        title_style = ParagraphStyle("Title", parent=styles["Title"], fontName=font_name, fontSize=18)
        section_style = ParagraphStyle("Section", parent=styles["Normal"], fontName=font_name, fontSize=12, spaceAfter=6)
        content_style = ParagraphStyle("Content", parent=styles["Normal"], fontName=font_name, fontSize=10, spaceAfter=10, leftIndent=10)

        elements = []
        elements.append(Paragraph(f"施工日报 {log.date}", title_style))
        elements.append(Spacer(1, 10*mm))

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
        ws.append(["施工周报", f"周期: {report.week_start} ~ {report.week_end}"])
        ws.append([])
        sections = [
            ("进度汇总", report.progress or ""),
            ("人员投入", report.personnel_summary or ""),
            ("机械投入", report.machinery_summary or ""),
            ("材料使用", report.materials_summary or ""),
            ("问题汇总", report.issues_summary or ""),
            ("下周计划", report.next_week_plan or ""),
        ]
        for label, value in sections:
            ws.append([label, value])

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
        ws.append(["施工月报", f"月份: {report.month}"])
        ws.append([])
        sections = [
            ("进度汇总", report.progress or ""),
            ("人员投入", report.personnel_summary or ""),
            ("机械投入", report.machinery_summary or ""),
            ("材料使用", report.materials_summary or ""),
            ("问题汇总", report.issues_summary or ""),
            ("下月计划", report.next_month_plan or ""),
        ]
        for label, value in sections:
            ws.append([label, value])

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
        doc = SimpleDocTemplate(output, pagesize=A4, topMargin=20*mm, bottomMargin=20*mm)
        styles = getSampleStyleSheet()
        title_style = ParagraphStyle("Title", parent=styles["Title"], fontName=font_name, fontSize=18)
        section_style = ParagraphStyle("Section", parent=styles["Normal"], fontName=font_name, fontSize=12, spaceAfter=6)

        elements = []
        elements.append(Paragraph(f"施工周报 {xml_escape(str(report.week_start))} ~ {xml_escape(str(report.week_end))}", title_style))
        elements.append(Spacer(1, 10*mm))
        for label, value in [
            ("进度汇总", report.progress),
            ("人员投入", report.personnel_summary),
            ("机械投入", report.machinery_summary),
            ("材料使用", report.materials_summary),
            ("问题汇总", report.issues_summary),
            ("下周计划", report.next_week_plan),
        ]:
            elements.append(Paragraph(f"<b>{xml_escape(label)}:</b> {xml_escape(value or '-')}", section_style))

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
        doc = SimpleDocTemplate(output, pagesize=A4, topMargin=20*mm, bottomMargin=20*mm)
        styles = getSampleStyleSheet()
        title_style = ParagraphStyle("Title", parent=styles["Title"], fontName=font_name, fontSize=18)
        section_style = ParagraphStyle("Section", parent=styles["Normal"], fontName=font_name, fontSize=12, spaceAfter=6)

        elements = []
        elements.append(Paragraph(f"施工月报 {xml_escape(str(report.month))}", title_style))
        elements.append(Spacer(1, 10*mm))
        for label, value in [
            ("进度汇总", report.progress),
            ("人员投入", report.personnel_summary),
            ("机械投入", report.machinery_summary),
            ("材料使用", report.materials_summary),
            ("问题汇总", report.issues_summary),
            ("下月计划", report.next_month_plan),
        ]:
            elements.append(Paragraph(f"<b>{xml_escape(label)}:</b> {xml_escape(value or '-')}", section_style))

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
