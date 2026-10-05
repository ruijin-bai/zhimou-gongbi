"""DailyLog 日报表 + DailyLogImage 关联表"""
import enum
import uuid
from datetime import datetime, timezone, date, timezone

from sqlalchemy import Column, String, Date, Integer, DateTime, ForeignKey, Enum as SAEnum, Text, Boolean, Numeric, JSON, UniqueConstraint
from sqlalchemy import UUID
from app.core.db_types import StrSafeUUID
from sqlalchemy.orm import relationship

from app.database import Base
from app.core.time_utils import utcnow_naive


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
    workpoint_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("workpoints.id", ondelete="CASCADE"), nullable=False, index=True, comment="所属分项")
    work_task_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("work_tasks.id", ondelete="RESTRICT"), nullable=True, index=True, comment="显式施工任务；历史未绑定不推断回填")
    ai_observation_refs = Column(JSON, nullable=True, comment="草稿固定的AI尝试、输入摘要、字段引用快照")
    confirmed_facts = Column(JSON, nullable=True, comment="提交人确认的当前结构化事实及版本，不替代独立批准")
    capture_item_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("capture_items.id", ondelete="RESTRICT", use_alter=True, name="fk_daily_log_capture_item"), nullable=True, unique=True)
    record_kind = Column(String(30), nullable=True)
    capture_policy_version = Column(String(30), nullable=True)
    field_origin_snapshot = Column(JSON, nullable=True)
    weather = Column(String(100), nullable=True, comment="天气")
    crew = Column(String(100), nullable=True, comment="分包队伍/班组（土方队/结构队/测量组等）")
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
    completion_percent = Column(Integer, nullable=True, comment="本分项完成度%（0-100）")
    daily_output_value = Column(Numeric(18, 2), nullable=True, comment="当日产值（元，工程量×单价或手填）")
    # ===== 模板化信息资产 =====
    # 保存日报创建时的字段定义快照，模板后续演进不影响历史日报的解释与报表口径。
    template_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("daily_log_templates.id", ondelete="SET NULL"), nullable=True, index=True, comment="创建时使用的日报模板")
    template_version = Column(Integer, nullable=True, comment="创建时模板版本")
    template_snapshot = Column(JSON, nullable=True, comment="创建时字段定义快照")
    # 状态与版本
    status = Column(SAEnum(DailyLogStatus), nullable=False, default=DailyLogStatus.draft, comment="状态")
    created_by = Column(StrSafeUUID(as_uuid=True), ForeignKey("users.id"), nullable=False, comment="编制人")
    version = Column(Integer, default=1, nullable=False, comment="版本号")
    created_at = Column(DateTime, default=lambda: utcnow_naive(), nullable=False, comment="创建时间")
    updated_at = Column(DateTime, default=lambda: utcnow_naive(), onupdate=lambda: utcnow_naive(), nullable=False, comment="更新时间")
    submitted_at = Column(DateTime, nullable=True, comment="提交时间")
    # 三级审批签名（交工资料"编制/复核/批准"）：
    # 编制 = created_by；复核 = submitted_by（提交复核人）；批准 = approved_by/approved_at
    submitted_by = Column(StrSafeUUID(as_uuid=True), ForeignKey("users.id"), nullable=True, comment="复核人（提交人）")
    approved_by = Column(StrSafeUUID(as_uuid=True), ForeignKey("users.id"), nullable=True, comment="批准人")
    approved_at = Column(DateTime, nullable=True, comment="批准时间")

    # 产值发布幂等标记：**提交 ≠ 批准** —— 提交只表示"写完了"，不表示"有人核对过"。
    # 产值只在批准时进入统计（置位），退回时清空，避免同一笔产值被反复计入。
    # 参考 OpenConstructionERP 的 diary_labour_published 迁移：改口径若不加幂等标记，
    # 历史已提交数据会在批准瞬间二次计入，项目成本翻倍。
    output_value_published_at = Column(DateTime, nullable=True, comment="产值进入统计的时间（批准时置位，退回时清空）")
    output_value_published_by = Column(StrSafeUUID(as_uuid=True), ForeignKey("users.id"), nullable=True, comment="产值发布操作人")
    # 试点量化埋点：AI 草稿原始快照（from-recognition 创建时写入，提交时与最终内容对比算修改比）
    ai_generated = Column(Boolean, default=False, nullable=False, comment="是否由 AI 识别生成")
    ai_draft_snapshot = Column(JSON, nullable=True, comment="AI 草稿原始内容快照")
    source_kind = Column(String(24), nullable=False, server_default="legacy_unknown", default="legacy_unknown", comment="来源种类：real_capture/demo/synthetic/legacy_unknown（R13；不在演示清单里也不等于真实）")
    revision_number = Column(Integer, nullable=False, server_default="1", default=1, comment="内容修订号：每次经服务层的实质修订 +1，历史版本在 daily_log_versions")

    # 关系
    project = relationship("Project", back_populates="daily_logs")
    workpoint = relationship("Workpoint", back_populates="daily_logs")
    creator = relationship("User", back_populates="created_daily_logs", foreign_keys=[created_by])
    images = relationship("DailyLogImage", back_populates="daily_log", cascade="all, delete-orphan")
    field_values = relationship("DailyLogFieldValue", back_populates="daily_log", cascade="all, delete-orphan")
    operation_logs = relationship("OperationLog", back_populates="daily_log", foreign_keys="OperationLog.entity_id", primaryjoin="DailyLog.id == foreign(OperationLog.entity_id)")

    def __repr__(self) -> str:
        return f"<DailyLog {self.date} ({self.status})>"


class DailyLogImage(Base):
    """日报-影像关联表（多对多）"""
    __tablename__ = "daily_log_images"

    id = Column(StrSafeUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    daily_log_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("daily_logs.id", ondelete="CASCADE"), nullable=False, index=True, comment="日报ID")
    image_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("site_images.id", ondelete="CASCADE"), nullable=False, index=True, comment="影像ID")
    created_at = Column(DateTime, default=lambda: utcnow_naive(), nullable=False, comment="关联时间")

    # 关系
    daily_log = relationship("DailyLog", back_populates="images")
    image = relationship("SiteImage", back_populates="daily_log_associations")

    def __repr__(self) -> str:
        return f"<DailyLogImage log={self.daily_log_id} image={self.image_id}>"


class DailyLogVersion(Base):
    """日报历史版本快照 — 每次编辑保存上一版，可回看（交工资料留痕）"""
    __tablename__ = "daily_log_versions"

    id = Column(StrSafeUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    daily_log_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("daily_logs.id", ondelete="CASCADE"), nullable=False, index=True, comment="日报ID")
    version = Column(Integer, nullable=False, comment="版本号（编辑前的最新版本）")
    data = Column(Text, nullable=False, comment="该版本内容快照（JSON）")
    created_by = Column(StrSafeUUID(as_uuid=True), ForeignKey("users.id"), nullable=True, comment="操作人")
    created_at = Column(DateTime, default=lambda: utcnow_naive(), nullable=False, comment="快照时间")

    def __repr__(self) -> str:
        return f"<DailyLogVersion log={self.daily_log_id} v{self.version}>"


class DailyLogFieldValue(Base):
    """模板化字段值。

    核心高频字段仍保留在 DailyLog 列中；模板扩展字段以一行一值保存，便于按字段
    查询、聚合和溯源，而不是把全部信息塞进不可分析的长文本或 JSON。
    """
    __tablename__ = "daily_log_field_values"
    __table_args__ = (
        UniqueConstraint("daily_log_id", "field_key", name="uq_daily_log_field_value"),
    )

    id = Column(StrSafeUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    daily_log_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("daily_logs.id", ondelete="CASCADE"), nullable=False, index=True)
    field_key = Column(String(100), nullable=False, index=True, comment="模板字段编码")
    label = Column(String(200), nullable=False, comment="字段标签快照")
    field_type = Column(String(30), nullable=False, default="text", comment="text/number/date/select/boolean")
    value_text = Column(Text, nullable=True)
    value_number = Column(Numeric(18, 3), nullable=True)
    value_date = Column(Date, nullable=True)
    value_boolean = Column(Boolean, nullable=True)
    value_json = Column(JSON, nullable=True, comment="多选等复合值")
    unit = Column(String(30), nullable=True)
    source = Column(String(20), nullable=False, default="manual", comment="manual/ai/import/system")
    is_confirmed = Column(Boolean, nullable=False, default=True, comment="人工确认状态")
    updated_at = Column(DateTime, default=lambda: utcnow_naive(), onupdate=lambda: utcnow_naive(), nullable=False)

    daily_log = relationship("DailyLog", back_populates="field_values")

    def __repr__(self) -> str:
        return f"<DailyLogFieldValue {self.daily_log_id}:{self.field_key}>"
