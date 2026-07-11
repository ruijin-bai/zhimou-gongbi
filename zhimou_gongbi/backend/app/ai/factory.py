"""AIServiceFactory — AI 供应商工厂（读取环境变量 + 自动降级）"""
import logging

from app.ai.base_provider import AIRecognitionProvider
from app.ai.glm_provider import GLM4VProvider
from app.ai.qwen_provider import QwenVLProvider
from app.ai.openai_provider import OpenAIProvider
from app.ai.jiaorong_provider import JiaorongProvider
from app.ai.rule_engine import RuleEngineProvider
from app.config import settings

logger = logging.getLogger(__name__)

# 供应商注册表
PROVIDER_REGISTRY = {
    "glm-4v": GLM4VProvider,
    "qwen-vl": QwenVLProvider,
    "gpt-4o": OpenAIProvider,
    "jiaorong": JiaorongProvider,
}


class AIServiceFactory:
    """AI 服务工厂

    读取 AI_PROVIDER 和 AI_API_KEY 环境变量：
    - 有 API Key → 实例化对应 Provider
    - 无 API Key 或调用异常 → 降级到 RuleEngineProvider
    """

    _instance: AIRecognitionProvider = None
    _initialized: bool = False

    @classmethod
    def check_api_key(cls) -> bool:
        """检查 API Key 是否配置"""
        return bool(settings.AI_API_KEY)

    @classmethod
    def create_provider(cls) -> AIRecognitionProvider:
        """创建供应商实例"""
        provider_name = settings.AI_PROVIDER.lower().strip()
        provider_cls = PROVIDER_REGISTRY.get(provider_name)

        if provider_cls and cls.check_api_key():
            logger.info("创建 AI 供应商: %s（真实调用模式）", provider_name)
            return provider_cls()
        else:
            if not cls.check_api_key():
                logger.warning("AI_API_KEY 未配置，降级到规则引擎")
            else:
                logger.warning("未知 AI 供应商: %s，降级到规则引擎", provider_name)
            return RuleEngineProvider()

    @classmethod
    def get_active_provider(cls) -> AIRecognitionProvider:
        """获取当前活跃的供应商（单例）"""
        if not cls._initialized:
            cls._instance = cls.create_provider()
            cls._initialized = True
        return cls._instance

    @classmethod
    def get_status(cls) -> dict:
        """获取 AI 服务状态"""
        provider = cls.get_active_provider()
        return {
            "provider": provider.get_provider_name(),
            "mode": "real" if cls.check_api_key() else "fallback",
            "available": provider.is_available(),
            "api_key_configured": cls.check_api_key(),
        }

    @classmethod
    def reset(cls):
        """重置（测试用）"""
        cls._instance = None
        cls._initialized = False
