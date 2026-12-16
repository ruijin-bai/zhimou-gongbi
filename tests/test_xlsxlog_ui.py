"""Excel 日报录入。用合成预览数据运行真实 Vue 组件，网络请求仅由内存桩接收。"""
from test_ui_fixes import run_js


SETUP = r"""
const C = XlsxImportPage;
// Node 桩没有 HTML 实体解析器，模板表达式中的 && 按原样保留。
for (const c of [C, XlActivity]) Vue.compile(c.template, {decodeEntities:s=>s, onError(e) { throw e; }});
const ui = Object.assign(C.data(), C.methods, {today: () => "2026-12-16"});
for (const [key, fn] of Object.entries(C.computed)) Object.defineProperty(ui, key, {get:fn.bind(ui)});
const A = {code:"A", name:"填砂 CH1+000-CH1+060", unit:"m", score:8};
const B = {code:"B", name:"填砂 CH1+060-CH1+100", unit:"m", score:8};
const row = (i, x={}) => ({i, excel_row:i+13, unit:"m", daily:100, allowed_codes:["A"], candidates:[A], ...x});
const open = (rows, extra={}) => ui.apply({
  import_id:7, parsed:{date:"2026-12-10", rows}, activities:[A,B], ...extra
});
const single = row(0);
const cross = row(0,{allowed_codes:[], candidates:[], review_reason:"跨段"});
const s1 = {activity_code:"A", location:"CH1+000-CH1+060", qty:60, unit:"m", evidence:"测量单 9-1"};
const s2 = {activity_code:"B", location:"CH1+060-CH1+100", qty:40, unit:"m", evidence:"测量单 9-2"};
"""


def test_suggestions_zero_blank_invalid_conflict_and_explicit_skip():
    out = run_js(SETUP + r"""
      const rows = [row(0,{daily:0,raw_daily:"0"}),row(1,{daily:null,raw_daily:""}),
        row(2,{daily:null,raw_daily:"约3"}),row(3),row(4,{allowed_codes:[]}),row(5,{review_reason:"需核实"}),
        row(6,{candidates:[A,B]}),row(7,{unit:""}),row(8,{daily:0})];
      open(rows);
      ui.choose(rows[8],"skip"); ui.suggestAll(); ui.suggestAll();
      return {choices:rows.map(r=>ui.decision(r)), shown:rows.slice(0,3).map(r=>ui.rawDaily(r)), ready:ui.ready,
              allowed:rows.slice(0,3).map(r=>ui.canChoose(r,"p6")), splitZero:ui.canChoose(rows[0],"split")};
    """)
    assert [x["action"] for x in out["choices"]] == ["p6", "text", "text", "p6", "text", "text", "text", "text", "skip"]
    assert out["choices"][0]["qty"] == 0 and out["choices"][0]["activity_code"] == "A"
    assert out["ready"] and out["allowed"] == [True, False, False] and not out["splitZero"]
    assert out["shown"] == ["0（明示零）", "未填", "约3（无法计量）"]
    assert all("qty" not in q for q in out["choices"] if q["action"] != "p6")


def test_manual_adjustment_requires_reason_and_original_bound():
    out = run_js(SETUP + r"""
      open([single]); ui.suggestAll();
      const x = ui.dec[0], ready = [];
      for (const q of [100, 110, -1, "", 60]) { x.qty = q; ready.push(ui.ready); }
      x.reason = "测量单 10"; ready.push(ui.ready);
      const saved = ui.decision(single);
      x.activity_code = "B"; ready.push(ui.ready);
      return {ready,saved};
    """)
    assert out["ready"] == [True, False, False, False, False, True, False]
    assert out["saved"] == {"i": 0, "action": "p6", "activity_code": "A", "qty": 60, "reason": "测量单 10"}


def test_split_manual_partial_full_invalid_and_restore():
    out = run_js(SETUP + r"""
      open([cross]); ui.choose(cross,"p6"); const blocked = !ui.dec[0].action;
      ui.choose(cross,"split"); const ss = ui.dec[0].segments;
      const initial = [ss.length, ss[0].qty, ui.ready, ui.firstRow];
      Object.assign(ss[0],s1); const partial = [ui.ready, ui.balance(cross)];
      ui.addSegment(cross); const blank = ss[1].qty;
      const invalid = [];
      for (const bad of [{qty:50},{qty:0},{qty:""},{activity_code:"X"},{unit:"m²"},{evidence:" "},{evidence:"待核"},{location:" ch1+000-ch1+060 "}]) {
        Object.assign(ss[1],s2,bad); invalid.push(ui.ready);
      }
      Object.assign(ss[1],s2); ui.suggestAll();
      const full = [ui.ready, ui.balance(cross), ui.decision(cross)];
      ui.choose(cross,"text"); const asText = ui.decision(cross);
      ui.choose(cross,"split"); ss.splice(1,1);
      return {blocked,initial,partial,blank,invalid,full,asText,afterDelete:ui.decision(cross)};
    """)
    assert out["blocked"] and out["initial"] == [1, "", False, 13] and out["blank"] == ""
    assert out["partial"] == [True, "已填 60m · 待核 40m"]
    assert out["invalid"] == [False] * 8
    assert out["full"][:2] == [True, "已填 100m · 待核 0m"]
    segments = out["full"][2]["segments"]
    assert [s["activity_code"] for s in segments] == ["A", "B"]
    assert all(set(s) == {"activity_code", "location", "qty", "unit", "evidence"} for s in segments)
    assert out["asText"] == {"i": 0, "action": "text"}
    assert out["afterDelete"] == {"i": 0, "action": "split", "segments": segments[:1]}


def test_revision_on_return_only_date_freeze_retry_and_double_click():
    out = run_js(SETUP + r"""
      const original = {confirmed_at:"2026-12-11", log_date:"2026-12-11", log_id:4, revision:6, can_revise:true,
        keep:{staff:false}, decisions:[{i:0,action:"split",segments:[s1]}]};
      const states = [];
      for (const [status,flag] of [["submitted",true],["approved",true],["draft",false],["draft",true],["returned",true]]) {
        open([cross], {...original, day_log:{status},can_revise:flag}); states.push([ui.readonly, ui.ready]);
      }
      const day = ui.day; ui.day = "2026-12-12"; const changed = ui.ready; ui.day = day;
      ui.addSegment(cross); Object.assign(ui.dec[0].segments[1],s2);
      const calls = [];
      window.fetch = async (url, opts) => {
        calls.push([url,JSON.parse(opts.body)]);
        if (calls.length === 1) return {status:409,ok:false,json:async()=>({detail:"第 13 行已变更，请核对"})};
        return {status:200,ok:true,json:async()=>({log_id:4})};
      };
      await Promise.all([ui.confirmIt(),ui.confirmIt()]);
      const failed = [ui.saveError, ui.ready, ui.dec[0].segments[1].evidence];
      await ui.confirmIt();
      return {states, day, changed, calls, failed, url:location.hash};
    """)
    assert out["states"] == [[True, False]] * 3 + [[False, True]] * 2
    assert out["day"] == "2026-12-11" and not out["changed"]
    assert len(out["calls"]) == 2 and out["calls"][0] == out["calls"][1]
    assert out["failed"] == ["第 13 行已变更，请核对", True, "测量单 9-2"]
    endpoint, body = out["calls"][0]
    assert endpoint == "/api/logs/xlsx/7/confirm" and body["revision"] == 6 and not body["keep"]["staff"]
    assert body["log_date"] == out["day"] and out["url"] == "#/log?id=4"
    assert [x["qty"] for x in body["decisions"][0]["segments"]] == [60, 40]


def test_confirm_zero_open_original_return_and_refresh_revision():
    out = run_js(SETUP + r"""
      const zero = row(0,{daily:0,raw_daily:"0"}), day = "2026-12-10", calls = [];
      const fresh = {import_id:7, parsed:{date:day,rows:[zero]}, activities:[A]};
      let saved;
      window.fetch = async (url, opts) => {
        calls.push([opts.method,url]);
        if (opts.method === "GET") return {ok:true,status:200,json:async()=>({
          ...fresh, day_log:{status:"returned"},log_id:15,log_date:day,confirmed_at:day,can_revise:true,revision:8,
          decisions:saved.decisions,keep:saved.keep
        })};
        saved = JSON.parse(opts.body);
        return {ok:true,status:200,json:async()=>({log_id:15})};
      };
      ui.apply(fresh); ui.suggestAll();
      Object.assign(ui.dec[0],{qty:1,reason:"不允许从零改成正量"});
      await ui.confirmIt(); const rejected = calls.length === 0;
      ui.dec[0].qty = 0; await ui.confirmIt(); const link = location.hash;
      const first = saved;
      store.route = {name:"xlsx", params:{id:"7"}};
      await C.mounted.call(ui);
      const afterOpen = [ui.ready,ui.day,ui.dec[0].qty];
      await ui.confirmIt();
      return {rejected,first,link,afterOpen,calls,saved};
    """)
    assert out["rejected"] and out["link"] == "#/log?id=15" and "revision" not in out["first"]
    assert out["afterOpen"] == [True, "2026-12-10", 0]
    assert out["calls"] == [["POST", "/api/logs/xlsx/7/confirm"], ["GET", "/api/logs/xlsx/7"],
                            ["POST", "/api/logs/xlsx/7/confirm"]]
    assert out["saved"]["revision"] == 8 and out["saved"]["decisions"] == out["first"]["decisions"]
