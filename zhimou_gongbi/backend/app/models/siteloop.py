"""现场闭环（SiteLoop）—— 快报草稿、Agent 运行与建议、固定模板报告、周产值记录。

设计边界（与既有领域契约一致）：
- `capture_drafts` 只是"现场快报"的草稿容器：AI 建议（parse）与人工确认（confirmed）分列保存，
  提交后转成既有日报（daily_logs）走原有复核/批准/账本链路，不另起一条量值账。
- `agent_runs` / `agent_suggestions` 记录每个 Agent 读取了哪些数据（tool_calls）、给出什么建议、
  依据（evidence）是什么、谁如何处置（采纳/驳回/修正）。建议本身不改变任何业务事实。
- `report_editions` 固定模板周月报：数值由程序按口径计算并冻结来源，叙述只填模板槽位；
  已发布版本不可修改，修订生成新 revision。
- `weekly_value_records` 周度产值记录：区分真实导入与仿真，仿真数据只能作演示/约束，不进入正式统计口径。
"""
import enum
import uuid

from sqlalchemy import (
    Column, Date, DateTime, ForeignKey, Index, Integer, JSON, Numeric, String, Text, UniqueConstraint,
)

from app.core.db_types import StrSafeUUID
from app.core.time_utils import utcnow_naive
from app.database import Base


class WorkbenchRole(str, enum.Enum):
    """工作台视角（岗位），与权限角色 UserRole 独立：权限决定能做什么，视角决定先看什么。"""
    leader = "leader"            # 领导：偏差、风险、待决策
    engineering = "engineering"  # 工程：任务、待办、进度风险
    commercial = "commercial"    # 商务：产值、价格依据、清单映射
    safety = "safety"            # 安全质量：隐患、整改、复查
    field = "field"              # 现场：我的快报、退回、整改


class CaptureDraftStatus(str, enum.Enum):
    draft = "draft"
    submitted = "submitted"
    discarded = "discarded"


class CaptureDraft(Base):
    """现场快报草稿（语音/短文本/照片 → 结构化草稿 → 人工确认 → 日报）。"""
    __tablename__ = "capture_drafts"
    __table_args__ = (
        UniqueConstraint("project_id", "created_by", "client_draft_id", name="uq_capture_draft_client"),
        Index("ix_capture_drafts_project_status", "project_id", "status"),
    )

    id = Column(StrSafeUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    client_draft_id = Column(String(80), nullable=False, comment="客户端草稿ID（弱网重放幂等键）")
    channel = Column(String(16), nullable=False, default="text", comment="voice/text/photo")
    raw_text = Column(Text, nullable=True, comment="现场原话/短文本（语音为转写文本）")
    occurrence_date = Column(Date, nullable=True, comment="施工日期")
    image_ids = Column(JSON, nullable=True, comment="已上传佐证影像ID")
    parse = Column(JSON, nullable=True, comment="采集整理Agent的结构化建议（含候选与依据），不是事实")
    agent_run_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("agent_runs.id", ondelete="SET NULL"), nullable=True)
    confirmed = Column(JSON, nullable=True, comment="人工确认值（数量/单位/任务/人数/机械等）")
    corrections = Column(JSON, nullable=True, comment="人工对AI建议的修正记录")
    status = Column(String(16), nullable=False, default=CaptureDraftStatus.draft.value)
    daily_log_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("daily_logs.id", ondelete="SET NULL"), nullable=True)
    source_kind = Column(String(24), nullable=False, default="real_capture", comment="real_capture/synthetic/demo")
    created_by = Column(StrSafeUUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    created_at = Column(DateTime, default=lambda: utcnow_naive(), nullable=False)
    updated_at = Column(DateTime, default=lambda: utcnow_naive(), onupdate=lambda: utcnow_naive(), nullable=False)
    submitted_at = Column(DateTime, nullable=True)


class AgentRun(Base):
    """一次 Agent 运行：读了什么、用什么引擎、产出什么。"""
    __tablename__ = "agent_runs"
    __table_args__ = (Index("ix_agent_runs_project_agent", "project_id", "agent_code", "started_at"),)

    id = Column(StrSafeUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    agent_code = Column(String(32), nullable=False)
    trigger = Column(String(16), nullable=False, default="manual", comment="manual/event/scheduled/simulation")
    subject_type = Column(String(32), nullable=True)
    subject_id = Column(String(64), nullable=True)
    engine = Column(String(64), nullable=False, comment="rules:v1 / llm:<model> / vision:<model> / sim-annotation")
    status = Column(String(16), nullable=False, default="succeeded", comment="succeeded/failed/partial")
    input_digest = Column(JSON, nullable=True)
    tool_calls = Column(JSON, nullable=True, comment="[{tool,args,summary}]")
    output = Column(JSON, nullable=True)
    error = Column(Text, nullable=True)
    started_by = Column(StrSafeUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    started_at = Column(DateTime, default=lambda: utcnow_naive(), nullable=False)
    finished_at = Column(DateTime, nullable=True)
    duration_ms = Column(Integer, nullable=True)


class AgentSuggestion(Base):
    """Agent 建议：带依据、可采纳/驳回/修正，处置结果可追踪到业务对象。"""
    __tablename__ = "agent_suggestions"
    __table_args__ = (
        Index("ix_agent_suggestions_project_status", "project_id", "status", "agent_code"),
        Index("ix_agent_suggestions_dedupe", "project_id", "agent_code", "dedupe_key"),
    )

    id = Column(StrSafeUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    run_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("agent_runs.id", ondelete="CASCADE"), nullable=False, index=True)
    project_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    agent_code = Column(String(32), nullable=False)
    kind = Column(String(40), nullable=False)
    severity = Column(String(16), nullable=False, default="medium", comment="info/low/medium/high/critical")
    title = Column(String(300), nullable=False)
    body = Column(Text, nullable=True)
    evidence = Column(JSON, nullable=True, comment="[{type,id,label,value}] 依据，必须可回查")
    proposed_action = Column(JSON, nullable=True)
    subject_type = Column(String(32), nullable=True)
    subject_id = Column(String(64), nullable=True)
    dedupe_key = Column(String(160), nullable=True)
    audience = Column(String(24), nullable=True, comment="建议优先展示的工作台视角")
    status = Column(String(16), nullable=False, default="open", comment="open/accepted/rejected/corrected/resolved/expired")
    decided_by = Column(StrSafeUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    decided_at = Column(DateTime, nullable=True)
    decision_note = Column(Text, nullable=True)
    correction = Column(JSON, nullable=True)
    result_type = Column(String(32), nullable=True)
    result_id = Column(String(64), nullable=True)
    created_at = Column(DateTime, default=lambda: utcnow_naive(), nullable=False)


class ReportEdition(Base):
    """固定模板周报/月报的一个版本。published 后不可改；修订另起 revision。"""
    __tablename__ = "report_editions"
    __table_args__ = (
        UniqueConstraint("project_id", "template_code", "period_start", "revision", name="uq_report_edition_revision"),
        Index("ix_report_editions_period", "project_id", "template_code", "period_start"),
    )

    id = Column(StrSafeUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    template_code = Column(String(32), nullable=False)
    template_version = Column(String(16), nullable=False)
    period_start = Column(Date, nullable=False)
    period_end = Column(Date, nullable=False)
    revision = Column(Integer, nullable=False, default=1)
    revision_of_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("report_editions.id", ondelete="RESTRICT"), nullable=True)
    status = Column(String(16), nullable=False, default="draft", comment="draft/published/superseded")
    data_cutoff = Column(DateTime, nullable=False, comment="已知事实截点")
    metrics = Column(JSON, nullable=False)
    sections = Column(JSON, nullable=False)
    source_refs = Column(JSON, nullable=True)
    narrative_engine = Column(String(64), nullable=True)
    content_sha256 = Column(String(64), nullable=True)
    change_note = Column(Text, nullable=True)
    created_by = Column(StrSafeUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime, default=lambda: utcnow_naive(), nullable=False)
    published_by = Column(StrSafeUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    published_at = Column(DateTime, nullable=True)


class WeeklyValueRecord(Base):
    """周度产值记录（外部台账口径）。真实导入与仿真严格分列。"""
    __tablename__ = "weekly_value_records"
    __table_args__ = (
        UniqueConstraint("project_id", "week_start", "source_kind", name="uq_weekly_value_week_source"),
    )

    id = Column(StrSafeUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    week_start = Column(Date, nullable=False)
    week_end = Column(Date, nullable=False)
    output_value = Column(Numeric(18, 2), nullable=False)
    planned_value = Column(Numeric(18, 2), nullable=True)
    currency = Column(String(8), nullable=False)
    source_kind = Column(String(24), nullable=False, comment="real_import / synthetic")
    source_file = Column(String(255), nullable=True)
    source_row = Column(Integer, nullable=True)
    note = Column(Text, nullable=True)
    created_by = Column(StrSafeUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime, default=lambda: utcnow_naive(), nullable=False)
