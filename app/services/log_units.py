"""施工单位取自原单身份。统计更正不改变原件权限，旧库绝不按今天的人员表补历史。"""
from __future__ import annotations

import re

from ..db import all_, audit, insert, now_iso, one, tx

PENDING = "归属待核"
OWNERS = {"logs": "author_id", "notes": "author_id", "media": "uploader_id",
          "xlsx_imports": "user_id", "voice_pending": "user_id"}


def backup_before_upgrade(conn, path, version):
    """既有数据库升级前保留 SQLite 一致性副本，含未合并的 WAL 页。"""
    import sqlite3
    from contextlib import closing
    from uuid import uuid4
    from ..storage import SCHEMA_VERSION
    if version >= SCHEMA_VERSION or not one(conn, "SELECT 1 FROM sqlite_master WHERE type='table' AND name='logs'"):
        return
    target = path.with_name(f"{path.name}.v{version}-before-v{SCHEMA_VERSION}-{uuid4().hex}.bak")
    with closing(sqlite3.connect(target)) as backup:
        conn.backup(backup)
        if backup.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise ValueError("升级前备份未通过完整性检查，已停止升级")


def _late_markers(conn):
    """来源可能在审批后才查清。只撤销账号推定，保留原快照及有独立凭证的核正。"""
    for table, condition, note, direct in (
        ("audit", "NEW.action='historical.backfill'", "n.id=CAST(substr(NEW.target,6) AS INTEGER) AND NEW.target='note:'||n.id",
         "d.id=CAST(substr(NEW.target,5) AS INTEGER) AND NEW.target='log:'||d.id"),
        ("events", "NEW.kind='historical.source'", "NEW.project_id=n.project_id AND NEW.ref_id=n.id", "0"),
    ):
        conn.execute(f"""CREATE TRIGGER IF NOT EXISTS log_unit_late_{table}
            AFTER INSERT ON {table} WHEN {condition}
            BEGIN
              UPDATE logs SET unit_company=NULL,unit_source='历史补录'
              WHERE unit_source IN ('提交时账号','周确认同步','登记时账号')
                AND (EXISTS (SELECT 1 FROM notes n WHERE {note}
                        AND n.project_id=logs.project_id AND n.author_id=logs.author_id
                        AND n.unit_role=logs.unit_role AND n.unit_company=logs.unit_owner
                        AND n.note_date BETWEEN logs.log_date AND COALESCE(logs.period_end,logs.log_date)
                        AND logs.mode='ai' AND (
                          EXISTS (SELECT 1 FROM ai_runs a, json_each(a.input_meta_json,'$.note_ids') j
                              WHERE a.id=logs.ai_run_id AND a.project_id=logs.project_id AND j.value=n.id)
                          OR EXISTS (SELECT 1 FROM events e WHERE e.project_id=n.project_id AND e.ref_id=n.id
                              AND e.kind='note.add' AND e.created_at<=logs.submitted_at
                              AND (logs.unit_source='周确认同步' OR e.id < (
                                SELECT MAX(s.id) FROM events s WHERE s.kind='log.submit'
                                AND s.project_id=logs.project_id AND s.ref_id=logs.id)))))

                  OR EXISTS (SELECT 1 FROM logs d WHERE {direct}
                        AND d.project_id=logs.project_id AND d.author_id=logs.author_id
                        AND d.unit_role=logs.unit_role AND d.unit_owner=logs.unit_owner
                        AND (d.id=logs.id OR (logs.period='week' AND d.period='day' AND d.mode='ai'
                             AND d.log_date BETWEEN logs.log_date AND logs.period_end))));
            END""")


def install(conn):
    """v15。保留旧列、原编号、索引、触发器。失败整笔回滚，重复启动不重建。"""
    from ..storage import SCHEMA_VERSION
    if (conn.execute("PRAGMA user_version").fetchone()["user_version"] == SCHEMA_VERSION
            and "unit_role" in {r["name"] for r in conn.execute("PRAGMA table_info(quick_idem)")}):
        _late_markers(conn)
        return
    conn.execute("PRAGMA foreign_keys=OFF")
    try:
        with tx(conn):
            cols = [r["name"] for r in conn.execute("PRAGMA table_info(logs)")]
            if "unit_owner" not in cols:
                sql = one(conn, "SELECT sql FROM sqlite_master WHERE type='table' AND name='logs'")["sql"]
                # 同一人调动当周两份周单各自取数，不覆盖旧草稿。
                ddl, count = re.subn(r"UNIQUE\s*\(\s*project_id\s*,\s*author_id\s*,\s*log_date\s*,\s*mode\s*,\s*period\s*\)",
                    """unit_owner TEXT, unit_role TEXT, unit_scope TEXT, unit_company TEXT, unit_source TEXT,
                    unit_version INTEGER, UNIQUE(project_id,author_id,log_date,mode,period,unit_owner,unit_role)""",
                    sql[sql.index("("):], flags=re.I)
                if count != 1:
                    raise ValueError("日志表结构不符，已停止升级")
                extras = all_(conn, """SELECT sql FROM sqlite_master WHERE tbl_name='logs'
                                      AND type IN ('index','trigger') AND sql IS NOT NULL""")
                fields = ",".join('"' + c.replace('"', '""') + '"' for c in cols)
                conn.execute("CREATE TABLE logs_v15 " + ddl)
                conn.execute(f"INSERT INTO logs_v15({fields}) SELECT {fields} FROM logs")
                conn.execute("DROP TABLE logs")
                conn.execute("ALTER TABLE logs_v15 RENAME TO logs")
                for obj in extras:
                    conn.execute(obj["sql"])
            for table in (*OWNERS,"quick_idem"):
                if table == "logs":
                    continue
                fields = {r["name"] for r in conn.execute(f"PRAGMA table_info({table})")}
                for key in ("unit_company", "unit_role"):
                    if key not in fields:
                        conn.execute(f"ALTER TABLE {table} ADD COLUMN {key} TEXT")
            _late_markers(conn)
            if conn.execute("PRAGMA foreign_key_check").fetchone():
                raise ValueError("原单关联不完整，已停止升级")
            conn.execute(f"PRAGMA user_version={SCHEMA_VERSION}")
    finally:
        conn.execute("PRAGMA foreign_keys=ON")


def on_create(conn, table, values):
    # 仅新建时采集，历史迁移和恢复走原始拷贝。客户端传值不得覆盖服务端身份。
    who = one(conn, "SELECT role,company,wbs_scope FROM users WHERE id=? AND project_id=? AND active=1",
              (values.get(OWNERS[table]), values.get("project_id")))
    if not who:
        return values
    company = (who["company"] or "").strip()
    data = dict(values, unit_role=who["role"], unit_company=company)
    if table == "logs":
        submitted = values.get("status") in ("submitted", "approved")
        data.update(unit_owner=company, unit_scope=who["wbs_scope"], unit_source="登记时账号" if submitted else "建单时账号",
                    unit_version=values.get("version", 1) if submitted else None)
    return data


def identity(user):
    return ((user.get("company") or "").strip(), user["role"])


def original(row):
    return (row.get("unit_owner", row.get("unit_company")), row.get("unit_role"))


def same(row, user):
    return bool(row and row.get("project_id", user["project_id"]) == user["project_id"]
                and original(row) == identity(user))


def shared(row, user):
    """已获本单位查看范围时再核对原件。未知单位不得跨人共享。"""
    owner, role = original(row)
    uid = row.get("author_id", row.get("uploader_id"))
    if uid == user["id"]:
        return same(row, user)
    return bool(owner and role in ("tech", "sub_safety") and owner == user.get("company")
                and user["project_id"] == row["project_id"])


def _record(conn, row, user, company, source, version, evidence=""):
    return insert(conn, "log_unit_history", dict(project_id=row["project_id"], log_id=row["id"],
                  version=version, company=company, submit_role=row["unit_role"], scope=row["unit_scope"],
                  source=source, operator_id=user["id"], recorded_at=now_iso(), evidence=evidence))


def historical(conn, row):
    # 两条后台补录通道。历史作业单位须另有原始凭据，不能由代办人当前身份推断。
    args = (row["project_id"], row["author_id"], row["log_date"], row["period_end"] or row["log_date"], *original(row))
    return bool(one(conn, """SELECT 1 FROM notes n
        WHERE n.project_id=? AND n.author_id=? AND n.note_date BETWEEN ? AND ?
            AND n.unit_company IS ? AND n.unit_role IS ? AND (
              EXISTS (SELECT 1 FROM events e WHERE e.ref_id=n.id AND e.project_id=n.project_id AND e.kind='historical.source')
              OR EXISTS (SELECT 1 FROM audit a WHERE a.target='note:'||n.id AND a.action='historical.backfill'))
        UNION ALL SELECT 1 FROM logs l WHERE l.project_id=? AND l.author_id=? AND l.log_date BETWEEN ? AND ?
            AND l.unit_owner IS ? AND l.unit_role IS ? AND (l.id=? OR (l.period='day' AND ?='week'))
            AND (l.unit_source='历史补录' OR EXISTS (SELECT 1 FROM audit a WHERE a.target='log:'||l.id AND a.action='historical.backfill'))
        LIMIT 1""", (*args,*args,row["id"],row["period"])))


def freeze(conn, row, user, via_week=False):
    """与提交、分量入账共用同一写事务。退回重报追加记录，不能替换首报凭证。"""
    from .logs import Conflict
    if not same(row, user) or row["author_id"] != user["id"]:
        raise Conflict("原单身份已变化，请切回原单位核对")
    active = one(conn, "SELECT * FROM users WHERE project_id=? AND id=? AND active=1",
                 (row["project_id"], user["id"]))
    if not active or not same(row, active) or active["session_version"] != user.get("session_version", active["session_version"]):
        raise Conflict("填报身份已变更，请重新登录")
    company = identity(active)[0] or None
    version = row["version"] + 1
    source = "周确认同步" if via_week else "提交时账号"
    if historical(conn, row):
        company, source = None, "历史补录"
    conn.execute("UPDATE logs SET unit_company=?,unit_source=?,unit_version=?,unit_scope=? WHERE id=?",
                 (company, source, version, active["wbs_scope"], row["id"]))
    _record(conn, dict(row, unit_scope=active["wbs_scope"]), user, company, source, version)


def label(row):
    return row.get("unit_company") or PENDING


def view(conn, row, user):
    events = all_(conn, """SELECT id,version,company,source,recorded_at,operator_id,evidence FROM log_unit_history
                   WHERE project_id=? AND log_id=? ORDER BY id""", (row["project_id"],row["id"]))
    can_check = user["role"] == "eng_sup" and row["author_id"] != user["id"]
    return dict(company=label(row), source=row["unit_source"] or "旧版缺证", version=row["unit_version"],
                seq=events[-1]["id"] if events else 0, history=events if can_check else [],
                can_correct=can_check and row["status"] == "approved")


def correct(conn, row, user, company, evidence, version, seq):
    """主管凭原件勘误。保留提交快照，只更新统计投影，不改原文、分量、权限或已发稿。"""
    from .logs import Conflict, LogError
    company, evidence = company.strip(), evidence.strip()
    if not company or len(evidence) < 4 or company == PENDING:
        raise LogError("请填写项目施工单位和可核对的原始凭据")
    with tx(conn):
        current = one(conn, "SELECT * FROM logs WHERE id=? AND project_id=?", (row["id"], user["project_id"]))
        meta = view(conn, current, user)
        if not meta["can_correct"] or current["version"] != version or meta["seq"] != seq:
            raise Conflict("仅可核正已批原件，请刷新核对")
        if not one(conn, """SELECT 1 FROM users WHERE project_id=? AND role IN ('tech','sub_safety') AND company=?
                           UNION ALL SELECT 1 FROM logs WHERE project_id=? AND unit_owner=?""",
                   (user["project_id"],company,user["project_id"],company)):
            raise LogError("请输入本项目有据可查的施工单位")
        if meta["company"] == company:
            raise LogError("施工单位没有变化")
        # 周单与随周提交的日报为同一核算范围。不得把独立提交的日报一并改属。
        root = current
        if current["period"] == "day" and current["mode"] == "ai":
            linked = one(conn, """SELECT id FROM logs WHERE project_id=? AND author_id=? AND period='week'
                    AND mode='ai' AND status='approved' AND ? BETWEEN log_date AND period_end
                    AND unit_owner IS ? AND unit_role IS ? AND submitted_at IS ?""",
                    (current["project_id"], current["author_id"], current["log_date"], *original(current),current["submitted_at"]))
            if linked:
                raise LogError("请从对应的周确认核正施工单位")
        changed = [root]
        if root["period"] == "week":
            changed += all_(conn, """SELECT * FROM logs WHERE project_id=? AND author_id=? AND period='day'
                AND mode='ai' AND status='approved' AND log_date BETWEEN ? AND ? AND unit_owner IS ? AND unit_role IS ?
                AND submitted_at IS ?""", (root["project_id"],root["author_id"],root["log_date"],root["period_end"],
                                            *original(root),root["submitted_at"]))
        for r in changed:
            ref = _record(conn,r,user,company,"主管核正",r["version"],evidence)
            conn.execute("UPDATE logs SET unit_company=?,unit_source='主管核正' WHERE id=?", (company,r["id"]))
            audit(conn, user["id"], "log.unit", f"log:{r['id']}", f"{label(r)} → {company}，凭据 #{ref}")

