"""清单的人工结论绑定核实时可用的原单，不从备注或账号现状推定来源。"""
from __future__ import annotations

from collections import defaultdict
from hashlib import sha256
import re

from ..db import all_, dumps, loads, now_iso, insert

SCHEMA = """
CREATE TABLE IF NOT EXISTS gate_batch_assignment (
    batch_id INTEGER PRIMARY KEY REFERENCES material_batches(id) ON DELETE CASCADE,
    project_id INTEGER NOT NULL, scopes_json TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_gate_batch_assign ON gate_batch_assignment(project_id);
CREATE TABLE IF NOT EXISTS gate_reviews (
    id INTEGER PRIMARY KEY, project_id INTEGER NOT NULL, import_id INTEGER NOT NULL,
    activity_code TEXT NOT NULL, cond_key TEXT NOT NULL, actor INTEGER,
    at TEXT, state TEXT NOT NULL, note TEXT NOT NULL, origin TEXT NOT NULL, proof_json TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_gate_reviews ON gate_reviews(project_id,import_id,activity_code,cond_key,id);
"""


def stamp_assignment(conn, bid, pid):
    """冻结首张进场单当时的技术员责任面，不保存人员身份。"""
    scopes = all_(conn, """SELECT DISTINCT company, wbs_scope FROM users
                     WHERE project_id=? AND active=1 AND role='tech' AND trim(wbs_scope)!=''
                     ORDER BY company,wbs_scope""", (pid,))
    conn.execute("INSERT OR IGNORE INTO gate_batch_assignment VALUES(?,?,?)", (bid, pid, dumps(scopes)))


def applies(ctx, act, batch, units):
    from .p6 import in_scope
    companies = ctx.batch_units.get(batch["id"])
    if not companies or batch.get("uncertain"):
        return True
    frozen = batch.get("assignment")
    if frozen is not None:
        owners = {r["company"] for r in frozen if r["company"] and in_scope(act, r["wbs_scope"])}
        return not owners or bool(owners & companies)
    # 旧库没有当时责任面。一致时仍按已知原单位核对，本部位未完复试和不合格不能随人消失。
    if batch["retest_status"] in ("fail", "pending", "sampled") and batch.get("receipts"):
        return True
    return not units or bool(companies & units)


def protected(d):
    kind = d.get("auto") or ""
    return kind == "material" or kind.startswith("conceal:")


def components(part):
    return set(re.findall("墩身|承台|墩柱|盖梁|桩基|系梁|桥台|梁板|桥面", part or ""))


def multiple(part):
    from .parts import _PART_RE, _STA, _PIER_RE
    return (len(components(part)) > 1 or len(set(_PART_RE.findall(part))) + len(set(_PIER_RE.findall(part))) > 1
            or len(set(_STA.findall(part))) > 1
            or bool(re.search(r"\d+\s*[#＃号]?\s*[-、,，/至~～]\s*\d+\s*[#＃号]", part)))


def _receipts(conn, pid):
    from .gate import _opt
    # 附属单及旧批不得借用上传人的今天身份。旧材料批次留存的入账范围也是独立依据。
    return _opt(conn, """SELECT t.id,t.batch_id,t.ticket_no,t.qty,t.batch_no,t.confirmed_at,t.updated_at,
                     t.media_ids_json,t.sha_json,t.part,t.unit_company,t.import_id,t.status,
                     s.company scoped_unit, s.import_id scoped_batch, s.part scoped_part
              FROM tickets t LEFT JOIN material_batch_scope s ON s.batch_id=t.batch_id
              WHERE t.project_id=? AND t.doc_kind='material_receipt' AND t.batch_id IS NOT NULL
              ORDER BY t.id""", (pid,)) or []


def _unit(t):
    return t["scoped_unit"] if t["scoped_unit"] is not None else t.get("unit_company")


def companies(conn, pid):
    result = {}
    for t in _receipts(conn, pid):
        company = _unit(t)
        if t["status"] == "confirmed" and company:
            result.setdefault(t["batch_id"], set()).add(company)
    return result


def load(ctx, conn, imp, basis, single):
    pid = ctx.project_id
    ctx.batch = (imp or {}).get("id")
    ctx.reviews = defaultdict(list)
    for r in all_(conn, """SELECT * FROM gate_reviews WHERE project_id=? AND import_id=? ORDER BY id""",
                  (pid, ctx.batch)):
        ctx.reviews[r["activity_code"], r["cond_key"]].append(r)
    ctx.receipts, ctx.batch_units = {}, {}
    batches = {b["id"]: b for b in (ctx.batches or [])}
    for row in all_(conn, "SELECT batch_id,scopes_json FROM gate_batch_assignment WHERE project_id=?", (pid,)):
        if row["batch_id"] in batches:
            batches[row["batch_id"]]["assignment"] = loads(row["scopes_json"])
    for r in all_(conn, "SELECT batch_id,MAX(id) seq FROM retest_history WHERE project_id=? GROUP BY batch_id", (pid,)):
        if r["batch_id"] in batches:
            batches[r["batch_id"]]["seq"] = r["seq"]
    for t in _receipts(conn, pid):
        bid = t["batch_id"]
        labels = ctx.receipts.setdefault(bid, [])
        b = batches.get(bid)
        if t["status"] != "confirmed" or b is None:
            continue
        versions = {v for v in (t["scoped_batch"], t.get("import_id"), basis.get(("tickets", t["id"]))) if v is not None}
        if versions and ctx.batch not in versions:
            continue
        company = _unit(t)
        part = (t["part"] or "").strip()
        labels.append(part)
        if company:
            ctx.batch_units.setdefault(bid, set()).add(company)
        if (company is None or company.startswith("个人#") or len(versions) > 1 or (not versions and not single)
                or t.get("unit_company") not in (None, company)
                or (t["scoped_part"] is not None and t["scoped_part"] != part)):
            b["uncertain"] = True
            if t["scoped_part"] and t["scoped_part"] != part:
                labels.append(t["scoped_part"])
        b.setdefault("receipts", []).append(dict(id=t["id"], unit=company, part=part,
            batch=sorted(versions), number=t["ticket_no"], quantity=t["qty"], lot=t["batch_no"],
            at=t["confirmed_at"], changed=t["updated_at"], media=t["media_ids_json"], sha=t["sha_json"]))
    for bid, units in ctx.batch_units.items():
        if len(units) > 1:
            batches[bid]["uncertain"] = True


def inspect(conn, r):
    """一轮只核查相关作业实际涉及的验收单。不要把重算时刻混入凭据版本。"""
    if r["status"] == "passed" and "_verified" not in r:
        from .conceal import verified_snapshot
        raw = loads(r.get("missing_json"), {}) or {}
        live = dict(verified_snapshot(conn, r))
        if not raw and not loads(r.get("photos_json"), []):
            # 无原快照的历史登记只能核对登记状态，须回原单补正。
            live = {"legacy": True}
        live.pop("at", None)
        r["_verified"] = True
        r["missing_json"] = dumps(live)


def inspection_basis(r):
    return {k: r.get(k) for k in ("id", "activity_code", "revision", "template_key", "part", "status",
            "result_at", "missing_json", "photos_json", "fields_json", "template_json")}


def _hash(data):
    return sha256(dumps(data).encode()).hexdigest()


def _snapshot(ctx, act, d, cat):
    from .gate import _material_matches, _inspection_matches
    kind = d["auto"]
    if kind == "material":
        rows = _material_matches(ctx, act, cat) if ctx.batches else []
        return [dict(id=b["id"], lot=b.get("batch_no"), material=b.get("name"), spec=b.get("spec"),
                     result=b["retest_status"], report=b.get("report_no"), at=b.get("reported_at"),
                     revision=b.get("seq"), receipts=b.get("receipts", []), uncertain=bool(b.get("uncertain")))
                for b in rows]
    records = _inspection_matches(ctx, act, kind.split(":")[1])[1] if ctx.conceal else []
    return [dict(id=r["id"], part=r["part"], status=r["status"], revision=r.get("revision"),
                 proof=_hash(inspection_basis(r))) for r in sorted(records, key=lambda r:r["id"])]


def assess(ctx, act, d, auto, previous, cat):
    if not protected(d) or not hasattr(ctx, "reviews"):
        return {}
    key = (act["code"], d["key"])
    snapshot = _snapshot(ctx, act, d, cat)
    rows = ctx.reviews.get(key, [])
    latest = rows[-1] if rows else None
    prior = next((r for r in reversed(rows) if r["state"] in ("ready", "na")), None)
    ms = previous["manual_state"] if previous else "pending"
    stale = (ms in ("ready", "na") and (not latest or latest["state"] != ms or
             latest["actor"] != previous["manual_by"] or latest["note"] != previous["manual_note"]))
    if prior and (prior["origin"] == "legacy" or prior["proof_json"] != dumps(snapshot)):
        stale = True
    version = _hash([ctx.project_id, ctx.batch, key, snapshot, latest and latest["id"], ms])
    return dict(evidence_version=version, recheck=stale,
                field_check=not snapshot or auto.get("verify", False) or auto["state"] != "ok",
                review_reason=("缺少原核实依据，请重新核实" if not prior or prior["origin"] == "legacy"
                               else "原单、复试结果或验收凭据已变化，请重新核实") if stale else "")


def record(ctx, user, act, d, previous, state, note, cat, field_check):
    rows = ctx.reviews.get((act["code"], d["key"]), [])
    def save(actor, at, status, reason, origin, refs):
        insert(ctx.conn, "gate_reviews", dict(project_id=ctx.project_id, import_id=ctx.batch,
            activity_code=act["code"], cond_key=d["key"], actor=actor, at=at, state=status,
            note=reason, origin=origin, proof_json=dumps(refs)))
    if not rows and previous and previous["manual_state"] != "pending":
        save(previous["manual_by"], previous["manual_at"], previous["manual_state"],
             previous["manual_note"], "legacy", [])
    refs = _snapshot(ctx, act, d, cat)
    origin = "field" if not refs or field_check else "records"
    save(user["id"], now_iso(), state, note, origin, refs)


def add_history(ctx, code, conds):
    # 留存原确认时的报告号和票号。作废原因单独查当前状态，不能回填旧意见。
    reasons = {t["id"]: t["void_reason"] or "已作废" for t in all_(ctx.conn,
        "SELECT id,void_reason FROM tickets WHERE project_id=? AND status='void' AND doc_kind='material_receipt'",
        (ctx.project_id,))}
    for c in conds:
        rows = ctx.reviews.get((code, c["key"]), [])
        if rows:
            c["checks"] = [dict(state=r["state"], note=r["note"], at=r["at"], origin=r["origin"],
                 by_name=ctx.users.get(r["actor"], {}).get("name"),
                 refs=[dict(id=f["id"], report=f.get("report"), lot=f.get("lot"),
                            tickets=[t["id"] for t in f.get("receipts", [])],
                            voids=[dict(id=t["id"], reason=reasons[t["id"]])
                                   for t in f.get("receipts", []) if t["id"] in reasons])
                       for f in loads(r["proof_json"], [])]) for r in rows]
