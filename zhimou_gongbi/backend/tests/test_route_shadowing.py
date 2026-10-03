"""路由遮蔽自检 — 静态路径被更早注册的动态路由抢占

背景（真实事故）：`GET /workpoints/boq-template` 与 `GET /workpoints/{workpoint_id}`
同在一个 router 里，但前者注册在后者之后。路由按注册顺序匹配，
/boq-template 被动态路由抢先命中，workpoint_id 收到字符串 "boq-template"
→ UUID 校验失败 422。前端「下载 BOQ 模板」按钮因此 100% 失败，
而整条工程量清单导入流程的第一步就是下模板。

这类 bug 静态读代码很难发现（两个路由各自都正确），只测服务层也测不出来。
本测试把它变成 CI 硬失败。

⚠️ 必须用 tests/route_inventory 展开路由（本项目的 FastAPI 版本把子路由
挂在惰性 `_IncludedRouter` 里，经典 `isinstance(route, APIRoute)` 扫描
一条业务路由都扫不到）。
"""
import re

from app.main import app

from tests.route_inventory import route_registrations

# 不参与业务匹配的方法
_IGNORED_METHODS = {"HEAD", "OPTIONS"}


def _to_regex(path: str) -> re.Pattern:
    """把 /a/{b}/c 转成匹配同形态具体路径的正则。"""
    parts = re.split(r"(\{[^}]+\})", path)
    out = []
    for part in parts:
        if part.startswith("{") and part.endswith("}"):
            out.append(r"[^/]+")
        else:
            out.append(re.escape(part))
    return re.compile("^" + "".join(out) + "$")


def _rows():
    return [
        (path, method, route)
        for path, method, route in route_registrations(app)
        if method not in _IGNORED_METHODS
    ]


def test_route_inventory_is_not_empty():
    """守卫自检：路由清单必须真的扫到业务端点。

    这条断言是为了防止「扫描逻辑静默失效」——本项目的权限矩阵测试就曾因
    FastAPI 升级导致路由扫描归零，长期在空集合上断言、CI 一直假绿。
    """
    rows = _rows()
    assert len(rows) >= 50, (
        f"只扫到 {len(rows)} 条路由，路由清单可能已失效（框架升级后 _IncludedRouter "
        "包装器需要被展开），请检查 tests/route_inventory.py"
    )


def test_no_static_route_shadowed_by_dynamic():
    """静态路径必须注册在会匹配它的动态路由之前。"""
    rows = _rows()
    conflicts = []
    for index, (path, method, _route) in enumerate(rows):
        if "{" in path:
            continue  # 只审查静态路径
        for prev_path, prev_method, _prev in rows[:index]:
            if prev_method != method or "{" not in prev_path or prev_path == path:
                continue
            if _to_regex(prev_path).match(path):
                conflicts.append(
                    f"{method} {path} 被更早注册的 {method} {prev_path} 抢先匹配"
                )
                break

    assert not conflicts, (
        "检测到路由遮蔽：静态路径永远不可达。\n"
        "修法：把静态路由的注册位置移到动态路由（含 {param}）之前。\n  - "
        + "\n  - ".join(conflicts)
    )


def test_boq_template_route_reachable():
    """回归：BOQ 模板下载必须能解析到自己的处理函数，且在动态路由之前。"""
    order = [path for path, _m, _r in _rows() if path.startswith("/api/v1/workpoints")]
    assert "/api/v1/workpoints/boq-template" in order, (
        "GET /workpoints/boq-template 未注册"
    )
    assert order.index("/api/v1/workpoints/boq-template") < order.index(
        "/api/v1/workpoints/{workpoint_id}"
    ), (
        "/workpoints/boq-template 必须注册在 /workpoints/{workpoint_id} 之前，"
        "否则请求会被 UUID 校验吃掉（前端下载模板必然 422）"
    )
    owners = [
        r.endpoint.__name__
        for path, _m, r in _rows()
        if path == "/api/v1/workpoints/boq-template"
    ]
    assert owners == ["download_boq_template"]


def test_no_duplicate_route_registration():
    """同一 (method, path) 不允许重复注册（后注册的不可达）。"""
    seen = set()
    duplicates = []
    for path, method, _route in _rows():
        key = (method, path)
        if key in seen:
            duplicates.append(f"{method} {path}")
        seen.add(key)
    assert not duplicates, "存在重复注册的路由（后者不可达）：\n  - " + "\n  - ".join(duplicates)
