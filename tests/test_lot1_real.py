from datetime import date

from app import db as dbmod
from app.services import output
from tools.lot1_real import lot_scope


def test_mixed_lot_and_chainage_not_assigned():
    assert lot_scope("LOT1 CH4+440 涵洞") == "lot1"
    assert lot_scope("LOT1、LOT2共用拌合站") == "mixed"
    assert lot_scope("LOT1 CH4+000、CH10+950") == "mixed"
    assert lot_scope("CH10+950桩基") == "lot2"
    assert lot_scope("钢筋笼 L1-4#") == "unknown"
    assert lot_scope("LOT10") == "unknown"


def test_authoritative_plan_pct_requires_matching_period_and_cumulative(env):
    c = dbmod.connect()
    pid = env["project_id"]
    dbmod.insert(c,"output_records",{"project_id":pid,"period_start":"2026-09-28","period_end":"2026-10-04",
        "actual":100,"planned":150,"baseline":150,"currency":"USD","source":"record"})
    output.save_plan_config(c,pid,1,1000,boq_total=1000)
    cfg=dbmod.loads(dbmod.one(c,"SELECT config_json FROM projects WHERE id=?",(pid,))["config_json"],{})
    row={"start":"2026-09-28","end":"2026-10-04","reported":"2026-10-08","cum":100,"plan_pct":17.123,
         "actual":100,"planned":150,"baseline":150}
    cfg["output_ledger"]={"file":"权威台账.xlsx","sha256":"abc","confirmed_by":1,"currency":"USD","rows":[row]}
    def read():
        c.execute("UPDATE projects SET config_json=? WHERE id=?",(dbmod.dumps(cfg),pid))
        return output.report_kpis(c,pid,today=date(2026,10,11))["cumulative"]
    r=read()
    assert r["plan_pct"]==17.12 and r["gap"]==-7.12
    row["cum"]=101
    assert read()["plan_pct"] is None
    row["cum"]=100
    row["start"]="2026-09-21"
    assert read()["plan_pct"] is None
    row["start"]="2026-09-28"
    cfg["output_ledger"]["currency"]="CNY"
    assert read()["plan_pct"] is None
    c.close()
