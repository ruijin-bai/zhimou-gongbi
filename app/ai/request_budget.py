"""按项目和服务器本地日期计外部请求。发送前占用，失败、切换线路和修复也占次数。"""
from contextlib import closing
from datetime import date

from ..db import connect, loads, one, tx

PATROL = frozenset(("qa.discover", "progress.inquiry", "safety.inquiry", "quality.inquiry", "qa.inquiry", "qa.reassess"))


class LimitReached(Exception):
    pass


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


def reserve(pid, kind):
    if pid is None:  # 无项目的本地 CLI 连通测试，仍遵守模型池额度。
        return
    with closing(connect()) as conn, tx(conn):
        state = status(conn, pid)
        patrol = kind in PATROL
        if state["remaining"] == 0:
            raise LimitReached("本项目今日外部模型请求已达上限")
        if patrol and (not state["enabled"] or not state["patrol_remaining"]):
            raise LimitReached("主动调查已关闭或今日请求已达上限")
        conn.execute("""INSERT INTO ai_request_usage(project_id,day,requests,patrol)
            VALUES (?,?,1,?) ON CONFLICT(project_id,day) DO UPDATE SET
            requests=requests+1,patrol=patrol+excluded.patrol""", (pid, state["day"], int(patrol)))
