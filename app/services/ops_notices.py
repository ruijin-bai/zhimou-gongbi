"""站内运维提示只带任务分类与运行号，不含业务正文、原始异常或模型凭据。"""
from ..db import all_, dumps, insert, one, tx
from .metric_sources import obj

REASONS = {"quota": "额度不足或无可用 Key", "paused": "调用已暂停", "rate": "接口限流",
           "format": "返回格式不合格", "timeout": "请求超时", "net": "网络异常",
           "config": "配置不可用或已切换", "bad_request": "请求被拒", "server": "服务端异常"}


def category(meta):
    return REASONS.get(str(meta.get("error_kind")), "任务失败，具体原因未分类")


def issue(conn, pid, rid):
    row = one(conn, """SELECT id,kind,created_at,provider,model,input_meta_json FROM ai_runs
                        WHERE project_id=? AND id=? AND ok=0""", (pid, rid))
    if not row:
        return None
    # 同项目、同任务、同供应商与同模型。仅表示后续调用成功，不替代原业务重办或确认。
    success = one(conn, """SELECT id,created_at FROM ai_runs WHERE project_id=? AND kind=? AND provider=?
                        AND model=? AND id>? AND ok=1 ORDER BY id LIMIT 1""",
                  (pid, row["kind"], row["provider"], row["model"], row["id"]))
    return dict(id=row["id"], kind=row["kind"], error=category(obj(row["input_meta_json"])),
                created_at=row["created_at"], mock=row["provider"] == "mock", success=success)


def on_failure(conn, pid, rid):
    if not pid:
        return
    with tx(conn):
        info = issue(conn, pid, rid)
        if not info:
            return
        previous = one(conn, """SELECT a.ok,a.input_meta_json FROM ai_runs a JOIN ai_runs b
              ON a.project_id=b.project_id AND a.provider=b.provider AND a.model=b.model AND a.kind=b.kind
              WHERE b.project_id=? AND b.id=? AND a.id<b.id ORDER BY a.id DESC LIMIT 1""", (pid, rid))
        if previous and not previous["ok"] and category(obj(previous["input_meta_json"])) == info["error"]:
            return
        title = ("离线模拟" if info["mock"] else "AI 运行") + " · " + info["error"]
        for u in all_(conn, "SELECT id FROM users WHERE active=1 AND role='admin' AND project_id=?", (pid,)):
            insert(conn, "notifications", dict(project_id=pid, user_id=u["id"], title=title,
                   body=f"任务 #{rid} {info['kind']}。请核对运行记录和模型与额度设置。",
                   channels_json=dumps({"inapp":"sent"}), created_at=info["created_at"],
                   link_json=dumps({"route":"audit", "params":{"tab":"ai", "run":str(rid)}})))
