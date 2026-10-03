"""SQLAlchemy 异步引擎 + 会话工厂 + 初始化。

Schema 事实源约定：
- 开发（SQLite）：以 ORM 元数据 `Base.metadata.create_all` 建表（幂等，阶段 1B 收口后
  是 SQLite 唯一 schema 路径；历史手写 ALTER/重建已删除，旧库差异用 tools/schema_doctor.py 检查）。
- 生产（PostgreSQL）：只允许 Alembic 管理 schema；容器启动命令先执行
  `alembic upgrade head`，应用启动时只校验迁移状态，绝不以 ORM 自动建表兜底。

禁止在生产代码里并行维护 create_all/手写 ALTER/Alembic 三套 schema 路径。
"""
import logging
from pathlib import Path
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine, async_sessionmaker
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy import Engine, text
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
    """SQLite 连接级设置（外键 / 锁等待 / WAL）。

    ⚠️ 这段代码**绝不允许抛异常**，踩过的坑：
    早期版本在每个新连接上都执行 `PRAGMA journal_mode=WAL`。该 PRAGMA 需要**独占锁**
    才生效，且是**数据库的持久属性**（设一次即可）。于是只要库被别的进程占着
    （后台灌数脚本 / 批量识别 / 另一个后端实例），连接就会抛
    `sqlite3.OperationalError: database is locked` ——
    **整个后端启动直接失败**，因为 init_db 拿不到连接。
    修法：① 只有当前不是 WAL 才去设置；② 整段包 try/except，失败只告警不阻断。
    """
    module = type(dbapi_connection).__module__
    if module != "sqlite3" and not module.startswith("sqlalchemy.dialects.sqlite."):
        return
    logger = logging.getLogger(__name__)
    cursor = dbapi_connection.cursor()
    try:
        # 每条 PRAGMA 独立兜底：**任何一条失败都不能让连接失败**。
        # 本函数挂在每个新连接上，抛异常 = init_db 拿不到连接 = 后端起不来。
        for statement in ("PRAGMA foreign_keys=ON", "PRAGMA busy_timeout=15000"):
            try:
                cursor.execute(statement)
            except Exception as exc:  # noqa: BLE001
                logger.warning("SQLite PRAGMA 执行失败（忽略并继续）：%s — %s", statement, exc)

        # WAL：读写不互斥。持久属性，设一次即可；重复设置（已是 WAL 时）是无锁的廉价 no-op。
        # ⚠️ 不读返回值再判断：本项目 async 引擎走 aiosqlite，其 cursor.execute()
        # 返回的不是游标本身，`.fetchone()` 会报 NoneType——曾经的判断逻辑
        # 会在每个新连接上打一遍"WAL 启用失败"告警（刷日志，且从未真正验证过）。
        try:
            cursor.execute("PRAGMA journal_mode=WAL")
        except Exception as exc:  # noqa: BLE001 — 启不了 WAL 也要能启动
            logger.warning(
                "未能启用 SQLite WAL（可能有其他进程在写库）：%s；继续以默认日志模式运行", exc
            )
    finally:
        try:
            cursor.close()
        except Exception:  # noqa: BLE001
            pass


if _is_sqlite:
    @event.listens_for(engine.sync_engine, "connect")
    def _sqlite_transaction_control(dbapi_connection, connection_record):
        # Legacy sqlite3 does not BEGIN before SAVEPOINT. Releasing that first
        # savepoint would commit a warning before its events/outbox can roll back.
        dbapi_connection.isolation_level = None

    @event.listens_for(engine.sync_engine, "begin")
    def _sqlite_begin(connection):
        connection.exec_driver_sql("BEGIN")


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


async def init_db() -> None:
    """初始化数据库。

    - SQLite 开发库：create_all 直接按 ORM 建表（幂等，不重建已存在的表/列）；
      历史手写 ALTER/表重建已于阶段 1B 收口删除，旧库 schema 漂移用
      `python tools/schema_doctor.py` 检查（差异库需重建或人工处置，启动不再静默补）。
    - PostgreSQL 生产库：schema 只由启动前的 `alembic upgrade head` 创建或升级；
      此处仅验证 alembic_version 存在，避免 ORM 自动建表掩盖迁移失败或 schema 漂移。
    """
    if _is_sqlite:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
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
