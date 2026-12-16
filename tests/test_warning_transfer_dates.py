"""实到与补录不在同一天。核两端及对应节点，旧单缺件不得变成无干预。"""
from datetime import date, timedelta

from time_machine import travel

from app import db
from app.services.warning_interventions import InterventionIndex, state
from conftest import login
from test_daily_chain import ok
from test_recovery_offer import confirm, pair, sample, track  # noqa: F401


def test_late_registration_and_missing_donor(sample):
    c, pid, eng, pm, cid, _, uid, offer = sample
    ok(track(eng, cid, 1, "verify", people=4, machines=1))
    item = ok(confirm(pm, cid, uid, 2))["item_id"]
    ok(track(pm, cid, 3, "link", item))
    ok(track(eng, cid, 4, "ack", item))
    batch = db.one(c, "SELECT batch FROM recovery_cases WHERE id=?", (cid,))["batch"]
    acts = {a["code"]: a for a in db.all_(c, "SELECT code,name FROM activities WHERE import_id=?", (batch,))}
    actual = date.fromisoformat(offer["start"])

    def day(n):
        return str(actual + timedelta(days=n))

    def check(expected, judge=-1, finish=1):
        index = InterventionIndex(c, pid, {batch: {"imported_at": day(-19)+"T07:00:00+00:00"}},
                                  lambda _: (acts, set(), "v1"))
        for code in ("A100", "D100"):
            for kind in ("activity", "node"):
                r = dict(at=day(judge)+"T09:00:00+00:00", import_id=batch, kind=kind,
                         code=code if kind == "activity" else "M100", predicted=False, witnesses=[code])
                events = index.find(r, "v1", day(finish), {}, [])
                assert state(events, None)[0] == expected
                if expected == "executed":
                    assert events[0]["actual_day"] == day(0)
                    assert events[0]["at"][:10] == day(3)

    check("none")
    with travel(day(3)+" 12:00:00", tick=False):
        ok(track(login("eng"), cid, 5, "execute", item, day=day(0), people=4, machines=1, incoming=38, outgoing=22))
        check("executed")
        check("uncertain", judge=0)
        check("uncertain", finish=0)
        check("none", judge=1, finish=2)
        check("none", judge=-2, finish=-1)
        c.execute("UPDATE recovery_cases SET measures_json=json_remove(measures_json,'$[1]') WHERE id=?", (cid,))
        check("uncertain")
        c.execute("DELETE FROM recovery_events WHERE case_id=? AND action='execute'", (cid,))
        check("uncertain")
