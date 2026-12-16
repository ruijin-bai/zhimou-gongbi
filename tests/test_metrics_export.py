"""成效导出契约，全部为离线构造的汇总值。"""
import csv
import io
from codecs import BOM_UTF8
from copy import deepcopy

import pytest

from app.services.metrics_export import render


def _sample():
    agent = dict(key="scribe", name="现场记录", calls=5, repaired=0, regen=1, degraded=0,
                 success=dict(k=4, n=5, rate=.8), adoption=dict(k=4, n=5, rate=.8),
                 rejection=dict(k=1, n=5, rate=.2), reasons=[dict(text="隐私原因")])
    ops = dict(
        daily_log=dict(cadence="day", submitted=5, manual_submitted=3, notes=6,
                       week_minutes=dict(n=3, median=1), manual_minutes=dict(n=3, median=10),
                       note_seconds=dict(n=0, median=None), baseline_week_minutes=10, time_saving=.9,
                       on_time_rate=.8, on_time_count=4, adopted_rate=.8, adopted_count=4,
                       edit_ratio=dict(n=5, median=0)),
        usage=dict(active_users=2, photos=0),
        reports=dict(count=3, gen_seconds=dict(n=1, median=15)),
        alerts=dict(total=7, confirmed=3, false_alarm=1, feedback_precision=.75,
                    data_gaps_now=None, data_gaps_history=2, replay_excluded=2),
        ai_adoption=dict(simulation=False, agents=[agent]),
    )
    return dict(**deepcopy(ops), operations=ops, project_id=19, as_of="2026-12-16T12:00:00+01:00",
                sources=[dict(label="调用", total=5, field=4, historical=0, trial=0, mock=1,
                              simulation=0, unknown=0, rule=0, manual=0)],
                baselines=[dict(who="隐私姓名")], ai_runs=[dict(input_meta_json="隐私正文")])


def _rows(summary):
    content = render(summary)
    assert content.startswith(BOM_UTF8)
    text = content.decode("utf-8-sig")
    assert "隐私" not in text
    reader = csv.DictReader(io.StringIO(text))
    rows = list(reader)
    assert all(None not in row and None not in row.values() and row["项目编号"] == "19" for row in rows)
    return {r["指标"]: r for r in rows}


def test_mixed_samples_do_not_create_rates_or_hide_totals():
    m = _sample()
    m["daily_log"].update(time_saving=None, week_minutes=dict(n=0, median=None))
    m["reports"]["gen_seconds"] = dict(n=0, median=None)
    m["ai_adoption"]["agents"][0].update(calls=4, success=dict(k=3, n=4, rate=None),
                                        adoption=dict(k=3, n=4, rate=None), rejection=dict(k=1, n=4, rate=None))
    rows = _rows(m)
    assert rows["报表总量"]["运营总量或中位数"] == "3"
    t = rows["生成用时"]
    assert (t["运营总量或中位数"], t["运营分母或样本数"], t["合格实测值"], t["实测分母或样本数"]) == ("15", "1", "—", "0")
    for key in ("成功率", "采纳率"):
        r = rows[key]
        assert (r["运营分子"], r["运营分母或样本数"], r["运营总量或中位数"]) == ("4", "5", "—")
        assert (r["实测分子"], r["实测分母或样本数"], r["合格实测值"]) == ("3", "4", "—")
    assert rows["调用 · 离线模拟"]["运营总量或中位数"] == "1"
    assert rows["调用 · 来源未知"]["运营总量或中位数"] == "0"
    assert rows["记录耗时节省比例"]["合格实测值"] == rows["记录耗时节省比例"]["运营总量或中位数"] == "—"


def test_verified_samples_and_zero_duration():
    m = _sample()
    m["reports"]["gen_seconds"] = dict(n=1, median=0)
    m["operations"]["reports"]["gen_seconds"] = dict(n=1, median=0)
    rows = _rows(m)
    assert rows["生成用时"]["合格实测值"] == rows["生成用时"]["运营总量或中位数"] == "0"
    assert rows["随手记录入耗时"]["合格实测值"] == "—"
    assert rows["记录耗时节省比例"]["合格实测值"] == "90%"
    for label in ("按时确认率", "草稿采纳率", "成功率", "采纳率"):
        assert rows[label]["合格实测值"] == "80%" and rows[label]["实测分子"] == "4"
    assert rows["草稿修改率中位数"]["合格实测值"] == "0%"
    assert rows["规则预警反馈命中率"]["合格实测值"] == "—"
    assert rows["规则预警反馈命中率"]["实测分母或样本数"] == "4"
    assert rows["实际成本"]["合格实测值"] == rows["净节时"]["合格实测值"] == "—"


def test_weekly_comparison_and_confirmed_only():
    m = _sample()
    for group in (m, m["operations"]):
        group["daily_log"].update(cadence="week", workdays_per_week=6, baseline_week_minutes=60,
                                  week_minutes=dict(n=3, median=72), time_saving=-.2)
        group["ai_adoption"]["agents"][0]["confirm_only"] = [dict(label="提出与确认", done=4, offered=5)]
    rows = _rows(m)
    assert rows["原方式每周耗时"]["合格实测值"] == "60"
    assert rows["记录耗时节省比例"]["合格实测值"] == "-20%"
    assert rows["提出与确认"]["合格实测值"] == "—"
    assert (rows["提出与确认"]["实测分子"], rows["提出与确认"]["实测分母或样本数"]) == ("4", "5")


def test_simulated_project_keeps_operations_only():
    m = _sample()
    m["ai_adoption"]["simulation"] = True
    rows = _rows(m)
    assert rows["调用"]["运营总量或中位数"] == "5"
    for row in rows.values():
        assert "仿真项目" in row["项目属性"]
        assert row["实测分子"] == row["实测分母或样本数"] == row["合格实测值"] == "—"


@pytest.mark.parametrize("prefix", ["=", " +", "\t@", "\r\n-", "\ufeff=", "＝"])
def test_formula_like_labels_are_text(prefix):
    m = _sample()
    m["operations"]["ai_adoption"]["agents"][0]["name"] = prefix + 'SUM(1,2)"'
    rows = _rows(m)
    assert rows["调用"]["分组"].startswith("'")
    assert rows["调用"]["分组"].endswith('SUM(1,2)"')
