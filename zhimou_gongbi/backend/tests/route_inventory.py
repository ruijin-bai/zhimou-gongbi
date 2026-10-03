"""路由清单工具 — 把惰性嵌套的路由树展平成 [(full_path, method, APIRoute)]

为什么需要它：本项目用的 FastAPI 0.139 / Starlette 1.3 里，`include_router`
不再把子路由摊平到 `app.routes`，而是挂一个 `_IncludedRouter` 包装器
（含 `include_context.prefix` 与 `include_context.included_router`）。
因此 `for route in app.routes if isinstance(route, APIRoute)` 这种经典写法
**只能扫到 app 自己注册的端点**，子路由一条都扫不到。

教训：tests/test_permission_matrix.py 曾用经典写法扫端点，FastAPI 升级后
静默退化为「在空集合上断言」——CI 一直绿，但守卫早已失效，
导致路由遮蔽类问题（GET /workpoints/boq-template 不可达）无人拦截。
"""
from typing import Iterator, List, Tuple

from fastapi.routing import APIRoute


def _walk(router, prefix: str = "") -> Iterator[Tuple[str, APIRoute]]:
    """递归展开 router.routes，处理 _IncludedRouter 的 prefix 与嵌套。"""
    for route in getattr(router, "routes", []) or []:
        context = getattr(route, "include_context", None)
        if context is not None:
            child_prefix = prefix + (getattr(context, "prefix", "") or "")
            child_router = getattr(context, "included_router", None)
            if child_router is not None:
                yield from _walk(child_router, child_prefix)
            continue
        if isinstance(route, APIRoute):
            yield prefix + route.path, route


def route_inventory(app) -> List[Tuple[str, APIRoute]]:
    """返回 [(带前缀的完整路径, APIRoute)]，按注册顺序。"""
    return list(_walk(app))


def route_registrations(app) -> List[Tuple[str, str, APIRoute]]:
    """返回 [(路径, 方法, APIRoute)]，按注册顺序展开（一个端点多方法拆多行）。"""
    rows: List[Tuple[str, str, APIRoute]] = []
    for path, route in route_inventory(app):
        for method in sorted(route.methods or set()):
            rows.append((path, method, route))
    return rows
