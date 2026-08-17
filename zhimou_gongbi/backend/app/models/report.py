"""WeeklyReport 周报 + MonthlyReport 月报 ORM 模型"""
import enum
import uuid
from datetime import datetime, date, timezone

from sqlalchemy import Column, String, Date, Integer, DateTime, ForeignKey, Enum as SAEnum, Text, Numeric
from sqlalchemy import UUID
from app.core.db_types import StrSafeUUID
from sqlalchemy.orm import relationship

from app.database import Base


class ReportStatus(str, enum.Enum):
    """报表状态枚举"""
    draft = "draft"          # 草稿
    submitted = "submitted"  # 已提交


class WeeklyReport(Base):
    """周报表"""
    __tablename__ = "weekly_reports"

    id = Column(StrSafeUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True, comment="所属项目")
    week_start = Column(Date, nullable=False, index=True, comment="周开始日期")
    week_end = Column(Date, nullable=False, comment="周结束日期")
    workpoint_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("workpoints.id", ondelete="CASCADE"), nullable=False, index=True, comment="所属分部分项")
    progress = Column(Text, nullable=True, comment="本周进度")
    personnel_summary = Column(Text, nullable=True, comment="人员投入汇总")
    machinery_summary = Column(Text, nullable=True, comment="机械投入汇总")
    materials_summary = Column(Text, nullable=True, comment="材料使用汇总")
    issues_summary = Column(Text, nullable=True, comment="问题汇总")
    next_week_plan = Column(Text, nullable=True, comment="下周计划")
    # 结构化汇总字段（从日报结构化数据 SUM）
    total_person_days = Column(Integer, nullable=True, comment="本周总人天")
    total_machinery_days = Column(Integer, nullable=True, comment="本周总机械台班")
    total_quantity = Column(Numeric(18, 3), nullable=True, comment="本周累计工程量")
    quantity_unit = Column(String(20), nullable=True, comment="工程量单位")
    total_output_value = Column(Numeric(18, 2), nullable=True, comment="本周累计产值（元）")
    completion_percent = Column(Integer, nullable=True, comment="完成度%")
    status = Column(SAEnum(ReportStatus), nullable=False, default=ReportStatus.draft, comment="状态")
    version = Column(Integer, default=1, nullable=False, comment="版本号")
    created_at = Column(DateTime, default=datetime.now(timezone.utc), nullable=False, comment="创建时间")
    updated_at = Column(DateTime, default=datetime.now(timezone.utc), onupdate=datetime.now(timezone.utc), nullable=False, comment="更新时间")

    # 关系
    project = relationship("Project", back_populates="weekly_reports")
    workpoint = relationship("Workpoint", back_populates="weekly_reports")

    def __repr__(self) -> str:
        return f"<WeeklyReport {self.week_start}~{self.week_end} ({self.status})>"


class MonthlyReport(Base):
    """月报表"""
    __tablename__ = "monthly_reports"

    id = Column(StrSafeUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True, comment="所属项目")
    month = Column(String(7), nullable=False, index=True, comment="月份 YYYY-MM")
    workpoint_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("workpoints.id", ondelete="CASCADE"), nullable=False, index=True, comment="所属分部分项")
    progress = Column(Text, nullable=True, comment="本月进度")
    personnel_summary = Column(Text, nullable=True, comment="人员投入汇总")
    machinery_summary = Column(Text, nullable=True, comment="机械投入汇总")
    materials_summary = Column(Text, nullable=True, comment="材料使用汇总")
    issues_summary = Column(Text, nullable=True, comment="问题汇总")
    next_month_plan = Column(Text, nullable=True, comment="下月计划")
    # 结构化汇总字段（从日报结构化数据 SUM）
    total_person_days = Column(Integer, nullable=True, comment="本月总人天")
    total_machinery_days = Column(Integer, nullable=True, comment="本月总机械台班")
    total_quantity = Column(Numeric(18, 3), nullable=True, comment="本月累计工程量")
    quantity_unit = Column(String(20), nullable=True, comment="工程量单位")
    total_output_value = Column(Numeric(18, 2), nullable=True, comment="本月累计产值（元）")
    completion_percent = Column(Integer, nullable=True, comment="完成度%")
    status = Column(SAEnum(ReportStatus), nullable=False, default=ReportStatus.draft, comment="状态")
    version = Column(Integer, default=1, nullable=False, comment="版本号")
    created_at = Column(DateTime, default=datetime.now(timezone.utc), nullable=False, comment="创建时间")
    updated_at = Column(DateTime, default=datetime.now(timezone.utc), onupdate=datetime.now(timezone.utc), nullable=False, comment="更新时间")

    # 关系
    project = relationship("Project", back_populates="monthly_reports")
    workpoint = relationship("Workpoint", back_populates="monthly_reports")

    def __repr__(self) -> str:
        return f"<MonthlyReport {self.month} ({self.status})>"
