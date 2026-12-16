"""同一份报告的交接、版本冲突和下载件。所有凭据都是 conftest 临时合成数据。"""
from contextlib import closing
from hashlib import sha256
from io import BytesIO
from concurrent.futures import ThreadPoolExecutor
import threading
import time

from docx import Document
import pytest

from app import db
from app.services import qa, reports
from conftest import login
from test_field_handoff import _case
from test_roles import _add


@pytest.fixture
def draft(env):
    _add(env, "boss", "leader", "公司领导")
    eng, tech, day, week, url = _case(env)
    with closing(db.connect()) as c:
        c.execute("UPDATE logs SET dq_json=NULL WHERE id=?", (week["id"],))
    assert eng.post(url+"/review", json={"action":"approve","decisions":[]}).is_success
    r = eng.post("/api/reports", json={"kind":"week","from_log":week["id"]}).json()
    return eng, login("pm"), login("boss"), f"/api/reports/{r['id']}", r


def _payload(view, status="draft", **changes):
    return {"status":status, "narrative":{**view["narrative"], **changes},
            "verified":view["number_check"], "revision":view.get("revision")}


def test_stale_tab_same_report(draft):
    eng, pm, _, url, r = draft
    old = pm.get(url).json()
    assert eng.put(url, json=_payload(r, overview="主管核对修改")).is_success
    conflict = pm.put(url, json=_payload(old, overview="经理旧页"))
    assert conflict.status_code == 409, conflict.status_code
    assert pm.put(url, json=_payload(old, "published")).status_code == 409
    assert pm.put(url, json={"narrative":old["narrative"]}).status_code == 409
    assert pm.get(url+"/docx?revision=0").status_code == 409
    assert pm.get(url).json()["narrative"]["overview"] == "主管核对修改"


def test_simultaneous_edits_one_wins(draft):
    eng, pm, _, url, r = draft
    barrier = threading.Barrier(2)

    def save(client, text):
        barrier.wait(timeout=5)
        return client.put(url, json=_payload(r, overview=text))

    with ThreadPoolExecutor(max_workers=2) as executor:
        tasks = [executor.submit(save, eng, "甲"), executor.submit(save, pm, "乙")]
        results = [f.result() for f in tasks]
    assert sorted(res.status_code for res in results) == [200, 409]
    winner = next(res for res in results if res.is_success).json()
    assert pm.get(url).json()["narrative"] == winner["narrative"]


def test_return_amend_release(draft):
    eng, pm, boss, url, r = draft
    task = lambda c: [i for i in c.get("/api/todo").json()["items"] if i["source"] == "report"]
    note = "请补充进度与处置依据"
    req = {**_payload(r, "returned"), "reason":note}
    assert eng.put(url,json=req).status_code == 403
    assert pm.put(url,json={**req,"reason":" "}).status_code == 400
    ret = pm.put(url,json=req)
    assert ret.is_success, ret.text[:120]
    assert ret.json()["status"] == "draft"
    assert not task(pm) and "退回" in task(eng)[0]["reason"]
    assert pm.get("/api/reports").json()[0]["returned"]
    assert not boss.get("/api/reports").json()
    with closing(db.connect()) as c:
        pid = db.one(c, "SELECT project_id FROM reports WHERE id=?", (r["id"],))["project_id"]
        assert not qa._report_facts(c, pid, "manager")
    assert boss.get(url).status_code == boss.get(url+"/docx").status_code == 404
    returned = eng.get(url).json()
    assert returned["return_reason"] == note
    assert pm.put(url,json=_payload(returned, "published")).status_code == 409
    assert eng.put(url,json=_payload(r, overview="旧页")).status_code == 409
    revised = eng.put(url,json=_payload(returned, overview="已核对本期桩基记录"))
    assert revised.is_success and not revised.json()["return_reason"]
    assert task(pm) and not pm.get("/api/reports").json()[0]["returned"]
    latest = pm.get(url).json()
    assert latest["narrative"]["overview"] == "已核对本期桩基记录"
    assert pm.put(url,json=_payload(latest,"published")).is_success
    assert not task(pm) and not task(eng)
    assert "return_reason" not in boss.get(url).json()


def test_republish_same_period(draft):
    eng, pm, boss, url, r = draft
    assert pm.put(url, json=_payload(r, "published")).is_success
    first = boss.get(url).json()
    old_doc = boss.get(url+"/docx").content
    new = eng.post("/api/reports", json={"kind":"week", "ref_date":r["period_start"]}).json()
    path = f"/api/reports/{new['id']}"
    assert boss.get(path).status_code == 404
    publication = pm.put(path, json=_payload(new, "published", overview="更正表述"))
    assert publication.is_success, publication.text[:130]
    assert boss.get(url).json() == first
    assert boss.get(url+"/docx").content == old_doc
    assert boss.get(path).json()["narrative"]["overview"] == "更正表述"


def test_archive_and_report_answer_same_version(draft):
    eng, pm, boss, url, r = draft
    assert pm.put(url, json=_payload(r, "published", overview="原版项目说明")).is_success
    new = eng.post("/api/reports", json={"kind":"week", "ref_date":r["period_start"]}).json()
    path = f"/api/reports/{new['id']}"
    q = lambda text: boss.post("/api/ask", json={"agent":"report","question":text}).json()
    assert not q(f"施工周报 R{new['id']}")["refs"]
    unavailable = boss.post("/api/ask",json={"question": f"施工周报 R{new['id']} 完成量"}).json()
    assert not unavailable["refs"] and unavailable["facts_count"] == 0
    assert pm.put(path, json=_payload(new, "published", overview="新版项目说明")).is_success
    latest = q("施工周报已发布的工程量")
    assert latest["refs"] == [f"R{new['id']}"] and "新版项目说明" in latest["answer"]
    assert "1根" in latest["answer"] and "2根" not in latest["answer"]
    old = q(f"施工周报 R{r['id']} 的工程量")
    assert old["refs"] == [f"R{r['id']}"] and "原版项目说明" in old["answer"]
    automatic = boss.post("/api/ask",json={"question": f"施工周报 R{r['id']} 完成量"}).json()
    assert automatic["refs"] == [f"R{r['id']}"] and "原版项目说明" in automatic["answer"]
    assert automatic["topics"] == ["report"] and "1根" in automatic["answer"]
    with closing(db.connect()) as c:
        c.execute("INSERT INTO reports(id,project_id,kind,period_start,period_end,facts_json,narrative_json,status,created_at)"
                  " SELECT ?,project_id,kind,period_start,period_end,facts_json,narrative_json,status,created_at"
                  " FROM reports WHERE id=?", (r["id"]*10+1, r["id"]))
    result = boss.get("/api/drive/search",params={"q": f"施工周报 已发布 R{r['id']}"}).json()["items"]
    assert len(result) == 1 and result[0]["key"] == f"report:{r['id']}"
    assert boss.get(result[0]["download"]).content == boss.get(url+"/docx").content


def test_repeat_download_digest(draft):
    eng, pm, boss, url, r = draft
    assert pm.put(url, json=_payload(r, "published")).is_success
    first = boss.get(url+"/docx")
    assert first.is_success
    time.sleep(2.1)  # ZIP 的时间戳精度为 2 秒
    again = boss.get(url+"/docx")
    assert sha256(first.content).hexdigest() == sha256(again.content).hexdigest()


def test_english_export(draft):
    eng, pm, boss, url, r = draft
    res = pm.get(url+"/docx?lang=en")
    assert res.is_success
    doc = Document(BytesIO(res.content))
    assert "Weekly" in doc.paragraphs[0].text
    assert any(p.text == r["narrative"]["overview"] for p in doc.paragraphs)
    assert "Quantity" in [c.text for c in doc.tables[0].rows[0].cells]
    assert pm.get(url+"/docx?lang=fr").status_code == 400
    images = {"photo_ids":[r["photos"][0]["id"]], "lang":"en"}
    assert boss.post(url+"/docx",json=images).status_code == 404
    assert pm.put(url, json=_payload(r,"published")).is_success
    en_doc = boss.post(url+"/docx",json=images)
    assert en_doc.is_success and "no-store" in en_doc.headers.get("Cache-Control","")
    actual = Document(BytesIO(en_doc.content))
    assert len(actual.inline_shapes) == 1
    assert any("Daily log L" in p.text for p in actual.paragraphs)
    assert len(actual.tables[-1].rows) == 11
    assert "Weekly indicators" in [p.text for p in actual.paragraphs]
    assert pm.get(url+"/docx?lang=en").content != en_doc.content
    assert boss.post(url+"/docx",json=images).content == en_doc.content


def test_name_freeze_and_pm_evidence_only(draft):
    eng, pm, boss, url, r = draft
    p = pm.get(url).json()
    assert "field_index" not in p["facts"]
    e = p["facts"]["quantity_sources"]["entries"][0]
    assert "origin" not in e and e["confirmed_at"] and e["confirmed_by"] == "工程主管"
    assert e["choice"] == {"decision":"modify","ai":2,"final":1}
    assert pm.put(url,json=_payload(p,"published")).is_success
    old = boss.get(url).json()
    assert not {"field_index","quantity_sources"}.intersection(old["facts"])
    old_doc = boss.get(url+"/docx").content
    with closing(db.connect()) as c:
        c.execute("UPDATE activities SET name='同一编码新作业名'")
        c.execute("UPDATE p6_imports SET is_current=0")
    assert boss.get(url).json() == old
    assert boss.get(url+"/docx").content == old_doc


def test_guard_rejects_original_measure_even_when_number_is_elsewhere(draft):
    eng, pm, boss, url, r = draft
    assert r["facts"]["progress"][0]["qty"][0]["qty"] == 1
    assert r["facts"]["field_index"]["entries"][0]["choice"]["ai"] == 2
    for stale in ("本周完成2根", "本周完成1立方米", "本周完成137根"):
        rejected = pm.put(url, json=_payload(r, "published", progress=stale))
        assert rejected.status_code == 400 and "没核实" in rejected.text
    assert pm.put(url, json=_payload(r, "published", progress="本周完成1根")).is_success


def test_draft_reopen_shows_changed_source_and_blocks_release(draft):
    eng, pm, _, url, r = draft
    assert not r["sources_changed"]
    with closing(db.connect()) as c:
        c.execute("UPDATE logs SET version=version+1 WHERE id=?", (r["facts"]["logs"]["ids"][0],))
    assert pm.get(url).json()["sources_changed"]
    assert eng.get(url).json()["sources_changed"]
    assert pm.put(url, json=_payload(r,"published")).status_code == 409
    req = {"kind":r["kind"],"ref_date":r["period_start"],"previous_id":r["id"]}
    new = eng.post("/api/reports",json=req).json()
    assert new["id"] != r["id"] and not new["sources_changed"]
    assert eng.post("/api/reports",json=req).json()["id"] == new["id"]
    assert eng.post("/api/reports",json={**req,"ref_date":"2001-04-05"}).status_code == 409
    with closing(db.connect()) as c:
        assert db.one(c,"SELECT COUNT(*) n FROM ai_runs WHERE kind='report.week'")["n"] == 2
    assert eng.get(url).json()["superseded"]
    assert eng.put(url,json=_payload(r)).status_code == 400


def test_quantity_guard_units_and_date():
    facts = {"progress":[{"qty":[{"qty":50,"unit":"立方米"}]}]}
    prompt = "2026-11-15 施工，完成50立方米"
    for text in ["完成50方","50 m3","50m³"]:
        assert not reports.number_checks({"progress":text}, facts, prompt)
    for text in ["完成15方", "完成50米", "50 m²"]:
        assert reports.number_checks({"progress":text}, facts, prompt)


def test_progress_question_uses_effective_quantity_only(draft):
    eng, pm, boss, url, r = draft
    entry = r["facts"]["field_index"]["entries"][0]
    raw_url = f"/api/logs/{entry['days'][0]}"
    before = eng.get(raw_url).json()
    assert before["content"]["progress"][0]["qty"] == 2
    for user in (boss, pm, eng):
        query = {"question":"本周A1010实际完成多少根？", "agent":"progress"}
        answer = user.post("/api/ask",json=query).json()
        assert "1根" in answer["answer"] and "2根" not in answer["answer"]
        assert f"L{entry['log_id']}" in answer["refs"] and f"L{entry['days'][0]}" not in answer["refs"]
    assert eng.get(raw_url).json()["content"] == before["content"]
    assert "2根" in before["voice_text"]
    assert "钢筋工" in str(before["content"]["labor"])
    labor = eng.post("/api/ask",json={"question":"本周钢筋工多少人？","agent":"scribe"}).json()
    assert "钢筋工12.0人" in labor["answer"] and f"L{entry['days'][0]}" in labor["refs"]
    mixed = boss.post("/api/ask",json={"question":"本周A1010完成量与计划对比", "agent":"progress"}).json()
    assert "1根" in mixed["answer"] and "2根" not in mixed["answer"]


def test_progress_unmodified_quantity_and_normal_description(env):
    from conftest import TODAY
    from test_flow import _import
    from test_site import _mklog
    pm = login("pm")
    _import(pm)
    with closing(db.connect()) as c:
        work = {"part":"3#墩","process":"桩基","activity_code":"A1010","desc":"已完桩基按图复核"}
        lid = _mklog(c,env,"tech1",TODAY.isoformat(),{"works":[work]},progress=[("A1010", 15, "根", 22)])
        def ask(question):
            return pm.post("/api/ask",json={"question":question,"agent":"progress"}).json()
        amount = ask("本周A1010实际完成多少根？")
        assert "15根" in amount["answer"] and amount["refs"] == [f"L{lid}"]
        normal = ask("本周A1010施工情况")
        assert "已完桩基按图复核" in normal["answer"]
        c.execute("UPDATE log_progress SET voided_at=? WHERE log_id=?", (db.now_iso(), lid))
        assert not ask("本周A1010实际完成多少根？")["refs"]

@pytest.mark.parametrize("kind", ["weekly_en", "monthly_en"])
def test_english_snapshot_code_and_redownload_after_plan_change(draft, kind):
    from zipfile import ZipFile

    eng, pm, boss, _, r = draft
    d = eng.post("/api/gongbi/docs", json={"kind":kind, "ref":r["period_start"]}).json()
    ui = f"/api/gongbi/docs/{d['id']}"
    assert boss.get(ui+"/docx").status_code == 404
    assert pm.put(ui, json={"expected_revision":d["edit_revision"], "confirm":True, "narrative":d["narrative"],
                            "verified":d["check"]}).is_success
    old = boss.get(ui).json()
    assert old["tables"]["progress"]["rows"][0][0] == "A1010"
    word = boss.get(ui+"/docx")
    assert "no-store" in word.headers["Cache-Control"]
    with ZipFile(BytesIO(word.content)) as archive:
        assert {i.date_time for i in archive.infolist()} == {(1980, 1, 1, 0, 0, 0)}
    wd = Document(BytesIO(word.content))
    assert wd.tables[0].cell(1, 0).text == "A1010"
    assert "submitted logs" in " ".join(p.text for p in wd.paragraphs)
    with closing(db.connect()) as c:
        c.execute("UPDATE activities SET name='下一批计划名称'")
    assert boss.get(ui).json() == old
    assert boss.get(ui+"/docx").content == word.content


@pytest.mark.parametrize("kind", ["weekly_en", "monthly_en"])
def test_missing_actual_and_forecast_do_not_imply_on_time(kind):
    from app.services.gongbi_docs import finalize
    from app.ai import docs_registry as reg
    f = {"project":"Sample", "period_start":"2026-12-14", "period_end":"2026-12-20",
         "logs":{"count":1}, "photos":0, "progress":[{"code":"A1010", "name":"Pier 3",
            "qty":[{"qty":13, "unit":"m³"}], "end_pct":None, "plan_pct":100, "gap":None}],
         "milestones":[], "issues":[], "next":[], "alerts":[], "works":[]}
    rule = reg.rule(kind, f)
    assert "cannot be assessed" in rule["progress"] and "cannot be assessed" in rule["summary"]
    key = "milestones" if kind == "weekly_en" else "comparison"
    assert "forecasts are incomplete" in rule[key]
    ai = {**rule, "progress":"Activities are generally progressing on programme.", key:"Key milestones are on time."}
    fixed, issues, fallback = finalize(kind, ai, f, True)
    assert not issues and fixed == rule and set(fallback) == {"progress",key}
    for conjunction in (", but ", " however ", " yet ", " and "):
        conflict = {"progress": "Actual progress is unknown" + conjunction + "the project is on programme.",
                    key: "Forecasts are unknown" + conjunction + "all milestones will finish on time."}
        fixed, issues, fallback = finalize(kind, {**rule, **conflict}, f, True)
        assert not issues and fixed == rule and set(fallback) == {"progress", key}
    assert not reg.period_checks(kind, {"summary":"It is unknown whether work is on schedule."}, f)
    f["progress"][0].update(end_pct=80, gap=-20)
    assert reg.period_checks(kind, {"summary":"Work is on schedule."}, f)
    assert "20 percentage points behind" in reg.rule(kind, f)["progress"]
    assert not reg.period_checks(kind, {"progress":"Progress is on schedule."},
                                 {"progress":[{"gap":0}], "milestones":[]})
