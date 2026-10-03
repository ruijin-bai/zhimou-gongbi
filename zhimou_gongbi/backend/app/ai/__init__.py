"""AI 多模型服务层 — 统一接口 + 工厂模式 + 自动降级"""
from app.ai.base_provider import AIRecognitionProvider, RecognitionElements
from app.ai.factory import AIServiceFactory

__all__ = [
    "AIRecognitionProvider",
    "RecognitionElements",
    "AIServiceFactory",
]
