"""FastAPI 应用入口 — 路由注册/中间件/异常处理"""
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.config import settings
from app.api.router import api_router
from app.core.exceptions import AppException, app_exception_handler
from app.ai.factory import AIServiceFactory

# 日志配置
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """应用生命周期：启动/关闭"""
    logger.info("🚀 智眸·工笔 v%s 启动中...", settings.APP_VERSION)
    logger.info("📋 AI 供应商: %s", settings.AI_PROVIDER)
    logger.info("🔑 AI API Key: %s", "已配置" if settings.AI_API_KEY else "未配置（降级规则引擎）")

    # 初始化数据库（开发模式：自动建表 + 种子数据）
    from app.database import init_db
    from app.models import Base
    # 确保所有模型已注册
    from app.models import user, project, workpoint, image, recognition, daily_log, report, operation_log  # noqa
    await init_db()
    logger.info("✅ 数据库表已创建")

    # 运行种子数据
    import asyncio
    from sqlalchemy import select
    from app.database import async_session_factory
    from app.models import User
    async with async_session_factory() as db:
        result = await db.execute(select(User).limit(1))
        if not result.scalar_one_or_none():
            logger.info("🌱 首次启动，正在初始化种子数据...")
            from seed import seed
            await seed()
            logger.info("✅ 种子数据初始化完成")
        else:
            logger.info("📊 数据库已有数据，跳过种子初始化")

    # 从数据库 system_config 同步 AI 配置（若已在前端配置过，则覆盖 .env 默认值）
    await AIServiceFactory.sync_runtime_config()

    yield
    logger.info("👋 智眸·工笔 关闭")


app = FastAPI(
    title=f"{settings.APP_NAME} — 施工日志及报表自动生成平台",
    description="基于现场影像的施工日志及报表自动生成平台 API",
    version=settings.APP_VERSION,
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url="/redoc",
)

# CORS 中间件
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 注册 API 路由
app.include_router(api_router, prefix="/api/v1")

# 全局异常处理
app.add_exception_handler(AppException, app_exception_handler)


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    """全局未捕获异常处理"""
    logger.error("未捕获异常: %s", str(exc), exc_info=True)
    return JSONResponse(
        status_code=500,
        content={"code": 500, "message": "服务器内部错误", "data": None},
    )


@app.get("/")
async def root():
    """根路径"""
    return {
        "code": 200,
        "message": "欢迎使用智眸·工笔 API",
        "data": {
            "name": settings.APP_NAME,
            "version": settings.APP_VERSION,
            "docs": "/docs",
        },
    }
