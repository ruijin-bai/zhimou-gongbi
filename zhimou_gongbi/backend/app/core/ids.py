"""ID 归一化工具

背景：项目的 UUID 列（`StrSafeUUID`）在 SQLite 下以 **32 位无连字符 hex** 落库，
而 ORM 结果处理与对外接口统一返回 **小写带连字符** 形式。两种写法同时存在，
任何在 Python 侧直接比较 ID 的地方都必须先归一化，否则会出现
「同一个 ID 两种写法互不相等」的假拒绝——曾导致日报绑定影像时误报
「存在不属于本项目分项的影像」（实则只是传了无连字符写法）。

约定：只在这里做归一化，禁止各处手写 replace("-", "") 或 str(uuid)。
"""
import uuid
from typing import Any


def normalize_uuid(value: Any) -> str:
    """UUID 归一化为「小写带连字符」字符串；无法解析的值按 str 原样返回。

    None → ""（便于直接参与集合比较，不必到处判空）。
    """
    if value is None:
        return ""
    if isinstance(value, uuid.UUID):
        return str(value)
    try:
        return str(uuid.UUID(str(value)))
    except (ValueError, TypeError, AttributeError):
        return str(value)
