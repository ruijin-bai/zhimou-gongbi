"""Synthetic Decimal counterexamples and independent in-memory domain constraints."""
import copy
import importlib
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, localcontext
from uuid import uuid4

import pytest
from pydantic import ValidationError
from sqlalchemy import Column, MetaData, Table, UniqueConstraint, create_engine, event
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.db_types import StrSafeUUID
from app.models.measure_decision import MeasureDecision, MeasureDecisionReview
from app.schemas.measure_decision import ComparisonInput, DecisionCreate, DecisionReviewCreate


def _math():
    return importlib.import_module("app.services.measures_comparison")


def _input(**changes):
    data = {"remainingQuantity": "0.3", "unit": "m³", "availableShifts": "5", "currency": "USD",
            "measures": [{"id": "a", "name": "合成方案甲", "productivity": "0.1",
                          "preparationShifts": "2", "mobilizationCost": "100",
                          "incrementalCostPerShift": "5", "basis": "合成人工假设，待岗位确认"},
                         {"id": "b", "name": "合成方案乙", "productivity": "0.15",
                          "preparationShifts": "0", "mobilizationCost": "120",
                          "incrementalCostPerShift": "6", "basis": "另一合成人工假设"}]}
    data.update(changes)
    return data


def _snapshot(data=None):
    return _math().comparison_snapshot(data or _input(), "manual_assumption", "合成剩余量依据")


def _decision():
    return {"project_id": str(uuid4()), "import_id": str(uuid4()), "p6_task_id": str(uuid4()),
            "work_task_id": str(uuid4()), "as_of": "2026-10-02", "fact_cutoff": "2026-10-02T12:00:00Z",
            "expected_context_sha256": "a" * 64, "request_id": str(uuid4()), "comparison": _input(),
            "selected_option_id": "a", "quantity_basis": "manual_assumption", "quantity_note": "合成人工假设",
            "selection_reason": "合成选择理由", "review_goal": "核对合成资源和批准实绩",
            "issue": {"title": "合成措施责任事项", "owner_id": str(uuid4()), "responsibility": "合成责任班组"}}


def _review(**changes):
    data = {"request_id": str(uuid4()), "expected_context_sha256": "a" * 64,
            "expected_issue_version": 3, "expected_issue_round": 1, "action": "return_review",
            "assessment": "insufficient_evidence", "note": "合成缺据复查说明",
            "start_date": "2026-10-01", "end_date": "2026-10-02", "fact_cutoff": "2026-10-02T12:00:00Z"}
    data.update(changes)
    return data


def test_decimal_ceil_and_cost_do_not_charge_preparation_days():
    before = _input()
    snapshot = _snapshot(before)
    assert before == _input(), "Computing must not mutate assumptions"
    assert snapshot["version"] == "measure_comparison_v1"
    assert snapshot["input"]["remainingQuantity"] == "0.3"
    assert snapshot["quantity_basis"] == "manual_assumption"
    assert snapshot["quantity_note"] == "合成剩余量依据"
    first = snapshot["results"][0]
    assert first == {"option_id": "a", "name": "合成方案甲", "production_shifts": 3,
                     "total_shifts": 5, "window_gap": 0, "incremental_cost": "115",
                     "currency": "USD", "errors": [], "gaps": []}
    assert _math().validate_comparison_selection(snapshot, "a") == first
    assert "completion_date" not in first and "cpm_impact" not in first


def test_decimal_ceil_cannot_round_a_small_positive_remainder_away():
    data = _input(remainingQuantity="1.00000000000000000000000000000000000000000000000001")
    with localcontext() as context:
        context.prec = 3
        result = _snapshot(data)["results"][0]
    assert result["production_shifts"] == 11
    assert result["total_shifts"] == 13 and result["window_gap"] == 8
    assert result["incremental_cost"] == "155"


def test_zero_quantity_is_known_but_unknown_daily_cost_stays_unknown():
    data = _input(remainingQuantity="0")
    data["measures"][0]["incrementalCostPerShift"] = None
    result = _snapshot(data)["results"][0]
    assert result["production_shifts"] == 0 and result["total_shifts"] == 2
    assert result["incremental_cost"] is None and result["gaps"]
    assert not result["errors"]


@pytest.mark.parametrize("field", ["mobilizationCost", "incrementalCostPerShift", "currency", "availableShifts"])
def test_unknown_cost_currency_or_window_never_becomes_zero(field):
    data = _input()
    if field in data:
        data[field] = " "
    else:
        data["measures"][0][field] = " "
    snapshot = _snapshot(data)
    result = snapshot["results"][0]
    assert result["production_shifts"] == 3 and not result["errors"] and result["gaps"]
    if field == "availableShifts":
        assert result["window_gap"] is None
    else:
        assert result["incremental_cost"] is None
    if field == "currency":
        assert result["currency"] is None
    assert _math().validate_comparison_selection(snapshot, "a") == result


@pytest.mark.parametrize("field", ["remainingQuantity", "unit", "productivity", "preparationShifts", "basis"])
def test_unknown_quantity_unit_or_source_cannot_select_an_option(field):
    data = _input()
    if field in data:
        data[field] = None
    else:
        data["measures"][0][field] = ""
    snapshot = _snapshot(data)
    first = snapshot["results"][0]
    assert first["errors"] and first["production_shifts"] is None and first["incremental_cost"] is None
    with pytest.raises(ValueError):
        _math().validate_comparison_selection(snapshot, "a")


@pytest.mark.parametrize("field,value", [("productivity", "0"), ("productivity", "-1"),
                                         ("preparationShifts", "-1"), ("preparationShifts", "1.5"),
                                         ("mobilizationCost", "-1"), ("incrementalCostPerShift", "-0.01")])
def test_invalid_unselected_option_retained_but_cannot_be_selected(field, value):
    data = _input()
    data["measures"].append({**data["measures"][0], "id": "invalid", field: value})
    snapshot = _snapshot(data)
    invalid = snapshot["results"][2]
    assert invalid["option_id"] == "invalid" and invalid["errors"] and invalid["total_shifts"] is None
    assert _math().validate_comparison_selection(snapshot, "b")["option_id"] == "b"
    with pytest.raises(ValueError):
        _math().validate_comparison_selection(snapshot, "invalid")
    with pytest.raises(ValueError):
        _math().validate_comparison_selection(snapshot, "missing")


def test_at_least_two_effective_alternatives_are_required():
    data = _input()
    data["measures"][1]["basis"] = ""
    with pytest.raises(ValueError):
        _math().validate_comparison_selection(_snapshot(data), "a")
    for available in ("-1", "1.5"):
        snapshot = _snapshot(_input(availableShifts=available))
        assert all(result["errors"] for result in snapshot["results"])
        with pytest.raises(ValueError):
            _math().validate_comparison_selection(snapshot, "a")


@pytest.mark.parametrize("bad", [True, False, "NaN", "Infinity", "-Infinity", float("nan"), float("inf"), Decimal("sNaN")])
def test_bool_and_nonfinite_decimal_inputs_rejected(bad):
    for field in ("remainingQuantity", "availableShifts", "productivity", "preparationShifts",
                  "mobilizationCost", "incrementalCostPerShift"):
        data = _input()
        if field in data:
            data[field] = bad
        else:
            data["measures"][0][field] = bad
        with pytest.raises(ValidationError):
            ComparisonInput.model_validate(data)


def test_camel_aliases_snake_inputs_unknown_and_duplicate_ids():
    model = ComparisonInput.model_validate(_input())
    assert model.remaining_quantity == Decimal("0.3")
    assert model.measures[0].preparation_shifts == Decimal("2")
    assert ComparisonInput.model_validate(model.model_dump()).model_dump() == model.model_dump()
    assert _snapshot(model)["input"] == _snapshot()["input"]
    data = _input(remainingQuantity=None, unit=" ", currency="", availableShifts=None)
    data["measures"][0].update(productivity="", preparationShifts=None, mobilizationCost=" ")
    unknown = ComparisonInput.model_validate(data)
    assert unknown.unit is None and unknown.currency is None and unknown.remaining_quantity is None
    assert unknown.measures[0].productivity is None and unknown.measures[0].mobilization_cost is None
    for count in (1, 6):
        with pytest.raises(ValidationError):
            ComparisonInput.model_validate(_input(measures=[{**_input()["measures"][0], "id": str(i)} for i in range(count)]))
    data = _input()
    data["measures"][1]["id"] = " a "
    with pytest.raises(ValidationError):
        ComparisonInput.model_validate(data)


def test_no_extra_fields_or_client_calculated_results():
    for container in ("comparison", "option", "decision", "issue", "review"):
        data = _decision() if container in ("decision", "issue") else _review() if container == "review" else _input()
        target = data["issue"] if container == "issue" else data["measures"][0] if container == "option" else data
        target["server_calculated_result"] = {"total_shifts": 0}
        validator = DecisionCreate if container in ("decision", "issue") else DecisionReviewCreate if container == "review" else ComparisonInput
        with pytest.raises(ValidationError):
            validator.model_validate(data)


def test_manual_quantity_and_aware_cutoff_need_explicit_basis():
    valid = _decision()
    assert DecisionCreate.model_validate(valid).fact_cutoff.tzinfo is not None
    for note in (None, "", " "):
        with pytest.raises(ValidationError):
            DecisionCreate.model_validate({**valid, "quantity_note": note})
    for cutoff in ("2026-10-02T12:00:00", True, 1790942400):
        with pytest.raises(ValidationError):
            DecisionCreate.model_validate({**valid, "fact_cutoff": cutoff})
    assert DecisionCreate.model_validate({**valid, "quantity_basis": "frozen_task", "quantity_note": None}).quantity_note is None
    with pytest.raises(ValidationError):
        DecisionCreate.model_validate({**valid, "quantity_basis": "plan_total"})


def test_numeric_strings_cannot_impersonate_explicit_aware_cutoffs():
    for schema, body in ((DecisionCreate, _decision()), (DecisionReviewCreate, _review())):
        for cutoff in ("1790000000", "0"):
            with pytest.raises(ValidationError):
                schema.model_validate({**body, "fact_cutoff": cutoff})


def test_review_unknowns_zero_and_fractional_days_need_explicit_basis():
    unknown = DecisionReviewCreate.model_validate(_review(cost_amount="", currency=" "))
    assert unknown.cost_amount is None and unknown.production_shifts is None and unknown.preparation_shifts is None and unknown.currency is None
    for field in ("production_shifts", "preparation_shifts", "cost_amount"):
        with pytest.raises(ValidationError):
            DecisionReviewCreate.model_validate(_review(**{field: "0"}))
        known = DecisionReviewCreate.model_validate(_review(**{field: "0", "measurement_basis": "合成人工记录依据"}))
        assert getattr(known, field) == Decimal("0")
        for invalid in (True, "NaN", "-1", "1e30"):
            with pytest.raises(ValidationError):
                DecisionReviewCreate.model_validate(_review(**{field: invalid, "measurement_basis": "合成依据"}))
    for field in ("production_shifts", "preparation_shifts"):
        measured = DecisionReviewCreate.model_validate(_review(**{field: "1.5", "measurement_basis": "合成依据"}))
        assert getattr(measured, field) == Decimal("1.5")
    for field in ("expected_issue_version", "expected_issue_round"):
        for invalid in (True, "1", 1.5, 0):
            with pytest.raises(ValidationError):
                DecisionReviewCreate.model_validate(_review(**{field: invalid}))
    with pytest.raises(ValidationError):
        DecisionReviewCreate.model_validate(_review(end_date="2026-09-30"))


def test_review_cost_scope_defaults_to_unknown_without_discarding_reported_cost():
    value = DecisionReviewCreate.model_validate(_review(
        cost_amount="150", currency="USD", measurement_basis="合成岗位费用记录，口径尚未核定"))
    assert value.cost_amount == Decimal("150")
    assert value.cost_scope == "unspecified"
    assert value.model_dump()["cost_scope"] == "unspecified"


def test_review_cost_scope_is_explicit_and_part_of_the_request_content():
    values = []
    for scope in ("incremental_same_basis", "total_cost", "unspecified"):
        value = DecisionReviewCreate.model_validate(_review(
            cost_amount="150", currency="USD", cost_scope=scope,
            measurement_basis="合成岗位费用登记；总费用与同范围增量费用分开"))
        assert value.cost_scope == scope and value.cost_amount == Decimal("150")
        values.append(_math().context_sha256(value.model_dump()))
    assert len(set(values)) == 3


def test_review_cost_scope_rejects_illegal_values_and_unrecognized_fields():
    for invalid in ("incremental", "total", "", None, True, 0):
        with pytest.raises(ValidationError):
            DecisionReviewCreate.model_validate(_review(cost_scope=invalid))
    with pytest.raises(ValidationError):
        DecisionReviewCreate.model_validate(_review(cost_basis="incremental_same_basis"))


def test_context_hash_is_canonical_but_preserves_unknown_and_types():
    identity = uuid4()
    value = {"task": identity, "quantity": Decimal("0.3000"), "unknown": None,
             "cutoff": datetime(2026, 10, 2, 12, tzinfo=timezone.utc), "as_of": date(2026, 10, 2)}
    other = {"as_of": date(2026, 10, 2), "unknown": None, "quantity": Decimal("0.3"),
             "cutoff": datetime(2026, 10, 2, 13, tzinfo=timezone(timedelta(hours=1))), "task": identity}
    assert _math().context_sha256(value) == _math().context_sha256(other)
    assert _math().context_sha256(value) != _math().context_sha256({**value, "unknown": 0})
    assert _math().context_sha256({"quantity": False}) != _math().context_sha256({"quantity": 0})
    for invalid in ({"x": float("nan")}, {"x": Decimal("Infinity")}, {1: "non-string key"}, {"x": {1, 2}}):
        with pytest.raises(ValueError):
            _math().context_sha256(invalid)


@pytest.fixture
def domain_db():
    """Only these domain tables plus ID-only synthetic FK parents; never a business database."""
    metadata = MetaData()
    parents = ("projects", "workpoints", "work_tasks", "p6_imports", "p6_tasks", "issues", "users", "site_images")
    ids = {name: [uuid4(), uuid4(), uuid4()] for name in parents}
    for name in parents:
        Table(name, metadata, Column("id", StrSafeUUID(as_uuid=True), primary_key=True))
    MeasureDecision.__table__.to_metadata(metadata)
    MeasureDecisionReview.__table__.to_metadata(metadata)
    engine = create_engine("sqlite:///:memory:")
    @event.listens_for(engine, "connect")
    def foreign_keys(connection, _):
        connection.execute("PRAGMA foreign_keys=ON")
    metadata.create_all(engine)
    with engine.begin() as connection:
        for name in parents:
            connection.execute(metadata.tables[name].insert(), [{"id": identifier} for identifier in ids[name]])
    try:
        with Session(engine, expire_on_commit=False) as db:
            yield db, ids
    finally:
        engine.dispose()


def _decision_row(ids, **changes):
    fields = dict(project_id=ids["projects"][0], workpoint_id=ids["workpoints"][0],
                  work_task_id=ids["work_tasks"][0], import_id=ids["p6_imports"][0], p6_task_id=ids["p6_tasks"][0],
                  issue_id=ids["issues"][0], as_of=date(2026, 10, 2), fact_cutoff=datetime(2026, 10, 2, 12),
                  context_snapshot={"synthetic": True}, context_sha256="a" * 64,
                  comparison_snapshot={"version": "synthetic-domain-fixture"}, selected_option_id="a",
                  quantity_basis="manual_assumption", quantity_note="合成依据", selection_reason="合成选择理由",
                  review_goal="合成复查目标", request_id=uuid4(), request_sha256="b" * 64, created_by=ids["users"][0])
    fields.update(changes)
    return MeasureDecision(**fields)


def _review_row(decision, ids, **changes):
    fields = dict(decision_id=decision.id, project_id=decision.project_id, issue_id=decision.issue_id,
                  issue_version=3, issue_round=1, action="return_review", assessment="insufficient_evidence",
                  note="合成复查说明", start_date=date(2026, 10, 1), end_date=date(2026, 10, 2),
                  fact_cutoff=datetime(2026, 10, 2, 12), context_sha256=decision.context_sha256,
                  snapshot={"synthetic": True}, request_id=uuid4(), request_sha256="c" * 64, created_by=ids["users"][1])
    fields.update(changes)
    return MeasureDecisionReview(**fields)


def test_domain_records_are_append_only_in_actual_orm_flush(domain_db):
    db, ids = domain_db
    decision = _decision_row(ids)
    db.add(decision)
    db.commit()
    review = _review_row(decision, ids)
    db.add(review)
    db.commit()
    for row, field, changed in ((decision, "selection_reason", "覆盖原决定"),
                                (decision, "comparison_snapshot", {"forged": True}),
                                (review, "assessment", "observed_improvement"),
                                (review, "snapshot", {"forged": True})):
        original = copy.deepcopy(getattr(row, field))
        setattr(row, field, changed)
        with pytest.raises(ValueError, match="append-only"):
            db.commit()
        db.rollback()
        db.refresh(row)
        assert getattr(row, field) == original
    for row in (review, decision):
        db.delete(row)
        with pytest.raises(ValueError, match="append-only"):
            db.commit()
        db.rollback()
        assert db.get(type(row), row.id) is not None


def test_domain_request_uniqueness_includes_actor_and_one_review_per_round(domain_db):
    db, ids = domain_db
    decision = _decision_row(ids)
    db.add(decision)
    db.commit()
    duplicate = _decision_row(ids, request_id=decision.request_id, issue_id=ids["issues"][1])
    db.add(duplicate)
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()
    other_actor = _decision_row(ids, request_id=decision.request_id, issue_id=ids["issues"][1], created_by=ids["users"][1])
    db.add(other_actor)
    db.commit()
    review = _review_row(decision, ids)
    db.add(review)
    db.commit()
    db.add(_review_row(decision, ids, issue_round=2, request_id=review.request_id))
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()
    db.add(_review_row(decision, ids, issue_round=1, created_by=ids["users"][2]))
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()
    db.add(_review_row(decision, ids, issue_round=2, request_id=review.request_id, created_by=ids["users"][2]))
    db.commit()


def test_domain_foreign_keys_restrict_removal_and_optional_observations_stay_null(domain_db):
    db, ids = domain_db
    decision = _decision_row(ids)
    db.add(decision)
    db.commit()
    review = _review_row(decision, ids)
    db.add(review)
    db.commit()
    db.refresh(review)
    assert review.production_shifts is None and review.preparation_shifts is None and review.cost_amount is None
    for model in (MeasureDecision, MeasureDecisionReview):
        assert model.__table__.foreign_keys and all(foreign_key.ondelete == "RESTRICT" for foreign_key in model.__table__.foreign_keys)
    assert ("project_id", "created_by", "request_id") in {tuple(column.name for column in constraint.columns)
        for constraint in MeasureDecision.__table__.constraints if isinstance(constraint, UniqueConstraint)}
    issue_table = Table("issues", MetaData(), Column("id", StrSafeUUID(as_uuid=True)))
    with pytest.raises(IntegrityError):
        db.execute(issue_table.delete().where(issue_table.c.id == decision.issue_id))
    db.rollback()


def test_review_fractional_work_days_save_and_read_without_rounding(domain_db):
    db, ids = domain_db
    value = DecisionReviewCreate.model_validate(_review(
        start_date="2026-10-03", end_date="2026-10-03", fact_cutoff="2026-10-03T12:00:00Z",
        production_shifts="0.5", preparation_shifts="0.25", cost_amount="0", currency=None,
        measurement_basis="合成人工计时与费用记录，未认证实施因果"))
    decision = _decision_row(ids)
    db.add(decision)
    db.commit()
    review = _review_row(decision, ids, start_date=value.start_date, end_date=value.end_date,
                         fact_cutoff=value.fact_cutoff.replace(tzinfo=None),
                         production_shifts=value.production_shifts, preparation_shifts=value.preparation_shifts,
                         cost_amount=value.cost_amount, currency=value.currency, measurement_basis=value.measurement_basis)
    db.add(review)
    db.commit()
    identifier = review.id
    db.expunge_all()
    restored = db.get(MeasureDecisionReview, identifier)
    assert restored.production_shifts == Decimal("0.5")
    assert restored.preparation_shifts == Decimal("0.25")
    assert restored.cost_amount == Decimal("0") and restored.currency is None
    assert restored.measurement_basis == value.measurement_basis
