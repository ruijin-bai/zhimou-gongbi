"""AIRecognitionProvider 抽象基类 — 统一多模态识别接口"""
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Dict, Optional


@dataclass
class RecognitionElements:
    """识别结果 — 6类施工要素"""
    construction_part: Optional[str] = None       # 施工部位
    process: Optional[str] = None                  # 工序内容
    personnel: Optional[str] = None                # 人员投入
    machinery: Optional[str] = None                # 机械投入
    materials: Optional[str] = None                # 材料使用
    completion_status: Optional[str] = None        # 完成状态
    issues: Optional[str] = None                   # 现场问题
    confidence: float = 0.0                        # 置信度(0-1)
    source: str = "ai"                             # 来源: ai / rule_engine
    ai_provider: Optional[str] = None              # AI供应商名称
    original_elements: Optional[Dict[str, Any]] = field(default_factory=dict)  # 原始结果
    is_demo: bool = False              # 是否 DEMO 模式产出（诚实标注，非真实 AI）
    needs_review: bool = False         # 模型输出关键字段缺失/异常，标记待人工复核（LLM 信任边界）

    def to_dict(self) -> Dict[str, Any]:
        """转为字典"""
        return {
            "construction_part": self.construction_part,
            "process": self.process,
            "personnel": self.personnel,
            "machinery": self.machinery,
            "materials": self.materials,
            "completion_status": self.completion_status,
            "issues": self.issues,
            "confidence": self.confidence,
            "source": self.source,
            "ai_provider": self.ai_provider,
            "original_elements": self.original_elements,
            "is_demo": self.is_demo,
            "needs_review": self.needs_review,
        }


class AIRecognitionProvider(ABC):
    """AI 识别供应商抽象基类"""

    @abstractmethod
    async def recognize(self, image_path: str, metadata: Dict[str, Any]) -> RecognitionElements:
        """识别 6 类施工要素

        Args:
            image_path: 图片文件路径
            metadata: 影像元数据（分部分项/部位/采集方式等）

        Returns:
            RecognitionElements: 识别结果
        """
        ...

    @abstractmethod
    def get_provider_name(self) -> str:
        """获取供应商名称"""
        ...

    @abstractmethod
    def is_available(self) -> bool:
        """检查是否可用（API Key 是否配置）"""
        ...
