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
    # 开发期"点角色直接进入"：仅对 sim_ 开头、且只属于 -SIM 仿真项目的账号生效。
    # 默认关闭；正式部署不得开启（关闭时相关端点一律 404，登录页不显示角色按钮）。
    DEV_QUICK_LOGIN: bool = False
    # ----- 数据库 -----
    # 本地安全默认使用 SQLite；生产/Docker 必须显式注入 PostgreSQL URL。
    DATABASE_URL: str = "sqlite+aiosqlite:///./zhimou.db"
    DB_NAME: str = "zhimou"
    DB_USER: str = "zhimou"
    DB_PASSWORD: str = ""

    # ----- 种子数据边界（阶段 6 清洁部署铁律） -----
    # 启动时是否灌入**演示业务数据**（4 个演示项目 / 分项树 / 影像 / 示例日报）。
    # 部署态（PostgreSQL）默认关闭：客户空库首启绝不允许被塞入厂商演示数据。
    # 需要演示环境的 PG 部署时显式 SEED_DEMO_DATA=true（或改用 tools/seed_leki_demo.py）。
    # 开发态（SQLite）不受此开关影响，保持原行为。
    SEED_DEMO_DATA: bool = False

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
    # Explicit copied-instance locator. Keep DB paths/frozen metadata unchanged.
    # None preserves normal deployment; the copied root must be separate and exist.
    UPLOAD_REFERENCE_ROOT: str | None = None
    # 独立私有账单附件，不通过现场照片或静态资源目录发布。
    EFFECT_ATTACHMENT_DIR: str = "./effect-attachments"
    MAX_UPLOAD_SIZE_MB: int = 50

    # ----- 站内通知投递调度（T16：可运维性） -----
    # 默认关闭：定时器会周期性写库，属部署侧行为，需由部署方显式开启（见 docs/部署手册.md）。
    # 关闭时仍可手动调用 POST /ops/outbox/dispatch，积压情况用 GET /ops/outbox 查看。
    OUTBOX_DISPATCH_ENABLED: bool = False
    OUTBOX_DISPATCH_INTERVAL_SECONDS: int = 60
    OUTBOX_DISPATCH_BATCH: int = 50
    # 仅部署方在获授权目标就绪后开启，不通过产品API暴露地址或签名密钥。
    OUTBOX_WEBHOOK_ENABLED: bool = False
    OUTBOX_WEBHOOK_TARGETS_JSON: str = Field(default="[]", repr=False, exclude=True)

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

# F-05：弱密钥/弱口令检查。
# 策略（阶段 1A）：SQLite 开发态 → 告警不阻断（本地演示环境密钥为占位值属已知约定）；
# 非 SQLite（PostgreSQL 部署态）→ 弱 JWT 密钥或空加密密钥直接拒绝启动。
_WEAK_JWT_SECRET_PLACEHOLDERS = {
    "change-me", "changeit", "changeme", "secret", "9f2c", "123456", "password",
}

_IS_DEPLOYED = not settings.DATABASE_URL.startswith("sqlite")
_JWT_SECRET_WEAK = (
    settings.JWT_SECRET.lower() in _WEAK_JWT_SECRET_PLACEHOLDERS
    or settings.JWT_SECRET.lower().startswith("9f2c")
)

if _JWT_SECRET_WEAK:
    if _IS_DEPLOYED:
        raise RuntimeError(
            "❌ 部署态（PostgreSQL）检测到弱/占位 JWT 密钥，拒绝启动。\n"
            "   请使用以下命令生成真实密钥并设置到环境变量 ZHIMOU_JWT_SECRET：\n"
            "   openssl rand -hex 32"
        )
    logger.warning("⚠️ 安全告警：JWT 密钥为弱值/占位，部署前必须轮换 JWT 密钥！")

if not settings.ZHIMOU_ENCRYPTION_KEY:
    if _IS_DEPLOYED:
        raise RuntimeError(
            "❌ 部署态（PostgreSQL）缺少 ZHIMOU_ENCRYPTION_KEY（AI Key 加密密钥），拒绝启动。\n"
            "   请使用 `openssl rand -hex 32` 生成并设置独立密钥（不得复用 JWT 密钥）。"
        )
    logger.warning(
        "⚠️ 安全告警：未设置 ZHIMOU_ENCRYPTION_KEY，AI Key 加密密钥由 JWT_SECRET 派生"
        "（仅开发环境可接受，部署前必须设置独立密钥）。"
    )

_WEAK_DB_PASSWORDS = {"zhimou123", "postgres", "password", "123456", "root"}
if not settings.DATABASE_URL.startswith("sqlite"):
    # 仅在 DB_PASSWORD 显式提供时判定（口令可能仅内联在 DATABASE_URL 中，无法可靠断言）
    if settings.DB_PASSWORD and settings.DB_PASSWORD in _WEAK_DB_PASSWORDS:
        raise RuntimeError(
            "❌ 部署态检测到弱数据库口令，拒绝启动。请轮换 POSTGRES_PASSWORD 后重新部署。"
        )
    if not settings.DB_PASSWORD:
        logger.warning(
            "⚠️ 安全告警：部署态未通过 DB_PASSWORD 显式注入数据库口令"
            "（若口令内联于 DATABASE_URL 可忽略）。"
        )


def should_seed_demo_data() -> bool:
    """启动时是否允许灌入演示业务数据（演示项目 / 分项树 / 影像 / 示例日报）。

    判定规则（阶段 6 清洁部署铁律）：
    - `SEED_DEMO_DATA=true` —— 显式开启（仅演示环境）；
    - 否则：仅**开发态（SQLite）**允许灌演示数据，部署态（PostgreSQL）一律跳过，
      空库首启只做引导（管理员账号 + 全局默认模板）。

    背景：干净目录部署演练实测，PG 空库首次启动会被写入 4 个演示项目与 27 张
    演示影像——这在真实交付中属于把厂商演示数据污染客户生产库，必须硬性拦住。
    """
    if settings.SEED_DEMO_DATA:
        return True
    return not _IS_DEPLOYED
