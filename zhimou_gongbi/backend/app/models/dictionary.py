"""ProjectDictionary 项目数据字典

分包队伍、工程量单位、工序名称原本都是自由文本："张班组"和"张施工队"会被当成两个队伍，
"m³ / 立方米 / M3" 会让累计工程量和占比散架。数据越攒越多，没有受控词表就等于在攒债——
一年后想按队伍或单位做年统计时，清洗成本会超过重新录入。

词表按「项目 + 类别」维护，日报表单据此提供下拉候选（仍允许新增，避免挡住现场）。
"""
from datetime import datetime, timezone

from sqlalchemy import Column, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import relationship

from app.core.db_types import StrSafeUUID
from app.database import Base
from app.core.time_utils import utcnow_naive


class DictionaryCategory(str):
    """词表类别（存字符串，避免枚举迁移成本）"""
    crew = "crew"        # 分包队伍
    unit = "unit"        # 工程量单位
    process = "process"  # 工序名称


class ProjectDictionary(Base):
    __tablename__ = "project_dictionaries"
    __table_args__ = (
        UniqueConstraint("project_id", "category", name="uq_project_dictionary_category"),
    )

    id = Column(StrSafeUUID(as_uuid=True), primary_key=True, default=__import__("uuid").uuid4)
    project_id = Column(
        StrSafeUUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False, index=True, comment="所属项目",
    )
    category = Column(String(20), nullable=False, comment="词表类别：crew/unit/process")
    values = Column(Text, nullable=False, default="[]", comment="词条 JSON 数组")
    revision = Column(Integer, nullable=False, default=1, server_default="1", comment="词表治理版本；缺类别为0，写入须CAS")
    updated_by = Column(StrSafeUUID(as_uuid=True), ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, default=lambda: utcnow_naive(), nullable=False)
    updated_at = Column(
        DateTime, default=lambda: utcnow_naive(),
        onupdate=lambda: utcnow_naive(), nullable=False,
    )

    project = relationship("Project")

    def __repr__(self) -> str:
        return f"<ProjectDictionary {self.category} of {self.project_id}>"
