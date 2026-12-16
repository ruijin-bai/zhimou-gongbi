"""资料欠账：完工作业缺隐蔽验收、已用未复试；补齐通知工程主管确认后才下发给负责单位技术员，签收后核对原件。合成数据。"""
from conftest import login
from test_site import D, _mklog, _world

from app import db as dbmod


def _finish_a1010(env, batch=True):
    conn = dbmod.connect()
    _mklog(conn, env, "tech1", D(0), {"works": [{"part": "3#墩", "process": "桩基", "desc": "3#墩桩基全部完成", "activity_code": "A1010"}], "labor": [], "machinery": [], "issues": []},
           progress=[("A1010", 2, "根", 100)])
    if batch:
        dbmod.insert(conn, "material_batches", {"project_id": env["project_id"], "category": "rebar", "name": "HRB400 钢筋", "batch_no": "B-01", "arrived_at": D(8),
                                                "retest_status": "pending", "created_at": dbmod.now_iso()})
    conn.close()


def test_done_activity_lists_conceal_and_material_debts(env):
    _world(env)
    _finish_a1010(env)
    d = login("eng").get("/api/doc-debt").json()
    it = next(i for i in d["items"] if i["code"] == "A1010")
    kinds = [x["type"] for x in it["debts"]]
    assert "conceal" in kinds and "material" in kinds
    assert "周确认累计完成 100%" in it["basis"] and it["units"] == ["甲"]
    assert any("HRB400" in x["text"] and "待取样" in x["text"] for x in it["debts"])
    assert all(i["code"] != "A3010" for i in d["items"])          # 没完工的不列


def test_not_done_no_debt(env):
    _world(env)
    assert login("eng").get("/api/doc-debt").json()["items"] == []


def test_only_eng(env):
    _world(env)
    for u in ("pm", "tech1", "ss"):
        assert login(u).get("/api/doc-debt").status_code == 403, u


def test_notice_issue_and_ack(env):
    _world(env)
    _finish_a1010(env)
    eng = login("eng")
    assert eng.post("/api/gongbi/docs", json={"kind": "docdebt_notice", "ref": "A1010|乙"}).status_code == 400   # 乙不负责该作业
    doc = eng.post("/api/gongbi/docs", json={"kind": "docdebt_notice", "ref": "A1010|甲"}).json()
    assert doc["check"] == [] and "HRB400" in doc["narrative"]["fact"] and "罚" not in str(doc["narrative"])
    t1 = login("tech1")
    assert t1.get("/api/gongbi/letters").json() == []
    assert eng.put(f"/api/gongbi/docs/{doc['id']}", json={"narrative": doc["narrative"], "confirm": True}).status_code == 200
    got = t1.get("/api/gongbi/letters").json()
    assert len(got) == 1 and got[0]["area"] == "quality"
    assert t1.post(f"/api/gongbi/letters/{got[0]['id']}/ack").status_code == 200
    url = f"/api/gongbi/letters/{got[0]['id']}"
    assert t1.get(url).json()["status"] == "acked"
    assert len(t1.get(url).json()["outstanding"]) >= 2
    it = next(i for i in eng.get("/api/doc-debt").json()["items"] if i["code"] == "A1010")
    assert it["notices"]["甲"]["letter_status"] == "待补资料"
    assert t1.post(url+"/reply",json={"text":"该批次用于其他部位，见调拨记录 B02","expected_revision":t1.get(url).json()["revision"]}).status_code == 200
    assert eng.post(url+"/review",json={"accept":False,"reason":"验收还需补正","expected_revision":eng.get(url).json()["revision"]}).status_code == 200
    assert t1.get(url).json()["status"] == "returned"
    conn = dbmod.connect()
    try:
        conn.execute("UPDATE material_batches SET retest_status='pass'")
        for x in it["debts"]:
            if x["type"]=="conceal":
                record=t1.post("/api/conceal",json=dict(activity_code="A1010",template_key=x["template_key"],part="3#墩")).json()
                conn.execute("UPDATE conceal_records SET status='submitted' WHERE id=?", (record["id"],))
        # 仅变更登记状态不能补齐。按原模板上传、录入并重新提交后，才沿用既有正例。
        assert t1.get(url).json()["status"] == "returned"
        from test_conceal import _complete_pile
        for rec in dbmod.all_(conn, "SELECT id,template_key FROM conceal_records WHERE activity_code='A1010'"):
            assert rec["template_key"] == "pile"
            conn.execute("UPDATE conceal_records SET status='draft' WHERE id=?", (rec["id"],))
            _complete_pile(t1, rec["id"])
            path=f"/api/conceal/{rec['id']}"
            assert t1.post(path+"/ready",json={}).is_success
            assert t1.post(path+"/submit",json={}).is_success
        assert t1.get(url).json()["status_name"] == "资料已补齐"
        conn.execute("UPDATE conceal_records SET status='rejected' WHERE activity_code='A1010'")
        assert t1.get(url).json()["status"] == "returned"
    finally:
        conn.close()


def test_refs_for_docs_page(env):
    _world(env)
    _finish_a1010(env)
    refs = login("eng").get("/api/gongbi/refs?kind=docdebt_notice").json()
    assert [r["key"] for r in refs] == ["A1010|甲"]
