"""应用配置 — 读取 .env 环境变量

安全约定：
- JWT 签名密钥必须从环境变量 ZHIMOU_JWT_SECRET 注入，**不允许硬编码默认值**。
  缺失时进程启动即报错退出，避免可伪造 token。
- AI Key 加密密钥从 ZHIMOU_ENCRYPTION_KEY 注入；缺失时用 JWT_SECRET 派生并告警
  （仅开发环境可接受，生产必须设置独立密钥）。
"""
import logging
from typing import List
from pydantic import Field, AliasChoices
from pydantic_settings import BaseSettings, SettingsConfigDict

logger = logging.getLogger(__name__)


class Settings(BaseSettings):
    """全局配置，从环境变量读取"""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # ----- 应用 -----
    APP_NAME: str = "智眸·工笔"
    APP_VERSION: str = "2.0.0"
    # 生产默认关闭 DEBUG（同时控制 SQLAlchemy echo 与 /docs、/redoc 挂载）
    DEBUG: bool = False
    # ----- 数据库 -----
    # 本地安全默认使用 SQLite；生产/Docker 必须显式注入 PostgreSQL URL。
    DATABASE_URL: str = "sqlite+aiosqlite:///./zhimou.db"
    DB_NAME: str = "zhimou"
    DB_USER: str = "zhimou"
    DB_PASSWORD: str = ""

    # ----- AI 配置 -----
    AI_PROVIDER: str = "glm-4v"
    AI_API_KEY: str = ""
    # 交融 MaaS 文档指定密钥环境变量（优先于 AI_API_KEY）
    ZHIMOU_AI_API_KEY: str = ""
    # 可选：覆盖默认多模态模型名（如 jiaorong-glm-4.6v / jiaorong-qwen3-vl-32b-instruct）
    AI_MODEL: str = ""
    AI_API_BASE_URL: str = ""
    AI_PROMPT_VERSION: str = "v1"
    # 多模态推理通常明显慢于文本接口；读超时单独放宽，避免已受理的图片请求被 60 秒误判失败。
    AI_REQUEST_TIMEOUT_SECONDS: int = 180

    # ----- JWT 认证 -----
    # 安全刚需：无默认值，必须由环境变量 ZHIMOU_JWT_SECRET 提供。
    # 兼容旧环境变量名 JWT_SECRET。缺失时启动直接失败（见下方校验）。
    JWT_SECRET: str = Field(
        default="",
        validation_alias=AliasChoices("ZHIMOU_JWT_SECRET", "JWT_SECRET"),
    )
    JWT_ALGORITHM: str = "HS256"
    JWT_EXPIRE_HOURS: int = 24

    # ----- AI Key 加密密钥（F-08，可选；缺失则用 JWT_SECRET 派生并告警） -----
    ZHIMOU_ENCRYPTION_KEY: str = Field(
        default="",
        validation_alias=AliasChoices("ZHIMOU_ENCRYPTION_KEY", "ENCRYPTION_KEY"),
    )

    # ----- 文件存储 -----
    STORAGE_TYPE: str = "local"
    UPLOAD_DIR: str = "./uploads"
    MAX_UPLOAD_SIZE_MB: int = 50

    # ----- CORS -----
    # 显式来源列表（逗号分隔），**绝不**使用 "*"。默认仅本地开发/前端地址。
    CORS_ORIGINS: str = "http://localhost,http://localhost:80,http://localhost:3000,http://localhost:5173"

    @property
    def cors_origin_list(self) -> List[str]:
        """解析 CORS 来源列表（过滤掉通配符，避免误配 '*'）"""
        origins = [origin.strip() for origin in self.CORS_ORIGINS.split(",") if origin.strip()]
        return [o for o in origins if o and o != "*"]

    @property
    def max_upload_size_bytes(self) -> int:
        """最大上传字节数"""
        return self.MAX_UPLOAD_SIZE_MB * 1024 * 1024


settings = Settings()

# ===== 安全启动校验 =====
if not settings.JWT_SECRET:
    raise RuntimeError(
        "❌ 缺少必需环境变量 ZHIMOU_JWT_SECRET（JWT 签名密钥）。\n"
        "   请使用以下命令生成并在 .env / 容器环境中设置：\n"
        "   openssl rand -hex 32\n"
        "   示例：ZHIMOU_JWT_SECRET=$(openssl rand -hex 32)"
    )

# F-05：弱密钥/弱口令告警（不阻断启动，但强制提醒部署前轮换；不硬编码真实密钥）
_WEAK_JWT_SECRET_PLACEHOLDERS = {
    "change-me", "changeit", "changeme", "secret", "9f2c", "123456", "password",
}
if settings.JWT_SECRET.lower() in _WEAK_JWT_SECRET_PLACEHOLDERS or \
        settings.JWT_SECRET.lower().startswith("9f2c"):
    logger.warning("⚠️ 安全告警：JWT 密钥为弱值/占位，部署前必须轮换 JWT 密钥！")

_WEAK_DB_PASSWORDS = {"zhimou123", "postgres", "password", "123456", "root", ""}
if not settings.DATABASE_URL.startswith("sqlite") and settings.DB_PASSWORD in _WEAK_DB_PASSWORDS:
    logger.warning("⚠️ 安全告警：数据库口令为弱默认口令，部署前必须轮换数据库密码！")
