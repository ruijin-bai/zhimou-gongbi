"""按项目和服务器本地日期计外部请求。发送前占用，失败、切换线路和修复也占次数。"""
from contextlib import closing
from dataclasses import dataclass
from datetime import date

from ..db import connect, loads, one, tx
from . import pool

PATROL = frozenset(("qa.discover", "progress.inquiry", "safety.inquiry", "quality.inquiry", "qa.inquiry", "qa.reassess"))


class LimitReached(Exception):
    pass


class KeyUnavailable(LimitReached):
    """选中后到发送前，该 Key 的可用性已变。"""


@dataclass
class Task:
    """同一任务的分段、重试和修复共用一个个人名额。"""
    user_id: int | None
    day: str = ""


def status(conn, pid):
    project = one(conn, "SELECT config_json FROM projects WHERE id=?", (pid,))
    if not project:
        raise LimitReached("项目已不可用")
    config = loads(project["config_json"], {})
    day = date.today().isoformat()
    used = one(conn, "SELECT requests,patrol FROM ai_request_usage WHERE project_id=? AND day=?", (pid, day)) or {}
    total, patrol = used.get("requests", 0), used.get("patrol", 0)
    limit = config.get("ai_daily_requests", -1)
    cap = config.get("patrol_daily_requests", 5)
    left = max(0, limit-total) if limit >= 0 else None
    available = max(0, cap-patrol)
    return dict(day=day, used=total, limit=limit, remaining=left, patrol_used=patrol, patrol_limit=cap,
                patrol_remaining=min(available, left) if left is not None else available,
                enabled=config.get("patrol_ai") is True)


def _reserve_key(conn, key, lane, provider, kind, day):
    # 重新检查持久化开关，不依赖其他进程尚未过期的配置缓存。
    settings = {
        r["k"]: r["v"] for r in conn.execute("SELECT k,v FROM ai_settings WHERE k IN ('paused','active_provider')")}
    if loads(settings.get("paused"), False):
        raise LimitReached("管理员已暂停 AI 调用")
    if kind != "ai.test" and settings.get("active_provider", provider) != provider:
        raise LimitReached("供应商已切换，请重新提交")
    if key.id != -1:
        row = one(conn, "SELECT * FROM ai_keys WHERE id=? AND fp=? AND provider=?", (key.id, key.fp, provider))
        if not row or not row["enabled"] or (kind != "ai.test" and row["status"] == "invalid"):
            raise KeyUnavailable("Key 已删除、停用或失效")
        reason = pool.exhausted_reason(row, pool.usage_map(conn, day).get(key.id))
        if reason:
            raise KeyUnavailable(reason)
    conn.execute("""INSERT INTO ai_usage(key_id, day, lane, calls) VALUES (?,?,?,1)
                    ON CONFLICT(key_id, day, lane) DO UPDATE SET calls=calls+1""", (key.id, day, lane))


def _reserve_task(conn, task, day):
    if task is None or task.user_id is None or task.day == day:
        return
    row = one(conn, "SELECT v FROM ai_settings WHERE k='user_daily_calls'")
    cap = int(loads(row["v"], 0)) if row else 0
    n = pool.user_calls_today(conn, task.user_id, day)
    if cap and n >= cap and not one(conn, "SELECT 1 FROM users WHERE id=? AND role='admin'", (task.user_id,)):
        raise LimitReached(f"今日 AI 调用已达个人上限（{cap} 次），明天自动恢复，或联系管理员调整")
    conn.execute("""INSERT INTO ai_user_usage(user_id,day,tasks) VALUES (?,?,?)
                    ON CONFLICT(user_id,day) DO UPDATE SET tasks=tasks+1""", (task.user_id, day, n+1))


def reserve(pid, kind, *, key=None, lane=None, provider=None, task=None):
    """只在本次发送的所有限制同时满足时占用。网络请求期间不持写锁。"""
    with closing(connect()) as conn, tx(conn):
        if pid is not None:
            state = status(conn, pid)
            day = state["day"]
            patrol = kind in PATROL
            if state["remaining"] == 0:
                raise LimitReached("本项目今日外部模型请求已达上限")
            if patrol and (not state["enabled"] or not state["patrol_remaining"]):
                raise LimitReached("主动调查已关闭或今日请求已达上限")
            conn.execute("""INSERT INTO ai_request_usage(project_id,day,requests,patrol)
                VALUES (?,?,1,?) ON CONFLICT(project_id,day) DO UPDATE SET
                requests=requests+1,patrol=patrol+excluded.patrol""", (pid, day, int(patrol)))
        else:
            day = date.today().isoformat()
        if key is not None:
            _reserve_key(conn, key, lane, provider, kind, day)
        _reserve_task(conn, task, day)
    if key is not None:
        key.reserved_day = day
    if task is not None:
        task.day = day
