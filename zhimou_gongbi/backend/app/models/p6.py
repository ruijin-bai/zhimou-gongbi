"""P6 进度计划导入与分项对齐模型。

计划与固定来源表：
- ``p6_imports``：一次 .xer 导入的批次（含项目、文件名、XER 项目名、sha256 幂等键）。
- ``p6_tasks``：导入批次下的每条 P6 作业，携带「自动/手动对齐到 workpoints」的结果。
- ``p6_source_relations/calendars``：固定批次的关系与日历原始出处。

建表完全兼容 SQLite（StrSafeUUID / 标准类型），与现有模型写法一致，不引入 PG 专属类型。
"""
import uuid
from datetime import datetime, timezone, date

from sqlalchemy import (
    Boolean,
    Column,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    JSON,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import relationship

from app.core.db_types import StrSafeUUID
from app.database import Base
from app.core.time_utils import utcnow_naive


class P6Import(Base):
    """一次 P6 .xer 导入批次。"""

    __tablename__ = "p6_imports"

    id = Column(StrSafeUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id = Column(
        StrSafeUUID(as_uuid=True),
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
        comment="所属项目",
    )
    file_name = Column(String(255), nullable=False, comment="上传文件名")
    xer_project_name = Column(String(255), nullable=True, comment="XER 内 PROJECT 表导出的项目名")
    sha256 = Column(String(64), nullable=True, index=True, comment="文件sha256（同项目同哈希复用版本，仅补缺失出处）")
    data_date = Column(Date, nullable=True, comment="P6 数据日期（last_recalc_date / 计划数据日期）")
    baseline_name = Column(String(255), nullable=True, comment="选定基线名称（XER 内基线/项目基线标识）")
    has_calendar_data = Column(Boolean, nullable=False, default=False, server_default="0", comment="本次导入是否含日历表（缺失时不得声称关键路径分析完成）")
    has_relation_data = Column(Boolean, nullable=False, default=False, server_default="0", comment="本次导入是否含作业关系表（TASKPRED）")
    has_float_data = Column(Boolean, nullable=False, default=False, server_default="0", comment="本次导入是否含浮时/关键标记字段")
    network_metadata = Column(JSON, nullable=True, comment="关系/日历来源捕获与缺口；旧批次为空，不按bool补完整")
    task_count = Column(Integer, default=0, nullable=False, comment="本次导入 P6 作业条数")
    aligned_count = Column(Integer, default=0, nullable=False, comment="其中自动对齐到分项的数量")
    imported_by = Column(
        StrSafeUUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        comment="导入人",
    )
    imported_at = Column(DateTime, nullable=True, comment="导入时间")
    created_at = Column(DateTime, default=lambda: utcnow_naive(), nullable=False, comment="创建时间")
    updated_at = Column(
        DateTime,
        default=lambda: utcnow_naive(),
        onupdate=lambda: utcnow_naive(),
        nullable=False,
        comment="更新时间",
    )

    # 反向关系（项目侧不挂 back_populates，避免改动 Project 模型）
    tasks = relationship(
        "P6Task",
        back_populates="import_rec",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class P6Task(Base):
    """P6 作业（导入后再与 workpoints 对齐）。"""

    __tablename__ = "p6_tasks"
    __table_args__ = (
        # 同一导入批次内，源 P6 作业ID 唯一
        UniqueConstraint("import_id", "task_id", name="uq_p6_task"),
    )

    id = Column(StrSafeUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    import_id = Column(
        StrSafeUUID(as_uuid=True),
        ForeignKey("p6_imports.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
        comment="所属导入批次",
    )
    project_id = Column(
        StrSafeUUID(as_uuid=True),
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
        comment="所属项目（冗余，便于项目级隔离查询）",
    )
    # ---- 源 P6 作业字段（原样落库，便于复核/重对齐）----
    task_id = Column(String(64), nullable=False, comment="源 P6 作业ID（字符串）")
    task_code = Column(String(50), nullable=True, comment="P6 作业代码")
    task_name = Column(String(255), nullable=True, comment="P6 作业名称")
    wbs_path = Column(String(512), nullable=True, comment="由 PROJWBS 拼出的层级路径")
    planned_start = Column(Date, nullable=True, comment="计划开始")
    planned_end = Column(Date, nullable=True, comment="计划完成")
    source_snapshot = Column(JSON, nullable=True, comment="完整XER原行/时间/字段向量及来源SHA；仅补缺出处")
    planned_duration_hours = Column(Numeric(18, 6), nullable=True, comment="XER原计划工期小时；无完整日历不换算为天")
    planned_duration_days = Column(Integer, nullable=True, comment="计划工期（天，可空）")
    planned_quantity = Column(Numeric(18, 3), nullable=True, comment="计划工程量（target_work_qty 等）")
    quantity_unit = Column(String(20), nullable=True, comment="计划工程量单位")
    phys_complete_pct = Column(Numeric(5, 2), nullable=True, comment="P6 报出的实物完成%（**是实际侧口径，不是计划完成度**）")
    # ---- 基线（T09：计划目标必须与"实际完成"分开表达）----
    # P6 的 target_* 是"当前目标"，base_* 是"基线"。两者都不等于实际完成。
    # 原实现把 phys_complete_pct 当计划完成度用，是本任务要修的核心口径错误。
    baseline_start = Column(Date, nullable=True, comment="基线开始（base_start_date）")
    baseline_end = Column(Date, nullable=True, comment="基线完成（base_end_date）")
    target_start = Column(Date, nullable=True, comment="当前目标开始（target_start_date）")
    target_end = Column(Date, nullable=True, comment="当前目标完成（target_end_date）")
    actual_start = Column(Date, nullable=True, comment="P6 记录的实际开始（act_start_date）")
    actual_end = Column(Date, nullable=True, comment="P6 记录的实际完成（act_end_date）")
    # ---- 日历 / 网络关系 / 浮时 / 关键标记（T09：字段缺失必须显示缺失，不凭日期猜）----
    calendar_id = Column(String(64), nullable=True, comment="作业日历 ID（clndr_id）")
    calendar_name = Column(String(255), nullable=True, comment="作业日历名（日历表解析得到，可空）")
    total_float_hours = Column(Numeric(12, 2), nullable=True, comment="总浮时（total_float_hr_cnt，P6 权威值）")
    free_float_hours = Column(Numeric(12, 2), nullable=True, comment="自由浮时（free_float_hr_cnt）")
    is_critical = Column(Boolean, nullable=True, comment="P6 关键作业标记（clndr/critical 字段缺失时为 NULL = 未知，不猜）")
    remaining_duration_hours = Column(Numeric(12, 2), nullable=True, comment="剩余工期（remain_drtn_hr_cnt）")
    # ---- 对齐结果 ----
    workpoint_id = Column(
        StrSafeUUID(as_uuid=True),
        ForeignKey("workpoints.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
        comment="对齐到的系统分项",
    )
    work_task_id = Column(
        StrSafeUUID(as_uuid=True),
        ForeignKey("work_tasks.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
        comment="对齐到的计量任务（T09 任务级映射）：实绩按任务累计，避免同一实绩被多条作业重复计入",
    )
    allocation_rule = Column(
        String(20), nullable=True,
        comment="实绩分配规则：sole(独占) / shared_ratio(按比例) / none(不分配)。shared_ratio 必须给出比例",
    )
    allocation_ratio = Column(Numeric(9, 6), nullable=True, comment="共享作业的实绩分配比例（0-1），sole 时为 1")
    mapping_status = Column(
        String(20), nullable=False, default="pending", server_default="pending",
        comment="映射审核状态：pending 待确认 / confirmed 已人工确认 / rejected 已否决",
    )
    mapping_confirmed_by = Column(StrSafeUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, comment="映射确认人")
    mapping_confirmed_at = Column(DateTime, nullable=True, comment="映射确认时间")
    align_method = Column(
        String(20),
        nullable=True,
        comment="对齐方式：code_exact / name_match / manual / none",
    )
    align_confidence = Column(
        String(10),
        nullable=True,
        comment="对齐置信度：high / medium / low / None（没中）",
    )
    excluded = Column(Boolean, default=False, nullable=False, comment="是否从偏差统计中排除")

    created_at = Column(DateTime, default=lambda: utcnow_naive(), nullable=False, comment="创建时间")
    updated_at = Column(
        DateTime,
        default=lambda: utcnow_naive(),
        onupdate=lambda: utcnow_naive(),
        nullable=False,
        comment="更新时间",
    )

    import_rec = relationship("P6Import", back_populates="tasks")
    workpoint = relationship("Workpoint")


class P6SourceRelation(Base):
    """固定导入批次的 TASKPRED 原行，不跨批次猜端点。"""
    __tablename__ = "p6_source_relations"
    __table_args__ = (UniqueConstraint("import_id", "source_row_number", name="uq_p6_source_relation_row"),)
    id = Column(StrSafeUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    import_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("p6_imports.id", ondelete="CASCADE"), nullable=False, index=True)
    source_row_number = Column(Integer, nullable=False)
    source_relation_id = Column(String(128), nullable=True)
    predecessor_source_id = Column(String(128), nullable=True)
    successor_source_id = Column(String(128), nullable=True)
    predecessor_source_project_id = Column(String(128), nullable=True)
    successor_source_project_id = Column(String(128), nullable=True)
    predecessor_task_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("p6_tasks.id", ondelete="SET NULL"), nullable=True, index=True)
    successor_task_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("p6_tasks.id", ondelete="SET NULL"), nullable=True, index=True)
    relation_type_raw = Column(String(128), nullable=True)
    relation_type = Column(String(2), nullable=True)
    lag_raw = Column(Text, nullable=True)
    lag_hours = Column(Numeric(18, 6), nullable=True)
    parse_status = Column(String(24), nullable=False)
    reasons = Column(JSON, nullable=False)
    raw_fields = Column(JSON, nullable=False)
    captured_at = Column(DateTime, nullable=False, default=lambda: utcnow_naive())


class P6SourceCalendar(Base):
    """完整日历原文；未解码工作时段/例外日时始终标 raw_only。"""
    __tablename__ = "p6_source_calendars"
    __table_args__ = (
        UniqueConstraint("import_id", "source_calendar_id", name="uq_p6_source_calendar_id"),
        UniqueConstraint("import_id", "source_row_number", name="uq_p6_source_calendar_row"),
    )
    id = Column(StrSafeUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    import_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("p6_imports.id", ondelete="CASCADE"), nullable=False, index=True)
    source_row_number = Column(Integer, nullable=False)
    source_calendar_id = Column(String(128), nullable=True)
    name = Column(String(255), nullable=True)
    base_calendar_id = Column(String(128), nullable=True)
    calendar_type_raw = Column(String(128), nullable=True)
    day_hours = Column(Numeric(18, 6), nullable=True)
    week_hours = Column(Numeric(18, 6), nullable=True)
    month_hours = Column(Numeric(18, 6), nullable=True)
    year_hours = Column(Numeric(18, 6), nullable=True)
    calendar_data_raw = Column(Text, nullable=True)
    parse_status = Column(String(24), nullable=False)
    reasons = Column(JSON, nullable=False)
    raw_fields = Column(JSON, nullable=False)
    captured_at = Column(DateTime, nullable=False, default=lambda: utcnow_naive())
