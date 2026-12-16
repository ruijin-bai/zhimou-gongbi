"""成效取证。仅管理员可核对来源，补充事件不改原单。缺失、冲突或已变更的证据不进入实测。"""
from __future__ import annotations

import hashlib
import json
import os
import re
from collections import Counter, defaultdict

from ..db import all_, audit, event, one, tx
from . import ai_trace, demo
from .reports import has_snapshot

# 所有动态 SQL 标识符来自此表，与用户输入无关。
TABLES = {
    "note": ("随手记", "notes", "author_id", "note_date", "created_at"),
    "media": ("照片", "media", "uploader_id", "taken_at", "uploaded_at"),
    "log": ("日志及周确认", "logs", "author_id", "log_date", "started_at"),
    "report": ("周月报", "reports", "created_by", "period_start", "created_at"),
    "run": ("模型调用", "ai_runs", "created_by", None, "created_at"),
    "classify": ("归类处置", "note_classify", "user_id", None, "decided_at"),
    "alert": ("预警", "alerts", "feedback_by", "as_of", "first_detected"),
    "finding": ("事项", "findings", "feedback_by", None, "created_at"),
    "ticket": ("票据", "tickets", "uploaded_by", "ticket_date", "created_at"),
    "mapping": ("清单映射", "boq_map", "confirmed_by", None, "updated_at"),
    "event": ("问答及人工基线", "events", "user_id", None, "created_at"),
}
CATEGORIES = ("field", "manual", "historical", "trial", "mock", "simulation", "rule", "unknown")
HARD = {"historical", "trial", "mock", "simulation"}
CODE = re.compile(r"[\w./\-]+")
SIZE = 12


def obj(raw):
    try:
        data = json.loads(raw or "{}")
        return data if isinstance(data, dict) else {}
    except (ValueError, TypeError):
        return {}


def ids(raw):
    try:
        data = json.loads(raw or "[]")
        return data if isinstance(data, list) and all(type(i) is int for i in data) else [None]
    except (ValueError, TypeError):
        return [None]


def digest(row):
    return hashlib.sha256(json.dumps(row, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


class Ledger:
    """项目内取证快照。负面依据优先，现场核验绑定对象内容与批次，衍生对象还要逐级验证。"""

    def __init__(self, conn, pid):
        self.pid = pid
        self.cfg = obj((one(conn, "SELECT config_json FROM projects WHERE id=?", (pid,)) or {}).get("config_json"))
        self.sim = bool(self.cfg.get("simulation") or os.environ.get("ZB_DEMO_DAY"))
        self.rows = {}
        for kind, (_, table, *_) in TABLES.items():
            cols = "*"
            where = ""
            if kind == "run":
                cols = "id,project_id,kind,provider,model,prompt_version,ok,created_by,created_at,input_meta_json,latency_ms"
            if kind == "event":
                where = " AND (kind='qa.ask' OR kind LIKE 'baseline.%')"
            if kind == "classify":
                cols = "*,note_id id"
                where = " AND decision IS NOT NULL"
            self.rows[kind] = {r["id"]: r for r in all_(conn, f"SELECT {cols} FROM {table} WHERE project_id=?{where}", (pid,))}
        self.users = {r["id"]: r for r in all_(conn, "SELECT id,username,role FROM users WHERE project_id=? OR role IN ('admin','leader')", (pid,))}
        from .warning_origin import Evidence
        self.warning_origins = Evidence(conn, pid)
        self.imports = {r["id"]: r for r in all_(conn, "SELECT * FROM p6_imports WHERE project_id=?", (pid,))}
        self.marks, self.block, self.decisions, self.history = {}, {}, {}, {}
        self.unverified_alerts = set()
        for kind, table in (("decision", "alert_decisions"), ("notification", "notifications")):
            for row in all_(conn, f"SELECT * FROM {table} WHERE project_id=? AND alert_id IS NOT NULL", (pid,)):
                if not self.warning_origins.valid(kind, row) or (
                        row.get("read_at") and not self.warning_origins.valid("receipt", row)):
                    self.unverified_alerts.add(row["alert_id"])
        for check in all_(conn, "SELECT * FROM warning_checks WHERE project_id=?", (pid,)):
            if not self.warning_origins.trusted("check", check):
                for observation in obj(check["evidence_json"]).get("rows", []):
                    self.unverified_alerts.update(observation["alerts"])
        self.parents = defaultdict(list)
        self.first = {}
        self.activity = []
        self.cache = {}
        for e in all_(conn, """SELECT * FROM events WHERE project_id=? AND kind IN
                ('metrics.source','trial.source','historical.source','classify.source','log.submit','report.generate') ORDER BY id""", (pid,)):
            data = obj(e["data_json"])
            i = e["ref_id"]
            if e["kind"] == "trial.source":
                if not (self.warning_origins.sim and data.get("kind") in ("alert", "log")):
                    self.block.setdefault((data.get("kind"), i), data["source"])
            elif e["kind"] == "metrics.source":
                key = (data.get("kind"), i)
                self.marks[key] = dict(data, seq=e["id"], reviewed_at=e["created_at"], reviewed_by=e["user_id"])
                if data.get("source") in ("historical", "trial"):
                    self.block[key] = data["source"]
            elif e["kind"] == "historical.source":
                kind = data.get("kind", "note")
                self.block[kind, i] = "historical"
                self.history[kind, i] = data.get("batch")
            elif e["kind"] == "classify.source":
                self.decisions[i] = dict(data, actor=e["user_id"])
            else:
                self.activity.append(e)
        for a in all_(conn, """SELECT target, action, detail, user_id, created_at FROM audit
                 WHERE action IN ('historical.backfill','alert.feedback','note.classify') ORDER BY id"""):
            kind, _, rid = a["target"].partition(":")
            if not rid.isdecimal() or int(rid) not in self.rows.get(kind, {}):
                continue
            i = int(rid)
            if a["action"] == "historical.backfill":
                self.block[kind, i] = "historical"
            elif a["action"] == "alert.feedback" and a["detail"] in ("confirmed", "false_alarm"):
                self.first.setdefault(i, a)
            elif a["action"] == "note.classify" and a["detail"].startswith("manual:"):
                self.block["classify", i] = "manual"
        for r in all_(conn, """SELECT alert_id FROM alert_tags t JOIN alerts a ON a.id=t.alert_id
                            WHERE tag='replay' AND a.project_id=?""", (pid,)):
            self.block["alert", r["alert_id"]] = "historical"
        self._link()

    def _link(self):
        for i, n in self.rows["note"].items():
            # 旧前缀只可作排除线索，绝不作准入凭据。
            if n["text"].lstrip().startswith("【资料代录】"):
                self.block["note", i] = "historical"
            for mid in ids(n["media_json"]):
                self.parents["note", i].append(("media", mid))
                if self.block.get(("note", i)) in HARD:
                    self.block["media", mid] = self.block["note", i]
            self.parents["classify", i].append(("note", i))
        for i, r in self.rows["report"].items():
            facts = obj(r["facts_json"])
            if facts.get("backfill_batch"):
                self.history["report", i] = facts["backfill_batch"]
                self.block["report", i] = "historical"
            elif facts.get("draft_provider") == "mock":
                self.block["report", i] = "mock"
            elif facts.get("draft_provider") == "manual":
                self.block["report", i] = "manual"
            index = facts.get("field_index")
            days = index.get("days") if isinstance(index, dict) else None
            if (not has_snapshot(facts) or not isinstance(days, list) or not days
                    or any(facts[k] != r[k] for k in ("period_start", "period_end"))):
                self.parents["report", i].append(("log", None))
            else:
                # 工程量来自周确认，不能只检查日报。旧报告绑定当时版本，新版日志重新核对也不能复活旧稿。
                refs = set()
                logs = facts.get("logs")
                frozen = logs.get("ids") if isinstance(logs, dict) else None
                if (not isinstance(frozen, list) or not all(type(lid) is int for lid in frozen)
                        or frozen != [d.get("id") if isinstance(d, dict) else None for d in days]
                        or len(set(frozen)) != len(days) or logs.get("count") != len(days)):
                    refs.add(None)
                for rows, field in ((days, "id"), (index.get("entries"), "log_id")):
                    for d in rows if isinstance(rows, list) else [None]:
                        lid = d.get(field) if isinstance(d, dict) else None
                        original = self.rows["log"].get(lid) if type(lid) is int else None
                        if (not original or original["status"] not in ("submitted", "approved")
                                or type(d.get("version")) is not int or original["version"] != d["version"]
                                or (field == "id" and (original["period"] != "day" or
                                    not r["period_start"] <= original["log_date"] <= r["period_end"]))):
                            refs.add(None)
                        else:
                            refs.add(lid)
                self.parents["report", i].extend(("log", lid) for lid in refs)
        for i, r in self.rows["ticket"].items():
            self.parents["ticket", i].extend(("media", m) for m in ids(r["media_ids_json"]))
        for i, r in self.rows["finding"].items():
            if r["ref_type"] in ("log", "media", "note"):
                self.parents["finding", i].append((r["ref_type"], r["ref_id"]))
        for i, r in self.rows["media"].items():
            if r["log_id"]:
                self.parents["log", r["log_id"]].append(("media", i))
                if self.block.get(("log", r["log_id"])) in HARD:
                    self.block["media", i] = self.block["log", r["log_id"]]
        for i, r in self.rows["run"].items():
            meta = obj(r["input_meta_json"])
            if r["provider"] == "mock":
                self.block["run", i] = "mock"
            elif r["kind"].startswith("ai."):
                self.block["run", i] = "trial"
            elif r["provider"] in ("rule", "disabled"):
                self.block["run", i] = "rule"
            for k, name in (("log", "log_id"), ("note", "note"), ("alert", "alert_id"), ("finding", "finding")):
                ref = meta.get(name)
                if name not in meta:
                    continue
                if type(ref) is not int or ref not in self.rows[k]:
                    self.block.setdefault(("run", i), "unknown")
                elif self.block.get((k, ref)) in HARD:
                    self.block["run", i] = self.block[k, ref]
                elif k in ("note", "finding"):
                    self.parents["run", i].append((k, ref))
                elif k == "log" and r["kind"] in ("log.week", "log.draft"):
                    if self.rows[k][ref]["author_id"] != r["created_by"]:
                        self.block.setdefault(("run", i), "unknown")
            if r["kind"] in ("note.classify", "note.followup") and "note" not in meta:
                self.block.setdefault(("run", i), "unknown")
            if r["kind"] in ("log.week", "log.draft") and not meta.get("log_id"):
                self.block.setdefault(("run", i), "unknown")
            if r["kind"] == "safety.scan" and not meta.get("media"):
                self.block.setdefault(("run", i), "unknown")
            if "import_id" in meta and (type(meta["import_id"]) is not int or meta["import_id"] not in self.imports):
                self.block.setdefault(("run", i), "unknown")
            for key, typ in (("note_ids", "note"), ("day_ids", "log"), ("media_ids", "media"), ("media", "media")):
                if key in meta:
                    self.parents["run", i].extend((typ, j) for j in ids(json.dumps(meta[key])))
        for kind in ("log", "report", "classify", "ticket", "finding", "mapping"):
            for i, row in self.rows[kind].items():
                run = row.get("ai_run_id") or row.get("vision_run_id")
                if run:
                    # 运行不能反向依赖自己产生的原单，只检查它真正使用的上游资料。
                    if kind in ("report", "ticket", "finding", "log"):
                        self.parents["run", run].extend(self.parents[kind, i])
                    self.parents[kind, i].append(("run", run))
                    if self.block.get((kind, i)) in HARD:
                        self.block["run", run] = self.block[kind, i]
        self.fallbacks = ai_trace.answer_fallbacks(e for e in self.rows["event"].values() if e["kind"] == "qa.ask")
        for i, e in self.rows["event"].items():
            if e["kind"] == "qa.ask":
                data = obj(e["data_json"])
                plan_id = data.get("plan_run_id")
                plan = self.rows["run"].get(plan_id) if type(plan_id) is int else None
                rid = data.get("run_id")
                run = self.rows["run"].get(rid) if type(rid) is int else None
                # 同项目、同人、同一问答的任一环节标记为试填/历史时，规划和回答一起排除。
                linked = [("event", i)]
                if plan and plan["kind"] == "qa.plan" and plan["created_by"] == e["user_id"]:
                    linked.append(("run", plan_id))
                if run and run["kind"] == "qa.answer" and run["created_by"] == e["user_id"]:
                    linked.append(("run", rid))
                excluded = next((self.block[k] for k in linked if self.block.get(k) in HARD), None)
                if excluded:
                    for k in linked:
                        if self.block.get(k) not in HARD:
                            self.block[k] = excluded
                if not run or run["kind"] != "qa.answer" or run["created_by"] != e["user_id"]:
                    self.block.setdefault(("event", i), "unknown")
                    continue
                self.parents["event", i].append(("run", rid))

    def fingerprint(self, kind, i):
        row = self.rows[kind][i]
        return digest([row, self.decisions.get(i) if kind == "classify" else None,
                       self.first.get(i) if kind == "alert" else None])

    def batch(self, kind, i):
        return self.marks.get((kind, i), {}).get("batch")

    def check(self, kind, i):
        key = kind, i
        if key not in self.cache:
            self.cache[key] = ("unknown", "关联循环或原单缺失")
            self.cache[key] = self._check(kind, i)
        return self.cache[key]

    def _check(self, kind, i):
        key = kind, i
        if self.sim:
            return "simulation", "仿真或演示环境"
        r = self.rows[kind].get(i)
        if not r:
            return "unknown", "找不到本项目原单"
        mark = self.marks.get(key, {})
        block = self.block.get(key)
        if block in HARD:
            return block, "已识别补录、试填、回放或模拟来源"
        actor = self.users.get(r.get(TABLES[kind][2]))
        if actor and demo.is_demo(actor):
            return "simulation", "演示身份"
        missing = None
        for parent in self.parents[key]:
            status, _ = self.check(*parent)
            if status in HARD:
                return status, f"关联来源 {parent[0]} #{parent[1]} 已排除"
            if status != "field" or self.batch(*parent) != mark.get("batch"):
                missing = f"请先核对同批次 {parent[0]} #{parent[1]}"
        if block:
            return block, "来源缺失或不属于当前项目" if block == "unknown" else "人工操作或规则处理"
        if kind == "classify":
            dec = self.decisions.get(i, {})
            if dec.get("source") in ("manual", "rule"):
                return dec["source"], "人工归类或规则建议"
            if (dec.get("source") != "vision" or dec.get("actor") != r["user_id"] or
                    dec.get("decision") != r["decision"] or dec.get("run_id") != r["vision_run_id"] or
                    r["vision_status"] != "done" or not r["decided_at"]):
                return "unknown", "缺少与处置匹配的视觉建议记录"
        if kind == "run":
            meta = obj(r["input_meta_json"])
            http = meta.get("http_calls")
            if (r["provider"] not in ("jiaorong", "deepseek") or not r["model"] or not r["prompt_version"]
                    or type(http) is not int or http < 1):
                return "unknown", "没有可核对的模型请求记录"
        if kind == "alert":
            if r["rule"] == "stale" or r["import_id"] not in self.imports:
                return "unknown", "数据缺口或计划批次不明"
            from .warning_evidence import synthetic
            plan = self.imports[r["import_id"]]
            if (i in self.unverified_alerts or synthetic(plan) or not self.warning_origins.valid("import", plan)
                    or not self.warning_origins.alert_ok(r)):
                return "unknown", "首报、计划、检测、通知、判断或反馈来源待核"
            issue = self.alert_basis(r)
            if issue:
                return issue
            first = self.first.get(i)
            if not first or first["user_id"] not in self.users:
                return "unknown", "缺少本项目首次有效反馈审计"
            if demo.is_demo(self.users[first["user_id"]]):
                return "simulation", "首次反馈来自演示身份"
        if kind == "log" and r["mode"] == "manual":
            if r["ai_run_id"] or r["ai_draft_json"]:
                return "unknown", "人工对照包含模型草稿"
        elif kind in ("classify", "report", "log", "ticket", "mapping", "finding", "event"):
            if kind != "event" or r["kind"] == "qa.ask":
                reason = self._model_check(kind, i, r)
                if reason:
                    return reason
        if missing:
            return "unknown", missing
        if not actor or not r.get(TABLES[kind][4]):
            return "unknown", "原单缺少本项目人员或记录时间"
        if mark.get("source") != "field":
            return "unknown", "缺少本次现场使用凭证"
        if mark.get("hash") != self.fingerprint(kind, i):
            return "unknown", "原单或处置已变更，请重新核对"
        if kind == "log" and r["mode"] == "manual" or kind == "event" and r["kind"].startswith("baseline."):
            return "manual", "已核验人工对照"
        return "field", "现场来源及批次已核对"

    def alert_basis(self, row):
        """反馈与前瞻复核共用。逐次查验首报和同号更新实际使用的进度与风险来源。"""
        if self.warning_origins.sim:
            return None
        key = "alert", row["id"]
        if key not in self.warning_origins.seals:
            return "unknown", "首报依据缺失"
        seen = set()
        for _, proof in [self.warning_origins.seals[key], *self.warning_origins.updates[key]]:
            basis = proof.get("logs")
            if not isinstance(basis, list) or (not basis and row["rule"] != "late_start"):
                return "unknown", "缺少预警日志依据"
            for lid, version in basis:
                original = self.rows["log"].get(lid)
                status, _ = self.check("log", lid)
                if status in HARD:
                    return status, f"预警依据日志 #{lid} 已排除"
                if (not original or original["version"] != version or original["status"] != "approved"
                        or status != "field"):
                    return "unknown", f"预警依据日志 #{lid} 未核或已更正"
                seen.add(lid)
        if any(signal.get("log_id") not in seen for signal in obj(row["detail_json"]).get("risk_signals", [])):
            return "unknown", "当前风险信号的日志依据缺失"
        return None

    def _model_check(self, kind, i, r):
        run_id = r.get("ai_run_id") or r.get("vision_run_id")
        if kind == "event":
            run_id = obj(r["data_json"]).get("run_id")
        run = self.rows["run"].get(run_id)
        if not run:
            if not run_id and kind == "log" and r["period"] == "week" and r["ai_draft_json"]:
                return "rule", "周确认没有模型运行记录"
            return "unknown", "缺少本项目模型记录"
        meta = obj(run["input_meta_json"])
        if meta.get("degraded"):
            return "rule", "规则降级产出"
        if not run["ok"]:
            return "unknown", "调用失败不能证明产出"
        if kind in ("log", "report", "classify", "event") and run["created_by"] != r[TABLES[kind][2]]:
            return "unknown", "模型操作人不匹配"
        match = {
            "log": lambda: run["kind"] == ("log.week" if r["period"] == "week" else "log.draft")
                  and meta.get("log_id") == i and r["ai_draft_json"],
            "classify": lambda: run["kind"] == "note.classify" and meta.get("note") == i
                  and self.rows["note"].get(i, {}).get("author_id") == r["user_id"],
            "report": lambda: run["kind"] == "report." + r["kind"] and meta.get("period") == [r["period_start"], r["period_end"]]
                  and obj(r["facts_json"]).get("draft_provider") == run["provider"],
            "ticket": lambda: run["kind"] == "ticket.ocr" and r["ai_status"] == "done",
            "mapping": lambda: ai_trace.agent_of_kind(run["kind"]) == "output",
            "finding": lambda: ai_trace.agent_of_kind(run["kind"]) == r["agent"],
            "event": lambda: run["kind"] == "qa.answer" and not obj(r["data_json"]).get("degraded"),
        }
        if not match[kind]():
            return "unknown", "产出与模型任务不匹配"
        return None

    def eligible(self, kind):
        return [r for i, r in self.rows[kind].items() if self.check(kind, i)[0] == "field" or
                (kind in ("log", "event") and self.check(kind, i)[0] == "manual")]

    def distribution(self):
        items = []
        for kind, rows in self.rows.items():
            counts = Counter(self.check(kind, i)[0] for i in rows)
            items.append(dict(label=TABLES[kind][0], total=len(rows), **{k: counts[k] for k in CATEGORIES}))
        return items

    def item(self, kind, i):
        r = self.rows[kind][i]
        mark = self.marks.get((kind, i), {})
        _, _, actor, date, at = TABLES[kind]
        status, reason = self.check(kind, i)
        day = r.get(date)
        if kind == "classify":
            day = self.rows["note"].get(i, {}).get("note_date")
        trace = {}
        if kind == "event":
            day = obj(r["data_json"]).get("sample_date")
        elif kind == "log":
            trace = dict(version=r["version"], edit_ratio=r["edit_ratio"], approved_by=r["reviewed_by"],
                         approved_at=r["reviewed_at"], submitted_at=r["submitted_at"])
        elif kind == "run":
            meta = obj(r["input_meta_json"])
            trace = dict(task=r["kind"], provider=r["provider"], request_count=meta.get("http_calls"),
                         ok=bool(r["ok"]), degraded=bool(meta.get("degraded") or
                                                       (r["kind"] == "qa.answer" and (i, r["created_by"]) in self.fallbacks)))
        elif kind == "alert" and i in self.first:
            first = self.first[i]
            trace = dict(first_feedback=first["detail"], first_actor=first["user_id"], first_time=first["created_at"])
        return dict(id=i, **trace, source=status, reason=reason, business_date=str(day)[:10] if day else None,
                    recorded_at=r.get(at), actor_id=r.get(actor), run_id=r.get("ai_run_id") or r.get("vision_run_id") or (obj(r["data_json"]).get("run_id") if kind == "event" else None),
                    batch=self.history.get((kind, i)) or mark.get("batch"), evidence=mark.get("evidence"),
                    reviewed_at=mark.get("reviewed_at"), reviewed_by=mark.get("reviewed_by"),
                    revision=digest([self.pid, kind, self.fingerprint(kind, i), mark.get("seq"), status]))

    def page(self, kind, page, i=None):
        keys = sorted(self.rows[kind], reverse=True) if i is None else ([i] if i in self.rows[kind] else [])
        return dict(items=[self.item(kind, k) for k in keys[(page-1)*SIZE:page*SIZE]], total=len(keys), page=page, size=SIZE)


def review(conn, user, body):
    """追加凭证，与原单版本检查在同一事务内，避免并发覆盖和重复写入。"""
    kind, i = body.kind, body.id
    with tx(conn):
        book = Ledger(conn, user["project_id"])
        if i not in book.rows[kind]:
            raise LookupError("找不到本项目原单")
        old = book.item(kind, i)
        if body.revision != old["revision"]:
            raise ValueError("记录或核验状态已变更，请刷新")
        if old["source"] in HARD and body.source in ("field", "unknown"):
            raise ValueError("补录、试填、模拟或回放记录不能转为实测")
        data = dict(kind=kind, source=body.source, batch=body.batch, evidence=body.evidence,
                    hash=book.fingerprint(kind, i), business_date=old["business_date"],
                    recorded_at=old["recorded_at"], actor_id=old["actor_id"], run_id=old["run_id"])
        if body.source == "field":
            book.marks[kind, i] = data
            book.cache.clear()
            status, reason = book.check(kind, i)
            if status != "field" and not (status == "manual" and kind in ("log", "event")):
                raise ValueError(reason)
        event(conn, "metrics.source", user_id=user["id"], project_id=book.pid, ref_id=i, data=data)
        audit(conn, user["id"], "metrics.source", f"{kind}:{i}", body.source)
    return {"ok": True}
