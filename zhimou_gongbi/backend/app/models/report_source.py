"""报告来源快照与更正传播（T13）

## 为什么需要一张"逐条来源"表

T03 已经在周/月报上落了 `source_snapshot`（源日报 ID + 版本）、`metric_version`、`source_cutoff_at`，
但那是一个 JSON 列，回答不了三个必答问题：

1. **报告里的某个数字来自哪条记录、哪张影像？** —— 要能逐项跳回（清单 T13 验收项）。
2. **发布后源数据又变了，这份报告还能原样重现吗？** —— 要冻结"当时引用的版本"，而不是"重新算一遍"。
3. **某条实绩被更正后，哪些已发布报告受影响？** —— 要能反查并生成新修订，而不是让旧报告悄悄失真。

`ReportSource` 就是这张逐条来源表：一行 = 报告的一个修订引用的一个源对象
（日报 / 影像 / 实绩账本行），带**内容摘要**，因此可以逐字节校验"文件有没有被换过"。
"""
import uuid
from datetime import datetime

from sqlalchemy import (
    Column, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint,
)
from sqlalchemy.orm import relationship

from app.core.db_types import StrSafeUUID
from app.core.time_utils import utcnow_naive
from app.database import Base


class ReportSourceKind:
    """来源对象类型（字符串常量，不建枚举表：新增类型不需要迁移）。"""
    daily_log = "daily_log"
    image = "image"
    actual_entry = "actual_entry"
    plan_task = "plan_task"
    p6_task = "p6_task"
    p6_import = "p6_import"
    task_plan_mapping = "task_plan_mapping"
    work_task = "work_task"
    issue = "issue"
    historical_batch = "historical_batch"
    historical_period = "historical_period"
    opening_balance = "opening_balance"
    opening_quantity = "opening_quantity"
    progress_basis = "progress_basis"
    progress_weight = "progress_weight"
    plan_quantity = "plan_quantity"
    capture_revision = "capture_revision"
    ai_run = "ai_run"
    image_clue_decision = "image_clue_decision"


class ReportSource(Base):
    """报告修订冻结的逐条来源。"""

    __tablename__ = "report_sources"
    __table_args__ = (
        # 同一报告 + 同一来源对象只允许一行（重复引用不重复计）
        UniqueConstraint("report_kind", "report_id", "source_kind", "source_id", name="uq_report_source"),
        Index("ix_report_sources_lookup", "source_kind", "source_id"),
        Index("ix_report_sources_report", "report_kind", "report_id"),
    )

    id = Column(StrSafeUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id = Column(
        StrSafeUUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True,
    )
    report_kind = Column(String(16), nullable=False, comment="weekly / monthly")
    report_id = Column(StrSafeUUID(as_uuid=True), nullable=False, comment="报告 id（周报或月报）")
    report_revision = Column(Integer, nullable=False, default=1, comment="报告修订号快照")

    source_kind = Column(String(24), nullable=False, comment="daily_log / image / actual_entry / plan_task")
    source_id = Column(StrSafeUUID(as_uuid=True), nullable=False, comment="源对象 id")
    source_version = Column(Integer, nullable=True, comment="引用时的源对象版本（日报 version / 实绩序号）")
    # 内容摘要：报告发布后源文件被换掉时必须能检出（R14：不能只校验 ID）
    content_sha256 = Column(String(64), nullable=True, comment="引用时的内容摘要（影像原件 sha256 / 日报内容哈希）")
    # 影像专用：便于"图片字节变动检测失败"的显式上报
    file_path = Column(String(500), nullable=True)
    captured_at = Column(DateTime, nullable=True, comment="源对象时间（影像拍摄时间 / 日报日期）")
    note = Column(Text, nullable=True)

    created_at = Column(DateTime, default=lambda: utcnow_naive(), nullable=False)
