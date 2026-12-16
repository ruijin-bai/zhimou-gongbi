"""在线判定的干预证据。只读原单，执行、反馈、签收和采纳分别核对。"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime

from ..db import all_, loads, now_iso


def _time(value):
    """仅完整、带时区的登记时间可以比较先后。"""
    try:
        t = datetime.fromisoformat(value)
        return t if t.tzinfo else None
    except (TypeError, ValueError):
        return None


def valid_check(check, data, imp, next_import):
    at = _time(check["created_at"])
    start = _time(imp.get("imported_at"))
    end = _time(next_import.get("imported_at"))
    return bool(at and start and start <= at <= _time(now_iso())
                and (not next_import or (end and at <= end))
                and at.date().isoformat() == check["judge_date"]
                and data.get("version") == imp.get("sha256")
                and data.get("data_date") == imp.get("data_date")
                and all(r.get("judge") == check["judge_date"] for r in data["rows"]))


def _sides(raw):
    try:
        p = loads(raw)["transfer"]["proposal"]
        codes = (p["focus_code"], p["option"]["source_code"])
        if all(isinstance(k, str) and k for k in codes):
            return set(codes)
    except (KeyError, TypeError, ValueError):
        pass
    return set()


def _transfer(row, records):
    """借调的实到日来自执行原件。补录时间只能证明登记，不能替代实到日。"""
    try:
        execution, = [r for r in records if r["action"] == "execute"]
        doc = loads(execution["data_json"])
        day = date.fromisoformat(doc["actual_day"]).isoformat()
        proposed = loads(row["summary_json"])["transfer"]["proposal"]
        option = proposed["option"]
        registered = _time(row["executed_at"])
        recorded = _time(execution["created_at"])
        ack = _time(row["ack_at"])
        valid = (registered and recorded and ack and day == doc["actual_day"]
                 and registered <= recorded and ack.date().isoformat() <= day <= registered.date().isoformat()
                 and option["start"] <= day <= option["end"]
                 and proposed["import_id"] == row["batch"]
                 and execution["actor"] == row["owner_id"] and doc["role"] == "eng_sup"
                 and doc["evidence"] == row["execution"]
                 and not any(e["action"] in ("absent", "cancel") for e in records))
        return day, bool(valid)
    except (KeyError, TypeError, ValueError):
        return None, False


def _events(conn, pid):
    """先按项目收窄，再按服务端留存的措施编码关联，不用标题或问答文字猜测。"""
    events = defaultdict(list)
    for d in all_(conn, """SELECT d.id,d.alert_id,a.activity_code,a.import_id,d.decided_at,a.first_detected
            FROM alert_decisions d JOIN alerts a ON a.id=d.alert_id AND a.project_id=d.project_id
            WHERE d.project_id=? AND d.decision='adopt' ORDER BY d.id""", (pid,)):
        events[d["activity_code"]].append(dict(source="adopt", batch=d["import_id"], at=d["decided_at"],
                    decision=d["id"], alert=d["alert_id"], first=d["first_detected"]))
    feedback = defaultdict(list)
    for e in all_(conn, """SELECT e.id,e.case_id,e.code,e.kind,e.day,e.revoked_at
            FROM recovery_experience e JOIN recovery_cases c ON c.id=e.case_id
            WHERE c.project_id=? AND e.kind IN ('effective','ineffective') ORDER BY e.id""", (pid,)):
        feedback[e["case_id"], e["code"]].append(dict(id=e["id"], day=e["day"], kind=e["kind"],
                                                       revoked=bool(e["revoked_at"])))
    transfers = defaultdict(list)
    for e in all_(conn, """SELECT e.* FROM recovery_events e JOIN recovery_cases c ON c.id=e.case_id
            WHERE c.project_id=? AND c.plan='transfer' AND e.action IN ('execute','absent','cancel')""", (pid,)):
        transfers[e["case_id"]].append(e)
    for row in all_(conn, """SELECT c.id,c.batch,c.plan,c.created_at,c.archived_at,c.measures_json,l.item_id,l.owner_id,
            t.summary_json, (SELECT v.summary_json FROM recovery_offer_versions v WHERE v.case_id=c.id
                ORDER BY v.version DESC LIMIT 1) AS offer,
            l.linked_at,l.ack_at,l.executed_at,l.execution,l.due,i.meeting_id,m.confirmed_at
            FROM recovery_cases c LEFT JOIN recovery_links l ON l.case_id=c.id
            LEFT JOIN recovery_trials t ON t.case_id=c.id AND c.plan='transfer'
            LEFT JOIN meeting_items i ON i.id=l.item_id AND i.project_id=c.project_id
            LEFT JOIN meetings m ON m.id=i.meeting_id AND m.project_id=c.project_id
            WHERE c.project_id=? AND (l.executed_at IS NOT NULL OR l.execution IS NOT NULL
                OR EXISTS (SELECT 1 FROM recovery_events e WHERE e.case_id=c.id AND e.action='execute'))
            ORDER BY c.id""", (pid,)):
        extra = {}
        try:
            measures = loads(row["measures_json"], [])
            names = {m["activity_code"]: m.get("name") for m in measures}
        except (KeyError, TypeError, ValueError):
            measures, names = [], {}
        if row["plan"] == "transfer":
            day, complete = _transfer(row, transfers[row["id"]])
            # 单边措施遗失时，仍从末版报价及原试算找到可能受影响的两端。
            sides = _sides(row["summary_json"]) | _sides(row["offer"])
            complete = (complete and len(measures) == len(sides) == 2 and names.keys() == sides
                        and row["summary_json"] == row["offer"])
            for code in sorted(sides):
                names.setdefault(code, None)
            extra = dict(actual_day=day, complete=complete)
        for code, name in names.items():
            events[code].append(dict(source="execute", batch=row["batch"], at=row["executed_at"],
                    **extra,
                    case=row["id"], meeting=row["meeting_id"], item=row["item_id"], due=row["due"],
                    feedback=feedback[row["id"], code], name=name, created=row["created_at"],
                    linked=row["linked_at"], ack=row["ack_at"], confirmed=row["confirmed_at"],
                    trace=bool((row["execution"] or "").strip()) and not row["archived_at"]))
    return events


def _basis(row):
    """作业仅核自身。报出的节点按当时净传递来源及控制链，未报节点按当时有效上游观察。"""
    if row["kind"] == "activity":
        return {row["code"]}
    if row["predicted"]:
        return set(row.get("sources", ())) | set(row.get("path", ())[:-1])
    return set(row.get("witnesses", ()))


class InterventionIndex:
    def __init__(self, conn, pid, imports, network):
        self.events = _events(conn, pid)
        self.imports = imports
        self.network = network
        self.now = _time(now_iso())
        self.successor = dict(zip(list(imports), list(imports)[1:]))

    def find(self, r, signature, actual, finishes, alerts):
        result = []
        first = _time(r["at"])
        for code in sorted(_basis(r)):
            for ev in self.events.get(code, []):
                batch, at = ev["batch"], _time(ev["at"])
                if batch not in self.imports or batch < r["import_id"]:
                    continue
                acts, bad, key = self.network(batch)
                if key != signature or code not in acts:
                    continue
                if ev["source"] == "adopt" and ev["alert"] not in alerts:
                    continue
                # 现场只有完成日。同日无法证明先后，次日及以后不倒推为事前干预。
                end = min(filter(None, (actual, finishes.get(code))), default=None)
                transfer = "actual_day" in ev
                day = ev["actual_day"] if transfer else (at.astimezone().date().isoformat() if at else None)
                old = self.successor.get(batch)
                start = _time(self.imports[batch]["imported_at"])
                limit = _time(self.imports[old]["imported_at"]) if old else None
                issue = ""
                if not at or not first or not start or at < start or at > self.now or (old and (not limit or at > limit)):
                    issue = "登记时间或计划版本待核"
                elif code in bad:
                    issue = "原计划依据待核"
                elif ev["source"] == "execute":
                    chain = [_time(ev[k]) for k in ("created", "linked", "ack", "at")]
                    confirmed = _time(ev["confirmed"])
                    if transfer and not ev["complete"]:
                        issue = "借调实到日或执行原件待核"
                    elif (not ev["trace"] or ev["name"] != acts[code]["name"] or not all(chain)
                            or not confirmed or confirmed > chain[1] or chain != sorted(chain) or chain[0] < start):
                        issue = "执行凭证或原单时序待核"
                elif not _time(ev["first"]) or _time(ev["first"]) > at:
                    issue = "采纳对应的首报时间待核"
                if not transfer or not issue:
                    if first and at and (day < first.date().isoformat() if transfer else at < first):
                        continue
                    if day and end and day > end:
                        continue
                if not issue and end and day == end:
                    issue = "同日完工，干预先后待核"
                if not issue and transfer and day == first.date().isoformat():
                    issue = "首判与实到同日，干预先后待核"
                fields = ("source", "batch", "at", "actual_day", "case", "item", "meeting", "feedback", "decision", "alert", "due")
                result.append(dict({k: ev[k] for k in fields if k in ev}, code=code, issue=issue))
        return result


def state(events, review):
    if any(e["source"] == "execute" and not e["issue"] for e in events):
        return "executed", "已登记执行，干预效果单列"
    if any(e["source"] == "adopt" and not e["issue"] for e in events):
        return "adopted", "已采纳赶工方案，干预效果待核"
    if review and review["reason"] == "intervention":
        return "manual", "措施干预"
    if events:
        return "uncertain", events[0]["issue"]
    return "none", ""

