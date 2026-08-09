"""AIServiceFactory — AI 供应商工厂（读取环境变量 + 显式 demo 模式）"""
import logging
import os

from app.ai.base_provider import AIRecognitionProvider
from app.ai.glm_provider import GLM4VProvider
from app.ai.qwen_provider import QwenVLProvider
from app.ai.openai_provider import OpenAIProvider
from app.ai.jiaorong_provider import JiaorongProvider
from app.ai.rule_engine import RuleEngineProvider
from app.config import settings
from app.core.exceptions import AppException

logger = logging.getLogger(__name__)

# 供应商注册表
PROVIDER_REGISTRY = {
    "glm-4v": GLM4VProvider,
    "qwen-vl": QwenVLProvider,
    "gpt-4o": OpenAIProvider,
    "jiaorong": JiaorongProvider,
}


class AIServiceUnavailable(AppException):
    """AI 识别服务不可用（无 Key / 调用失败 / 未知供应商）

    替代旧版"静默降级到规则引擎并伪造高置信度"的伪真实行为：
    明确抛错，前端据错误状态提示用户配置 AI，绝不偷换为规则引擎冒充真实 AI。
    """

    def __init__(self, message: str = "AI 识别服务暂不可用", data=None):
        super().__init__(message=message, code=503, data=data)


class AIServiceFactory:
    """AI 服务工厂

    读取 AI_PROVIDER 和 AI_API_KEY 环境变量：
    - DEMO_MODE=true → 使用规则引擎（source=demo，低置信度，诚实标注演示）
    - 有 API Key → 实例化对应真实 Provider
    - 无 API Key / 未知供应商 → 明确抛 AIServiceUnavailable，不静默降级、不伪造高置信度
    """

    @classmethod
    def is_demo_mode(cls) -> bool:
        """是否开启 DEMO 模式。

        NOTE: app/config.py 的 Settings 归安全工程师维护，当前未提供 DEMO_MODE 字段；
        此处从环境变量 DEMO_MODE 读取（"1/true/yes/on" 视为开启）。
        待后端在 app/config.py 的 Settings 中补充 `DEMO_MODE: bool = False`（env=DEMO_MODE）
        后，可改为 `return settings.DEMO_MODE` 统一经配置中心管理。
        """
        return os.getenv("DEMO_MODE", "false").lower() in ("1", "true", "yes", "on")

    _instance: AIRecognitionProvider = None
    _initialized: bool = False

    @classmethod
    def check_api_key(cls) -> bool:
        """检查 API Key 是否配置（交融 ZHIMOU_AI_API_KEY 或通用 AI_API_KEY）"""
        return bool(settings.ZHIMOU_AI_API_KEY or settings.AI_API_KEY)

    @classmethod
    def create_provider(cls) -> AIRecognitionProvider:
        """创建供应商实例（在 DEMO 模式外，无 Key 直接抛错，绝不静默降级）"""
        if cls.is_demo_mode():
            logger.info("DEMO_MODE 开启：使用规则引擎（source=demo，低置信度，不作伪 AI）")
            return RuleEngineProvider(demo=True)

        provider_name = settings.AI_PROVIDER.lower().strip()
        provider_cls = PROVIDER_REGISTRY.get(provider_name)

        if provider_cls and cls.check_api_key():
            logger.info("创建 AI 供应商: %s（真实调用模式）", provider_name)
            return provider_cls()

        # 明确报错：不静默降级、不伪造高置信度
        if not cls.check_api_key():
            raise AIServiceUnavailable(
                "未配置 AI_API_KEY / ZHIMOU_AI_API_KEY，无法调用真实识别服务（已禁用静默降级，请配置密钥或开启 DEMO_MODE）"
            )
        raise AIServiceUnavailable(
            f"未知的 AI 供应商: {provider_name}，无法调用真实识别服务（请检查 AI_PROVIDER 配置）"
        )

    @classmethod
    def get_active_provider(cls) -> AIRecognitionProvider:
        """获取当前活跃的供应商（单例）"""
        if not cls._initialized:
            cls._instance = cls.create_provider()
            cls._initialized = True
        return cls._instance

    @classmethod
    def get_status(cls) -> dict:
        """获取 AI 服务状态（不触发 Provider 实例化，避免无 Key 时抛错）"""
        if cls.is_demo_mode():
            mode, available, provider = "demo", True, "rule_engine"
        elif cls.check_api_key():
            mode, available, provider = "real", True, settings.AI_PROVIDER
        else:
            mode, available, provider = "unavailable", False, "none"

        return {
            "provider": provider,
            "mode": mode,
            "available": available,
            "api_key_configured": cls.check_api_key(),
            "demo_mode": cls.is_demo_mode(),
        }

    @classmethod
    async def sync_runtime_config(cls):
        """从数据库 system_config 同步 AI 配置到运行时（热更新，无需重启）

        - DB 中有配置则覆盖 .env（settings 单例）
        - DB 未初始化/读取失败时静默沿用 .env
        - 同步后 reset()，下次请求重建 Provider 即生效
        """
        from app.services.system_config_service import system_config_service

        try:
            cfg = await system_config_service.get_ai_config_raw()
        except Exception as e:  # 表不存在等
            logger.warning("读取系统 AI 配置失败，沿用 .env：%s", e)
            return

        settings.AI_PROVIDER = cfg["provider"]
        if cfg["api_key"]:
            settings.AI_API_KEY = cfg["api_key"]
            settings.ZHIMOU_AI_API_KEY = cfg["api_key"]
        if cfg["api_base_url"]:
            settings.AI_API_BASE_URL = cfg["api_base_url"]
        if cfg["model"]:
            settings.AI_MODEL = cfg["model"]

        cls.reset()
        logger.info(
            "AI 配置已同步：provider=%s, mode=%s",
            cfg["provider"],
            "real" if cfg["api_key"] else "fallback",
        )

    @classmethod
    def reset(cls):
        """重置（测试用 / 配置热更新后调用）"""
        cls._instance = None
        cls._initialized = False
