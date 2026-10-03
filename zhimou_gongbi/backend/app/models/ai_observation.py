"""AI 观察与字段确认（T11）—— AIObservation

## 为什么必须单独留一张"每次观察"的表

设计第 5 节要求：**每次识别尝试留存；新识别不覆盖已被正式记录引用的旧结果**（01 §5 `AIObservation`）。

现有 `recognition_results` 与影像 **1:1**（`image_id` 唯一），本质上是"这张图现在的结果"。
一旦重识别，旧结果被替换 —— 于是"当时那条正式日报引用的 AI 依据"就消失了。
这不是缺功能，是**证据链断裂**：事后无法回答"这条量值当时凭什么给的"。

因此 `AIObservation` 是**只追加**的观察历史：
- 一条观察 = 一次识别尝试（job）对一个输入影像集合的输出快照；
- 字段级 `field_citations` 记录"这个字段的值来自哪些输入影像"，不含置信度编造；
- `sufficiency` / `contradictions` 只作**建议**，确认前不得进入实绩（R04）；
- 确认动作单独留痕（谁确认、何时、确认了哪些字段、是否修改过），AI 自己不能改变批准状态。
"""
import enum
import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean, Column, DateTime, Enum as SAEnum, ForeignKey, Index, Integer,
    String, Text, UniqueConstraint,
)
from sqlalchemy.orm import relationship

from app.core.db_types import StrSafeUUID
from app.core.time_utils import utcnow_naive
from app.database import Base


class ObservationStatus(str, enum.Enum):
    """观察的处置状态。

    - `pending`：已产生建议，等人工确认；
    - `confirmed`：字段已被人工确认（确认明细在 confirmations）；
    - `rejected`：人工判定不可用；
    - `failed`：模型调用失败（**失败也是事实，必须留痕**，不得伪装成功）。
    """
    pending = "pending"
    confirmed = "confirmed"
    rejected = "rejected"
    failed = "failed"


class AIObservation(Base):
    """一次识别尝试的输出快照（只追加）。"""

    __tablename__ = "ai_observations"
    __table_args__ = (
        UniqueConstraint("job_id", name="uq_ai_observation_job"),
        Index("ix_ai_observations_image", "primary_image_id", "created_at"),
        Index("ix_ai_observations_daily_log", "daily_log_id"),
    )

    id = Column(StrSafeUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id = Column(
        StrSafeUUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    # 一次识别尝试 = 一个 job（retry 是新的 job，因此也是新的观察，历史不被覆盖）
    job_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("recognition_jobs.id", ondelete="CASCADE"), nullable=False)
    attempt = Column(Integer, nullable=False, default=1, comment="同一影像的第几次尝试")
    primary_image_id = Column(
        StrSafeUUID(as_uuid=True), ForeignKey("site_images.id", ondelete="SET NULL"), nullable=True,
        comment="主输入影像",
    )
    # 证据引用：本次观察实际用到的输入影像 id 列表（JSON 数组），字段级引用见 field_citations
    input_image_ids = Column(Text, nullable=True, comment="输入影像 id 列表（JSON）")
    input_image_sha256 = Column(Text, nullable=True, comment="{image_id: sha256}，用于证明看的是哪一版原件")

    # 模型与提示词来源：可复算"当时用的是哪个模型/提示词"
    provider = Column(String(100), nullable=True)
    model_name = Column(String(150), nullable=True)
    prompt_version = Column(String(100), nullable=True)
    prompt_hash = Column(String(64), nullable=True)

    # 字段输出与引用
    fields = Column(Text, nullable=True, comment="字段输出 JSON：{field_key: value}")
    field_citations = Column(
        Text, nullable=True,
        comment="字段级证据引用 JSON：{field_key: [image_id,...]}；空表示该字段没有可指的证据",
    )
    rationale = Column(Text, nullable=True, comment="模型给出的判断依据（原文），不加工成结论")

    # 建议（不是结论）：充分性与矛盾
    sufficiency = Column(Text, nullable=True, comment="证据充分性建议 JSON：{level, missing:[...], note}")
    contradictions = Column(Text, nullable=True, comment="与既有事实/计划的矛盾建议 JSON 数组")
    suggested_actions = Column(Text, nullable=True, comment="建议动作 JSON 数组（补拍/复核/手工填写）")

    status = Column(
        SAEnum(ObservationStatus, native_enum=False), nullable=False, default=ObservationStatus.pending, index=True,
    )
    failure_code = Column(String(80), nullable=True, comment="失败时的错误码（与 status=failed 配对）")
    failure_reason = Column(Text, nullable=True)

    # 关联到的正式记录（**只读关联**：AI 不能借此改变日报状态）
    daily_log_id = Column(
        StrSafeUUID(as_uuid=True), ForeignKey("daily_logs.id", ondelete="SET NULL"), nullable=True,
        comment="被引用的日报（正式记录引用后，本观察不得被覆盖）",
    )
    referenced_at = Column(DateTime, nullable=True, comment="首次被正式记录引用的时间")

    created_at = Column(DateTime, default=lambda: utcnow_naive(), nullable=False)
    updated_at = Column(DateTime, default=lambda: utcnow_naive(), onupdate=lambda: utcnow_naive(), nullable=False)

    confirmations = relationship(
        "ObservationFieldConfirmation", back_populates="observation", cascade="all, delete-orphan",
    )


class ObservationFieldConfirmation(Base):
    """字段级人工确认（只追加）：AI 建议 → 人确认 → 才可进入实绩。"""

    __tablename__ = "observation_field_confirmations"
    __table_args__ = (
        Index("ix_obs_confirmations_lookup", "observation_id", "field_key"),
    )

    id = Column(StrSafeUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    observation_id = Column(
        StrSafeUUID(as_uuid=True), ForeignKey("ai_observations.id", ondelete="CASCADE"), nullable=False, index=True,
    )
    field_key = Column(String(100), nullable=False)
    ai_value = Column(Text, nullable=True, comment="AI 给出的原值（保留，便于统计修改率）")
    confirmed_value = Column(Text, nullable=True, comment="人工确认值；与 AI 值不同表示人工修改过")
    is_modified = Column(Boolean, nullable=False, default=False, server_default="0", comment="人工是否修改了 AI 值")
    unknown = Column(
        Boolean, nullable=False, default=False, server_default="0",
        comment="确认为'看不清/无法判断'：与'填了 0'完全不同，聚合时按未知处理",
    )
    confirmed_by = Column(StrSafeUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    confirmed_at = Column(DateTime, default=lambda: utcnow_naive(), nullable=False)
    note = Column(Text, nullable=True)

    observation = relationship("AIObservation", back_populates="confirmations")
