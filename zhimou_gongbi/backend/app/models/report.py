"""WeeklyReport 周报 + MonthlyReport 月报 ORM 模型"""
import enum
import uuid
from datetime import datetime, timezone, date, timezone

from sqlalchemy import Column, String, Date, Integer, DateTime, ForeignKey, Enum as SAEnum, Text, Numeric, Index, event, JSON
from sqlalchemy import UUID
from app.core.db_types import StrSafeUUID
from sqlalchemy.orm import relationship

from app.database import Base
from app.core.time_utils import utcnow_naive


class ReportStatus(str, enum.Enum):
    """报表状态枚举"""
    draft = "draft"          # 草稿
    submitted = "submitted"  # 已提交


class WeeklyReport(Base):
    """周报表"""
    __tablename__ = "weekly_reports"
    __table_args__ = (
        Index("ux_weekly_report_scope_revision", "project_id", "week_start", "scope_key", "revision_number", unique=True),
    )

    id = Column(StrSafeUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True, comment="所属项目")
    week_start = Column(Date, nullable=False, index=True, comment="周开始日期")
    week_end = Column(Date, nullable=False, comment="周结束日期")
    workpoint_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("workpoints.id", ondelete="CASCADE"), nullable=True, index=True, comment="所属分项（空=项目级汇总报表）")
    progress = Column(Text, nullable=True, comment="本周进度")
    personnel_summary = Column(Text, nullable=True, comment="人员投入汇总")
    machinery_summary = Column(Text, nullable=True, comment="机械投入汇总")
    materials_summary = Column(Text, nullable=True, comment="材料使用汇总")
    materials_kind = Column(String(16), nullable=True, comment="材料栏实际语义：material/quantity/mixed，避免把工程量当材料")
    # 数据完整性：7 天只有 2 天日报绝不能静默生成报表
    expected_days = Column(Integer, nullable=True, comment="应报天数（区间内截至今日应报日报的天数）")
    reported_days = Column(Integer, nullable=True, comment="实报天数")
    missing_dates = Column(Text, nullable=True, comment="缺报日期清单 JSON 数组")
    issue_stats = Column(Text, nullable=True, comment="问题台账 JSON：本期新增/销项/期末遗留计数 + 遗留逐条清单")
    workpoint_breakdown = Column(Text, nullable=True, comment="项目级报表分项明细 JSON：各分项日报数/人天/台班/工程量/产值/计划完成率/红黄绿灯")
    evidence = Column(Text, nullable=True, comment="影像证据 JSON：本期影像张数 + 各分项首末对比（影像溯源是核心卖点，报表不能与影像脱钩）")
    ai_narrative = Column(Text, nullable=True, comment="AI 归纳 JSON：本周综述 + 风险提示 + 下期计划建议（人工可改；失败不落库）")
    issues_summary = Column(Text, nullable=True, comment="问题汇总")
    next_week_plan = Column(Text, nullable=True, comment="下周计划")
    # 结构化汇总字段（从日报结构化数据 SUM）
    total_person_days = Column(Integer, nullable=True, comment="本周总人天")
    total_machinery_days = Column(Integer, nullable=True, comment="本周总机械台班")
    total_quantity = Column(Numeric(18, 3), nullable=True, comment="本周累计工程量")
    quantity_unit = Column(String(20), nullable=True, comment="工程量单位")
    total_output_value = Column(Numeric(18, 2), nullable=True, comment="本周累计产值（元）")
    completion_percent = Column(Integer, nullable=True, comment="完成度%")
    completion_percent_start = Column(Integer, nullable=True, comment="期初完成度%（区间开始前最后一份日报），用于计算本周推进量")
    # 参照系快照：只给绝对值的指标没有管理价值（累计量/累计产值/合同量/合同额）
    cumulative_quantity = Column(Numeric(18, 3), nullable=True, comment="截至周末累计工程量")
    cumulative_output_value = Column(Numeric(18, 2), nullable=True, comment="截至周末累计产值（元）")
    contract_quantity = Column(Numeric(18, 3), nullable=True, comment="合同工程量（分项静态值）")
    contract_value = Column(Numeric(18, 2), nullable=True, comment="合同产值（分项静态值，元）")
    # 计划兑现对照（报表业务价值重构：没有计划参照系的周报等于流水账）
    plan_status = Column(String(20), nullable=True, comment="计划兑现状态：on_track/at_risk/behind/no_plan")
    target_quantity = Column(Numeric(18, 3), nullable=True, comment="计划工程量")
    target_output_value = Column(Numeric(18, 2), nullable=True, comment="计划产值（元）")
    plan_quantity_rate = Column(Numeric(6, 1), nullable=True, comment="工程量计划完成率%")
    plan_output_rate = Column(Numeric(6, 1), nullable=True, comment="产值计划完成率%")
    plan_comparison = Column(Text, nullable=True, comment="计划对照明细JSON：工序/计划量/实际量/完成率/偏差/责任人/状态")
    status = Column(SAEnum(ReportStatus), nullable=False, default=ReportStatus.draft, comment="状态")
    version = Column(Integer, default=1, nullable=False, comment="版本号")
    scope_key = Column(String(64), nullable=False, default="project", server_default="project", comment="项目级=project；分项级=workpoint:<id>")
    revision_number = Column(Integer, nullable=False, default=1, server_default="1", comment="同项目/周期/范围内的正式修订序号")
    revision_of_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("weekly_reports.id", ondelete="RESTRICT"), nullable=True)
    revision_reason = Column(Text, nullable=True, comment="显式修订原因")
    source_snapshot = Column(Text, nullable=True, comment="生成时的源日报 ID/版本 JSON")
    source_state = Column(String(24), nullable=False, default="legacy_unknown", server_default="legacy_unknown")
    metric_version = Column(String(40), nullable=True, comment="报告聚合指标口径版本")
    source_cutoff_at = Column(DateTime, nullable=True, comment="来源采集时间 UTC")
    ledger_snapshot = Column(JSON, nullable=True, comment="生成时完整账本/计划/分组统计与内容摘要；旧报告不回填")
    as_of = Column(Date, nullable=True, comment="实际发生日期截点")
    fact_cutoff = Column(DateTime, nullable=True, comment="生成时已知事实截点 UTC")
    created_at = Column(DateTime, default=lambda: utcnow_naive(), nullable=False, comment="创建时间")
    updated_at = Column(DateTime, default=lambda: utcnow_naive(), onupdate=lambda: utcnow_naive(), nullable=False, comment="更新时间")

    # 关系
    project = relationship("Project", back_populates="weekly_reports")
    workpoint = relationship("Workpoint", back_populates="weekly_reports")

    def __repr__(self) -> str:
        return f"<WeeklyReport {self.week_start}~{self.week_end} ({self.status})>"


class MonthlyReport(Base):
    """月报表"""
    __tablename__ = "monthly_reports"
    __table_args__ = (
        Index("ux_monthly_report_scope_revision", "project_id", "month", "scope_key", "revision_number", unique=True),
    )

    id = Column(StrSafeUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True, comment="所属项目")
    month = Column(String(7), nullable=False, index=True, comment="月份 YYYY-MM")
    workpoint_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("workpoints.id", ondelete="CASCADE"), nullable=True, index=True, comment="所属分项（空=项目级汇总报表）")
    progress = Column(Text, nullable=True, comment="本月进度")
    personnel_summary = Column(Text, nullable=True, comment="人员投入汇总")
    machinery_summary = Column(Text, nullable=True, comment="机械投入汇总")
    materials_summary = Column(Text, nullable=True, comment="材料使用汇总")
    materials_kind = Column(String(16), nullable=True, comment="材料栏实际语义：material/quantity/mixed，避免把工程量当材料")
    # 数据完整性：7 天只有 2 天日报绝不能静默生成报表
    expected_days = Column(Integer, nullable=True, comment="应报天数（区间内截至今日应报日报的天数）")
    reported_days = Column(Integer, nullable=True, comment="实报天数")
    missing_dates = Column(Text, nullable=True, comment="缺报日期清单 JSON 数组")
    issue_stats = Column(Text, nullable=True, comment="问题台账 JSON：本期新增/销项/期末遗留计数 + 遗留逐条清单")
    workpoint_breakdown = Column(Text, nullable=True, comment="项目级报表分项明细 JSON：各分项日报数/人天/台班/工程量/产值/计划完成率/红黄绿灯")
    evidence = Column(Text, nullable=True, comment="影像证据 JSON：本期影像张数 + 各分项首末对比（影像溯源是核心卖点，报表不能与影像脱钩）")
    ai_narrative = Column(Text, nullable=True, comment="AI 归纳 JSON：本周综述 + 风险提示 + 下期计划建议（人工可改；失败不落库）")
    issues_summary = Column(Text, nullable=True, comment="问题汇总")
    next_month_plan = Column(Text, nullable=True, comment="下月计划")
    # 结构化汇总字段（从日报结构化数据 SUM）
    total_person_days = Column(Integer, nullable=True, comment="本月总人天")
    total_machinery_days = Column(Integer, nullable=True, comment="本月总机械台班")
    total_quantity = Column(Numeric(18, 3), nullable=True, comment="本月累计工程量")
    quantity_unit = Column(String(20), nullable=True, comment="工程量单位")
    total_output_value = Column(Numeric(18, 2), nullable=True, comment="本月累计产值（元）")
    completion_percent = Column(Integer, nullable=True, comment="完成度%")
    completion_percent_start = Column(Integer, nullable=True, comment="期初完成度%（区间开始前最后一份日报），用于计算本月推进量")
    # 参照系快照：同周报口径
    cumulative_quantity = Column(Numeric(18, 3), nullable=True, comment="截至月末累计工程量")
    cumulative_output_value = Column(Numeric(18, 2), nullable=True, comment="截至月末累计产值（元）")
    contract_quantity = Column(Numeric(18, 3), nullable=True, comment="合同工程量（分项静态值）")
    contract_value = Column(Numeric(18, 2), nullable=True, comment="合同产值（分项静态值，元）")
    # 计划兑现对照（月报按当月内各周计划汇总）
    plan_status = Column(String(20), nullable=True, comment="计划兑现状态：on_track/at_risk/behind/no_plan")
    target_quantity = Column(Numeric(18, 3), nullable=True, comment="计划工程量")
    target_output_value = Column(Numeric(18, 2), nullable=True, comment="计划产值（元）")
    plan_quantity_rate = Column(Numeric(6, 1), nullable=True, comment="工程量计划完成率%")
    plan_output_rate = Column(Numeric(6, 1), nullable=True, comment="产值计划完成率%")
    plan_comparison = Column(Text, nullable=True, comment="计划对照明细JSON：工序/计划量/实际量/完成率/偏差/责任人/状态")
    status = Column(SAEnum(ReportStatus), nullable=False, default=ReportStatus.draft, comment="状态")
    version = Column(Integer, default=1, nullable=False, comment="版本号")
    scope_key = Column(String(64), nullable=False, default="project", server_default="project", comment="项目级=project；分项级=workpoint:<id>")
    revision_number = Column(Integer, nullable=False, default=1, server_default="1", comment="同项目/周期/范围内的正式修订序号")
    revision_of_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("monthly_reports.id", ondelete="RESTRICT"), nullable=True)
    revision_reason = Column(Text, nullable=True, comment="显式修订原因")
    source_snapshot = Column(Text, nullable=True, comment="生成时的源日报 ID/版本 JSON")
    source_state = Column(String(24), nullable=False, default="legacy_unknown", server_default="legacy_unknown")
    metric_version = Column(String(40), nullable=True, comment="报告聚合指标口径版本")
    source_cutoff_at = Column(DateTime, nullable=True, comment="来源采集时间 UTC")
    ledger_snapshot = Column(JSON, nullable=True, comment="生成时完整账本/计划/分组统计与内容摘要；旧报告不回填")
    as_of = Column(Date, nullable=True, comment="实际发生日期截点")
    fact_cutoff = Column(DateTime, nullable=True, comment="生成时已知事实截点 UTC")
    created_at = Column(DateTime, default=lambda: utcnow_naive(), nullable=False, comment="创建时间")
    updated_at = Column(DateTime, default=lambda: utcnow_naive(), onupdate=lambda: utcnow_naive(), nullable=False, comment="更新时间")

    # 关系
    project = relationship("Project", back_populates="monthly_reports")
    workpoint = relationship("Workpoint", back_populates="monthly_reports")

    def __repr__(self) -> str:
        return f"<MonthlyReport {self.month} ({self.status})>"


def _scope_key(workpoint_id) -> str:
    return f"workpoint:{workpoint_id}" if workpoint_id else "project"


@event.listens_for(WeeklyReport, "before_insert")
@event.listens_for(MonthlyReport, "before_insert")
def _set_report_scope_key(_mapper, _connection, report) -> None:
    report.scope_key = _scope_key(report.workpoint_id)
