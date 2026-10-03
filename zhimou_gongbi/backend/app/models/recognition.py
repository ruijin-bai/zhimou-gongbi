"""RecognitionResult 识别结果表 ORM 模型"""
import enum
import uuid
from datetime import datetime, timezone, timezone

from sqlalchemy import Column, String, Float, DateTime, ForeignKey, Enum as SAEnum, JSON, Text, Boolean
from sqlalchemy import UUID
from sqlalchemy.orm import relationship
from app.core.db_types import StrSafeUUID

from app.database import Base
from app.core.time_utils import utcnow_naive


class RecognitionSource(str, enum.Enum):
    """识别来源枚举

    重要：本项目**只产生 ai 来源**。识别链路不存在规则引擎/演示降级——
    未配置密钥或调用失败时直接抛 AIServiceUnavailable，绝不伪造结果
    （见 app/ai/factory.py）。

    rule_engine / demo 仅为兼容历史数据保留，新代码不得写入这两个值；
    unknown 用于模型返回来源不合法时的诚实标注（同时置 needs_review）。
    """
    ai = "ai"                      # 真实 AI 识别（唯一有效来源）
    unknown = "unknown"            # 来源缺失/不合法，需人工复核
    rule_engine = "rule_engine"    # 【历史遗留】不再产生
    demo = "demo"                  # 【历史遗留】不再产生


class RecognitionResult(Base):
    """AI识别结果表（1:1 关联 SiteImage）"""
    __tablename__ = "recognition_results"

    id = Column(StrSafeUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    image_id = Column(StrSafeUUID(as_uuid=True), ForeignKey("site_images.id", ondelete="CASCADE"), nullable=False, unique=True, index=True, comment="关联影像")
    # 6类施工要素
    construction_part = Column(Text, nullable=True, comment="施工部位")
    process = Column(Text, nullable=True, comment="工序内容")
    personnel = Column(Text, nullable=True, comment="人员投入")
    machinery = Column(Text, nullable=True, comment="机械投入")
    materials = Column(Text, nullable=True, comment="材料使用")
    completion_status = Column(Text, nullable=True, comment="完成状态")
    issues = Column(Text, nullable=True, comment="现场问题")
    # 元信息
    confidence = Column(Float, nullable=True, default=None, comment="置信度(0-1)；NULL=模型未给出，不编造数字")
    rationale = Column(Text, nullable=True, comment="模型给出的判断依据（依据画面哪些可见特征）")
    source = Column(SAEnum(RecognitionSource), nullable=False, default=RecognitionSource.rule_engine, comment="识别来源")
    ai_provider = Column(String(50), nullable=True, comment="AI供应商")
    original_elements = Column(JSON, nullable=True, comment="原始识别结果JSON")
    is_demo = Column(Boolean, default=False, nullable=False, comment="是否演示模式产出")
    needs_review = Column(Boolean, default=False, nullable=False, index=True, comment="关键字段缺失需人工复核")
    created_at = Column(DateTime, default=lambda: utcnow_naive(), nullable=False, comment="识别时间")
    updated_at = Column(DateTime, default=lambda: utcnow_naive(), onupdate=lambda: utcnow_naive(), nullable=False, comment="更新时间")

    # 关系
    image = relationship("SiteImage", back_populates="recognition_result")

    def __repr__(self) -> str:
        return f"<RecognitionResult image={self.image_id} source={self.source} confidence={self.confidence}>"
