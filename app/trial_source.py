"""试用登录按请求留痕，临时触发器只作用于当次请求及其派生任务的连接。"""
from contextvars import ContextVar

current = ContextVar("trial_source", default=None)


def attach(conn, now):
    # 对象和来源事件同一事务，失败回滚不留假记录。普通登录及其他连接不创建触发器。
    from .services.metric_sources import TABLES
    uid, source = current.get()
    assert type(uid) is int and source in ("trial", "simulation")
    conn.create_function("trial_time", 0, now)
    for kind, (_, table, *_) in TABLES.items():
        key = "note_id" if kind == "classify" else "id"
        when = "WHEN NEW.kind='qa.ask' OR NEW.kind LIKE 'baseline.%'" if kind == "event" else ""
        for op in ("INSERT", "UPDATE"):
            # 表名与字段来自固定表，来源取自服务端验签或演示身份。
            conn.execute(f"""CREATE TEMP TRIGGER mark_{table}_{op} AFTER {op} ON main.{table}
                {when} BEGIN
                  INSERT INTO events(project_id,user_id,kind,ref_id,data_json,created_at)
                  VALUES(NEW.project_id,{uid},'trial.source',NEW.{key},
                         json_object('kind','{kind}','source','{source}'),trial_time());
                END""")


# 仿真项目可演练。演示时钟本身不能把普通项目改成演练库。
def sim_project(conn, pid):
    from .db import one, loads
    project = one(conn, "SELECT config_json FROM projects WHERE id=?", (pid,))
    return bool(project and loads(project["config_json"], {}).get("simulation"))


def origin(conn, pid):
    import os
    ctx = current.get()
    if ctx:
        return ctx[1]
    if sim_project(conn, pid) or os.environ.get("ZB_DEMO_DAY"):
        return "simulation"
    return "business"


def warning_access(conn, pid):
    src = origin(conn, pid)
    sim = sim_project(conn, pid)
    real = src == "business" and not sim
    if sim:
        message = "仿真项目可演练预警流程。回测请选择仿真/测试数据，结果不计入实测。"
    elif not real:
        message = "试填或演示身份不能更改正式预警、计划和阈值。可预检计划、使用测试回测，或在仿真项目演练。"
    else:
        message = ""
    return dict(source=src, simulation=sim, writable=sim or real, real=real, message=message)


def require_warning(conn, pid):
    access = warning_access(conn, pid)
    if not access["writable"]:
        from fastapi import HTTPException
        raise HTTPException(409, access["message"])
