"""实绩账本与正式更正（T08）—— WorkTask / ActualEntry / ProjectSourceMapping

## 为什么单独建账本，而不是继续只信 daily_logs

`daily_logs` 是**现场填报文档**：八栏文本 + 几个结构化字段，状态在 draft→pending_review→
submitted 之间流转，编辑就是改列。用它当"量值权威"有三个结构性问题：

1. **改了就查不到原值**。更正只能原地覆盖，历史量消失，R06 要求"更正保留旧内容"做不到。
2. **同部位多工序会互相吞并**。日报按 `workpoint_id` 聚合，一个部位同一天两道工序
   只能填一个 `quantity_done`，两道工序的量要么合并、要么只填一个。
3. **量值没有计量项与单位身份**。`quantity_done + quantity_unit` 是自由文本对，
   "m³"和"m3"是两条聚合线，跨单位相加无人拦截。

所以这里建三张表，把"量值"从"填报文档"里分离出来：

- `work_tasks`：某部位某工序的**可计量任务**（一个部位可有多任务）。
- `actual_entries`：**只追加**的实绩账本行。发布后不改；更正走"冲正 + 替代"。
- `project_source_mappings`：外部权威出处映射（P6/BOQ/交融等），冲突必须显式处理。

## 与 daily_logs 的关系（不是平行体系）

`actual_entries.source_log_id` 指回日报，`source_revision` 记录发布时的日报版本号。
日报仍是**事实录入与复核的界面**；账本只承载"已确认并已发布"的量值。
同一笔量不会两边各算一套：账本发布以日报的 submitted 状态与人工确认为前置条件。

## 数量与单位

`quantity` + `unit` 必须成对，且聚合键含 `unit`（R08）。`Numeric(18,3)` 不用 float。
`currency` 与 `unit_price` 为价格依据留位；`unit_price` 为空时该行**不产生正式金额**。
"""
import enum
import uuid
from datetime import date, datetime

from sqlalchemy import (
    Boolean, Column, Date, DateTime, Enum as SAEnum, ForeignKey, Index, Integer,
    JSON, Numeric, String, Text, UniqueConstraint,
)
from sqlalchemy.orm import relationship

from app.core.db_types import StrSafeUUID
from app.core.time_utils import utcnow_naive
from app.database import Base


class WorkTaskStatus(str, enum.Enum):
    """任务状态：open 可挂实绩；closed 不再接受新实绩（历史保留）"""
    open = "open"
    closed = "closed"


class ActualEntryKind(str, enum.Enum):
    """账本行种类。

    - `original`：正常发布的实绩（净量为正或负都允许，负量属于异常复核范围）
    - `reversal`：冲正行，抵消某一条 original 的全部净量
    - `replacement`：替代行，更正后的正确量
    """
    original = "original"
    reversal = "reversal"
    replacement = "replacement"


class SourceKind(str, enum.Enum):
    """来源种类（R13，与 domain-contracts.md §3.1 固定枚举一致）。

    默认 **legacy_unknown**：没有可判定证据就不许标成真实采集。
    """
    real_capture = "real_capture"
    demo = "demo"
    synthetic = "synthetic"
    legacy_unknown = "legacy_unknown"


class WorkTask(Base):
    """部位 × 工序的可计量任务。

    一个部位可以有多个任务（例如同一段路基上"填筑"与"碾压"），因此唯一键是
    `(project_id, workpoint_id, process_code, metric_code)` 而不是只看部位。
    """

    __tablename__ = "work_tasks"
    __table_args__ = (
        UniqueConstraint(
            "project_id", "workpoint_id", "process_code", "metric_code",
            name="uq_work_task_scope",
        ),
        Index("ix_work_tasks_project_workpoint", "project_id", "workpoint_id"),
    )

    id = Column(StrSafeUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id = Column(
        StrSafeUUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True, comment="所属项目（项目隔离的唯一依据）",
    )
    workpoint_id = Column(
        StrSafeUUID(as_uuid=True), ForeignKey("workpoints.id", ondelete="CASCADE"),
        nullable=False, index=True, comment="所属 WBS/BOQ 节点",
    )
    process_code = Column(String(64), nullable=False, comment="工序编码（同部位区分不同工序）")
    process_name = Column(String(200), nullable=True, comment="工序名称快照")
    metric_code = Column(String(64), nullable=False, default="quantity", comment="计量项编码")
    unit = Column(String(20), nullable=True, comment="计量单位；未配置任务可收事实，不能发布数量实绩")
    target_quantity = Column(Numeric(18, 3), nullable=True, comment="目标量（可空；未知不为 0）")
    unit_price = Column(Numeric(18, 6), nullable=True, comment="经管理配置的单价；发布时冻结，不自动套同部位价格")
    currency = Column(String(8), nullable=True, comment="单价币种；缺失不计算金额")
    price_basis = Column(Text, nullable=True, comment="清单编号/依据版本及认价说明")
    owner_id = Column(
        StrSafeUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True, comment="任务责任人",
    )
    status = Column(
        SAEnum(WorkTaskStatus, native_enum=False), nullable=False, default=WorkTaskStatus.open, comment="任务状态",
    )
    source_kind = Column(
        SAEnum(SourceKind, native_enum=False), nullable=False, default=SourceKind.legacy_unknown,
        comment="来源种类；无可判定证据一律 legacy_unknown",
    )
    created_by = Column(StrSafeUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime, default=lambda: utcnow_naive(), nullable=False)
    updated_at = Column(
        DateTime, default=lambda: utcnow_naive(), onupdate=lambda: utcnow_naive(), nullable=False,
    )

    project = relationship("Project")
    workpoint = relationship("Workpoint")


class TaskPlanMapping(Base):
    """显式计划版本与稳定施工任务关联；调整追加版本，不删除旧依据。"""

    __tablename__ = "task_plan_mappings"
    __table_args__ = (
        UniqueConstraint("p6_task_id", "work_task_id", "version_number", name="uq_task_plan_mapping_version"),
        Index("ix_task_plan_mapping_scope", "project_id", "import_id", "work_task_id"),
    )
    id = Column(StrSafeUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    import_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("p6_imports.id", ondelete="RESTRICT"), nullable=False)
    p6_task_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("p6_tasks.id", ondelete="RESTRICT"), nullable=False, index=True)
    work_task_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("work_tasks.id", ondelete="RESTRICT"), nullable=False, index=True)
    allocation_ratio = Column(Numeric(9, 6), nullable=False, comment="本计划版本内分配比例，同一施工任务合计不得超过1")
    version_number = Column(Integer, nullable=False, default=1)
    is_active = Column(Boolean, nullable=False, default=True)
    confirmed_by = Column(StrSafeUUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    confirmed_at = Column(DateTime, nullable=False, default=lambda: utcnow_naive())
    superseded_at = Column(DateTime, nullable=True, comment="关联失效时间；历史截点仍可重建当时有效版本")
    note = Column(Text, nullable=True)


class ActualEntry(Base):
    """实绩账本（**只追加**）。

    不变量：
    - `release_key` 唯一：一笔实绩只能发布一次；网络重试返回原记录而不是新增一行。
    - 发布后不允许 UPDATE 数量/单位/发生日期；更正由冲正行 + 替代行表达。
    - `(work_task_id, metric_code, unit)` 是聚合键；同部位两工序不互相吞并。
    - 缺依据不出正式金额：`unit_price` 为空的行不计入金额汇总。
    """

    __tablename__ = "actual_entries"
    __table_args__ = (
        UniqueConstraint("release_key", name="uq_actual_entry_release_key"),
        Index("ix_actual_entries_scope_date", "project_id", "work_task_id", "occurrence_date"),
    )

    id = Column(StrSafeUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id = Column(
        StrSafeUUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True, comment="所属项目",
    )
    work_task_id = Column(
        StrSafeUUID(as_uuid=True), ForeignKey("work_tasks.id", ondelete="RESTRICT"),
        nullable=False, index=True, comment="所属计量任务",
    )
    metric_code = Column(String(64), nullable=False, default="quantity", comment="计量项编码")
    quantity = Column(Numeric(18, 3), nullable=False, comment="数量（缺值与 0 必须区分）")
    unit = Column(String(20), nullable=False, comment="单位")
    occurrence_date = Column(Date, nullable=False, index=True, comment="发生日期（as_of 口径）")
    kind = Column(
        SAEnum(ActualEntryKind, native_enum=False), nullable=False, default=ActualEntryKind.original, comment="账本行种类",
    )
    # 更正链：冲正行指向被冲正的 original；替代行指向同一条 original
    corrects_entry_id = Column(
        StrSafeUUID(as_uuid=True), ForeignKey("actual_entries.id", ondelete="RESTRICT"),
        nullable=True, comment="指向被冲正/被替代的原实绩行",
    )
    correction_reason = Column(Text, nullable=True, comment="更正原因（正式更正确认必填）")

    # 来源与依据
    source_kind = Column(
        SAEnum(SourceKind, native_enum=False), nullable=False, default=SourceKind.legacy_unknown, comment="来源种类",
    )
    source_log_id = Column(
        StrSafeUUID(as_uuid=True), ForeignKey("daily_logs.id", ondelete="SET NULL"),
        nullable=True, index=True, comment="来源日报（事实录入界面）",
    )
    source_revision = Column(Integer, nullable=True, comment="发布时日报版本号")
    evidence_image_ids = Column(Text, nullable=True, comment="证据影像 ID 列表（JSON 数组，不含字节）")

    # 价格与币种：留依据，缺依据不出正式金额
    unit_price = Column(Numeric(18, 6), nullable=True, comment="单价快照；为空则该行不出正式金额")
    amount_snapshot = Column(Numeric(18, 2), nullable=True, comment="valuation-v1逐行HALF_UP金额；旧行不回填")
    currency = Column(String(8), nullable=True, comment="币种；与单价成对出现")
    pricing_basis = Column(JSON, nullable=True, comment="发布时固定的单价出处/依据版本；旧行未知，不回填")

    # 发布与幂等
    release_key = Column(String(80), nullable=False, comment="幂等发布键（唯一）")
    released_at = Column(DateTime, nullable=False, default=lambda: utcnow_naive(), comment="入账时间")
    released_by = Column(
        StrSafeUUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False, comment="发布人（批准人）",
    )
    created_at = Column(DateTime, default=lambda: utcnow_naive(), nullable=False)

    work_task = relationship("WorkTask")
    source_log = relationship("DailyLog")
    releaser = relationship("User", foreign_keys=[released_by])


class ProjectSourceMapping(Base):
    """外部权威出处映射（P6 作业、BOQ 清单项、交融等）。

    冲突规则（01 §5）：不能"最后写入覆盖一切"。同一外部对象被映射到不同内部对象时，
    必须显式处理（改映射写新版本，旧版本保留）。
    """

    __tablename__ = "project_source_mappings"
    id = Column(StrSafeUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id = Column(
        StrSafeUUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True, comment="所属项目",
    )
    source_system = Column(String(32), nullable=False, comment="外部系统：p6 / boq / jiaorong / manual")
    external_id = Column(String(128), nullable=False, comment="外部对象 ID（源系统内唯一）")
    source_version = Column(String(64), nullable=False, default="1", comment="来源版本/批次标识")
    target_type = Column(String(32), nullable=False, comment="映射到的内部对象类型：work_task / workpoint / p6_task")
    target_id = Column(StrSafeUUID(as_uuid=True), nullable=False, comment="映射到的内部对象 ID")
    is_active = Column(Boolean, nullable=False, default=True, comment="是否当前有效版本")
    note = Column(Text, nullable=True, comment="映射依据说明")
    synced_at = Column(DateTime, nullable=True, comment="来源同步时间")
    created_by = Column(StrSafeUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime, default=lambda: utcnow_naive(), nullable=False)

    governance_revision = Column(Integer, nullable=False, default=1, server_default="1", comment="同一外部来源版本的治理修订，不覆盖旧指向")
    supersedes_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("project_source_mappings.id", ondelete="RESTRICT"), nullable=True)
    confirmed_by = Column(StrSafeUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    confirmed_at = Column(DateTime, nullable=True, comment="本次明确人工确认时间；旧行不补签")
    __table_args__ = (
        UniqueConstraint("project_id", "source_system", "external_id", "source_version", "governance_revision", name="uq_source_mapping_governance_revision"),
        Index("ix_source_mappings_lookup", "project_id", "source_system", "external_id"),
        Index("uq_source_mapping_active_identity", "project_id", "source_system", "external_id", "source_version", unique=True,
              postgresql_where=is_active.is_(True), sqlite_where=is_active.is_(True)),
    )
