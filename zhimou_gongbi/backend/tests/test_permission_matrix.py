"""权限矩阵自检 — 防止端点裸奔与权限码漂移

背景：本项目曾有 48 个端点只做「已登录」校验、不做动作级鉴权，且
ROLE_PERMISSIONS 与使用中的权限串互不一致（users:* 从未登记）。
本测试把这类问题变成 CI 硬失败：

1. 每个业务端点都必须带认证；
2. 每个写端点（POST/PUT/PATCH/DELETE）都必须带动作级权限或角色门禁；
3. 所有权限码都必须在 Permissions 中定义且至少被一个角色拥有。
"""
import pytest
from fastapi.routing import APIRoute

from app.core.permission_codes import Permissions, all_permission_codes
from app.core.permissions import ROLE_PERMISSIONS
from app.main import app
from tests.route_inventory import route_inventory as _route_inventory

# 不需要鉴权的公开端点（根欢迎页、健康检查、文档、静态资源）
# /auth/login 必须公开：登录这个动作本身无法要求"已登录"。
PUBLIC_PATHS = {
    "/", "/docs", "/redoc", "/openapi.json", "/api/v1/auth/login",
    # 健康探针：必须无认证（容器 healthcheck / 负载均衡无法携带 token），
    # 且只回 ok/ready 状态，不暴露任何业务数据（阶段 6 分层探活）。
    "/api/v1/health",
    "/api/v1/health/liveness",
    "/api/v1/health/readiness",
    # 开发期角色快捷登录：默认关闭即 404；开启后也只对 sim_ 仿真账号签发会话
    # （见 app/services/dev_quick_login.py 与 tests/test_dev_quick_login.py）。
    "/api/v1/auth/dev-accounts", "/api/v1/auth/dev-login",
}

# 自助会话端点：只作用于「调用者自己的会话」，不触碰他人/项目数据，
# 所以要求已登录（get_current_user）但不设动作级权限码。
SELF_SERVICE_PATHS = {
    "/api/v1/auth/refresh", "/api/v1/auth/logout",
    # 服务同时核对项目成员、recipient_ref=本人、in_app已投递状态。
    # 这是个人已读，不授予预警处置或读取别人的通知权限。
    "/api/v1/warnings/inbox/messages/{delivery_id}/read",
}

WRITE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


def _scan_route(route: APIRoute) -> dict:
    """递归扫描端点依赖树，收集权限/角色门禁与认证函数"""
    found = {"perms": set(), "roles": set(), "auth": False}

    def walk(dependant):
        for sub in dependant.dependencies:
            call = sub.call
            if call is None:
                continue
            if getattr(call, "permission_code", None):
                found["perms"].add(call.permission_code)
            if getattr(call, "required_roles", None):
                found["roles"].update(call.required_roles)
            if getattr(call, "__name__", "") == "get_current_user":
                found["auth"] = True
            walk(sub)

    walk(route.dependant)
    return found


def _business_routes():
    """返回 [(完整路径, APIRoute)]，排除公开端点。

    ⚠️ 必须用 route_inventory 展开路由树：本项目 FastAPI 0.139 / Starlette 1.3
    的 `include_router` 不再把子路由摊平到 `app.routes`，而是包一层惰性
    `_IncludedRouter`。此前这里用经典写法 `for route in app.routes if
    isinstance(route, APIRoute)`，升级后只能扫到 app 自身注册的根路由，
    三个守卫全部退化为「在空集合上断言」——CI 长期假绿，
    连 /workpoints/boq-template 被动态路由遮蔽这种问题都没能拦住。
    """
    return [
        (path, route)
        for path, route in _route_inventory(app)
        if path not in PUBLIC_PATHS
    ]


def _methods_of(route: APIRoute) -> set:
    return set(route.methods or set()) - {"HEAD", "OPTIONS"}


def test_route_scan_is_not_vacuous():
    """守卫自检：必须真的扫到业务端点，防止扫描逻辑再次静默失效。"""
    routes = _business_routes()
    assert len(routes) >= 50, (
        f"只扫到 {len(routes)} 个业务端点——路由扫描可能已失效"
        "（框架升级后需展开 _IncludedRouter），此时所有权限断言都会假绿"
    )


def test_every_business_endpoint_is_authenticated():
    """任何业务端点都必须携带 get_current_user（直接或经权限依赖间接引入）"""
    unauthenticated = []
    for path, route in _business_routes():
        info = _scan_route(route)
        # 权限依赖内部已依赖 get_current_user，故有权限也算已认证
        if not (info["auth"] or info["perms"] or info["roles"]):
            unauthenticated.append(f"{','.join(_methods_of(route))} {path}")
    assert not unauthenticated, f"以下端点缺少认证依赖：{unauthenticated}"


def test_write_endpoints_require_permission():
    """写端点必须有动作级权限或角色门禁，不能只靠「已登录」"""
    missing = []
    for path, route in _business_routes():
        write_methods = _methods_of(route) & WRITE_METHODS
        if not write_methods:
            continue
        if path in SELF_SERVICE_PATHS:
            continue
        info = _scan_route(route)
        if not (info["perms"] or info["roles"]):
            missing.append(f"{','.join(sorted(write_methods))} {path}")
    assert not missing, (
        "以下写端点缺少动作级鉴权（任意已登录用户均可调用）：\n  "
        + "\n  ".join(missing)
    )


def test_all_permission_codes_are_owned_by_some_role():
    """每个权限码至少被一个角色拥有，避免定义了却永远 403 的死权限"""
    owned = set()
    for role, perms in ROLE_PERMISSIONS.items():
        if "*" in perms:
            return  # admin 通配，全部权限可用
        owned.update(perms)
    orphan = all_permission_codes() - owned
    assert not orphan, f"以下权限码没有任何角色拥有：{sorted(orphan)}"


def test_matrix_has_no_undefined_codes():
    """矩阵中不得出现 Permissions 未定义的权限串（防拼写漂移）"""
    defined = all_permission_codes()
    unknown = set()
    for role, perms in ROLE_PERMISSIONS.items():
        for code in perms:
            if code != "*" and code not in defined:
                unknown.add(f"{role.value}: {code}")
    assert not unknown, f"矩阵中存在未定义的权限码：{sorted(unknown)}"


@pytest.mark.parametrize("role", list(ROLE_PERMISSIONS.keys()))
def test_non_admin_roles_cannot_manage_platform(role):
    """管理员域权限（用户授权/项目CRUD/AI密钥）不得下放给业务角色"""
    if role.value == "admin":
        pytest.skip("admin 通配")
    restricted = {
        Permissions.USERS_VIEW, Permissions.USERS_CREATE, Permissions.USERS_EDIT,
        Permissions.USERS_DELETE, Permissions.PROJECTS_MANAGE,
        Permissions.SYSTEM_CONFIG_MANAGE,
    }
    leaked = restricted & set(ROLE_PERMISSIONS[role])
    assert not leaked, f"角色 {role.value} 不应拥有管理员域权限：{sorted(leaked)}"
