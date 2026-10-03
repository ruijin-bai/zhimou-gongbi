"""健康检查路由 — 分层探活（阶段 6 部署体系，2026-09-23）

三层语义，供不同的调用方使用：
- `/health`            兼容旧调用（HTTP 恒 200，字段体现 db 状态；前端/看板可用）
- `/health/liveness`   进程活着即 200（**不探库**）——编排用它判断"要不要重启容器"；
- `/health/readiness`  **探库**：DB 不可用 → **HTTP 503**——compose healthcheck / 负载均衡
                        用它判断"能不能接流量"。

修复的正是"应用 200 但 DB 已死仍被判 healthy"的盲区：readiness 用 HTTP 状态码表达 DB 可用性，
healthcheck 直接判状态码即可，不再依赖响应体字段。

安全（F-18）：只回 ok/error 布尔语义，不暴露库名/主机等配置细节。
"""
from fastapi import APIRouter
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.database import engine as async_engine
from app.schemas.common import ApiResponse

router = APIRouter()


async def _db_ok() -> bool:
    """探库：能执行 SELECT 1 即视为可用。"""
    try:
        async with async_engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        return True
    except Exception:
        return False


@router.get("")
async def health_check():
    """兼容入口：HTTP 恒 200，字段体现 db 状态（调用方按字段判断）。"""
    ok = await _db_ok()
    return ApiResponse.success(data={"status": "ok" if ok else "degraded", "db": "ok" if ok else "error"})


@router.get("/liveness")
async def liveness():
    """存活探针：只证明进程在跑，不探库（避免 DB 抖动导致容器被反复重启）。"""
    return ApiResponse.success(data={"status": "alive"})


@router.get("/readiness")
async def readiness():
    """就绪探针：DB 不可用返回 503，供 compose healthcheck / 负载均衡判定能否接流量。"""
    ok = await _db_ok()
    payload = ApiResponse.success(data={"status": "ready" if ok else "not_ready",
                                        "app": "ok", "db": "ok" if ok else "error"}).model_dump()
    return JSONResponse(status_code=200 if ok else 503, content=payload)
