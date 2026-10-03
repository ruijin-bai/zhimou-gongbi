"""SystemConfigService — 系统配置读写（含 AI 配置运行时持久化与脱敏）

设计要点：
- AI 配置以 4 个 key 存入 system_config 表：ai_provider / ai_api_key / ai_api_base_url / ai_model
- 读：DB 有则用 DB，DB 无则回退 .env（settings）
- 写：PUT 接口保存后由 factory.sync_runtime_config() 热加载到运行时
- api_key 安全：
  * 落库以 cryptography.fernet 加密（F-08），密钥取自 ZHIMOU_ENCRYPTION_KEY，缺失时用
    JWT_SECRET 派生并告警；读时解密，对历史明文行兼容并自动重写加密。
  * GET 返回脱敏（后4位），明文仅后端 factory 内部使用。
- api_base_url 安全：保存前做 SSRF 校验（F-07），仅允许 https + 白名单 host，
  拒绝内网/元数据地址。
"""
import base64
import hashlib
import ipaddress
import logging
from typing import Optional
from urllib.parse import urlparse

from sqlalchemy import select
from cryptography.fernet import Fernet, InvalidToken

from app.database import async_session_factory
from app.models import SystemConfig
from app.config import settings

logger = logging.getLogger(__name__)

# AI 配置在 system_config 表中的键名与说明
AI_CONFIG_KEYS = {
    "ai_provider": "AI 供应商 (glm-4v/qwen-vl/gpt-4o/jiaorong)",
    "ai_api_key": "AI API Key（加密存储）",
    "ai_api_base_url": "AI API Base URL",
    "ai_model": "AI 模型名（可空，使用供应商默认）",
}

# 供应商白名单
VALID_PROVIDERS = {"glm-4v", "qwen-vl", "gpt-4o", "jiaorong"}

# ===== AI_API_BASE_URL SSRF 白名单（F-07）=====
# 仅允许 https 且 host 为以下主机或其子域；其余（含内网/元数据）一律拒绝。
_ALLOWED_AI_HOSTS = ("open.bigmodel.cn", "c4ai.ccccltd.cn")


def _fernet() -> Fernet:
    """获取 Fernet 实例（密钥取自 ZHIMOU_ENCRYPTION_KEY，缺失则用 JWT_SECRET 派生并告警）"""
    secret = settings.ZHIMOU_ENCRYPTION_KEY or settings.JWT_SECRET
    if not settings.ZHIMOU_ENCRYPTION_KEY:
        logger.warning(
            "⚠️ 未配置 ZHIMOU_ENCRYPTION_KEY，AI Key 将使用 JWT_SECRET 派生的密钥加密"
            "（仅建议开发环境）。生产环境请设置独立的强加密密钥。"
        )
    digest = hashlib.sha256(secret.encode("utf-8")).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def _encrypt_value(plaintext: Optional[str]) -> Optional[str]:
    """加密（空值原样返回）"""
    if not plaintext:
        return plaintext
    return _fernet().encrypt(plaintext.encode("utf-8")).decode("utf-8")


def _decrypt_value(ciphertext: Optional[str]) -> Optional[str]:
    """解密；失败（含历史明文）返回 None，由调用方决定兼容处理"""
    if not ciphertext:
        return None
    try:
        return _fernet().decrypt(ciphertext.encode("utf-8")).decode("utf-8")
    except (InvalidToken, ValueError):
        return None


def _is_private_ip(host: str) -> bool:
    """判断 host 是否为私有/环回/链路本地/保留 IP"""
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False  # 非 IP 字面量（域名）交给白名单判断
    return ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast


def validate_ai_base_url(url: Optional[str]) -> Optional[str]:
    """SSRF 校验（F-07）：仅允许 https 且 host 在白名单，拒绝内网/元数据地址。

    返回原值；不合法则抛出 ValueError。
    """
    if not url:
        return url
    parsed = urlparse(url)
    if parsed.scheme != "https":
        raise ValueError("AI_API_BASE_URL 仅允许 https:// 协议")
    host = (parsed.hostname or "").lower()
    if not host:
        raise ValueError("AI_API_BASE_URL 缺少合法主机名")
    if host in ("localhost", "0.0.0.0", "::1", "127.0.0.1", "169.254.169.254"):
        raise ValueError("AI_API_BASE_URL 不允许指向本地或元数据地址")
    if _is_private_ip(host):
        raise ValueError("AI_API_BASE_URL 不允许指向内网地址")
    if not any(host == h or host.endswith("." + h) for h in _ALLOWED_AI_HOSTS):
        raise ValueError(
            f"AI_API_BASE_URL 主机不在允许白名单：{', '.join(_ALLOWED_AI_HOSTS)}"
        )
    return url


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
        """含明文 key 的 AI 配置（仅供后端 factory 热加载，不对外暴露）

        api_key 列已加密存储，此处解密；对历史明文行做兼容：解密失败时视为明文，
        并自动以加密形式重写回库（F-08）。
        """
        db_provider = await self.get_value("ai_provider")
        enc_key = await self.get_value("ai_api_key")
        raw_key = None
        if enc_key:
            dec = _decrypt_value(enc_key)
            if dec is not None:
                raw_key = dec
            else:
                # 兼容已存在的明文行：当作明文并加密重写
                logger.warning("检测到明文存储的 ai_api_key，已自动加密重写。")
                raw_key = enc_key
                await self.set_value(
                    "ai_api_key", _encrypt_value(enc_key), AI_CONFIG_KEYS["ai_api_key"]
                )
        db_base = await self.get_value("ai_api_base_url")
        db_model = await self.get_value("ai_model")
        return {
            "provider": db_provider or settings.AI_PROVIDER,
            "api_key": raw_key or settings.ZHIMOU_AI_API_KEY or settings.AI_API_KEY,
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
        - api_base_url 经 SSRF 校验（F-07），仅允许 https + 白名单 host
        - api_key 为空串("")表示不修改（保留 DB 中已有值），非空时以 Fernet 加密落库（F-08）
        - 其余字段为空串表示清空
        返回脱敏后的最新配置。
        """
        provider = data.get("provider")
        if provider is not None and provider not in VALID_PROVIDERS:
            raise ValueError(f"不支持的 AI 供应商: {provider}")

        # SSRF 校验（F-07）：在落库前拦截非法 api_base_url
        if "api_base_url" in data:
            validate_ai_base_url(data["api_base_url"])

        if "provider" in data and data["provider"] is not None:
            await self.set_value("ai_provider", data["provider"], AI_CONFIG_KEYS["ai_provider"])
        if "api_base_url" in data:
            await self.set_value(
                "ai_api_base_url", data["api_base_url"] or None, AI_CONFIG_KEYS["ai_api_base_url"]
            )
        if "model" in data:
            await self.set_value("ai_model", data["model"] or None, AI_CONFIG_KEYS["ai_model"])
        # api_key 仅当非空时更新（空串 = 不修改，避免误清空），并以加密形式存储（F-08）
        if data.get("api_key"):
            await self.set_value("ai_api_key", _encrypt_value(data["api_key"]), AI_CONFIG_KEYS["ai_api_key"])

        return await self.get_ai_config_masked()


system_config_service = SystemConfigService()
