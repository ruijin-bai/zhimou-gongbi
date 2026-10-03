"""预警、通知与反馈（T10）—— Warning / WarningEvent / OutboxDelivery

## 为什么预警要落成表，而不是每次查询现算

现算有三个必然问题：
1. **无法追责与闭环**。谁确认了、谁处置了、什么时候复查关闭，没有地方存。
2. **重试会重复通知**。没有"这件事只通知一次"的持久事实，每次扫描都会再发一遍。
3. **口径会漂移**。阈值改了以后，上个月为什么报这条预警就说不清了。

所以：`Warning` = 一条有生命周期、有证据、有责任人的异常；`WarningEvent` = 它的每次流转；
`OutboxDelivery` = 待投递通知（与业务事件**同事务**入库，提交后再投递）。

## 几条硬规则

- `evidence_sufficient=False` 表示"证据不足"，必须**单列**，不得与"实际落后"混在一起显示。
- 通知只经 outbox：与业务事件同事务写入 → 提交后投递 → 失败重试且**同一事件同一渠道同一收件人只投一次**。
- 同一责任人不得独立复查自己的处置（R05 的同类要求）。
- 退回与重开保留**轮次**（round），历史轮次不删。
"""
import enum
import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean, Column, DateTime, Enum as SAEnum, ForeignKey, Index, Integer,
    Numeric, String, Text, UniqueConstraint,
)
from sqlalchemy.orm import relationship

from app.core.db_types import StrSafeUUID
from app.core.time_utils import utcnow_naive
from app.database import Base


class WarningStatus(str, enum.Enum):
    """预警生命周期：open → acknowledged → in_progress → pending_review → closed。

    额外允许从任意中间态 `dismissed`（证据不足/误报，需写明原因），
    以及从 pending_review 或 closed **退回/重开**（round +1，历史保留）。
    """
    open = "open"
    acknowledged = "acknowledged"
    in_progress = "in_progress"
    pending_review = "pending_review"
    closed = "closed"
    dismissed = "dismissed"


class WarningSeverity(str, enum.Enum):
    info = "info"
    warning = "warning"
    critical = "critical"


class OutboxStatus(str, enum.Enum):
    pending = "pending"
    delivered = "delivered"
    failed = "failed"
    skipped = "skipped"


class Warning(Base):
    """一条异常/预警。规则命中一次只有一条（幂等键唯一）。"""

    __tablename__ = "warnings"
    __table_args__ = (
        # 幂等键：同一规则版本 + 同一对象 + 同一口径（as_of/截点）只能有一条预警
        UniqueConstraint("dedup_key", name="uq_warning_dedup_key"),
        Index("ix_warnings_project_status", "project_id", "status"),
        Index("ix_warnings_subject", "subject_type", "subject_id"),
    )

    id = Column(StrSafeUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id = Column(
        StrSafeUUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True, comment="所属项目",
    )
    # ---- 规则与口径（版本化，保证"当时为什么报"可复算）----
    rule_code = Column(String(48), nullable=False, comment="规则编码，如 P6_TASK_OVERDUE")
    rule_version = Column(String(24), nullable=False, comment="规则版本；阈值改动必须升版本")
    rule_params = Column(Text, nullable=True, comment="本次判定使用的阈值 JSON")
    plan_version = Column(String(64), nullable=True, comment="计划版本（P6 导入批次 id）")
    as_of = Column(DateTime, nullable=True, comment="口径发生日期截点")
    fact_cutoff = Column(DateTime, nullable=True, comment="已知事实截点")

    # ---- 对象与证据 ----
    subject_type = Column(String(32), nullable=False, comment="对象类型：p6_task / workpoint / work_task")
    subject_id = Column(String(64), nullable=False, comment="对象 ID（源系统 id 或内部 id）")
    subject_label = Column(String(255), nullable=True, comment="对象名称快照（列表直接可读）")
    severity = Column(SAEnum(WarningSeverity, native_enum=False), nullable=False, default=WarningSeverity.warning)
    title = Column(String(255), nullable=False, comment="一句话说明发生了什么")
    detail = Column(Text, nullable=True, comment="可解释来源：偏差数值、依据、缺口")
    evidence_refs = Column(Text, nullable=True, comment="证据引用 JSON（影像 id / 日报 id / 作业 id）")
    evidence_sufficient = Column(
        Boolean, nullable=False, default=True, server_default="1",
        comment="证据是否充分。False 表示'未报/证据不足'，必须与实际落后分开显示",
    )
    dedup_key = Column(String(200), nullable=False, comment="幂等键：规则+对象+口径")

    # ---- 责任与时限 ----
    owner_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, comment="责任人")
    owner_name = Column(String(120), nullable=True, comment="责任人姓名快照")
    due_date = Column(DateTime, nullable=True, comment="处置期限")
    linked_issue_id = Column(
        StrSafeUUID(as_uuid=True), ForeignKey("issues.id", ondelete="SET NULL"),
        nullable=True, comment="已登记为现场问题的关联条目（避免两套处置台账）",
    )

    # ---- 生命周期 ----
    status = Column(SAEnum(WarningStatus, native_enum=False), nullable=False, default=WarningStatus.open, index=True)
    round = Column(Integer, nullable=False, default=1, server_default="1", comment="轮次：退回/重开 +1，历史轮次保留")
    version = Column(Integer, nullable=False, default=1, server_default="1")
    acknowledged_by = Column(StrSafeUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    acknowledged_at = Column(DateTime, nullable=True)
    closed_by = Column(StrSafeUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    closed_at = Column(DateTime, nullable=True)
    close_note = Column(Text, nullable=True, comment="复查结论")
    created_at = Column(DateTime, default=lambda: utcnow_naive(), nullable=False)
    updated_at = Column(DateTime, default=lambda: utcnow_naive(), onupdate=lambda: utcnow_naive(), nullable=False)

    events = relationship("WarningEvent", back_populates="warning", cascade="all, delete-orphan")
    owner = relationship("User", foreign_keys=[owner_id])


class WarningEvent(Base):
    """预警流转事件（只追加）。"""

    __tablename__ = "warning_events"

    id = Column(StrSafeUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    warning_id = Column(
        StrSafeUUID(as_uuid=True), ForeignKey("warnings.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    round = Column(Integer, nullable=False, default=1, comment="所属轮次")
    action = Column(String(32), nullable=False, comment="create/acknowledge/start/submit_review/close/reopen/dismiss/deliver")
    from_status = Column(String(24), nullable=True)
    to_status = Column(String(24), nullable=True)
    actor_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    actor_name = Column(String(120), nullable=True)
    note = Column(Text, nullable=True)
    created_at = Column(DateTime, default=lambda: utcnow_naive(), nullable=False)

    warning = relationship("Warning", back_populates="events")


class OutboxDelivery(Base):
    """待投递通知（事务性 outbox）。

    与业务事件**同事务**入库；提交后再投递。唯一键保证
    "同一事件 + 同一渠道 + 同一收件人"只投一次（重试不重复通知）。
    """

    __tablename__ = "outbox_deliveries"
    __table_args__ = (
        UniqueConstraint("event_key", "channel", "recipient_ref", name="uq_outbox_delivery_target"),
        Index("ix_outbox_status_next_attempt", "status", "next_attempt_at"),
    )

    id = Column(StrSafeUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=True, index=True)
    warning_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("warnings.id", ondelete="CASCADE"), nullable=True, index=True)
    event_key = Column(String(200), nullable=False, comment="业务事件幂等键（同事件只投一次）")
    channel = Column(String(24), nullable=False, default="in_app", comment="in_app / email / sms / webhook")
    recipient_ref = Column(String(120), nullable=False, comment="收件人引用（用户 id 或外部地址标识，不存明文密钥）")
    payload = Column(Text, nullable=True, comment="投递载荷 JSON（不含密钥）")
    status = Column(SAEnum(OutboxStatus, native_enum=False), nullable=False, default=OutboxStatus.pending, index=True)
    attempt = Column(Integer, nullable=False, default=0, server_default="0")
    next_attempt_at = Column(DateTime, nullable=True)
    receipt = Column(String(255), nullable=True, comment="投递回执；已读时间独立记录")
    read_at = Column(DateTime, nullable=True, comment="收件人已读时间，投递不等于已读")
    last_error = Column(Text, nullable=True)
    delivered_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=lambda: utcnow_naive(), nullable=False)
    updated_at = Column(DateTime, default=lambda: utcnow_naive(), onupdate=lambda: utcnow_naive(), nullable=False)
