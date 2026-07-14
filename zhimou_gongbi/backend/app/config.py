"""应用配置 — 读取 .env 环境变量"""
from typing import List
from pydantic_settings import BaseSettings, SettingsConfigDict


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
    DEBUG: bool = False

    # ----- 数据库 -----
    DATABASE_URL: str = "postgresql+asyncpg://zhimou:zhimou123@localhost:5432/zhimou"
    DB_NAME: str = "zhimou"
    DB_USER: str = "zhimou"
    DB_PASSWORD: str = "zhimou123"

    # ----- AI 配置 -----
    AI_PROVIDER: str = "glm-4v"
    AI_API_KEY: str = ""
    # 交融 MaaS 文档指定密钥环境变量（优先于 AI_API_KEY）
    ZHIMOU_AI_API_KEY: str = ""
    # 可选：覆盖默认多模态模型名（如 jiaorong-glm-4.6v / jiaorong-qwen3-vl-32b-instruct）
    AI_MODEL: str = ""
    AI_API_BASE_URL: str = ""

    # ----- JWT 认证 -----
    JWT_SECRET: str = "zhimou_gongbi_secret_key_2026"
    JWT_ALGORITHM: str = "HS256"
    JWT_EXPIRE_HOURS: int = 24

    # ----- 文件存储 -----
    STORAGE_TYPE: str = "local"
    UPLOAD_DIR: str = "./uploads"
    MAX_UPLOAD_SIZE_MB: int = 50

    # ----- CORS -----
    CORS_ORIGINS: str = "http://localhost,http://localhost:80,http://localhost:3000"

    @property
    def cors_origin_list(self) -> List[str]:
        """解析 CORS 来源列表"""
        return [origin.strip() for origin in self.CORS_ORIGINS.split(",") if origin.strip()]

    @property
    def max_upload_size_bytes(self) -> int:
        """最大上传字节数"""
        return self.MAX_UPLOAD_SIZE_MB * 1024 * 1024


settings = Settings()
