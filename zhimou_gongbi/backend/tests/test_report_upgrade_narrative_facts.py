"""Frozen historical value/physical grounding, no model calls or business writes."""
import copy
from datetime import date, datetime
from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.ai.factory import AIServiceUnavailable
from app.core.exceptions import ValidationException
from app.services.report_ledger_service import content_digest
from app.services.report_narrative_evidence_service import build_context, validate_claims, grounding, evaluate
from app.services.report_upgrade_narrative_facts import VALUE_SOURCE


def report_fixture(*, partial=False, physical=True):
    project = str(uuid4())
    scope = dict(project_id=project, workpoint_id=None, start_date="2026-09-28", as_of="2026-10-04", fact_cutoff="2026-10-05T08:00:00")
    value = dict(version="value-report-v1", value_basis=VALUE_SOURCE, scope=scope.copy(), opening_ids=[str(uuid4())],
        opening_cutoff_date="2026-10-02", data_gaps=[], cost=None, payment=None, client_certification=None,
        period={"state": "partial" if partial else "known", "amounts": [{"amount": None if partial else "1200.00",
            "known_subtotal": "1200.00", "currency": "USD", "missing_amount_records": 1 if partial else 0}]},
        annual={"amounts": [{"amount": "15882066.02", "known_subtotal": "15882066.02", "currency": "USD", "missing_amount_records": 0}]},
        cumulative={"amounts": [{"amount": "16209604.44", "known_subtotal": "16209604.44", "currency": "USD", "missing_amount_records": 0}]})
    value["content_sha256"] = content_digest(value)
    progress = dict(project_id=project, scope_key="project", as_of=scope["as_of"], fact_cutoff=scope["fact_cutoff"]+"Z",
        basis_kind="physical_work", rules_version="physical-progress-v1", level="L2" if physical else "L0",
        actual_percent="64" if physical else None, planned_percent="78" if physical else None, gap_pp="-14" if physical else None,
        comparison_actual_percent="64" if physical else None, known_subscope_percent="64" if physical else None,
        coverage_percent="100" if physical else None, comparison_as_of="2026-10-04", comparison_basis="exact_confirmed_plan_date",
        plan_source_refs=["合成已确认计划点"], data_gaps=[] if physical else ["physical_weight_basis_missing"],
        basis=dict(id=str(uuid4()), project_id=project, scope_key="project", scope_name="合成施工范围", scope_kind="project",
            version_number=1, baseline_ref="合成PB1", data_date="2026-09-01", source_ref="合成确认记录") if physical else None)
    ledger = dict(scope=scope, records=[], task_configuration={}, value_report=value, physical_progress=progress)
    ledger["content_sha256"] = content_digest(ledger)
    return SimpleNamespace(id=uuid4(), project_id=project, workpoint_id=None, revision_number=1, as_of=date(2026,10,4),
        fact_cutoff=datetime(2026,10,5,8), ledger_snapshot=ledger)


def claims_for(context, roles):
    return {"claims": [{"section": "summary", "kind": "fact", "text": "", "fact_ids": [],
        "measurement_ids": [row["measurement_id"] for row in context["measurements"] if row["role"] in roles]}]}


def test_frozen_value_keeps_year_opening_separate_and_physical_dates_versions():
    report = report_fixture()
    context = build_context(report,"2026-W40")
    original = copy.deepcopy(report.ledger_snapshot)
    result = validate_claims(claims_for(context,{"internal_value","physical_actual_percent","physical_planned_percent","physical_gap_pp"}),context)
    assert "本年度项目范围内部产值15882066.02USD" in result["summary"]
    assert "项目开累项目范围内部产值16209604.44USD" in result["summary"]
    assert "本期项目范围内部产值1200.00USD" in result["summary"]
    assert "物理实际进度64%" in result["summary"] and "权威计划进度78%" in result["summary"] and "物理偏差-14pp" in result["summary"]
    assert "版本1，截至2026-10-04" in result["summary"]
    assert all("source_sha256" in ref for claim in result["claims"] for ref in claim["references"])
    result["grounding"] = grounding(context)
    assert evaluate(result, context, source_verdict="intact")["grounding"]["can_apply"]
    assert report.ledger_snapshot == original


def test_unknown_complete_amount_only_known_subtotal_and_no_physical_gate():
    context = build_context(report_fixture(partial=True,physical=False),"2026-W40")
    assert not [r for r in context["measurements"] if r["role"].startswith("physical_")]
    result = validate_claims(claims_for(context,{"internal_value","internal_value_known_subtotal"}),context)
    assert "已知小计1200.00USD" in result["summary"] and "完整产值未知" in result["summary"]
    assert "项目开累" in result["summary"]
    for row in context["measurements"]:
        if row["period"] == "period": assert row["role"] == "internal_value_known_subtotal"
    # Unknown placeholders do not become an asserted zero production measurement.
    report = report_fixture(partial=True,physical=False)
    report.ledger_snapshot["value_report"]["period"]["amounts"][0]["known_subtotal"]="0.00"
    resign(report)
    assert not [r for r in build_context(report,"周")["measurements"] if r["period"]=="period"]


def resign(report):
    value=report.ledger_snapshot["value_report"]
    value.pop("content_sha256",None); value["content_sha256"]=content_digest(value)
    ledger=report.ledger_snapshot
    ledger.pop("content_sha256",None); ledger["content_sha256"]=content_digest(ledger)


@pytest.mark.parametrize("bad",["value_sha","value_project","physical_project","physical_date","basis_project","value_basis"])
def test_corrupt_or_cross_scope_frozen_inputs_rejected(bad):
    report=report_fixture()
    value=report.ledger_snapshot["value_report"]; physical=report.ledger_snapshot["physical_progress"]
    if bad=="value_sha": value["period"]["amounts"][0]["amount"]="999"
    if bad=="value_project": value["scope"]["project_id"]=str(uuid4())
    if bad=="physical_project": physical["project_id"]=str(uuid4())
    if bad=="physical_date": physical["as_of"]="2026-10-03"
    if bad=="basis_project": physical["basis"]["project_id"]=str(uuid4())
    if bad=="value_basis": value["value_basis"]="client_certified"
    if bad!="value_sha": resign(report)
    else:
        report.ledger_snapshot.pop("content_sha256"); report.ledger_snapshot["content_sha256"]=content_digest(report.ledger_snapshot)
    with pytest.raises(ValidationException): build_context(report,"周")


@pytest.mark.parametrize("text",["必延误14天","计划完成率78%","内部产值1200NGN","预计完工下月","增加两台设备"])
def test_free_prose_cannot_rewrite_numbers_currency_or_forecast(text):
    context=build_context(report_fixture(),"周")
    output=claims_for(context,{"internal_value"})
    output["claims"].append(dict(section="next_plan",kind="proposal",text=text,fact_ids=[],
        measurement_ids=[next(r["measurement_id"] for r in context["measurements"] if r["role"]=="physical_gap_pp")]))
    with pytest.raises(AIServiceUnavailable): validate_claims(output,context)


def test_single_numeric_field_cannot_bypass_full_measurement_identity():
    context=build_context(report_fixture(partial=True),"周")
    field=next(r["fact_id"] for r in context["facts"] if r["field"].endswith(".known_subtotal"))
    with pytest.raises(AIServiceUnavailable):
        validate_claims({"claims":[dict(section="summary",kind="fact",text="",fact_ids=[field],measurement_ids=[])]},context)
