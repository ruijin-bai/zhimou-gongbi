"""Independent counterexamples for numeric role/unit grounding; synthetic only."""
import asyncio
import copy
from decimal import Decimal

import pytest

from app.ai.factory import AIServiceUnavailable
from app.services.report_narrative_evidence_service import evaluate, grounding, validate_claims
from app.services.report_ledger_service import content_digest
from tests.test_report_narrative_evidence import context_for, valid, world


@pytest.mark.parametrize("case", ["unit", "borrow_target", "borrow_amount"])
def test_untyped_number_paraphrases_are_not_applyable(case):
    async def scenario():
        async with world() as w:
            context = context_for(w)
            output = copy.deepcopy(valid(context))
            if case == "unit":
                output["claims"][0]["text"] = "本期合成填筑净量10m²。"
            elif case == "borrow_target":
                ids = [f["fact_id"] for f in context["facts"] if f["source_kind"] == "work_task"]
                output["claims"][0] = {"section": "summary", "kind": "fact", "text": "本期已完成100m³。", "fact_ids": ids}
            else:
                output["claims"][0]["fact_ids"] += output["claims"][1]["fact_ids"]
                output["claims"][0]["text"] = "本期合成填筑净量25m³。"
            with pytest.raises(AIServiceUnavailable):
                validate_claims(output, context)
    asyncio.run(scenario())


def refreeze(w, mutate):
    snapshot = copy.deepcopy(w.report.ledger_snapshot)
    snapshot.pop("content_sha256")
    mutate(snapshot)
    snapshot["content_sha256"] = content_digest(snapshot)
    w.report.ledger_snapshot = snapshot
    return context_for(w)


def selected(row):
    return {"section": "summary", "kind": "fact", "text": "", "measurement_ids": [row["measurement_id"]], "fact_ids": []}


def test_target_comes_only_from_cutoff_configuration_not_later_record_value():
    async def scenario():
        async with world() as w:
            def later(snapshot):
                record = next(r for r in snapshot["records"] if r["source_kind"] == "work_task")
                record["data"]["target_quantity"] = 999
                record["content_sha256"] = content_digest(record["data"])
            context = refreeze(w, later)
            target = next(row for row in context["measurements"] if row["role"] == "task_target_quantity")
            assert Decimal(target["value"]) == 100 and target["work_task_id"] == str(w.task.id)
            result = validate_claims({"claims": [selected(target)]}, context)
            assert "任务配置目标量100" in result["summary"] and "不是完成量" in result["summary"]
            assert "999" not in result["summary"] and not [f for f in context["facts"] if f["source_kind"] == "work_task" and f["field"] == "target_quantity"]
            context = refreeze(w, lambda snapshot: snapshot.pop("task_configuration"))
            assert not [row for row in context["measurements"] if row["role"] == "task_target_quantity"]
    asyncio.run(scenario())


@pytest.mark.parametrize("quantity", ["-2.50", "0"])
def test_signed_and_zero_net_values_preserve_identity_and_period(quantity):
    async def scenario():
        async with world() as w:
            def values(snapshot):
                snapshot["period"]["actuals"][0]["net_quantity"] = quantity
                snapshot["cumulative"]["actuals"][0]["net_quantity"] = "30"
            context = refreeze(w, values)
            rows = [row for row in context["measurements"] if row["role"] == "approved_net_quantity"]
            frozen_unit = next(row["value"] for row in context["facts"] if row["field"] == "period.actuals.0.unit")
            assert all(row["work_task_id"] == str(w.task.id) and row["unit"] == frozen_unit for row in rows)
            body = validate_claims({"claims": [selected(row) for row in rows]}, context)["summary"]
            assert f"批准净量{quantity}m³" in body and "批准净量30m³" in body
            assert "本期" in body and "累计" in body
            context = refreeze(w, lambda snapshot: [snapshot[key].update(actuals=[]) for key in ("period", "cumulative")])
            assert not [row for row in context["measurements"] if row["role"] == "approved_net_quantity"]
    asyncio.run(scenario())


def test_amounts_keep_report_scope_currencies_sources_and_whole_scope_missing_count():
    async def scenario():
        async with world() as w:
            def values(snapshot):
                snapshot["period"]["amounts"].append({"amount": "5", "currency": "NGN", "source_kind": "legacy_unknown"})
                snapshot["period"]["entries_without_price"] = 2
            context = refreeze(w, values)
            amounts = [row for row in context["measurements"] if row["role"] == "priced_amount" and row["period"] == "period"]
            assert len(amounts) == 2 and all(row["work_task_id"] is None for row in amounts)
            result = validate_claims({"claims": [{"section": "summary", "kind": "fact", "text": "", "measurement_ids": [row["measurement_id"] for row in amounts]}]}, context)
            assert "25USD" in result["summary"] and "5NGN" in result["summary"]
            assert "已计价部分" in result["summary"] and "全范围有2条" in result["summary"]
            assert "不归属于单一任务、来源或币种" in result["summary"] and "来源待核" in result["summary"]
    asyncio.run(scenario())


@pytest.mark.parametrize("ids", [[{}], [None], ["foreign-report"]])
def test_illegal_measurement_selectors_are_explicitly_rejected(ids):
    async def scenario():
        async with world() as w:
            context = context_for(w)
            with pytest.raises(AIServiceUnavailable):
                validate_claims({"claims": [{"section": "summary", "kind": "fact", "text": "", "measurement_ids": ids}]}, context)
    asyncio.run(scenario())


@pytest.mark.parametrize("field", ["value", "role", "period", "work_task_id", "unit", "currency"])
def test_historical_measurement_tampering_disables_apply_without_rewriting_original(field):
    async def scenario():
        async with world() as w:
            context = context_for(w)
            narrative = {**validate_claims(valid(context), context), "grounding": grounding(context)}
            original = copy.deepcopy(narrative)
            narrative["claims"][0]["measurements"][0][field] = "tampered"
            marked = evaluate(narrative, context, source_verdict="intact")
            assert not marked["grounding"]["can_apply"] and marked["grounding"]["reference_validation"] == "failed"
            assert narrative["grounding"] == original["grounding"]
    asyncio.run(scenario())


def test_old_passed_current_narrative_is_historical_even_if_same_frozen_ledger():
    async def scenario():
        async with world() as w:
            context = context_for(w)
            narrative = {**validate_claims(valid(context), context), "grounding": grounding(context)}
            narrative["grounding"]["schema_version"] = 1
            old = copy.deepcopy(narrative)
            result = evaluate(narrative, context, source_verdict="intact")
            assert not result["grounding"]["can_apply"] and result["grounding"]["status"] == "stale"
            assert result["summary"] == old["summary"] and result["raw_model_output"] == old["raw_model_output"]
            assert narrative == old
    asyncio.run(scenario())


def test_numeric_entity_name_is_normal_text_but_cannot_lend_its_number_to_a_quantity():
    async def scenario():
        async with world() as w:
            def values(snapshot):
                record = next(r for r in snapshot["records"] if r["source_kind"] == "work_task")
                record["data"]["process_name"] = "2号桥P6-A100"
                record["content_sha256"] = content_digest(record["data"])
            context = refreeze(w, values)
            ids = [f["fact_id"] for f in context["facts"] if f["source_kind"] == "work_task" and f["field"] == "process_name"]
            output = valid(context)
            output["claims"].append({"section": "next_plan", "kind": "proposal", "text": "建议核对2号桥P6-A100的现场证据。", "fact_ids": ids})
            assert "2号桥P6-A100" in validate_claims(output, context)["next_plan"]
            output["claims"][-1]["text"] = "建议确认工程量100m³。"
            with pytest.raises(AIServiceUnavailable): validate_claims(output, context)
    asyncio.run(scenario())


@pytest.mark.parametrize("case", ["count_false", "revision_true"])
def test_json_types_are_part_of_historical_grounding_identity(case):
    async def scenario():
        async with world() as w:
            context = context_for(w)
            narrative = {**validate_claims(valid(context), context), "grounding": grounding(context)}
            if case == "count_false":
                claim = narrative["claims"][1]
                claim["measurements"][0]["entries_without_price"] = False
                for ref in claim["references"]:
                    if ref["field"] == "period.entries_without_price": ref["value"] = False
            else:
                narrative["grounding"]["revision_number"] = True
            assert not evaluate(narrative, context, source_verdict="intact")["grounding"]["can_apply"]
    asyncio.run(scenario())


@pytest.mark.parametrize("reasons", [1, [{}], "unknown-status"])
def test_malformed_historical_reasons_preserve_body_and_cannot_apply(reasons):
    async def scenario():
        async with world() as w:
            context = context_for(w)
            narrative = {**validate_claims(valid(context), context), "grounding": grounding(context)}
            narrative["grounding"]["stale_reasons"] = reasons
            old = copy.deepcopy(narrative)
            result = evaluate(narrative, context, source_verdict="intact")
            assert not result["grounding"]["can_apply"] and result["summary"] == old["summary"]
            assert narrative == old
    asyncio.run(scenario())


@pytest.mark.parametrize("missing", [None, False, -1, "unknown"])
def test_unknown_price_count_is_not_zero_or_complete_amount(missing):
    async def scenario():
        async with world() as w:
            context = refreeze(w, lambda snapshot: snapshot["period"].update(entries_without_price=missing))
            row = next(row for row in context["measurements"] if row["role"] == "priced_amount" and row["period"] == "period")
            assert row["entries_without_price"] is None
            result = validate_claims({"claims": [selected(row)]}, context)
            assert "缺价条数未核定" in result["summary"] and "完整计价范围" in result["summary"]
            assert not [row for row in context["measurements"] if row["role"] == "entries_without_price" and row["period"] == "period"]
    asyncio.run(scenario())


def test_full_quantitative_selection_can_be_read_back_even_with_many_paired_references():
    async def scenario():
        async with world() as w:
            context = context_for(w)
            rows = context["measurements"]
            result = validate_claims({"claims": [{"section": "summary", "kind": "fact", "text": "", "measurement_ids": [row["measurement_id"] for row in rows]}]}, context)
            assert len(result["claims"][0]["references"]) > 20
            narrative = {**result, "grounding": grounding(context)}
            assert evaluate(narrative, context, source_verdict="intact")["grounding"]["can_apply"]
    asyncio.run(scenario())


@pytest.mark.parametrize("text", ["本期净量完成一百方，完成百分之百。", "Approved output was ten cubic metres.", "已于2026-09-27完工。",
    "建议追加１０m³。", "计划完成1e2m³。", "总工程量10,000m³。"])
def test_free_explanations_cannot_rewrite_numbers_or_plan_dates(text):
    async def scenario():
        async with world() as w:
            context = context_for(w); output = valid(context)
            output["claims"].append({"section": "risks", "kind": "proposal", "text": text,
                "fact_ids": [row["fact_id"] for row in context["facts"] if row["field"] in ("process_name", "scope.as_of")]})
            with pytest.raises(AIServiceUnavailable): validate_claims(output, context)
    asyncio.run(scenario())
