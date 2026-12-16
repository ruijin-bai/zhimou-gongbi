"""同一首判下的执行、签收与独立核验。仅构造合成计划。"""
import csv
import io
from contextlib import closing
from datetime import date

import pytest
import time_machine

from app import db
from app.services import alerts, nudge, p6, qa, warning_evidence as we
from conftest import login
from test_daily_chain import ok
from test_joint_review import ask
from test_recovery_memory import MULTI, record, share
from test_warning_evidence import day, field, team, xer


def plan(n):
    lines = xer(n, actual=n == 24).decode().splitlines()
    task = False
    for i, line in enumerate(lines):
        if line.startswith("%T"):
            task = line == "%T\tTASK"
        if task and line.startswith("%F"):
            lines[i] += "\ttarget_drtn_hr_cnt"
        if task and line.startswith("%R"):
            lines[i] += "\t128" if line.split("\t")[1].startswith("A") else "\t0"
    return ("\n".join(lines)+"\n").encode()


def getrows(eng):
    return {r["code"]: r for r in ok(eng.get("/api/warnings"))["rows"]}


def verify(eng, r, batch):
    return eng.post("/api/warnings/review", json=dict(check_id=r["check_id"], kind=r["kind"], code=r["code"],
                    outcome_import=batch, reason="verified", reference="合成完工-"+r["code"]))


@pytest.mark.parametrize("execute", [False, True])
def test_count_by_first_check_and_linked_execution(env, monkeypatch, execute):
    monkeypatch.setattr(alerts, "_send_email", lambda *_: "failed:local")
    monkeypatch.setattr(alerts, "_send_webhook", lambda *_: "failed:local")
    pid, u = env["project_id"], env["users"]
    with time_machine.travel(day(7)+" 09:00:00", tick=False), closing(db.connect()) as c:
        team(env)
        eng, pm = login("eng"), login("pm")
        batch = p6.import_schedule(c, pid, u["eng"], "base.xer", plan(1))["import_id"]
        ok(eng.post("/api/warnings/target", json=dict(import_id=batch, reference="合成批复")))
        field(c, pid, u["tech1"], batch, {"A1":23,"A2":80,"A3":80,"A4":80,"A5":80})
        assert ok(eng.post("/api/alerts/detect", json={}))["new"] == 1
        first = getrows(eng)["M1"]
        aid = first["alerts"][0]
        ok(eng.post(f"/api/alerts/{aid}/feedback", json=dict(status="confirmed", note="复核原单")))
        answer = ask(eng, MULTI.replace("A1010", "甲段开挖"))
        case = ok(share(eng, answer, "A"))["id"]
        mid = ok(pm.post("/api/cmd/minutes", json=dict(text="工程主管核实甲段作业面，明天复查。")))["meeting"]["id"]
        item = ok(pm.post(f"/api/meetings/{mid}/items",
                  json=dict(text=f"复盘#{case} A1 交接", owner_id=u["eng"], due_date=day(9))))["id"]
        path = f"/api/recovery-experience/{case}/track"

        def action(person, kind, rev):
            return person.post(path, json=dict(action=kind, revision=rev, item_id=item, evidence="隔离核实凭证"))

        ok(action(pm, "link", 1))
        ok(action(eng, "ack", 2))
        assert getrows(eng)["M1"]["intervention"] == "none"
        if execute:
            ok(action(eng, "execute", 3))
            assert action(eng, "execute", 3).status_code == 400
            assert getrows(eng)["M1"]["intervention"] == "executed"
            ok(record(eng, case, "ineffective", 4, code="A1"))
        assert ok(eng.post("/api/alerts/detect", json={}))["new"] == 0
    with time_machine.travel(day(9)+" 12:00:00", tick=False), closing(db.connect()) as c:
        eng, pm = login("eng"), login("pm")
        assert nudge._collect_actions(c, pid, date.today(), 1)[0]
        p6.import_schedule(c, pid, u["eng"], "next.xer", plan(9))
        assert not nudge._collect_actions(c, pid, date.today(), 1)[0]
        user = dict(project_id=pid, role="manager", id=u["pm"])
        assert "换版" in str(qa._cmd_facts(c, user, [], "例会行动项"))
        assert "复盘#" not in str(qa._cmd_facts(c, user, [], "未完成行动项"))
        assert action(eng, "execute", 5 if execute else 3).status_code == 400
        result = ok(pm.get("/api/meetings/review", params={"meeting_id": mid}))
        assert result["readonly_items"][0]["recovery_case"] == case and result["stats"]["total"] == 0
    with time_machine.travel(day(24)+" 12:00:00", tick=False), closing(db.connect()) as c:
        eng = login("eng")
        end = p6.import_schedule(c, pid, u["eng"], "actual.xer", plan(24))["import_id"]
        original = getrows(eng)
        assert original["M1"]["signature"] == first["signature"]
        for code in ("A1","M1","A2","M2"):
            affected = execute and code.endswith("1")
            r = original[code]
            assert r["can_verify"] is not affected
            assert verify(eng, r, end).status_code == (400 if affected else 200)
        report = ok(eng.get("/api/warnings"))
        for s in report["summary"].values():
            assert s["tn"] == 1 and s["tp"] == int(not execute) and s["samples"] == 2-int(execute)
            assert s["interventions"]["executed"] == int(execute)
        url = "/api/warnings/export.csv"
        for role in ("tech1", "pm", "lead", "admin"):
            assert login(role).get(url).status_code == 403
        exported = list(csv.DictReader(io.StringIO(eng.get(url).content.decode("utf-8-sig"))))
        assert len(exported) == len(report["rows"]) == 10
        for item, r in zip(exported, report["rows"]):
            assert item["编码"] == r["code"] and item["结果"] == r["outcome"]
            assert item["干预"] == ("是" if execute and r["code"] in ("A1","M1") else "无")
        if execute:
            assert original["M1"]["interventions"][0]["feedback"][0]["kind"] == "ineffective"
            return
        # 模拟旧版本已核，后续找回早期执行登记。审核原件仍保留，只改变当前入样资格。
        for when, state in ((day(8)+"T09:00:00+01:00","executed"), (day(8),"uncertain"),
                            (day(22)+"T12:00:00+01:00","none")):
            c.execute("UPDATE recovery_links SET executed_at=?,execution='合成登记' WHERE case_id=?", (when,case))
            row = getrows(eng)["M1"]
            assert row["intervention"] == state and row["review"]["reason"] == "verified"
            assert row["outcome"] == ("TP" if state=="none" else "unknown")
        c.execute("UPDATE warning_checks SET created_at=? WHERE id=?", (day(23)+"T12:00:00+01:00", first["check_id"]))
        assert not we.read(c,pid)["summary"]["node"]["samples"]

