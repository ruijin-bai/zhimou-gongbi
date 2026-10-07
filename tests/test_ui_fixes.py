"""T-12a UI 低级错误（无主文件车道）。

A 级：
- S-1 统一的加载/出错状态组件 <load-state> 与全局错误兜底（errorHandler、unhandledrejection）：加载失败不白屏、不一直“加载中”；
- F-14 项目经理直达 #/logs、#/week 时显示“不在项目经理的查看范围”；
- AC-6.7 项目经理首页没有任何指向 #/chase 的入口，钉住的问数保留；
- N-2 现场圈点评与接力里的整改复核按 4.4 verify 契约写“AI 建议……”，隐患由人确认闭环之前不出现“已消除”一类肯定说法；
- G-16 tools/role_shots.mjs 必须指定 --base，并拒绝 8600、8601。

前端部分用 node 在 vm 里按 index.html 的顺序加载全部脚本（做法同 _compile_harness.js），fetch 换成桩，直接调组件的
computed / 方法与纯函数，不渲染。
"""
import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

import pytest

from conftest import login
from test_rectify_review import _ai, _dispatched, _finding, _photo, _set_verify

from app import db as dbmod

ROOT = Path(__file__).resolve().parent.parent
STATIC = ROOT / "app" / "static"
NODE = shutil.which("node")

LOADER = r"""
const vm = require('vm'), fs = require('fs'), path = require('path');
const dir = process.argv[2];
const REPLIES = /*REPLIES*/;
const noop = () => {};
const ev = {};
function el() { return { style: {}, setAttribute: noop, appendChild: noop, childNodes: [], children: [], textContent: '', innerHTML: '' }; }
const ctx = { console: { log: noop, warn: noop, error: noop, info: noop, debug: noop }, setTimeout, clearTimeout, setInterval: () => 0, clearInterval: noop,
  navigator: { userAgent: '' }, localStorage: { getItem: () => null, setItem: noop, removeItem: noop }, sessionStorage: { getItem: () => null, setItem: noop, removeItem: noop },
  location: { hash: '', reload: () => { ctx.__reloaded = (ctx.__reloaded || 0) + 1; } }, addEventListener: (t, fn) => { ev[t] = fn; },
  document: { addEventListener: noop, createElement: el, querySelector: () => null, documentElement: { style: {} }, hidden: false },
  fetch: async (url) => {
    const u = String(url).split('?')[0];
    if (!(u in REPLIES)) return { status: 401, ok: false, json: async () => ({ detail: '请先登录' }) };
    return { status: 200, ok: true, json: async () => REPLIES[u] };
  } };
ctx.window = ctx; ctx.self = ctx; ctx.__ev = ev;
for (const n of ['Image', 'FormData', 'Blob', 'File', 'XMLHttpRequest', 'MediaRecorder', 'ResizeObserver', 'IntersectionObserver', 'HTMLElement', 'Element', 'Event', 'CustomEvent']) ctx[n] = function () {};
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(path.join(dir, 'vendor/vue.global.prod.js'), 'utf8'), ctx);
const order = fs.readFileSync(path.join(dir, 'index.html'), 'utf8').match(/\/static\/[\w.\/-]+\.js/g).filter((x) => !x.includes('vendor'));
let src = '';
for (const f of order) src += fs.readFileSync(path.join(dir, f.replace(/^\/static\//, '')), 'utf8') + '\n;';
ctx.__done = (o) => process.stdout.write(JSON.stringify(o === undefined ? null : o), () => process.exit(0));
src += `\n;(async () => { await new Promise((r) => setTimeout(r, 30)); return await (async () => {\n/*SNIPPET*/\n})(); })()
  .then((o) => __done(o)).catch((e) => __done({ __err: String((e && e.stack) || e) }));`;
vm.runInContext(src, ctx);
"""


def run_js(snippet: str, replies: dict | None = None):
    if not NODE:
        pytest.skip("没有 node，跳过前端校验")
    h = Path(tempfile.mkdtemp(prefix="zb_ui_")) / "ui_fix_harness.js"
    h.write_text(LOADER.replace("/*REPLIES*/", json.dumps(replies or {}, ensure_ascii=False)).replace("/*SNIPPET*/", snippet), encoding="utf-8")
    r = subprocess.run([NODE, str(h), str(STATIC)], capture_output=True, text=True, encoding="utf-8", timeout=90)
    assert r.returncode == 0, r.stderr[:800]
    out = json.loads(r.stdout)
    assert not (isinstance(out, dict) and "__err" in out), out
    return out


def read(n):
    return (STATIC / n).read_text(encoding="utf-8")


# ============================================================================ S-1 加载与出错状态

def test_load_state_component_is_global_and_explains_errors():
    main = read("main.js")
    assert 'app.component("load-state", LoadState)' in main
    out = run_js(r"""
      const off = new Error('网络不可用，请检查网络后重试'); off.offline = true;
      const e500 = new Error('请求失败（500）'); e500.status = 500;
      const e404 = new Error('隐患不存在'); e404.status = 404;
      const r = (error) => LoadState.computed.reason.call({ error });
      Vue.compile(LoadState.template, { onError: (e) => { throw e; } });
      return { off: r(off), e500: r(e500), e404: r(e404), str: r('自定义原因'), none: r(null), props: Object.keys(LoadState.props),
               tpl: LoadState.template, errText: typeof errText };
    """)
    assert "信号" in out["off"] or "网络" in out["off"]
    assert "服务器" in out["e500"] and "500" in out["e500"]
    assert out["e404"] == "隐患不存在"           # 后端给了具体原因就照写
    assert out["str"] == "自定义原因" and out["none"] == ""
    assert {"loading", "error"} <= set(out["props"]) and out["errText"] == "function"
    # 出错时有可读原因和“重试”，优先于“加载中”；都没有时渲染默认插槽
    tpl = out["tpl"]
    assert "重试" in tpl and "加载中" in tpl and "<slot" in tpl
    assert tpl.index('v-if="error"') < tpl.index('v-else-if="loading"')


def test_load_state_retry_calls_handler_or_reloads():
    out = run_js(r"""
      let n = 0;
      LoadState.methods.retry.call({ onRetry: () => { n++; } });
      LoadState.methods.retry.call({ onRetry: undefined });
      return { n, reloaded: __reloaded || 0 };
    """)
    assert out == {"n": 1, "reloaded": 1}


def test_global_error_handler_shows_reason_instead_of_blank_page():
    main = read("main.js")
    assert "installErrorHandling(app)" in main
    out = run_js(r"""
      const app = { config: {} };
      installErrorHandling(app);
      const res = {};
      // 0 未登录（登录页）时不提示
      app.config.errorHandler(new Error('x'), null, 'https://vuejs.org/error-reference/#runtime-m');
      res.loggedOut = PAGE.err;
      store.me = { user: { role: 'tech', name: 'x' }, project: { features: {} } };
      // 1 生命周期里加载失败（如事项详情 mounted 里 GET 失败）：页面顶部给出原因和“重试”
      const e1 = new Error('隐患不存在'); e1.status = 404;
      app.config.errorHandler(e1, null, 'https://vuejs.org/error-reference/#runtime-m');
      res.hook = PAGE.err;
      // 2 重试：清掉错误并重新打开本页（routeKey 变化）
      const k0 = Root.computed.routeKey.call({});
      Root.methods.retryPage.call({});
      res.retried = { err: PAGE.err, changed: Root.computed.routeKey.call({}) !== k0 };
      // 3 没接住的 promise 失败（各页 mounted 里 this.load() 不 await）同样兜底
      const off = new Error('网络不可用'); off.offline = true;
      let prevented = false;
      __ev.unhandledrejection({ reason: off, preventDefault() { prevented = true; } });
      res.rej = PAGE.err; res.prevented = prevented;
      // 4 按钮点击出错（runtime-5/6）只弹提示，不占页面
      PAGE.err = null;
      const e2 = new Error('保存失败'); e2.status = 400;
      app.config.errorHandler(e2, null, 'https://vuejs.org/error-reference/#runtime-5');
      res.click = { err: PAGE.err, toast: store.toast && store.toast.msg };
      // 5 401 已经回登录页，不再提示
      const e401 = new Error('请先登录'); e401.status = 401;
      app.config.errorHandler(e401, null, 'https://vuejs.org/error-reference/#runtime-m');
      res.unauth = PAGE.err;
      // 6 换页清掉上一页的错误
      PAGE.err = '旧错误'; store.route = { name: 'circle', params: {} };
      await Vue.nextTick(); await new Promise((r) => setTimeout(r, 0));
      res.routeCleared = PAGE.err;
      return res;
    """)
    assert out["loggedOut"] is None
    assert out["hook"] == "隐患不存在"
    assert out["retried"] == {"err": None, "changed": True}
    assert "网络" in out["rej"] or "信号" in out["rej"]
    assert out["prevented"] is True
    assert out["click"] == {"err": None, "toast": "保存失败"}
    assert out["unauth"] is None
    assert out["routeCleared"] is None


def test_root_template_has_page_error_banner_and_keeps_invariants():
    main = read("main.js")
    tpl = main[main.index("template: `"):main.index("data: () =>")]
    # 页面级兜底就在 <main> 里、页面组件之前，复用 load-state
    m = tpl[tpl.index("<main"):tpl.index("</main>")]
    assert re.search(r'<load-state[^>]*:error="page\.err"[^>]*@retry="retryPage"', m)
    assert m.index("page.err") < m.index("<circle-feed")
    assert main.count("hubbar") == 1


# ============================================================================ F-14 项目经理口径的路由拦截

def test_pm_out_of_scope_routes():
    out = run_js(r"""
      const f = (role, name) => pmOutOfScope(role, name);
      return { pm: ['logs', 'week', 'capture', 'manual'].map((n) => f('manager', n)),
               pmOk: ['work', 'log', 'circle', 'progress', 'safety', 'quality', 'reports', 'finding', 'alert'].map((n) => f('manager', n)),
               others: ['eng_sup', 'tech', 'safety_sup', 'leader'].map((r) => f(r, 'logs') || f(r, 'week')),
               rootPm: Root.computed.outOfScope.call({ role: 'manager', r: { name: 'week', params: {} } }),
               rootEng: Root.computed.outOfScope.call({ role: 'eng_sup', r: { name: 'logs', params: {} } }) };
    """)
    assert out["pm"] == [True] * 4
    assert out["pmOk"] == [False] * 9          # 日志详情（周报引用、现场圈链接）仍可打开，字段由后端裁剪
    assert out["others"] == [False] * 4
    assert out["rootPm"] is True and out["rootEng"] is False


def test_pm_out_of_scope_branch_comes_first_and_is_plain():
    main = read("main.js")
    tpl = main[main.index("<main"):main.index("</main>")]
    i = tpl.index('v-if="outOfScope"')
    assert i < tpl.index("<log-list") and i < tpl.index("<tech-log") and i < tpl.index("<circle-feed")
    tag = tpl[tpl.rfind("<", 0, i):tpl.index(">", i)]
    assert "不在项目经理的查看范围" in tag
    for w in ("填报", "缺报", "没记录", "数据审核", "确认率", "产值"):
        assert w not in tag, w
    # 页面组件改成同一条 v-if 链，被拦截时一个都不渲染
    assert '<circle-feed v-else-if="r.name === \'circle\'"' in tpl


# ============================================================================ AC-6.7 项目经理首页没有催办台入口

NUDGE_REPLIES = {
    "/api/nudge/today": {"enabled": True, "objects": 3, "persons": 2, "escalated_n": 1, "deferred_quiet": 0, "deferred_cap": 0},
    "/api/nudge/pins": [{"id": 7, "question": "本周 3# 墩进度怎样", "last_run_at": "2026-10-07T08:00", "last_error": "",
                         "answer": {"answer": "按计划推进 [L12]", "refs": ["L12"]}}],
}


def _feed_for(role):
    return run_js(r"""
      store.me = { user: { role: '%s', name: 'x' }, project: { features: {} } };
      const items = await nudgeFeedItems();
      const home = { manager: 'work', eng_sup: 'eng', safety_sup: 'sdash' }['%s'];
      const all = await EXT.collect(home);
      return { items, all };
    """ % (role, role), NUDGE_REPLIES)


def test_pm_home_has_no_chase_entry_but_keeps_pins():
    out = _feed_for("manager")
    blob = json.dumps(out, ensure_ascii=False)
    assert "chase" not in blob and "催办台" not in blob and "催办Agent" not in blob
    assert [i["agent"] for i in out["items"]] == ["问工笔"] and out["items"][0]["title"] == "本周 3# 墩进度怎样"
    assert [a["label"] for a in out["items"][0]["actions"]][0] == "刷新"


def test_supervisors_still_reach_chase_desk():
    out = _feed_for("eng_sup")
    chase = [i for i in out["items"] if i["agent"] == "催办Agent"]
    assert chase and chase[0]["actions"] == [{"label": "催办台", "route": "chase"}]


# ============================================================================ N-2 现场圈点评与接力的整改复核口径

AFFIRM = re.compile(r"已(?:确认)?消除|已闭环|整改到位")


def _rect_key(tech, mid):
    key = f"rect:{mid}"
    assert any(p["key"] == key for p in tech.get("/api/feed?limit=50").json()["posts"])
    return key


def _relay_safety(c, key):
    steps = c.get(f"/api/circle/relay?key={key}").json()["steps"]
    return [s["text"] for s in steps if s["agent"] == "safety"]


def _safety_comment(c, key):
    c.post("/api/circle/review", json={"keys": [key]})
    post = next(p for p in c.get("/api/feed?limit=50").json()["posts"] if p["key"] == key)
    return next(x for x in post["comments"] if x.get("agent") and x["agent"]["view"] == "safety")


def test_rectify_review_is_ai_suggestion_until_human_closes(env):
    tech, ss, fid = _dispatched(env)
    m = _photo(tech)
    assert tech.post(f"/api/findings/{fid}/rectify", json={"media_id": m["id"]}).status_code == 200
    key = _rect_key(tech, m["id"])
    # 接力：AI 结论只是建议
    texts = _relay_safety(ss, key)
    assert any("AI 建议：已消除，待安全主管确认" in t for t in texts), texts
    assert not any("已确认消除" in t or "复核未通过" in t for t in texts)
    # 点评：正文与依据都不出现肯定说法
    c = _safety_comment(ss, key)
    blob = c["text"] + " ".join(e["text"] for e in c["agent"]["evidence"])
    assert "AI 建议：已消除，待安全主管确认" in blob
    for s in re.split(r"[。！？\n；]", blob):
        assert not (AFFIRM.search(s) and not re.search("建议|待", s)), s
    assert not c["agent"]["stale"]
    # 安全主管确认闭环之后才写“已闭环（谁确认）”
    assert ss.post(f"/api/findings/{fid}/status", json={"status": "resolved"}).status_code == 200
    assert any("已闭环（安全主管确认）" in t for t in _relay_safety(ss, key))


def test_relay_shows_pending_failed_and_returned_states(env, monkeypatch):
    tech, ss, fid = _dispatched(env)
    _ai(monkeypatch, verdict={"resolved": False, "same_scene": True, "reason": "临边仍无防护", "remaining": "临边防护缺失"})
    m = _photo(tech)
    assert tech.post(f"/api/findings/{fid}/rectify", json={"media_id": m["id"]}).status_code == 200
    key = _rect_key(tech, m["id"])
    texts = _relay_safety(ss, key)
    assert any("AI 建议：仍存在临边防护缺失" in t for t in texts)
    assert not any("识别中" in t for t in texts), texts          # 整改照片不做隐患识别，不再挂一条永远的“识别中”
    _set_verify(fid, state="failed", suggest=None)
    assert any("AI 复核失败，待人工复核" in t for t in _relay_safety(ss, key))
    _set_verify(fid, state="pending")
    assert any("AI 复核中" in t for t in _relay_safety(ss, key))
    # 安全主管退回重改：不再写“待安全主管确认”
    assert ss.post(f"/api/findings/{fid}/status", json={"status": "open", "note": "防护栏高度不够"}).status_code == 200
    texts = _relay_safety(ss, key)
    assert any("安全主管已退回重改" in t for t in texts) and not any("待安全主管确认" in t for t in texts)


def test_ai_comment_claiming_closure_falls_back_to_template(env, monkeypatch):
    from app.ai import client
    tech, ss, fid = _dispatched(env)
    m = _photo(tech)
    assert tech.post(f"/api/findings/{fid}/rectify", json={"media_id": m["id"]}).status_code == 200
    orig = client.call_json

    def bad(kind, **kw):
        if kind == "feed.comment":
            kw["mock"] = lambda: {"comments": [{"view": "safety", "text": "整改到位，隐患已消除，辛苦了"}]}
        return orig(kind, **kw)
    monkeypatch.setattr("app.services.feed_agents.call_json", bad)
    c = _safety_comment(ss, _rect_key(tech, m["id"]))
    assert c["agent"]["source"] == "rule" and "隐患已消除" not in c["text"] and "AI 建议" in c["text"]


def test_cached_closure_comment_is_marked_stale_until_closed(env):
    """早先生成的点评（T-13 之前）里写着“已确认消除”：隐患还没人确认闭环时按当前事实判为过时，依据改写为当前的 AI 建议。"""
    tech, ss, fid = _dispatched(env)
    m = _photo(tech)
    assert tech.post(f"/api/findings/{fid}/rectify", json={"media_id": m["id"]}).status_code == 200
    key = _rect_key(tech, m["id"])
    conn = dbmod.connect()
    try:
        conn.execute("INSERT INTO feed_agent_notes (project_id, post_key, perspective, text, evidence_json, source, ai_run_id, audience, created_at) VALUES (?,?,?,?,?,?,?,?,?)",
                     (env["project_id"], key, "safety", "整改照片复核通过，隐患已确认消除。",
                      dbmod.dumps([{"text": "这张整改照片经安全Agent 复核：已确认消除", "ref": {"type": "finding", "id": fid, "label": f"隐患 #{fid}"}}]),
                      "ai", None, "all", dbmod.now_iso()))
    finally:
        conn.close()
    c = _safety_comment(ss, key)
    assert c["agent"]["stale"] and c["agent"]["stale_reasons"]
    ev = " ".join(e["text"] for e in c["agent"]["evidence"])
    assert "已确认消除" not in ev and "AI 建议：已消除，待安全主管确认" in ev
    # 人确认闭环之后，原点评不再算过时
    assert ss.post(f"/api/findings/{fid}/status", json={"status": "resolved"}).status_code == 200
    assert _finding(fid)["status"] == "resolved"
    c = _safety_comment(ss, key)
    assert not c["agent"]["stale"]


# ============================================================================ G-16 role_shots 守卫

def _shots(*args):
    if not NODE:
        pytest.skip("没有 node")
    return subprocess.run([NODE, str(ROOT / "tools" / "role_shots.mjs"), *args], capture_output=True, text=True, encoding="utf-8", timeout=30, cwd=str(ROOT))


@pytest.mark.parametrize("args", [[], ["tech"], ["--base"], ["--base", "http://localhost:8600"], ["tech", "--base", "http://127.0.0.1:8601/"],
                                  ["--base", "http://localhost:8600/#/work"], ["--base", "not a url"]])
def test_role_shots_requires_base_and_refuses_business_ports(args):
    r = _shots(*args)
    assert r.returncode != 0
    assert "--base" in r.stderr or "8600" in r.stderr or "8601" in r.stderr, r.stderr


def test_role_shots_cdp_port_is_configurable():
    src = (ROOT / "tools" / "role_shots.mjs").read_text(encoding="utf-8")
    assert '"--cdp-port"' in src and 'opt("--base", "http' not in src     # 不再有默认目标
    r = _shots("--base", "http://localhost:8612", "--cdp-port", "abc")
    assert r.returncode != 0 and "--cdp-port" in r.stderr
