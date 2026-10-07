"""主路由聚合 — 注册全部子路由"""
from fastapi import APIRouter
from app.api.collection_report_rules import router as collection_report_rules_router
from app.api.ai_automation import router as ai_automation_router

from app.api.auth import router as auth_router
from app.api.image_social import router as image_social_router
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
from app.api.dictionaries import router as dictionaries_router
from app.api.vocabulary import router as vocabulary_router
from app.api.p6 import router as p6_router
from app.api.provenance import router as provenance_router
from app.api.warnings import router as warnings_router
from app.api.ai_observations import router as ai_observations_router
from app.api.fact_ledger import router as fact_ledger_router
from app.api.ops import router as ops_router
from app.api.spatial import router as spatial_router
from app.api.effects import router as effects_router
from app.api.effect_attachments import router as effect_attachments_router
from app.api.effect_reuse import router as effect_reuse_router
from app.api.measure_decisions import router as measure_decisions_router
from app.api.method_comparisons import router as method_comparisons_router

api_router = APIRouter()
api_router.include_router(ai_automation_router, prefix="/ai-automation", tags=["AI与自动化"])

# 注册子路由
api_router.include_router(auth_router, prefix="/auth", tags=["认证"])
api_router.include_router(users_router, prefix="/users", tags=["用户管理"])
api_router.include_router(projects_router, prefix="/projects", tags=["项目管理"])
api_router.include_router(workpoints_router, prefix="/workpoints", tags=["分项管理"])
api_router.include_router(images_router, prefix="/images", tags=["影像管理"])
api_router.include_router(image_social_router, prefix="/images", tags=["现场圈交流与影像去向"])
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
api_router.include_router(dictionaries_router, prefix="/projects", tags=["项目数据字典"])
api_router.include_router(vocabulary_router, prefix="/vocabulary", tags=["标准词表"])
api_router.include_router(p6_router, prefix="/p6", tags=["P6计划对齐"])
api_router.include_router(provenance_router, prefix="/provenance", tags=["来源清册"])
api_router.include_router(warnings_router, prefix="/warnings", tags=["预警与处置"])
api_router.include_router(ai_observations_router, prefix="/ai-observations", tags=["AI观察与确认"])
api_router.include_router(fact_ledger_router, prefix="/ledger", tags=["实绩账本与任务中心"])
api_router.include_router(collection_report_rules_router, prefix="/collection-report-rules", tags=["采集与报告规则"])
api_router.include_router(ops_router, prefix="/ops", tags=["运维可观测"])
api_router.include_router(spatial_router, prefix="/spatial", tags=["项目线路资料"])
api_router.include_router(effects_router, prefix="/effects", tags=["使用效果采集"])
api_router.include_router(effect_attachments_router, prefix="/effects", tags=["私有费用凭证"])
api_router.include_router(effect_reuse_router, prefix="/effects", tags=["受控配置复用"])
api_router.include_router(measure_decisions_router, prefix="/measure-decisions", tags=["处置决定与实施复查"])
api_router.include_router(method_comparisons_router, prefix="/method-comparisons", tags=["严格方法对照"])

from app.api.project_configuration import router as project_configuration_router
api_router.include_router(project_configuration_router, prefix="/project-configuration", tags=["项目配置审批与推广"])

from app.api.mobile_settings import router as mobile_settings_router
api_router.include_router(mobile_settings_router, prefix="/mobile-settings", tags=["本人归属与消息偏好"])

from app.api.scene_records import router as scene_records_router
api_router.include_router(scene_records_router, prefix="/scene-records", tags=["现场记录同步与引用"])
