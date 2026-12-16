"""保节点自然追问。所有项目、进度和报价均用本地夹具。"""
from conftest import login
from app import db
from app.services import node_advice, node_inputs
from test_node_transfer import pair, ask, tr, TRIAL, day  # noqa: F401

MAIN = "设备晚到3天，到底是等、借人机，还是改施工顺序？今天谁去核实什么，下次例会怎样判断有效？"
QUOTE = "预算2000元，每人每天50元，每台每天200元，转场费100元"


def quoted(pair):
    first = ask(pair, "M100 这个节点怎么保？设备晚到3天")
    loan = ask(pair, TRIAL, first["history_id"])
    return ask(pair, QUOTE, loan["history_id"])


def test_arrival_input_is_not_an_execution_date():
    for kind, offset, qs in [
        ("on_time", 0, ["设备按原计划进场", "设备不会晚到", "设备没晚到", "设备按计划进场，不用晚到3天",
                         "设备没有晚到，也没有提前到场", "设备如期进场"]),
        ("late", 5, ["设备晚到了5天", "设备晚到了五天", "设备不是晚四天，改到晚五天", "设备晚5天，能按期吗"]),
        ("early", -2, ["设备提前2天到", "设备早了两天进场"]),
        ("pending", None, ["设备到场时间未知", "设备按时到场了吗", "设备不会按时进场", "设备没能按计划进场",
                           "设备晚到3.5天", "设备晚到4小时", "晚到3650天", "设备晚到4个工作日", "晚到3至5天",
                           "设备按期到场或晚到3天", "设备不可能按期进场", "设备晚到半天", "延迟1天半"])]:
        for q in qs:
            a = node_inputs.arrival(node_inputs.normalize(q), dict(kind="late", offset=3))
            assert (a["kind"], a["offset"]) == (kind, offset), q


def test_baseline_clarification_and_early_arrival(pair):
    base = ask(pair, "LOT1护坡节点怎么保住？")
    assert base["node"]["calc"]["slip"] == 0 and "未指定" in base["answer"]
    plain = ask(pair, "LOT1 边坡防护完成节点资源调配")
    assert plain["node"]["calc"]["slip"] == 0 and not tr(plain)["options"]
    early = ask(pair, "M100 设备提前两天到", base["history_id"])["node"]["calc"]
    assert early["arrival"]["expected"] == day(0) and early["delayed"]["start"] == day(2)
    assert "不等于批准" in early["arrival_text"]
    uncertain = ask(pair, "设备按时到场了吗？", base["history_id"])["node"]["calc"]
    assert uncertain["arrival"]["kind"] == "pending" and not uncertain["options"]
    late = ask(pair, "设备晚到了五天", base["history_id"])
    assert late["node"]["calc"]["slip"] == 5
    assert ask(pair, "改成九天呢？", late["history_id"])["node"]["calc"]["slip"] == 9


def test_primary_question_and_ambiguity(pair):
    c, user, iid, _ = pair
    choice = ask(pair, MAIN)
    assert len(choice["choices"]) == 2 and "node" not in choice
    q = choice["choices"][0]
    result = ask(pair, q["ref"]+" "+q["continuation"], choice["history_id"])
    assert result["node"]["milestone_code"] == "M100"
    assert all(k in result["answer"] for k in ("等待","改施工顺序","两队","工程主管","下次例会","全线","借调","实际日产"))
    assert not tr(result)["options"] and tr(result)["sources"][0]["code"] == "D100"
    assert not db.one(c, "SELECT * FROM ai_runs")
    assert not db.one(c, "SELECT * FROM meeting_items")
    h = result["history_id"]
    for question in ("M100 和 M200 哪个要先处理？","M100 和排水交接都要借人吗？","另一个节点呢？","其他工点也要借调呢？"):
        assert len(ask(pair, question, h)["choices"]) == 2
    c.execute("UPDATE activities SET name='排水交接' WHERE code='M100' AND import_id=?", (iid,))
    assert len(ask(pair,"排水交接还要借8天吗？",h)["choices"]) == 2
    assert ask(pair,"M200 排水交接还要借8天吗？",h)["node"]["milestone_code"] == "M200"


def test_switch_and_cancel_do_not_revive_old_terms(pair):
    r = quoted(pair)
    h = r["history_id"]
    for q in ("排水交接还要借8天吗？","换个问题，排水交接也会拖期吗？","M200 借调8天","排水交接呢？"):
        a = ask(pair,q,h)
        assert a["node"]["milestone_code"] == "M200" and a["node"]["calc"]["slip"] == 0
        assert "3300" not in a["answer"] and "2000" not in a["answer"]
    assert tr(ask(pair,"排水交接也只有2000元预算呢？",h))["inputs"]["cost"] == dict(currency="CNY",limit="2000")
    for q in ("现在不借了，就按设备如期进场算一下。","借调取消。","清空全部假设，回到原计划。"):
        a = ask(pair,q,h)
        assert not a["node"]["calc"].get("transfer")
        b = ask(pair,"那设备晚到3天，借8天呢？", a["history_id"])
        assert not tr(b)["options"] and "2000" not in b["answer"]


def test_cost_overrides_and_capacity_reconfirmation(pair):
    h = quoted(pair)["history_id"]
    t = tr(ask(pair,"其余不变，预算加到3500元",h))["options"][0]
    assert t["ok"] and t["cost"]["subtotal"] == "3300" and t["cost"]["limit"] == "3500"
    for update in ("改调3人","改调三人，其余不变","如果只剩3名工人，机具不变，能不能借？"):
        a = ask(pair,update,h)
        assert not tr(a)["options"] and tr(a)["inputs"]["machines"] == 1
        assert "调入段日产" in a["answer"] and "预算2000" in a["answer"]
        b = ask(pair, "调入段日产仍为42米", a["history_id"])
        assert not tr(b)["options"] and "请补充调出段日产" in b["answer"]
        opt = tr(ask(pair,"调出段为24米，其余不变",b["history_id"]))["options"][0]
        assert (opt["people"],opt["days"],opt["cost"]["subtotal"],opt["ok"]) == (3,8,"2900",False)
        assert opt["cost"]["over_by"] == "900"
    assert "over_by" not in t["cost"]
    assert not tr(ask(pair,"调入段日产未知",h))["options"]
    exact = tr(ask(pair,"每人每天改为50.50元，其他不变",h))["options"][0]
    assert exact["cost"]["subtotal"] == "3316.00" and exact["cost"]["over"]
    assert exact["cost"]["over_by"] == "1316.00"
    one = tr(ask(pair,"改借7天，预算不变",h))["options"][0]
    assert one["cost"]["subtotal"] == "2900" and one["delta"] == .2
    skip = ask(pair,"暂时不看价格，改借7天，也能保住节点吗？",h)
    assert "cost_note" not in tr(skip)["options"][0] and not tr(skip)["options"][0]["ok"]
    assert tr(ask(pair,"恢复原报价，预算照旧",skip["history_id"]))["options"][0]["cost"]["over"]
    assert tr(ask(pair,"转场费改为200元",h))["options"][0]["cost"]["subtotal"] == "3400"


def test_unusable_dimensions_do_not_get_rounded_or_ignored(pair):
    h = quoted(pair)["history_id"]
    for s in ("改借8个自然日","借调8天半","改借8周","预算改为6000元/天","每台每天改为90美元","借调0天"):
        assert not tr(ask(pair,s,h))["options"], s
    for unit in ("吨","万米","公里","米/小时","米每小时","方","kg","m³"):
        bad = ask(pair,"调入段日产改为48"+unit+"，调出段为25米",h)
        assert not tr(bad)["options"] and "单位" in bad["answer"]
        assert not tr(ask(pair,"改借8天",bad["history_id"]))["options"]
        assert tr(ask(pair,"调入段日产改为42米/天",bad["history_id"]))["options"]


def test_original_offer_by_owner_is_read_only_and_rechecked(pair):
    c,u,iid,_ = pair
    r = quoted(pair)
    hid = r["history_id"]
    opt = tr(r)["options"][0]
    before = c.total_changes
    saved = node_advice.read_offer(c,u,hid,1)
    assert c.total_changes == before and saved["current"] and saved["reference"] == opt["reference"]
    assert saved["proposal"]["option"]["cost"]["over"] and saved["proposal"]["inputs"]["days"] == 8
    assert saved["proposal"]["option"]["source_code"] == "D100"
    for override in (dict(id=0),dict(project_id=99999),dict(role="eng_sup")):
        assert node_advice.read_offer(c,{**u, **override},hid,1) is None
    assert login("pm").get("/api/my-asks", params={"history_id":hid}).json()["items"][0]["id"] == hid
    c.execute("UPDATE activities SET act_start=? WHERE code='D100'", (day(0),))
    assert not node_advice.read_offer(c,u,hid,1)["current"]
    c.execute("UPDATE p6_imports SET is_current=0 WHERE id=?", (iid,))
    assert not node_advice.read_offer(c,u,hid,1)["current"]
