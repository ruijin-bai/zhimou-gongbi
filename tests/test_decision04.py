"""同批次、同一行动项、同一基准验算。"""
from datetime import date

from conftest import login
from test_daily_chain import case, ok  # noqa: F401
from test_joint_review import site, current  # noqa: F401
from test_recovery_memory import share, record, MULTI
from test_joint_review import ask as review
from test_recovery_review import proposal
from test_node_transfer import pair, ask, TRIAL, tr, day  # noqa: F401
from app.services import reports, schedule, recovery_tracking
from app import db


def test_budget_uses_exact_crew_and_dates(pair):
    first = ask(pair)
    eight = ask(pair, TRIAL, first["history_id"])
    item = tr(eight)["options"][0]
    assert item["ok"] and item["guard"]["rate"] == 30 and item["return_on"] == day(13)
    seven = tr(ask(pair, "只借7天", eight["history_id"]))["options"][0]
    assert seven["finish"] == day(22) and not seven["ok"] and seven["delta"] == 0.2
    quote = ask(pair, "预算4000元，每人每天50元，每台每天200元，转场费100元", eight["history_id"])
    assert "3300 CNY" in quote["answer"] and tr(quote)["options"][0]["ok"]
    half = ask(pair, "预算缩一半呢", quote["history_id"])
    assert "超预算" in half["answer"] and not tr(half)["options"][0]["ok"]
    gap = ask(pair, "预算缩到1000元", eight["history_id"])
    assert "不能判定预算" in gap["answer"] and not tr(gap)["options"][0]["ok"]
    assert "币种" in ask(pair, "预算100美元", quote["history_id"])["answer"]
    assert "假设失效" in ask(pair, "抽一台设备呢", quote["history_id"])["answer"]
    assert "边坡防护完成" not in ask(pair, "M200 资源调配", quote["history_id"])["answer"].splitlines()[0]
    assert "请指定" in ask(pair, "X9999 资源调配", quote["history_id"])["answer"]
    from test_roles import _add
    c, user, iid, _ = pair
    _add({"project_id":user["project_id"], "users":{}}, "eng", "eng_sup", "工程主管")
    ok(login("eng").put("/api/gate/D100/items/resources", json=dict(batch=iid, state="blocked", note="设备未到")))
    blocked = tr(ask(pair, TRIAL, first["history_id"]))
    assert "调出段 D100" in blocked["summary"] and not blocked["options"][0]["ok"]


def test_forecast_page_posts_versioned_body(site):
    from pathlib import Path
    js = (Path(__file__).parents[1] / "app/static/mgr.js").read_text(encoding="utf8")
    assert 'POST("/api/schedule/recovery", {' in js
    assert "batch:this.f.import_id" in js and "prior:this.rec?.revision" in js
    eng, c, *_ = site
    ok(eng.post("/api/schedule/forecast", json={}))
    forecast = ok(eng.get("/api/schedule/forecast"))
    body = dict(batch=forecast["import_id"], forecast_id=forecast["forecast_id"], prior="")
    url = "/api/schedule/recovery"
    first = ok(eng.post(url, json=body))
    assert eng.post(url, json=body).status_code == 400
    body["prior"] = first["revision"]
    assert eng.post(url, json={**body, "batch": -1}).status_code == 409
    assert ok(eng.get(url)) == first
    second = ok(eng.post(url, json=body))
    assert second["revision"] != first["revision"]
    assert eng.post(url, json=body).status_code == 400 and ok(eng.get(url)) == second


def test_dates_from_forward_not_rounded_gain(pair):
    c, u, iid, _ = pair
    c.execute("INSERT INTO relations VALUES(?,?,?,'FS',0)", (iid, "X100", "M200"))
    r = schedule.what_if(c, u["project_id"], [dict(activity_code="X100", duration_factor=.59)])
    node = next(t for t in r["targets"] if t["code"] == "M200")
    assert node["after"] == r["project_finish"]["after"] == day(27)


def test_gate_blocks_existing_and_new_choices(site):
    eng, c, *_ = site
    r = review(eng, MULTI)
    assert proposal(r)["negotiation"]["pick"] == "A"
    iid = db.one(c, "SELECT id FROM p6_imports WHERE is_current=1")["id"]
    for key, state in [("resources", "ready"), ("qc_points", "blocked")]:
        ok(eng.put("/api/gate/A3020/items/"+key, json=dict(batch=iid, state=state, note="复验单未通过")))
    assert current(eng,r)["investigation"]["stale"]
    assert share(eng, r, "A").status_code == 400
    p = proposal(review(eng, MULTI))
    assert p["negotiation"]["pick"] == "hold"
    assert all(t["blocks"] for t in p["negotiation"]["options"].values())


def test_case_owner_and_execution(site, env):
    eng, c, *_ = site
    pid = env["project_id"]
    pm = login("pm")
    cid = ok(share(eng, review(eng, MULTI), "A"))["id"]
    mid = ok(pm.post("/api/cmd/minutes", json=dict(text="工程主管核实路基作业面，明天复查。")))["meeting"]["id"]
    today = date.today().isoformat()
    def task(text):
        return ok(pm.post(f"/api/meetings/{mid}/items", json=dict(text=text, owner_id=env["users"]["eng"], due_date=today)))["id"]
    wrong = task(f"复盘#{cid} A30201 交接")
    item = task(f"复盘#{cid} A3020 交接")
    def track(who, action, rev, iid=item):
        return who.post(f"/api/recovery-experience/{cid}/track",
                        json=dict(action=action, revision=rev, item_id=iid, evidence="隔离核实凭证"))
    assert track(pm,"link",1,wrong).status_code == 400
    assert track(eng,"link",1).status_code == 403
    ok(track(pm,"link",1))
    assert track(pm,"link",1).status_code == 400
    assert track(pm,"ack",2).status_code == 403
    assert track(eng,"execute",2).status_code == 400
    assert track(eng,"ack",2,wrong).status_code == 400
    ok(track(eng,"ack",2))
    assert record(eng,cid,"effective",3,code="A3020").status_code == 400
    assert track(eng,"execute",3,wrong).status_code == 400
    ok(track(eng,"execute",3))
    ok(record(eng,cid,"ineffective",4,code="A3020"))
    rows = recovery_tracking.changes(c,pid,today,today)
    assert len(rows) == 1 and rows[0]["item"] == item and "未达预期" in rows[0]["status"]
    facts = reports.build_facts(c,pid,today,today)
    assert facts["recovery_changes"] == rows and "隔离核实凭证" not in str(rows)
    assert "未达预期" in str(reports.table_rows(facts,"issues"))
