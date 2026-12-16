"""同一问题的调用与拒答，项目隔离、到期认领、复评调用和跨日用量。"""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime, date, timedelta
import os
import subprocess
import sys

from conftest import login
from test_roles import _add
from test_daily_chain import case, ok  # noqa: F401
from test_joint_review import site, ask  # noqa: F401
from test_ai_reliability import Resp, fake, _call  # noqa: F401
from test_patrol_inquiry import seed, RUN, active
from test_inquiry_tasks import task, vote
from app import db
from app.ai import client, request_budget, pool
from app.services import agent_patrol


def test_one_question_guard_rechecks_and_redacts(site, request):
    eng, c, *_ = site
    fake_http = request.getfixturevalue("fake")
    pm, admin = login("pm"), login("admin")
    question = "A1010 施工日志的填报率是多少？"
    denied = ask(pm, question)
    assert denied["out_of_scope"] and not fake_http["posts"]
    fake_http["script"] = [Resp(200, "格式错误"), Resp(200, "再次错误"),
                           Resp(200, db.dumps(dict(answer="已达9987%，见[F9999]", refs=["F9999"])))]
    answer = ask(eng, question)
    assert answer["degraded"] and "9987" not in answer["answer"] and "F9999" not in answer["answer"]
    rows = ok(admin.get("/api/ai/runs"))[:2]
    assert [(r["kind"], r["requests"], r["degraded"]) for r in rows] == [("qa.answer",1,True), ("qa.plan",2,True)]
    assert question not in str(rows) and "9987" not in str(rows)
    events = db.all_(c, "SELECT ref_id,data_json FROM events WHERE kind='qa.ask' ORDER BY id DESC LIMIT 2")
    assert [e["ref_id"] for e in events] == [answer["history_id"], denied["history_id"]]
    assert db.loads(events[0]["data_json"])["run_id"] == rows[0]["id"]
    assert len(fake_http["posts"]) == 3 and eng.get("/api/ai/runs").status_code == 403
    print("审计",db.dumps(dict(question=question, manager=denied["answer"], eng=answer["answer"],
                              tasks=rows, events=events)))


def test_two_projects_double_tick_and_restart(env, monkeypatch):
    pid = env["project_id"]
    with closing(db.connect()) as c:
        pid2 = db.insert(c, "projects", dict(name="乙",code="PR04B",created_at=db.now_iso()))
        for name,role in [("ops_b","admin"),("mgr_b","manager")]:
            uid = _add(env,name,role,name)
            c.execute("UPDATE users SET project_id=? WHERE id=?", (pid2,uid))
        projects = [(pid, login("admin"), "甲",6,5,True),(pid2,login("ops_b"),"乙",12,1,False)]
        tpl = "/api/reports/template/week"
        for p, adm, name, hours, limit, on in projects:
            ok(adm.put("/api/project", json=dict(name=name,patrol_hours=hours,ai_daily_requests=limit,
                                                  patrol_daily_requests=limit,patrol_ai=on)))
            t = ok(adm.get(tpl))
            ok(adm.put(tpl,json={**t,"title":name+"周报"}))
            agent_patrol.scan(c,p,scheduled=True)
            assert not db.one(c,"SELECT 1 FROM agent_patrols")
        raw = agent_patrol.settings
        # 只替换调用点返回的调度标记，测试进程从不启动调度线程。
        monkeypatch.setattr(agent_patrol,"settings",lambda *a: {**raw(*a),"scheduler":True})
        base = datetime.now().astimezone().replace(microsecond=0)
        stamp = base
        monkeypatch.setattr(agent_patrol,"now_iso",lambda:stamp.isoformat())

        def tick(p):
            with closing(db.connect()) as local:
                agent_patrol.scan(local,p,scheduled=True)

        for h in [0,6,12]:
            stamp = base+timedelta(hours=h)
            with ThreadPoolExecutor(max_workers=4) as workers:
                list(workers.map(tick,[pid,pid2]*2))
            rows = db.all_(c,"SELECT project_id,auto_at FROM agent_patrols WHERE role='manager' ORDER BY project_id")
            assert len(rows)==2
            assert rows[0]["auto_at"] == stamp.isoformat()
            assert rows[1]["auto_at"] == (base+timedelta(hours=12 if h==12 else 0)).isoformat()
            print("到期",h,db.dumps(rows))
        request_budget.reserve(pid,"qa.discover")
        request_budget.reserve(pid2,"qa.answer")
        for p, adm, name, hours, limit, on in projects:
            assert ok(adm.get(tpl))["title"] == name+"周报"
            assert ok(adm.get("/api/agent-patrol/settings"))["hours"] == hours
            budget = ok(adm.get("/api/agent-patrol/budget"))
            assert budget["limit"]==limit and budget["enabled"]==on and budget["used"]==1
            print("项目",name,db.dumps(budget))
        # 新解释器复用 conftest 专用临时库并重新初始化所有注册表，检查持久认领和额度。
        assert "zb_test_" in os.environ["ZB_DATA_DIR"]
        childenv = {k:v for k,v in os.environ.items() if not k.startswith(("ZB_", "ZHIMOU_"))}
        childenv.update(ZB_DATA_DIR=os.environ["ZB_DATA_DIR"], ZB_ENV_FILE=os.devnull, ZB_AI_PROVIDER="mock",
                        ZB_SCHEDULER="0", PYTHONUTF8="1")
        source = """
from app import db
from app.ai import request_budget
from app.services import agent_patrol
db.init_db()
c=db.connect()
for p in (1,2):
    assert request_budget.status(c,p)['used']==1
    r=db.one(c, "SELECT auto_at FROM agent_patrols WHERE project_id=? AND role='manager'",(p,))
    assert not agent_patrol._due(r['auto_at'],r['auto_at'],agent_patrol.settings(c,p)['hours'])
    print(p, r['auto_at'], request_budget.status(c,p)['remaining'])
try: request_budget.reserve(2,'qa.answer')
except request_budget.LimitReached: pass
else: raise AssertionError('重启后额度丢失')
c.close()
"""
        result = subprocess.run([sys.executable,"-c",source],env=childenv,timeout=25,capture_output=True,
                                encoding="utf8",check=True)
        print("新进程",result.stdout)


def test_cross_day_same_task_reassess_no_duplicates(site, env, monkeypatch, request):
    eng,c,*_ = site
    seed(site)
    fake_http = request.getfixturevalue("fake")
    adm = login("admin")
    ok(adm.put("/api/project",json=dict(name="合成",ai_daily_requests=5,patrol_daily_requests=5,patrol_ai=True)))
    pick = dict(target="C1",refs=[],tools=["progress"],question="进度凭证齐备吗？")
    check = dict(stance="check", basis=["progress"],question="需要补充进度依据吗？")
    merge = dict(decision="verify",priority="progress",question="先查进度依据吗？")
    alt = dict(strategy="section",proposal="能否改用分段组织？",verify="交接条件是否具备？")
    fake_http["script"] = [Resp(200,db.dumps(v)) for v in (pick,check,check,check,merge,alt)]
    ok(eng.post(RUN))
    prev = task(eng)
    assert prev["state"]=="waiting"
    ok(vote(eng,prev,"progress","ineffective","crew",evidence="第1期凭证04-1"))
    ok(eng.post(RUN))
    assert task(eng)["state"]=="review" and len(fake_http["posts"])==5
    tomorrow = date.today()+timedelta(days=1)
    class NewDay(date):
        @classmethod
        def today(cls):
            return tomorrow
    monkeypatch.setattr(request_budget,"date",NewDay)
    monkeypatch.setattr(pool,"date",NewDay)
    ok(eng.post(RUN))
    ok(eng.post(RUN))
    current = task(eng)
    assert current["id"]==prev["id"] and current["state"]=="suggest" and len(fake_http["posts"])==6
    assert active(eng)["id"] == prev["inquiry"]
    usage = db.all_(c,"SELECT * FROM ai_request_usage ORDER BY day")
    assert [(u["requests"],u["patrol"]) for u in usage]==[(5,5),(1,1)]
    print("日界只切换记账时钟",db.dumps(dict(task=current,usage=usage,
          ledger=db.all_(c,"SELECT day,lane,calls,fails,tokens FROM ai_usage"),
          runs=[(r["id"],r["kind"],r["requests"],r["latency_ms"]) for r in ok(adm.get("/api/ai/runs"))[:6]])))


def test_disable_both_during_selection_and_after_first_retry(site, env, request, monkeypatch):
    eng,c,*_ = site
    seed(site)
    fake_http = request.getfixturevalue("fake")
    post = client.httpx.Client.post
    def stop(*args, **kwargs):
        with closing(db.connect()) as local:
            local.execute("UPDATE projects SET config_json=? WHERE id=?", (db.dumps({"patrol_ai":False}),env["project_id"]))
        return post(*args,**kwargs)
    monkeypatch.setattr(client.httpx.Client, "post", stop)
    pick = dict(target="C1",refs=[],tools=["progress"],question="进度凭证齐备吗？")
    fake_http["script"] = [Resp(200,db.dumps(pick))]
    ok(eng.post(RUN))
    assert not active(eng) and len(fake_http["posts"])==1
    assert db.one(c,"SELECT status FROM agent_inquiries")["status"]=="stale"
    assert not db.one(c,"SELECT 1 FROM inquiry_tasks")
    monkeypatch.setattr(client.httpx.Client,"post",post)
    fake_http["pause_on_sleep"]=True
    fake_http["script"] = [Resp(503)]
    import pytest
    with pytest.raises(client.AIError,match="暂停"):
        _call(project_id=env["project_id"])
    assert len(fake_http["posts"])==2
    print("调查中途关闭及重试时全局暂停",db.dumps(request_budget.status(c,env["project_id"])))
