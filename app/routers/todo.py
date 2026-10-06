"""各岗位首页统一待办队列接口：GET /api/todo。

只汇总现有数据（候选隐患、整改与质控、预警、放行清单、日志预审、报表草稿、例会行动项、扫码待认领等），不新增业务流程、不建表。
按当前登录角色过滤（角色一律取自会话，不接受客户端传入），权限沿用 app/roles.py 的 can() 与既有数据范围：
分包单位只见本单位条目；项目经理不出现日志预审/缺报、数据缺口、产值类条目；领导（只读）与系统管理员不参与业务决策，返回空待办。
"""
from __future__ import annotations

SCHEMA = ""  # 无自有表


def register(app) -> None:
    from fastapi import Depends

    from .. import main as M
    from ..services import todo as svc

    @app.get("/api/todo")
    def todo(user=Depends(M.current_user), conn=Depends(M.db)):
        return svc.build(conn, user)
