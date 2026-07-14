"""SystemConfigService — 系统配置读写（含 AI 配置运行时持久化与脱敏）

设计要点：
- AI 配置以 4 个 key 存入 system_config 表：ai_provider / ai_api_key / ai_api_base_url / ai_model
- 读：DB 有则用 DB，DB 无则回退 .env（settings）
- 写：PUT 接口保存后由 factory.sync_runtime_config() 热加载到运行时
- api_key 安全：GET 返回脱敏（后4位），明文仅后端 factory 内部使用
"""
import logging
from typing import Optional

from sqlalchemy import select

from app.database import async_session_factory
from app.models import SystemConfig
from app.config import settings

logger = logging.getLogger(__name__)

# AI 配置在 system_config 表中的键名与说明
AI_CONFIG_KEYS = {
    "ai_provider": "AI 供应商 (glm-4v/qwen-vl/gpt-4o/jiaorong)",
    "ai_api_key": "AI API Key（明文仅后端使用）",
    "ai_api_base_url": "AI API Base URL",
    "ai_model": "AI 模型名（可空，使用供应商默认）",
}

# 供应商白名单
VALID_PROVIDERS = {"glm-4v", "qwen-vl", "gpt-4o", "jiaorong"}


class SystemConfigService:
    """系统配置服务"""

    async def get_value(self, key: str) -> Optional[str]:
        """读取单个配置值"""
        async with async_session_factory() as db:
            res = await db.execute(select(SystemConfig).where(SystemConfig.key == key))
            row = res.scalar_one_or_none()
            return row.value if row else None

    async def set_value(
        self, key: str, value: Optional[str], description: Optional[str] = None
    ) -> None:
        """写入/更新单个配置值（upsert）"""
        async with async_session_factory() as db:
            res = await db.execute(select(SystemConfig).where(SystemConfig.key == key))
            row = res.scalar_one_or_none()
            if row:
                row.value = value
                if description:
                    row.description = description
            else:
                db.add(SystemConfig(key=key, value=value, description=description))
            await db.commit()

    @staticmethod
    def _mask(api_key: Optional[str]) -> str:
        """API Key 脱敏：仅保留后4位"""
        if not api_key:
            return ""
        if len(api_key) <= 4:
            return "********"
        return "********" + api_key[-4:]

    async def get_ai_config_raw(self) -> dict:
        """含明文 key 的 AI 配置（仅供后端 factory 热加载，不对外暴露）"""
        db_provider = await self.get_value("ai_provider")
        db_key = await self.get_value("ai_api_key")
        db_base = await self.get_value("ai_api_base_url")
        db_model = await self.get_value("ai_model")
        return {
            "provider": db_provider or settings.AI_PROVIDER,
            "api_key": db_key or settings.ZHIMOU_AI_API_KEY or settings.AI_API_KEY,
            "api_base_url": db_base or settings.AI_API_BASE_URL,
            "model": db_model or settings.AI_MODEL,
        }

    async def get_ai_config_masked(self) -> dict:
        """脱敏的 AI 配置（返回给前端展示）"""
        raw = await self.get_ai_config_raw()
        return {
            "provider": raw["provider"],
            "api_key_set": bool(raw["api_key"]),
            "api_key_masked": self._mask(raw["api_key"]),
            "api_base_url": raw["api_base_url"],
            "model": raw["model"],
        }

    async def save_ai_config(self, data: dict) -> dict:
        """保存 AI 配置

        - provider 必须是白名单内值
        - api_key 为空串("")表示不修改（保留 DB 中已有值）
        - 其余字段为空串表示清空
        返回脱敏后的最新配置。
        """
        provider = data.get("provider")
        if provider is not None and provider not in VALID_PROVIDERS:
            raise ValueError(f"不支持的 AI 供应商: {provider}")

        if "provider" in data and data["provider"] is not None:
            await self.set_value("ai_provider", data["provider"], AI_CONFIG_KEYS["ai_provider"])
        if "api_base_url" in data:
            await self.set_value(
                "ai_api_base_url", data["api_base_url"] or None, AI_CONFIG_KEYS["ai_api_base_url"]
            )
        if "model" in data:
            await self.set_value("ai_model", data["model"] or None, AI_CONFIG_KEYS["ai_model"])
        # api_key 仅当非空时更新（空串 = 不修改，避免误清空）
        if data.get("api_key"):
            await self.set_value("ai_api_key", data["api_key"], AI_CONFIG_KEYS["ai_api_key"])

        return await self.get_ai_config_masked()


system_config_service = SystemConfigService()
