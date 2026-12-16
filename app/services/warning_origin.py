"""预警取证原件的来源。事件与原件同事务，旧记录不按当前账号或项目配置追认。"""
from __future__ import annotations

from collections import defaultdict
from hashlib import sha256
import json

from .. import trial_source
from ..db import all_, event, one

# 只绑定冻结字段。重导后现行标志变化、已读、后续反馈均不覆盖原始凭据。
TABLES = {
    "import": ("p6_imports", "imported_by", "file_name sha256 proj_name data_date imported_by imported_at"),
    "target": ("warning_targets", "reviewer", "import_id approval_ref thresholds_json reviewer created_at"),
    "check": ("warning_checks", None, "import_id judge_date created_at signature"),
    "review": ("warning_reviews", "reviewer", "check_id code kind outcome_import reason reference reviewer created_at"),
    "alert": ("alerts", None, "import_id activity_code rule first_detected"),
    "notification": ("notifications", None, "alert_id user_id created_at channels_json"),
    "receipt": ("notifications", "user_id", "alert_id user_id read_at"),
    "decision": ("alert_decisions", "decided_by", "alert_id decision decided_by decided_at feedback_at note"),
    "feedback": ("audit", "user_id", "target user_id action detail created_at"),
}
ALIASES = {t: k for k, (t, _, _) in TABLES.items() if k != "receipt"}
ALIASES.update(p6="import", p6_import="import", warning_target="target", warning_check="check",
               warning_review="review", alert_decision="decision", notice="notification")


def _fingerprint(pid, kind, row, actor, metadata):
    fields = [row[k] for k in TABLES[kind][2].split()]
    stamp = [pid, kind, row["id"], actor, metadata, fields]
    return sha256(json.dumps(stamp, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def seal(conn, pid, kind, rid, actor=None, *, followup=False, **extra):
    table, owner, _ = TABLES[kind]
    row = one(conn, f"SELECT * FROM {table} WHERE id=?", (rid,))
    if not row or row.get("project_id", pid) != pid:
        raise ValueError("预警取证原件不存在或已换项目")
    if owner:
        actor = row[owner]
    source = trial_source.origin(conn, pid)
    if actor is None and kind not in ("check", "notification", "alert"):
        source = "unknown"
    data = dict(**extra, kind=kind, source=source, simulation=trial_source.sim_project(conn, pid))
    data["digest"] = _fingerprint(pid, kind, row, actor, data)
    event(conn, "warning.followup" if followup else "warning.source",
          project_id=pid, user_id=actor, ref_id=rid, data=data)


def _obj(raw):
    try:
        obj = json.loads(raw)
        return obj if isinstance(obj, dict) else {}
    except (ValueError, TypeError):
        return {}


class Evidence:
    """每次读取按项目构建一次。追补的历史证据优先于登记时的业务来源。"""
    def __init__(self, conn, pid):
        self.conn = conn
        self.qualified = {}
        self.pid = pid
        self.sim = trial_source.sim_project(conn, pid)
        self.seals = {}
        self.updates = defaultdict(list)
        self.blocked = set()
        for e in all_(conn, """SELECT user_id,kind,ref_id,data_json FROM events WHERE project_id=?
                AND kind IN ('warning.source','warning.followup','trial.source','metrics.source','historical.source') ORDER BY id""", (pid,)):
            data = _obj(e["data_json"])
            name = data.get("kind")
            if not isinstance(name, str):
                continue
            key = ALIASES.get(name, name), e["ref_id"]
            if e["kind"] == "warning.followup":
                self.updates[key].append((e["user_id"], data))
            elif e["kind"] == "warning.source":
                if key in self.seals:
                    self.blocked.add(key)
                self.seals[key] = (e["user_id"], data)
            elif self.sim and e["kind"] == "trial.source":
                continue
            elif e["kind"] != "metrics.source" or data.get("source") in ("historical", "trial", "simulation", "mock"):
                self.blocked.add(key)
        for entry in all_(conn, "SELECT target FROM audit WHERE action='historical.backfill'"):
            kind, _, rid = entry["target"].partition(":")
            if rid.isdecimal():
                self.blocked.add((ALIASES.get(kind, kind), int(rid)))
        self.feedback = defaultdict(list)
        for a in all_(conn, """SELECT au.* FROM audit au JOIN alerts a ON au.target='alert:'||a.id
                WHERE a.project_id=? AND au.action='alert.feedback' ORDER BY au.id""", (pid,)):
            self.feedback[int(a["target"].split(":")[1])].append(a)

    def valid(self, kind, row):
        if not row or row.get("project_id", self.pid) != self.pid:
            return False
        key = kind, row["id"]
        if key not in self.seals or key in self.blocked:
            return False
        return self._valid_stamp(kind, row, *self.seals[key])

    def _valid_stamp(self, kind, row, actor, data):
        owner = TABLES[kind][1]
        source = data.get("source")
        if kind == "import" and data.get("synthetic") and not self.sim:
            return False
        if owner and (not actor or actor != row[owner]):
            return False
        if data.get("simulation") != self.sim or (not self.sim and source != "business"):
            return False
        metadata = {k: v for k, v in data.items() if k != "digest"}
        return (source in ("business", "trial", "simulation")
                and data.get("digest") == _fingerprint(self.pid, kind, row, actor, metadata))

    def trusted(self, kind, row):
        """登记目标、判定、首报各自绑定当时的阈值，回测失证后不能继续计入。"""
        if not self.valid(kind, row):
            return False
        return self._qualified(self.seals[(kind, row["id"])][1])

    def _qualified(self, data):
        if self.sim:
            return True
        threshold = data.get("threshold")
        if not isinstance(threshold, dict) or threshold.get("source") not in ("default", "business"):
            return False
        bid = threshold.get("backtest_id")
        if bid is None:
            return True
        if type(bid) is not int:
            return False
        if bid not in self.qualified:
            from .backtest import qualified
            self.qualified[bid] = qualified(self.conn, self.pid, bid)
        return self.qualified[bid]

    def receipt(self, notice):
        """业务列表可收起已结事项，但原单只展示有本人凭据的签收。"""
        if not notice["read_at"]:
            return
        if not self.valid("receipt", notice):
            notice["receipt_pending"], notice["read_at"] = True, None
        elif self.seals[("receipt", notice["id"])][1].get("automatic"):
            notice["settled_at"], notice["read_at"] = notice["read_at"], None

    def alert_ok(self, row):
        if not self.trusted("alert", row):
            return False
        for actor, data in self.updates["alert", row["id"]]:
            if not self._valid_stamp("alert", row, actor, data) or not self._qualified(data):
                return False
        records = self.feedback[row["id"]]
        if row.get("feedback_by") and (not records or records[-1]["user_id"] != row["feedback_by"]):
            return False
        return all(self.valid("feedback", a) for a in records)
