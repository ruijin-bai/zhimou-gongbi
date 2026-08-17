"""SQLAlchemy 异步引擎 + 会话工厂 + 初始化

Schema 事实源约定：
- 开发（SQLite）：以 ORM 元数据 `Base.metadata.create_all` 直接建表/加列（幂等）。
- 生产（PostgreSQL）：以 Alembic 迁移（alembic/versions）为唯一权威，`upgrade head`
  后 `create_all` 兜底（只补缺失表，保证零漂移）。
二者都由 ORM 模型驱动，禁止在代码里再手写第二套 ALTER 阶梯。
"""
import logging
import os

from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine, async_sessionmaker
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy import Engine
from sqlalchemy import event

from app.config import settings

logger = logging.getLogger(__name__)

# 判断是否为 SQLite（开发环境）
_is_sqlite = settings.DATABASE_URL.startswith("sqlite")

# 异步引擎
if _is_sqlite:
    engine = create_async_engine(
        settings.DATABASE_URL,
        echo=settings.DEBUG,
    )
else:
    engine = create_async_engine(
        settings.DATABASE_URL,
        echo=settings.DEBUG,
        pool_size=10,
        max_overflow=20,
        pool_pre_ping=True,
    )

# 异步会话工厂
async_session_factory = async_sessionmaker(
    engine,
    class_=AsyncSession,
    expire_on_commit=False,
)


class Base(DeclarativeBase):
    """ORM 基类"""
    pass


@event.listens_for(Engine, "connect")
def _set_sqlite_pragma(dbapi_connection, connection_record):
    """SQLite 需显式开启外键约束，否则 ON DELETE CASCADE / SET NULL 不生效。"""
    if _is_sqlite:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()


async def get_db() -> AsyncSession:
    """获取数据库会话（FastAPI 依赖注入）"""
    async with async_session_factory() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()


def _run_alembic_upgrade_head() -> None:
    """生产环境（PostgreSQL）：执行 Alembic 迁移至最新版本。"""
    try:
        from alembic.config import Config
        from alembic import command

        ini_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "alembic.ini")
        cfg = Config(ini_path)
        cfg.set_main_option(
            "script_location",
            os.path.join(os.path.dirname(ini_path), "alembic"),
        )
        command.upgrade(cfg, "head")
        logger.info("✅ Alembic 迁移完成（upgrade head）")
    except Exception as exc:  # noqa: BLE001
        logger.warning("⚠️  Alembic 迁移失败（已回退至 create_all 兜底）：%s", exc)


def _ensure_sqlite_missing_columns(conn) -> None:
    """SQLite 开发库：create_all 只建表不加列，这里幂等补齐新增列（生产走 Alembic）。"""
    from sqlalchemy import text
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
    rr_cols = {r[1] for r in conn.execute(text("PRAGMA table_info(recognition_results)")).fetchall()}
    if "is_demo" not in rr_cols:
        conn.execute(text("ALTER TABLE recognition_results ADD COLUMN is_demo BOOLEAN NOT NULL DEFAULT 0"))
    if "needs_review" not in rr_cols:
        conn.execute(text("ALTER TABLE recognition_results ADD COLUMN needs_review BOOLEAN NOT NULL DEFAULT 0"))


async def init_db() -> None:
    """初始化数据库。

    - SQLite 开发库：create_all 直接按 ORM 建表（幂等，不重建已存在的表/列），
      再补幂等补齐新增列（_ensure_sqlite_missing_columns）。
    - PostgreSQL 生产库：先 Alembic upgrade head，再 create_all 兜底补缺失表。
    """
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        if _is_sqlite:
            await conn.run_sync(_ensure_sqlite_missing_columns)
    if not _is_sqlite:
        # 生产库迁移（含兜底建表）顺序：Alembic 权威 → create_all 补缺
        _run_alembic_upgrade_head()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
