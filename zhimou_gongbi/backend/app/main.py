"""FastAPI 应用入口 — 路由注册/中间件/异常处理"""
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.config import settings
from app.api.router import api_router
from app.core.exceptions import AppException, app_exception_handler
from app.core.log_redaction import install_log_redaction, is_redaction_installed
from app.ai.factory import AIServiceFactory

# 日志配置
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
# T16：日志脱敏兜底。必须挂在 handler 上（logger 级过滤拦不住向父级传播的记录），
# 且要在 uvicorn 配置完自己的 handler 之后安装 —— 本模块由 uvicorn 导入，时机成立。
install_log_redaction()
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """应用生命周期：启动/关闭"""
    from app.core.upload_paths import validate_upload_relocation
    validate_upload_relocation()
    logger.info("🚀 智眸·工笔 v%s 启动中...", settings.APP_VERSION)
    logger.info("📋 AI 供应商: %s", settings.AI_PROVIDER)
    logger.info("🔑 AI API Key: %s", "已配置" if settings.AI_API_KEY else "未配置")
    # 启动即自检脱敏是否真的装上了（装了却失效比没装更危险）
    if not is_redaction_installed():
        install_log_redaction()
    logger.info("🛡️ 日志脱敏: %s", "已启用" if is_redaction_installed() else "未启用（请检查日志配置）")

    # 初始化数据库（开发模式：自动建表 + 种子数据）
    from app.database import init_db
    from app.models import Base
    # 确保所有模型已注册
    from app.models import user, project, workpoint, image, recognition, recognition_job, daily_log, report, operation_log, dictionary  # noqa
    await init_db()
    logger.info("✅ 数据库表已创建")

    # 运行种子数据
    import asyncio
    from sqlalchemy import select
    from app.config import should_seed_demo_data
    from app.database import async_session_factory
    from app.models import User
    async with async_session_factory() as session:
        result = await session.execute(select(User).limit(1))
        if not result.scalar_one_or_none():
            # 空库首启：部署态=仅引导（admin + 全局模板）；开发态/SEED_DEMO_DATA=true=灌演示数据
            mode = "演示数据（含 4 个演示项目/影像）" if should_seed_demo_data() else "部署态引导（仅 admin + 全局模板，无演示数据）"
            logger.info("🌱 空库首次启动，执行初始化：%s", mode)
            from seed import seed
            await seed()
            logger.info("✅ 初始化完成")
        else:
            logger.info("📊 数据库已有数据，跳过种子初始化")

    # 从数据库 system_config 同步 AI 配置（若已在前端配置过，则覆盖 .env 默认值）
    await AIServiceFactory.sync_runtime_config()

    # T16：站内通知定时投递（默认关闭，由 OUTBOX_DISPATCH_ENABLED 决定；关闭时仍可手动补投）
    from app.services.outbox_scheduler import start_outbox_scheduler, stop_outbox_scheduler
    start_outbox_scheduler()
    from app.services.ai_run_scheduler import start_ai_run_scheduler, stop_ai_run_scheduler
    start_ai_run_scheduler()
    from app.services.scan_scheduler import start_scan_scheduler, stop_scan_scheduler
    start_scan_scheduler()

    yield

    await stop_outbox_scheduler()
    await stop_ai_run_scheduler()
    await stop_scan_scheduler()
    logger.info("👋 智眸·工笔 关闭")


app = FastAPI(
    title=f"{settings.APP_NAME} — 施工日志及报表自动生成平台",
    description="基于现场影像的施工日志及报表自动生成平台 API",
    version=settings.APP_VERSION,
    lifespan=lifespan,
    # F-11：生产(DEBUG=False)不挂载交互式文档，避免泄露 API 结构
    docs_url="/docs" if settings.DEBUG else None,
    redoc_url="/redoc" if settings.DEBUG else None,
)

# CORS 中间件（F-21：显式来源/方法/头，绝不配 "*"，保留 credentials）
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,  # 已在 config 中过滤 "*"
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "Accept", "Origin", "X-Requested-With"],
)


# F-14：统一安全响应头中间件
@app.middleware("http")
async def security_headers_middleware(request: Request, call_next):
    """为所有响应补充基础安全响应头"""
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    response.headers.setdefault(
        "Content-Security-Policy",
        "default-src 'self'; img-src 'self' data: blob:; media-src 'self' blob:; "
        "object-src 'none'; base-uri 'self'; frame-ancestors 'none'",
    )
    if request.url.scheme == "https":
        response.headers.setdefault(
            "Strict-Transport-Security", "max-age=31536000; includeSubDomains"
        )
    return response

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


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    """422 参数校验错误 → 统一 envelope（替代 FastAPI 默认 {"detail":[...]} 形状）"""
    errors = exc.errors()
    first = errors[0] if errors else {}
    loc = ".".join(str(p) for p in first.get("loc", []) if p not in ("body",))
    msg = first.get("msg", "参数校验失败")
    message = f"参数校验失败: {loc} {msg}" if loc else f"参数校验失败: {msg}"
    return JSONResponse(
        status_code=422,
        content={"code": 422, "message": message, "data": None},
    )


@app.get("/")
async def root():
    """根路径（DEBUG=False 时不暴露 docs 路径，避免信息泄露）"""
    data = {
        "name": settings.APP_NAME,
        "version": settings.APP_VERSION,
    }
    # F-04：仅在 DEBUG 开启时返回 docs 字段，生产环境不泄露文档路径
    if settings.DEBUG:
        data["docs"] = "/docs"
    return {"code": 200, "message": "欢迎使用智眸·工笔 API", "data": data}
