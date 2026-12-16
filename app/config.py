"""运行配置：环境变量优先，其次读取数据目录或程序目录下的 .env。

只保留部署真正需要的开关。密钥只从环境/本地 .env 读取，不写库、不回显。
"""
from __future__ import annotations

import os
import secrets
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent.parent

# 交融大模型 OpenAI 兼容接口（集团内网/互联网均可达的官方地址）
JIAORONG_BASE_URL = "https://c4ai.ccccltd.cn/api/compatible/v1"
DEEPSEEK_BASE_URL = "https://api.deepseek.com"
PROVIDER_NAMES = {"jiaorong": "交融", "deepseek": "DeepSeek"}
# 交融私有化地址可由服务器追加。DeepSeek 只连接官方固定地址。
DEFAULT_ALLOWED_AI_HOSTS = ("c4ai.ccccltd.cn",)


def _load_dotenv(path: Path) -> None:
    if not path.is_file():
        return
    for raw in path.read_text(encoding="utf-8-sig").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key, value = key.strip(), value.strip().strip('"').strip("'")
        os.environ.setdefault(key, value)


def _bool(name: str, default: bool) -> bool:
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


@dataclass
class Settings:
    data_dir: Path
    secret: str
    ai_provider: str  # 默认供应商或强制离线模式
    ai_base_url: str
    ai_api_key: str = field(repr=False)
    ai_vision_model: str
    ai_text_model: str
    ai_timeout: float
    ai_trust_env: bool
    ai_allowed_hosts: tuple[str, ...]
    ai_max_images: int
    ai_asr_model: str
    smtp_host: str
    smtp_port: int
    smtp_user: str
    smtp_password: str = field(repr=False)
    smtp_from: str
    smtp_ssl: bool
    webhook_url: str
    host: str
    port: int

    @property
    def db_path(self) -> Path:
        return self.data_dir / "zhimou.db"

    @property
    def media_dir(self) -> Path:
        return self.data_dir / "media"

    @property
    def export_dir(self) -> Path:
        return self.data_dir / "exports"

    def base_for(self, provider: str) -> str:
        return DEEPSEEK_BASE_URL if provider == "deepseek" else self.ai_base_url

    def ai_host_allowed(self, provider: str | None = None) -> bool:
        if (provider or self.ai_provider) == "deepseek":
            return self.base_for("deepseek") == "https://api.deepseek.com"
        host = (urlparse(self.ai_base_url).hostname or "").lower()
        if host == "api.deepseek.com":
            return False
        return any(host == h or host.endswith("." + h) for h in self.ai_allowed_hosts)


def load_settings() -> Settings:
    from . import storage
    if storage.managed():
        if not os.environ.get("ZB_DATA_DIR"):
            raise ValueError("请使用启动真实项目、启动决赛演示或启动开发测试入口")
        target = Path(os.environ["ZB_DATA_DIR"]).resolve()
        if target == storage.folder("real").resolve():
            if os.environ.get("ZB_PROFILE") != "real":
                raise ValueError("真实项目仅允许从专用入口启动")
            real = storage.require("real")
            os.environ["ZB_ENV_FILE"] = str(real / ".env")
            if os.environ.get("ZB_DEV_LOGIN") != "local":
                os.environ["ZB_DEV_LOGIN"] = "0"
        else:
            storage.guard_target(target, "demo", "dev", "showcase")
            if target.is_relative_to(storage.HOME.resolve()):
                os.environ.update(ZB_ENV_FILE=os.devnull, ZB_SCHEDULER="0",
                                  ZB_AI_PROVIDER="disabled" if target == storage.folder("demo") else "mock")
                for key in ("ZB_AI_API_KEY", "ZB_AI_API_KEYS", "ZB_DEEPSEEK_API_KEY", "ZHIMOU_AI_API_KEY", "ZB_SMTP_HOST",
                            "ZB_SMTP_PASSWORD", "ZB_WEBHOOK_URL", "ZB_SECRET"):
                    os.environ.pop(key, None)
        os.environ.setdefault("ZB_ENV_FILE", os.devnull)
    _load_dotenv(Path(os.environ.get("ZB_ENV_FILE", ROOT / ".env")))
    data_dir = Path(os.environ.get("ZB_DATA_DIR", ROOT / "data")).resolve()
    data_dir.mkdir(parents=True, exist_ok=True)

    secret = os.environ.get("ZB_SECRET", "")
    if not secret:
        # 首次运行生成本机会话密钥并保存在数据目录；不进入 Git
        secret_file = data_dir / ".secret"
        if secret_file.is_file():
            secret = secret_file.read_text().strip()
        else:
            secret = secrets.token_urlsafe(48)
            secret_file.write_text(secret)

    extra_hosts = tuple(h.strip().lower() for h in os.environ.get("ZB_AI_ALLOWED_HOSTS", "").split(",") if h.strip())
    api_key = os.environ.get("ZB_AI_API_KEY") or os.environ.get("ZHIMOU_AI_API_KEY", "")
    default_provider = "jiaorong" if api_key or os.environ.get("ZB_PROFILE") == "real" else "mock"
    provider = os.environ.get("ZB_AI_PROVIDER", default_provider).strip().lower()
    if provider not in (*PROVIDER_NAMES, "mock", "disabled"):
        raise ValueError("ZB_AI_PROVIDER 仅支持 jiaorong、deepseek、mock 或 disabled")

    return Settings(
        data_dir=data_dir,
        secret=secret,
        ai_provider=provider,
        ai_base_url=os.environ.get("ZB_AI_BASE_URL", JIAORONG_BASE_URL).rstrip("/"),
        ai_api_key=api_key,
        ai_vision_model=os.environ.get("ZB_AI_VISION_MODEL", "jiaorong-qwen3-vl-32b-instruct"),
        ai_text_model=os.environ.get("ZB_AI_TEXT_MODEL", "") or os.environ.get("ZB_AI_VISION_MODEL", "jiaorong-qwen3-vl-32b-instruct"),
        ai_timeout=float(os.environ.get("ZB_AI_TIMEOUT", "180")),
        ai_trust_env=_bool("ZB_AI_TRUST_ENV", False),
        ai_allowed_hosts=DEFAULT_ALLOWED_AI_HOSTS + extra_hosts,
        ai_max_images=int(os.environ.get("ZB_AI_MAX_IMAGES", "8")),
        ai_asr_model=os.environ.get("ZB_AI_ASR_MODEL", ""),
        smtp_host=os.environ.get("ZB_SMTP_HOST", ""),
        smtp_port=int(os.environ.get("ZB_SMTP_PORT", "465")),
        smtp_user=os.environ.get("ZB_SMTP_USER", ""),
        smtp_password=os.environ.get("ZB_SMTP_PASSWORD", ""),
        smtp_from=os.environ.get("ZB_SMTP_FROM", "") or os.environ.get("ZB_SMTP_USER", ""),
        smtp_ssl=_bool("ZB_SMTP_SSL", True),
        webhook_url=os.environ.get("ZB_WEBHOOK_URL", ""),
        host=os.environ.get("ZB_HOST", "0.0.0.0"),
        port=int(os.environ.get("ZB_PORT", "8600")),
    )


settings = load_settings()
