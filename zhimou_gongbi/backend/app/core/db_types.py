"""跨数据库安全的 UUID 类型。

背景：SQLAlchemy 通用 ``UUID`` 类型在 SQLite（字符型存储）下，其
``bind_processor`` 直接对传入值调用 ``value.hex``，假设值已经是
``uuid.UUID`` 对象；若直接传入字符串会抛
``'str' object has no attribute 'hex'``。本项目后端强制数据隔离时，
``effective_project_id`` / 路径参数 / dashboard 注入等众多场景都会把
字符串 id 传入查询，因此统一在此层做兼容，避免散落各处的类型转换。

实现要点（覆盖 2.0 的 bind_processor / result_processor API）：
- 字符型后端（SQLite）：bind 时 str/uuid.UUID -> 32 位 hex；result 时 hex -> uuid.UUID。
- 原生 UUID 后端（PostgreSQL）：bind 时 str -> uuid.UUID（驱动接受 uuid 对象）；result 时保持 uuid.UUID。
- 对 PostgreSQL 同样安全，且与原 schema（原生 UUID 列）兼容。
"""
import uuid
from typing import Any, Callable, Optional

from sqlalchemy import UUID
from sqlalchemy.engine import Dialect


class StrSafeUUID(UUID):
    """接受 str 或 uuid.UUID 的通用 UUID 类型（SQLite / PostgreSQL 兼容）。"""

    cache_ok = True

    @staticmethod
    def _to_uuid(value: Any) -> Any:
        """将 str / uuid.UUID 统一为 uuid.UUID；无法转换则原样返回。"""
        if value is None:
            return None
        if isinstance(value, uuid.UUID):
            return value
        try:
            return uuid.UUID(str(value))
        except (ValueError, TypeError, AttributeError):
            return value

    def _is_character_based(self, dialect: Dialect) -> bool:
        return (not dialect.supports_native_uuid) or (not self.native_uuid)

    def bind_processor(self, dialect: Dialect) -> Optional[Callable[[Any], Any]]:
        if self._is_character_based(dialect):
            # 字符型存储（SQLite）：统一转为 uuid 后再取 hex
            def process(value: Any) -> Any:
                converted = self._to_uuid(value)
                if converted is None:
                    return None
                if isinstance(converted, uuid.UUID):
                    return converted.hex
                return converted  # 转换失败，原样透传由驱动报错

            return process
        else:
            # 原生 UUID 后端（PostgreSQL）：驱动接受 uuid.UUID 对象
            def process(value: Any) -> Any:
                return self._to_uuid(value)

            return process

    def result_processor(
        self, dialect: Dialect, coltype: Any
    ) -> Optional[Callable[[Any], Any]]:
        if self.as_uuid:
            def process(value: Any) -> Any:
                return self._to_uuid(value)

            return process
        return None
