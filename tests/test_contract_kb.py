"""合同 / 规范条款库：导入切分、检索、问工笔引用 [C编号]、权限。条款文字为测试自拟的合成文本，不是任何真实合同。"""
from conftest import login
from test_roles import _team

from app.services import contract_kb as svc

TEXT = """Sub-Clause 20.2 承包商索赔
承包商认为有权获得延期或额外付款时，应在知悉事件后 28 天内向工程师发出通知。
逾期未通知的，承包商丧失相应权利。
Sub-Clause 8.5 竣工时间的延长
因异常不利的气候条件导致延误的，承包商可按第 20.2 款提出延期。
第 12 条 计量
工程量按实际完成并经检验合格的数量计量。
"""


def test_split_clauses():
    cs = svc.split_clauses(TEXT)
    assert [c["clause_no"] for c in cs] == ["20.2", "8.5", "12"]
    assert cs[0]["title"] == "承包商索赔" and "28 天内" in cs[0]["text"]
    plain = svc.split_clauses("第一段没有条款号。\n\n第二段也没有。")
    assert plain[0]["clause_no"] == "段1"


def test_import_search_and_roles(env):
    _team(env)
    eng = login("eng")
    r = eng.post("/api/contract/docs", data={"title": "合同条件（合成样例）", "kind": "contract", "text": TEXT})
    assert r.status_code == 200 and r.json()["clauses"] == 3
    hits = eng.get("/api/contract/search?q=20.2").json()["items"]
    assert hits[0]["clause_no"] == "20.2"
    hits = eng.get("/api/contract/search?q=气候延误").json()["items"]
    assert hits and hits[0]["clause_no"] == "8.5"
    assert eng.get(f"/api/contract/clause/{hits[0]['id']}").json()["clause_no"] == "8.5"
    assert login("ss").post("/api/contract/docs", data={"title": "x", "text": TEXT}).status_code == 403    # 安全主管只读
    pm = login("pm")   # RJ 10-11：合同页只给项目经理，项目经理也能导入
    assert pm.post("/api/contract/docs", data={"title": "x", "text": TEXT}).status_code == 200
    assert pm.get("/api/contract/docs").json()["can_import"] is True and pm.get("/api/contract/search?q=20.2").json()["items"]
    assert login("ss").get("/api/contract/docs").status_code == 200
    assert login("tech1").get("/api/contract/docs").status_code == 403


def test_upload_docx(env):
    _team(env)
    import io
    from docx import Document
    d = Document()
    for line in TEXT.splitlines():
        d.add_paragraph(line)
    buf = io.BytesIO()
    d.save(buf)
    r = login("eng").post("/api/contract/docs", data={"kind": "particular"}, files={"file": ("特殊条款.docx", buf.getvalue(), "application/octet-stream")})
    assert r.status_code == 200 and r.json()["title"] == "特殊条款" and r.json()["clauses"] == 3


def test_ask_cites_clause(env):
    _team(env)
    pm = login("pm")
    login("eng").post("/api/contract/docs", data={"title": "合同条件（合成样例）", "kind": "contract", "text": TEXT})
    a = pm.post("/api/ask", json={"question": "合同里索赔通知要在多少天内发出？"}).json()
    assert any(x.startswith("C") for x in a["refs"]), a
    b = pm.post("/api/ask", json={"question": "3#墩桩基进度怎么样"}).json()     # 不问合同时不引用条款库
    assert not any(x.startswith("C") for x in b["refs"])


def test_ask_no_clause_for_non_readers(env):
    """领导、技术员等不在条款库读者范围：问合同也不引用 [C编号]（否则回答里的链接点开 403）。"""
    from test_roles import _add
    _team(env)
    _add(env, "boss", "leader", "领导")
    login("eng").post("/api/contract/docs", data={"title": "合同条件（合成样例）", "kind": "contract", "text": TEXT})
    for who in ("boss", "tech1"):
        a = login(who).post("/api/ask", json={"question": "合同里索赔通知要在多少天内发出？"}).json()
        assert not any(x.startswith("C") for x in a.get("refs", [])), (who, a)


def test_deleted_clause_does_not_relink_history_or_pins(env):
    pm = login("pm")
    old = pm.post("/api/contract/docs", data={"title": "旧资料", "text": TEXT}).json()
    q = "合同条款20.2里索赔通知延期怎么登记？"
    ans = pm.post("/api/ask", json={"question": q}).json()
    assert len(ans["refs"]) == 1 and "合同条款库" in ans["scope"]
    ref = ans["refs"][0]
    assert ref.startswith("C")
    pin = pm.post("/api/nudge/pins", json={"question": q}).json()
    assert ref in pin["answer"]["refs"]
    assert ref in pm.get("/api/my-asks").json()["items"][0]["answer"]
    assert pm.delete(f"/api/contract/docs/{old['id']}").status_code == 200
    new = pm.post("/api/contract/docs", data={"title": "替代资料", "text": "Sub-Clause 8.1 其他\n替代资料索赔通知。"}).json()
    assert new["id"] > old["id"]
    assert pm.get("/api/contract/clause/" + ref[1:]).status_code == 404
    assert pm.get("/api/my-asks").json()["items"][0]["answer"] == svc.STALE_CLAUSE
    shown = pm.get("/api/nudge/pins").json()[0]["answer"]
    assert shown["answer"] == svc.STALE_CLAUSE and shown["refs"] == []
    assert all(not r.startswith("C") for r in pm.post("/api/ask", json={"question": q}).json()["refs"])


def test_explicit_clause_reference_cannot_follow_replacement_by_keyword(env):
    pm = login("pm")
    def add(edition):
        text = f"20.2 资料移交\n{edition}资料移交应留原始记录。\n20.2.1 附件\n附件另交。"
        return pm.post("/api/contract/docs", data={"title":"合成条件", "text":text}).json()["id"]

    old = add("首版")
    q = "合同条款20.2里原始记录怎样交付？"
    answer = pm.post("/api/ask", json={"question": q}).json()
    assert len(answer["refs"]) == 1
    ref = answer["refs"][0]
    assert pm.delete(f"/api/contract/docs/{old}").is_success
    add("二版")
    fresh = pm.post("/api/ask", json={"question": q}).json()
    now = fresh["refs"][0]
    assert now != ref and "二版" in fresh["answer"]
    for text in (f"合同引用 [{ref}] 的资料移交原文", f"查合同 {ref} 和 {now} 资料移交", f"[{ref}] 资料移交"):
        r = pm.post("/api/ask", json={"question":text,"previous_id":answer["history_id"]}).json()
        assert r["answer"] == svc.STALE_CLAUSE and not r["refs"] and not r["facts_count"]
    r = pm.post("/api/ask", json={"question":f"请查合同引用 [{now}] 的资料移交原文"}).json()
    assert r["refs"] == [now] and "二版" in r["answer"]
    assert not svc.cited_ids("C1010 作业进度")
    assert not svc.cited_ids("按合同 C30混凝土是否用于作业 C1010？")


def test_contract_import_rolls_back_all_on_failure(env, monkeypatch):
    import pytest
    real = svc.insert

    def fail_second(conn, table, values):
        if table == "contract_clauses" and values["seq"] == 1:
            raise RuntimeError("synthetic insert failure")
        return real(conn, table, values)

    pm = login("pm")
    monkeypatch.setattr(svc, "insert", fail_second)
    with pytest.raises(RuntimeError, match="synthetic insert failure"):
        pm.post("/api/contract/docs", data={"title": "合成失败样本", "text": TEXT})
    assert not pm.get("/api/contract/docs").json()["docs"]
    assert not pm.get("/api/contract/search?q=20.2").json()["items"]


def test_saved_clause_rechecks_current_visibility(env):
    from app import db
    from contextlib import closing
    pm = login("pm")
    pm.post("/api/contract/docs", data={"title": "合成资料", "text": TEXT})
    clause = pm.get("/api/contract/search?q=20.2").json()["items"][0]
    with closing(db.connect()) as conn:
        for role, pid in [("tech", env["project_id"]), ("manager", env["project_id"] + 100)]:
            answers = [{"answer": f"测试 [C{clause['id']}]"}, {"answer": "无引用"}]
            svc.check_saved_answers(conn, {"role": role, "project_id": pid}, answers)
            assert answers[0]["answer"] == svc.STALE_CLAUSE and answers[1]["answer"] == "无引用"

def test_reader_can_page_the_original_clauses_without_model(env):
    _team(env)
    eng = login("eng")
    sample = "\n".join(f"{k}.1 内容{k} 条款中规定的报送要求和时间。" for k in range(1, 16))
    did = eng.post("/api/contract/docs",data={"title":"分页测试","text":sample}).json()["id"]
    url = f"/api/contract/docs/{did}/clauses"
    first = login("pm").get(url).json()
    more = login("ss").get(url+"?offset=12").json()
    assert len(first["items"]) == 12 and len(more["items"]) == 3
    assert [r["seq"] for r in first["items"]+more["items"]] == list(range(15))
    assert login("tech1").get(url).status_code == 403
    assert eng.get(f"/api/contract/docs/{did+1}/clauses").status_code == 404
