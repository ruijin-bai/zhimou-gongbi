"""SQLAlchemy 异步引擎 + 会话工厂 + 初始化。

Schema 事实源约定：
- 开发（SQLite）：以 ORM 元数据 `Base.metadata.create_all` 直接建表/加列（幂等）。
- 生产（PostgreSQL）：只允许 Alembic 管理 schema；容器启动命令先执行
  `alembic upgrade head`，应用启动时只校验迁移状态，绝不以 ORM 自动建表兜底。

禁止在生产代码里并行维护 create_all/手写 ALTER/Alembic 三套 schema 路径。
"""
import logging
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine, async_sessionmaker
from sqlalchemy.orm import DeclarativeBase, Session
from sqlalchemy import DateTime, Engine, event, inspect, text

from app.config import settings

logger = logging.getLogger(__name__)
_is_sqlite = settings.DATABASE_URL.startswith("sqlite")

if _is_sqlite:
    engine = create_async_engine(settings.DATABASE_URL, echo=settings.DEBUG)
else:
    engine = create_async_engine(
        settings.DATABASE_URL,
        echo=settings.DEBUG,
        pool_size=10,
        max_overflow=20,
        pool_pre_ping=True,
    )

async_session_factory = async_sessionmaker(
    engine,
    class_=AsyncSession,
    expire_on_commit=False,
)


class Base(DeclarativeBase):
    pass


@event.listens_for(Engine, "connect")
def _set_sqlite_pragma(dbapi_connection, connection_record):
    if _is_sqlite:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()


@event.listens_for(Session, "before_flush")
def _normalize_timestamp_without_timezone(session, flush_context, instances) -> None:
    """防止 aware datetime 写入 ``TIMESTAMP WITHOUT TIME ZONE``。

    当前 Alembic 历史 schema 的普通 ``DateTime`` 列均按 UTC-naive 持久化。
    API 输入（例如带 ``Z`` 的拍摄时间）可能是 aware datetime，因此在 ORM flush
    边界统一转换为 UTC-naive。声明为 ``DateTime(timezone=True)`` 的列不受影响。

    只检查实例当前已载入的属性，避免 flush 钩子为读取过期/延迟列再触发 SQL。
    """
    candidates = session.new.union(session.dirty)
    for obj in candidates:
        state = inspect(obj)
        for prop in state.mapper.column_attrs:
            column = prop.columns[0]
            if not isinstance(column.type, DateTime) or getattr(column.type, "timezone", False):
                continue
            if prop.key not in state.dict:
                continue
            value = state.dict[prop.key]
            if isinstance(value, datetime) and value.tzinfo is not None:
                setattr(obj, prop.key, value.astimezone(timezone.utc).replace(tzinfo=None))


async def get_db() -> AsyncSession:
    async with async_session_factory() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()


def _ensure_sqlite_missing_columns(conn) -> None:
    """SQLite 开发库：create_all 只建表不加列，这里幂等补齐新增列（生产走 Alembic）。"""
    wp_cols = {r[1] for r in conn.execute(text("PRAGMA table_info(workpoints)")).fetchall()}
    if "unit_price" not in wp_cols:
        conn.execute(text("ALTER TABLE workpoints ADD COLUMN unit_price NUMERIC(18,2)"))

    dl_cols = {r[1] for r in conn.execute(text("PRAGMA table_info(daily_logs)")).fetchall()}
    if "crew" not in dl_cols:
        conn.execute(text("ALTER TABLE daily_logs ADD COLUMN crew VARCHAR(100)"))
    if "submitted_by" not in dl_cols:
        conn.execute(text("ALTER TABLE daily_logs ADD COLUMN submitted_by VARCHAR(36)"))
    if "approved_by" not in dl_cols:
        conn.execute(text("ALTER TABLE daily_logs ADD COLUMN approved_by VARCHAR(36)"))
    if "approved_at" not in dl_cols:
        conn.execute(text("ALTER TABLE daily_logs ADD COLUMN approved_at DATETIME"))
    if "template_id" not in dl_cols:
        conn.execute(text("ALTER TABLE daily_logs ADD COLUMN template_id VARCHAR(36)"))
    if "template_version" not in dl_cols:
        conn.execute(text("ALTER TABLE daily_logs ADD COLUMN template_version INTEGER"))
    if "template_snapshot" not in dl_cols:
        conn.execute(text("ALTER TABLE daily_logs ADD COLUMN template_snapshot JSON"))

    tpl_cols = {r[1] for r in conn.execute(text("PRAGMA table_info(daily_log_templates)")).fetchall()}
    if tpl_cols and "version" not in tpl_cols:
        conn.execute(text("ALTER TABLE daily_log_templates ADD COLUMN version INTEGER NOT NULL DEFAULT 1"))

    img_cols = {r[1] for r in conn.execute(text("PRAGMA table_info(site_images)")).fetchall()}
    if "file_size_bytes" not in img_cols:
        conn.execute(text("ALTER TABLE site_images ADD COLUMN file_size_bytes BIGINT"))
    if "client_upload_id" not in img_cols:
        conn.execute(text("ALTER TABLE site_images ADD COLUMN client_upload_id VARCHAR(64)"))
    if "client_file_index" not in img_cols:
        conn.execute(text("ALTER TABLE site_images ADD COLUMN client_file_index INTEGER"))
    if img_cols:
        conn.execute(text(
            "CREATE UNIQUE INDEX IF NOT EXISTS uq_site_images_mobile_upload_item "
            "ON site_images (uploaded_by, client_upload_id, client_file_index)"
        ))

    rr_cols = {r[1] for r in conn.execute(text("PRAGMA table_info(recognition_results)")).fetchall()}
    if "is_demo" not in rr_cols:
        conn.execute(text("ALTER TABLE recognition_results ADD COLUMN is_demo BOOLEAN NOT NULL DEFAULT 0"))
    if "needs_review" not in rr_cols:
        conn.execute(text("ALTER TABLE recognition_results ADD COLUMN needs_review BOOLEAN NOT NULL DEFAULT 0"))
    if "review_status" not in rr_cols:
        # 历史结果一律从“待人工确认”开始，不因升级自动获得正式数据资格。
        conn.execute(text("ALTER TABLE recognition_results ADD COLUMN review_status VARCHAR(20) NOT NULL DEFAULT 'pending_review'"))
    if "reviewed_by" not in rr_cols:
        conn.execute(text("ALTER TABLE recognition_results ADD COLUMN reviewed_by VARCHAR(36)"))
    if "reviewed_at" not in rr_cols:
        conn.execute(text("ALTER TABLE recognition_results ADD COLUMN reviewed_at DATETIME"))
    if "review_note" not in rr_cols:
        conn.execute(text("ALTER TABLE recognition_results ADD COLUMN review_note TEXT"))
    if rr_cols:
        conn.execute(text("CREATE INDEX IF NOT EXISTS ix_recognition_results_review_status ON recognition_results (review_status)"))
        conn.execute(text("CREATE INDEX IF NOT EXISTS ix_recognition_results_reviewed_by ON recognition_results (reviewed_by)"))

    issue_cols = {r[1] for r in conn.execute(text("PRAGMA table_info(issues)")).fetchall()}
    if issue_cols:
        issue_audit_columns = {
            "dispatched_by": "VARCHAR(36)",
            "dispatched_at": "DATETIME",
            "rectifying_by": "VARCHAR(36)",
            "rectifying_at": "DATETIME",
            "rectification_submitted_by": "VARCHAR(36)",
            "rectification_submitted_at": "DATETIME",
            "reviewed_by": "VARCHAR(36)",
            "reviewed_at": "DATETIME",
            "closed_by": "VARCHAR(36)",
            "voided_by": "VARCHAR(36)",
            "voided_at": "DATETIME",
        }
        for column, sql_type in issue_audit_columns.items():
            if column not in issue_cols:
                conn.execute(text(f"ALTER TABLE issues ADD COLUMN {column} {sql_type}"))


async def init_db() -> None:
    """初始化数据库。

    - SQLite 开发库：create_all 直接按 ORM 建表，再幂等补齐新增列。
    - PostgreSQL 生产库：schema 只由 `alembic upgrade head` 管理；此处只验证版本。
    """
    if _is_sqlite:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
            await conn.run_sync(_ensure_sqlite_missing_columns)
        return

    try:
        async with engine.connect() as conn:
            result = await conn.execute(text("SELECT version_num FROM alembic_version"))
            version = result.scalar_one_or_none()
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError(
            "PostgreSQL schema 未完成 Alembic 初始化；请先执行 `alembic upgrade head`"
        ) from exc
    if not version:
        raise RuntimeError(
            "PostgreSQL schema 缺少 Alembic 版本记录；请先执行 `alembic upgrade head`"
        )

    from alembic.config import Config
    from alembic.script import ScriptDirectory

    backend_dir = Path(__file__).resolve().parents[1]
    alembic_config = Config(str(backend_dir / "alembic.ini"))
    alembic_config.set_main_option("script_location", str(backend_dir / "alembic"))
    expected_head = ScriptDirectory.from_config(alembic_config).get_current_head()
    if version != expected_head:
        raise RuntimeError(
            f"PostgreSQL schema 迁移版本为 {version}，期望 {expected_head}；"
            "请先执行 `alembic upgrade head`"
        )
    logger.info("✅ PostgreSQL Alembic schema 已就绪，当前版本: %s", version)
