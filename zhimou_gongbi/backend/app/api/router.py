"""主路由聚合 — 注册全部子路由"""
from fastapi import APIRouter

from app.api.auth import router as auth_router
from app.api.users import router as users_router
from app.api.projects import router as projects_router
from app.api.workpoints import router as workpoints_router
from app.api.images import router as images_router
from app.api.recognition import router as recognition_router
from app.api.daily_logs import router as daily_logs_router
from app.api.reports import router as reports_router
from app.api.dashboard import router as dashboard_router
from app.api.export import router as export_router
from app.api.health import router as health_router
from app.api.system_config import router as system_config_router
from app.api.templates import router as templates_router
from app.api.issues import router as issues_router
from app.api.data_assets import router as data_assets_router
from app.api.production_cockpit import router as production_cockpit_router
from app.api.exceptions import router as exceptions_router

api_router = APIRouter()

# 注册子路由
api_router.include_router(auth_router, prefix="/auth", tags=["认证"])
api_router.include_router(users_router, prefix="/users", tags=["用户管理"])
api_router.include_router(projects_router, prefix="/projects", tags=["项目管理"])
api_router.include_router(workpoints_router, prefix="/workpoints", tags=["分部分项管理"])
api_router.include_router(images_router, prefix="/images", tags=["影像管理"])
api_router.include_router(recognition_router, prefix="/recognition", tags=["AI识别"])
api_router.include_router(daily_logs_router, prefix="/daily-logs", tags=["日报管理"])
api_router.include_router(reports_router, prefix="/reports", tags=["周报月报"])
api_router.include_router(dashboard_router, prefix="/dashboard", tags=["管理看板"])
api_router.include_router(export_router, prefix="/export", tags=["报表导出"])
api_router.include_router(health_router, prefix="/health", tags=["健康检查"])
api_router.include_router(system_config_router, prefix="/system", tags=["系统配置"])
api_router.include_router(templates_router, prefix="/templates", tags=["日报模板"])
api_router.include_router(issues_router, prefix="/issues", tags=["现场问题"])
api_router.include_router(data_assets_router, prefix="/data-assets", tags=["数据资产"])
api_router.include_router(production_cockpit_router, prefix="/production-cockpit", tags=["生产驾驶舱"])
api_router.include_router(exceptions_router, prefix="/exceptions", tags=["异常处置"])
