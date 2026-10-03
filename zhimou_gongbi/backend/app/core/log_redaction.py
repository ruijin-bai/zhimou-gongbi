"""日志脱敏（T16：可运维性 —— 日志不能成为第二个泄密面）。

## 为什么这件事必须做在框架层而不是"写日志时小心点"
现场排障需要开 INFO/DEBUG，登录、AI 调用、备份脚本都会把请求体、DSN、密钥顺手带进日志。
靠每位开发者记得"别打口令"是靠不住的：一次 `logger.info("payload=%s", body)` 就可能把
明文口令写进容器日志、CI 日志、甚至用户发来的截图里。

因此这里用**处理器级过滤器**做统一兜底：
- 挂在 root handlers 与 uvicorn 的 handlers 上（logger 级过滤拦不住向父级传播的记录，
  只有 handler 级过滤对所有记录生效）；
- 覆盖中文与英文的常见键名、Bearer/JWT、常见密钥前缀；
- 宁可多脱一点，也不让口令与 token 通过。

## 边界（不夸大）
这是"减少泄露面"的兜底，不是加密，也不是合规审计：
- 只处理**日志记录**，不影响数据库、接口响应、文件存储；
- 结构化到无法识别的密钥形态（例如把 token 拆成两半拼接打印）拦不住；
- 不改变任何业务行为，脱敏失败也不能让应用起不来（异常时保留原样并降级）。
"""
from __future__ import annotations

import logging
import re
from typing import Iterable, Pattern, Tuple

MASK = "***"

# 键名式：password=xxx / "password": "xxx" / api_key: xxx / 口令=xxx
_KEY_PATTERNS: Tuple[Pattern[str], ...] = (
    re.compile(
        r"(?i)((?:password|passwd|pwd|secret|token|access[_-]?token|refresh[_-]?token|"
        r"api[_-]?key|apikey|authorization|jwt[_-]?secret|client[_-]?secret|dsn|"
        r"口令|密码|密钥|令牌)\s*[\"']?\s*[:=]\s*)"
        r"([\"']?)([^\s\"',;)}\]]+)(\2)"
    ),
)

# 形态式：Bearer xxx / JWT / 常见密钥前缀
_VALUE_PATTERNS: Tuple[Pattern[str], ...] = (
    re.compile(r"(?i)\b(bearer\s+)([A-Za-z0-9._\-+/=]{8,})"),
    # JWT：三段 base64url，以 eyJ 开头（header 为 {"alg":...} 的 base64）
    re.compile(r"\beyJ[A-Za-z0-9_\-]{6,}\.[A-Za-z0-9_\-]{6,}\.[A-Za-z0-9_\-]{4,}\b"),
    re.compile(r"\bsk-[A-Za-z0-9_\-]{8,}\b"),
    # 数据库 DSN 里的口令：postgresql+asyncpg://user:secret@host
    re.compile(r"(?i)\b([a-z0-9+]+://[^:/\s@]+:)([^@/\s]+)(@)"),
)


def redact(text: str) -> str:
    """把一段文本里的口令/token/密钥替换为 ***（纯函数，便于单测）。"""
    if not text:
        return text
    out = text
    for pattern in _KEY_PATTERNS:
        out = pattern.sub(lambda m: f"{m.group(1)}{m.group(2)}{MASK}{m.group(4)}", out)
    for pattern in _VALUE_PATTERNS:
        if pattern.groups == 2:
            out = pattern.sub(lambda m: f"{m.group(1)}{MASK}", out)
        elif pattern.groups == 3:
            out = pattern.sub(lambda m: f"{m.group(1)}{MASK}{m.group(3)}", out)
        else:
            out = pattern.sub(MASK, out)
    return out


class RedactingFilter(logging.Filter):
    """处理器级过滤器：改写 record 的 msg/args 与异常文本。"""

    def filter(self, record: logging.LogRecord) -> bool:  # noqa: A003 - 与 logging 接口同名
        try:
            if isinstance(record.msg, str):
                record.msg = redact(record.msg)
            if record.args:
                if isinstance(record.args, dict):
                    record.args = {k: redact(v) if isinstance(v, str) else v for k, v in record.args.items()}
                elif isinstance(record.args, tuple):
                    record.args = tuple(redact(a) if isinstance(a, str) else a for a in record.args)
            # 有些日志把敏感串塞进 exc_info 文本
            if record.exc_text:
                record.exc_text = redact(record.exc_text)
        except Exception:  # noqa: BLE001 —— 脱敏失败绝不拦日志、绝不影响业务
            return True
        return True


def install_log_redaction(extra_loggers: Iterable[str] = ()) -> int:
    """把脱敏过滤器挂到 root 与常见第三方 logger 的**处理器**上。

    返回挂载次数，便于测试断言"真的装上了"，而不是定义了没人用。
    """
    redactor = RedactingFilter()
    installed = 0

    targets = [logging.getLogger()]
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access", "sqlalchemy.engine"):
        targets.append(logging.getLogger(name))
    targets.extend(logging.getLogger(n) for n in extra_loggers)

    seen_handlers: set[int] = set()
    for logger in targets:
        for handler in list(logger.handlers):
            if id(handler) in seen_handlers:
                continue
            seen_handlers.add(id(handler))
            if not any(isinstance(f, RedactingFilter) for f in handler.filters):
                handler.addFilter(redactor)
                installed += 1
        # root 的处理器负责所有向父级传播的记录
    for handler in list(logging.getLogger().handlers):
        if id(handler) in seen_handlers:
            continue
        seen_handlers.add(id(handler))
        if not any(isinstance(f, RedactingFilter) for f in handler.filters):
            handler.addFilter(redactor)
            installed += 1
    return installed


def is_redaction_installed() -> bool:
    """自检：root 的每个处理器是否都装了脱敏过滤器。"""
    handlers = list(logging.getLogger().handlers)
    if not handlers:
        return False
    return all(any(isinstance(f, RedactingFilter) for f in h.filters) for h in handlers)
