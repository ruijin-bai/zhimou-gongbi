"""DailyLog 日报表 + DailyLogImage 关联表"""
import enum
import uuid
from datetime import datetime, date, timezone

from sqlalchemy import Column, String, Date, Integer, DateTime, ForeignKey, Enum as SAEnum, Text, Boolean, Numeric
from sqlalchemy import UUID
from app.core.db_types import StrSafeUUID
from sqlalchemy.orm import relationship

from app.database import Base


class DailyLogStatus(str, enum.Enum):
    """日报状态枚举"""
    draft = "draft"                  # 草稿
    pending_review = "pending_review"  # 待复核
    submitted = "submitted"          # 已提交
    returned = "returned"            # 已退回


class DailyLog(Base):
    """施工日报表"""
    __tablename__ = "daily_logs"

    id = Column(StrSafeUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True, comment="所属项目")
    date = Column(Date, nullable=False, index=True, comment="日报日期")
    workpoint_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("workpoints.id", ondelete="CASCADE"), nullable=False, index=True, comment="所属工点")
    weather = Column(String(100), nullable=True, comment="天气")
    # 8 栏目内容
    construction_part = Column(Text, nullable=True, comment="施工部位")
    process = Column(Text, nullable=True, comment="工序内容")
    personnel = Column(Text, nullable=True, comment="人员投入")
    machinery = Column(Text, nullable=True, comment="机械投入")
    materials = Column(Text, nullable=True, comment="材料使用")
    completion = Column(Text, nullable=True, comment="完成情况")
    issues = Column(Text, nullable=True, comment="现场问题")
    next_day_plan = Column(Text, nullable=True, comment="次日计划")
    # ===== 结构化数据字段（人工填写/AI辅助，用于产值汇集与周月报自动化汇总）=====
    personnel_count = Column(Integer, nullable=True, comment="现场总人数（结构化）")
    machinery_count = Column(Integer, nullable=True, comment="机械总台数（结构化）")
    quantity_done = Column(Numeric(18, 3), nullable=True, comment="当日完成工程量（结构化）")
    quantity_unit = Column(String(20), nullable=True, comment="工程量单位（如 m³/t/根）")
    completion_percent = Column(Integer, nullable=True, comment="本工点完成度%（0-100）")
    daily_output_value = Column(Numeric(18, 2), nullable=True, comment="当日产值（元，工程量×单价或手填）")
    # 状态与版本
    status = Column(SAEnum(DailyLogStatus), nullable=False, default=DailyLogStatus.draft, comment="状态")
    created_by = Column(StrSafeUUID(as_uuid=True), ForeignKey("users.id"), nullable=False, comment="编制人")
    version = Column(Integer, default=1, nullable=False, comment="版本号")
    created_at = Column(DateTime, default=datetime.now(timezone.utc), nullable=False, comment="创建时间")
    updated_at = Column(DateTime, default=datetime.now(timezone.utc), onupdate=datetime.now(timezone.utc), nullable=False, comment="更新时间")
    submitted_at = Column(DateTime, nullable=True, comment="提交时间")
    # 试点量化埋点：AI 草稿原始快照（from-recognition 创建时写入，提交时与最终内容对比算修改比）
    ai_generated = Column(Boolean, default=False, nullable=False, comment="是否由 AI 识别生成")
    ai_draft_snapshot = Column(Text, nullable=True, comment="AI 草稿原始内容快照（JSON）")

    # 关系
    project = relationship("Project", back_populates="daily_logs")
    workpoint = relationship("Workpoint", back_populates="daily_logs")
    creator = relationship("User", back_populates="created_daily_logs", foreign_keys=[created_by])
    images = relationship("DailyLogImage", back_populates="daily_log", cascade="all, delete-orphan")
    operation_logs = relationship("OperationLog", back_populates="daily_log", foreign_keys="OperationLog.entity_id", primaryjoin="DailyLog.id == foreign(OperationLog.entity_id)")

    def __repr__(self) -> str:
        return f"<DailyLog {self.date} ({self.status})>"


class DailyLogImage(Base):
    """日报-影像关联表（多对多）"""
    __tablename__ = "daily_log_images"

    id = Column(StrSafeUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    daily_log_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("daily_logs.id", ondelete="CASCADE"), nullable=False, index=True, comment="日报ID")
    image_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("site_images.id", ondelete="CASCADE"), nullable=False, index=True, comment="影像ID")
    created_at = Column(DateTime, default=datetime.now(timezone.utc), nullable=False, comment="关联时间")

    # 关系
    daily_log = relationship("DailyLog", back_populates="images")
    image = relationship("SiteImage", back_populates="daily_log_associations")

    def __repr__(self) -> str:
        return f"<DailyLogImage log={self.daily_log_id} image={self.image_id}>"
