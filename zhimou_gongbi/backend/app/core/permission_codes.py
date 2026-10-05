"""权限码常量 — 单一真相源

历史问题：权限串曾以裸字面量散落在 18 个 router 中，改动权限名时无法静态检查，
且 ROLE_PERMISSIONS 矩阵与实际使用不一致（如 users:* 从未登记）导致非管理员
永远 403。此处集中定义，router 与矩阵均从本模块引用。

命名约定：`<资源>:<动作>`，动作取值 view / create / edit / delete / 业务动作。
"""


class Permissions:
    """权限码命名空间（仅作常量容器，不实例化）"""

    # 看板
    DASHBOARD_VIEW = "dashboard:view"

    # 影像
    IMAGES_VIEW = "images:view"
    IMAGES_UPLOAD = "images:upload"
    IMAGES_DELETE = "images:delete"

    # AI 识别
    RECOGNITION_VIEW = "recognition:view"
    RECOGNITION_EXECUTE = "recognition:execute"

    # 施工日报
    DAILY_LOGS_VIEW = "daily_logs:view"
    DAILY_LOGS_CREATE = "daily_logs:create"
    DAILY_LOGS_EDIT = "daily_logs:edit"
    DAILY_LOGS_SUBMIT = "daily_logs:submit"
    DAILY_LOGS_APPROVE = "daily_logs:approve"
    DAILY_LOGS_RETURN = "daily_logs:return"

    # 周报 / 月报
    REPORTS_VIEW = "reports:view"
    REPORTS_GENERATE = "reports:generate"
    REPORTS_EDIT = "reports:edit"
    REPORTS_SUBMIT = "reports:submit"

    # 分项 / 工点
    WORKPOINTS_VIEW = "workpoints:view"
    WORKPOINTS_CREATE = "workpoints:create"
    WORKPOINTS_EDIT = "workpoints:edit"
    WORKPOINTS_DELETE = "workpoints:delete"
    WORKPOINTS_IMPORT = "workpoints:import"  # BOQ 批量导入

    # 问题整改
    ISSUES_VIEW = "issues:view"
    ISSUES_DISCOVER = "issues:discover"
    ISSUES_DISPATCH = "issues:dispatch"
    ISSUES_RECTIFY = "issues:rectify"
    ISSUES_REVIEW = "issues:review"
    ISSUES_CLOSE = "issues:close"
    ISSUES_MANAGE = "issues:manage"  # 删除等高危动作

    # 产值驾驶舱
    COCKPIT_VIEW = "production_cockpit:view"
    COCKPIT_MANAGE = "production_cockpit:manage"

    # 数据导出
    EXPORT_VIEW = "export:view"

    # 项目管理（管理员域）
    PROJECTS_VIEW = "projects:view"
    PROJECTS_MANAGE = "projects:manage"

    # 用户与授权（管理员域）
    USERS_VIEW = "users:view"
    USERS_CREATE = "users:create"
    USERS_EDIT = "users:edit"
    USERS_DELETE = "users:delete"

    # 日报模板
    TEMPLATES_VIEW = "templates:view"
    TEMPLATES_MANAGE = "templates:manage"

    # 系统配置（AI 密钥等，管理员域）
    SYSTEM_CONFIG_MANAGE = "system_config:manage"

    # 数据资产
    DATA_ASSETS_VIEW = "data_assets:view"

    # 使用效果记录与独立复核；不扩日报审批/业务实绩权限。
    EFFECTS_VIEW = "effects:view"
    EFFECTS_RECORD = "effects:record"
    EFFECTS_REVIEW = "effects:review"
    EFFECTS_EXPORT = "effects:export"

    # 异常中心
    EXCEPTIONS_VIEW = "exceptions:view"

    # P6 进度计划对齐
    P6_VIEW = "p6:view"        # 查看导入批次 / 作业 / 偏差
    P6_MANAGE = "p6:manage"    # 导入 / 删除 / 手工对齐 P6 计划

    # 现场闭环：工作台 / Agent 运行与建议处置
    WORKBENCH_VIEW = "workbench:view"
    AGENTS_VIEW = "agents:view"        # 查看Agent运行记录与建议
    AGENTS_RUN = "agents:run"          # 触发Agent分析（只产生建议，不改业务事实）
    AGENTS_DECIDE = "agents:decide"    # 采纳/驳回/修正建议（落到业务对象仍受原权限约束）
    VALUE_RECORDS_IMPORT = "value_records:import"  # 导入周度产值台账

    # 运维可观测（T16）：任务积压与投递失败可见性；仅管理员
    OPS_VIEW = "ops:view"


def all_permission_codes() -> set[str]:
    """返回全部已定义权限码（供自检测试使用）"""
    return {
        value
        for name, value in vars(Permissions).items()
        if not name.startswith("_") and isinstance(value, str)
    }
