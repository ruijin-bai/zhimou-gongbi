"""C03: 实际HTTP/服务，全部隔离内存库、合成文件与模型替身。"""
import asyncio
import json
from datetime import datetime, timedelta

import pytest
from pydantic import ValidationError
from sqlalchemy import select

from app.ai.factory import AIServiceFactory, AIServiceUnavailable
from app.models.daily_log import DailyLog
from app.models.evidence_review import EvidenceReview
from app.models.fact_ledger import ActualEntry, TaskPlanMapping, WorkTask
from app.models.image import SiteImage
from app.models.p6 import P6Import, P6Task
from app.models.user import User, UserRole
from app.services.evidence_citation_service import EvidenceCitationService, citation
from app.schemas.evidence_review import EvidenceReviewRequest
from tests.test_archive_http_roundtrip import _run_http


def _provider(monkeypatch, response=None, fail=False):
    class SyntheticProvider:
        model = "synthetic-model-not-a-real-score"
        def is_available(self): return True
        def get_provider_name(self): return "synthetic-test"
        async def complete_text(self, prompt, **kwargs):
            if fail:
                raise RuntimeError("SECRET-test-raw-provider-error-must-not-return")
            context = json.loads(prompt)
            if callable(response):
                return json.dumps(response(context), ensure_ascii=False)
            return response or '{"findings":[]}'
    monkeypatch.setattr(AIServiceFactory, "get_active_provider", lambda: SyntheticProvider())


def test_http_rule_only_roundtrip_is_append_only_and_does_not_write_facts(monkeypatch, tmp_path):
    async def scenario(request, photo, create_log, submit, approve, observed, factory):
        image = await photo()
        log = await create_log(image_ids=[image["id"]])
        before = await request("tech", "GET", f"/daily-logs/{log['id']}")
        result = await request("tech", "POST", f"/daily-logs/{log['id']}/evidence-reviews",
            json={"expected_version": log["version"], "use_ai": False})
        after = await request("tech", "GET", f"/daily-logs/{log['id']}")
        assert before == after
        assert result["model_status"] == "not_requested" and result["current_match"] is True
        assert result["work_task_id"] == log["work_task_id"]
        assert result["context_snapshot"]["as_of"] == log["date"]
        history = await request("tech", "GET", f"/daily-logs/{log['id']}/evidence-reviews")
        assert len(history) == 1 and history[0]["id"] == result["id"] and history[0]["current_match"]
        for finding in result["findings"]:
            assert finding["citations"]
            for ref in finding["citations"]:
                assert EvidenceCitationService.validate(ref, result["context_snapshot"]["sources"]) == ref
        async with factory() as db:
            assert list((await db.execute(select(ActualEntry))).scalars()) == []
            assert len(list((await db.execute(select(EvidenceReview))).scalars())) == 1
    asyncio.run(_run_http(monkeypatch, tmp_path, scenario))


def test_unknown_is_not_zero_and_same_workpoint_other_task_or_future_history_not_included(monkeypatch, tmp_path):
    async def scenario(request, photo, create_log, submit, approve, observed, factory):
        image = await photo()
        log = await create_log(image_ids=[image["id"]])
        async with factory() as db:
            current = await db.get(DailyLog, log["id"])
            current.quantity_done = None; current.personnel_count = 0
            other = WorkTask(project_id=current.project_id, workpoint_id=current.workpoint_id,
                process_code="OTHER", process_name="NEVER-IN-AI-CONTEXT", metric_code="quantity", unit="m³")
            db.add(other); await db.flush()
            db.add(DailyLog(project_id=current.project_id, workpoint_id=current.workpoint_id, work_task_id=other.id,
                date=current.date, created_by=current.created_by, status="submitted", process="NEVER-IN-AI-CONTEXT"))
            db.add(DailyLog(project_id=current.project_id, workpoint_id=current.workpoint_id, work_task_id=current.work_task_id,
                date=current.date + timedelta(days=1), created_by=current.created_by, status="submitted", process="FUTURE-NOT-IN-CONTEXT"))
            await db.commit()
        result = await request("tech", "POST", f"/daily-logs/{log['id']}/evidence-reviews", json={"expected_version": 1, "use_ai": False})
        serialized = json.dumps(result)
        assert "NEVER-IN-AI-CONTEXT" not in serialized and "FUTURE-NOT-IN-CONTEXT" not in serialized
        codes = {item["code"] for item in result["findings"]}
        assert "missing_quantity_done" in codes and "missing_personnel_count" not in codes
        assert next(item for item in result["context_snapshot"]["sources"] if item["source_kind"] == "daily_log")["data"]["quantity_done"] is None
    asyncio.run(_run_http(monkeypatch, tmp_path, scenario))


@pytest.mark.parametrize("unavailable", [True, False], ids=["unconfigured", "request-failed"])
def test_model_unavailable_or_failure_keeps_rules_and_never_fakes_ai_or_leaks_error(monkeypatch, tmp_path, unavailable):
    if unavailable:
        def reject(): raise AIServiceUnavailable("not configured")
        monkeypatch.setattr(AIServiceFactory, "get_active_provider", reject)
    else:
        _provider(monkeypatch, fail=True)
    async def scenario(request, photo, create_log, submit, approve, observed, factory):
        log = await create_log()
        result = await request("tech", "POST", f"/daily-logs/{log['id']}/evidence-reviews", json={"expected_version": 1})
        assert result["model_status"] == ("unavailable" if unavailable else "failed")
        assert result["findings"] and all(item["origin"] == "rule" for item in result["findings"])
        assert "SECRET-test" not in json.dumps(result)
        history = await request("tech", "GET", f"/daily-logs/{log['id']}/evidence-reviews")
        assert len(history) == 1 and history[0]["model_status"] == result["model_status"]
    asyncio.run(_run_http(monkeypatch, tmp_path, scenario))


def test_real_model_adapter_result_has_validated_field_citation_and_limited_suggestion(monkeypatch, tmp_path):
    def response(context):
        log = next(item for item in context["sources"] if item["source_kind"] == "daily_log")
        return {"findings": [{"title": "合成语义疑点", "detail": "完成描述还需要部位近景核对。", "severity": "warning",
            "citations": [citation(log, "completion")], "suggestion": {"field": "next_day_plan", "text": "补拍该部位近景并人工核对完成描述。"}}]}
    _provider(monkeypatch, response)
    async def scenario(request, photo, create_log, submit, approve, observed, factory):
        log = await create_log()
        result = await request("tech", "POST", f"/daily-logs/{log['id']}/evidence-reviews", json={"expected_version": 1})
        assert result["model_status"] == "completed"
        ai = [item for item in result["findings"] if item["origin"] == "ai"]
        assert len(ai) == 1 and ai[0]["suggestion"]["field"] == "next_day_plan"
        assert ai[0]["citations"][0]["field_path"] == "completion"
        history = await request("tech", "GET", f"/daily-logs/{log['id']}/evidence-reviews")
        assert history[0]["findings"] == result["findings"] and history[0]["current_match"]
    asyncio.run(_run_http(monkeypatch, tmp_path, scenario))


@pytest.mark.parametrize("mutation", ["foreign", "version", "value", "field", "write-quantity"])
def test_invalid_model_reference_or_quantity_write_suggestion_is_not_adopted(monkeypatch, tmp_path, mutation):
    def response(context):
        source = next(item for item in context["sources"] if item["source_kind"] == "daily_log")
        ref = citation(source, "completion")
        suggestion = None
        if mutation == "foreign": ref["source_id"] = "00000000-0000-0000-0000-000000000000"
        elif mutation == "version": ref["source_version"] = 999
        elif mutation == "value": ref["value"] = "fabricated"
        elif mutation == "field": ref["field_path"] = "missing-field"
        else: suggestion = {"field": "quantity_done", "text": "100"}
        return {"findings": [{"title": "不应采用", "detail": "错误引用", "citations": [ref], "suggestion": suggestion}]}
    _provider(monkeypatch, response)
    async def scenario(request, photo, create_log, submit, approve, observed, factory):
        log = await create_log()
        result = await request("tech", "POST", f"/daily-logs/{log['id']}/evidence-reviews", json={"expected_version": 1})
        assert result["model_status"] == "invalid_output"
        assert all(item["origin"] == "rule" for item in result["findings"])
        history = await request("tech", "GET", f"/daily-logs/{log['id']}/evidence-reviews")
        assert history[0]["model_status"] == "invalid_output" and history[0]["current_match"]
    asyncio.run(_run_http(monkeypatch, tmp_path, scenario))


def test_old_review_cannot_be_adopted_after_fact_or_image_source_changes(monkeypatch, tmp_path):
    async def scenario(request, photo, create_log, submit, approve, observed, factory):
        image = await photo()
        log = await create_log(image_ids=[image["id"]])
        result = await request("tech", "POST", f"/daily-logs/{log['id']}/evidence-reviews", json={"expected_version": 1, "use_ai": False})
        assert result["current_match"]
        async with factory() as db:
            original = await db.get(SiteImage, image["id"])
            original.content_sha256 = "b" * 64
            await db.commit()
        history = await request("tech", "GET", f"/daily-logs/{log['id']}/evidence-reviews")
        assert not history[0]["current_match"] and history[0]["context_sha256"] == result["context_sha256"]
        await request("tech", "POST", f"/daily-logs/{log['id']}/evidence-reviews", expected=409, json={"expected_version": 99, "use_ai": False})
    asyncio.run(_run_http(monkeypatch, tmp_path, scenario))


def test_expected_version_is_required():
    with pytest.raises(ValidationError, match="expected_version"):
        EvidenceReviewRequest.model_validate({"use_ai": False})


@pytest.mark.parametrize("source_kind", ["demo", "synthetic_test", "unknown"])
def test_current_claim_and_approved_history_with_different_source_kinds_are_not_added(monkeypatch, tmp_path, source_kind):
    async def scenario(request, photo, create_log, submit, approve, observed, factory):
        image = await photo()
        original = await create_log(image_ids=[image["id"]])
        await approve(original)
        current = await create_log()
        async with factory() as db:
            log = await db.get(DailyLog, current["id"])
            task = await db.get(WorkTask, log.work_task_id)
            task.target_quantity = 15
            log.source_kind = source_kind
            entries = (await db.execute(select(ActualEntry))).scalars().all()
            assert len(entries) == 1
            entries[0].source_kind = "real_capture"
            await db.commit()
        result = await request("tech", "POST", f"/daily-logs/{current['id']}/evidence-reviews",
            json={"expected_version": 1, "use_ai": False})
        assert "target_exceeded" not in {finding["code"] for finding in result["findings"]}
        assert "claim_over_target" not in {finding["code"] for finding in result["findings"]}
    asyncio.run(_run_http(monkeypatch, tmp_path, scenario))


def test_documenter_only_reads_and_foreign_project_denied(monkeypatch, tmp_path):
    async def scenario(request, photo, create_log, submit, approve, observed, factory):
        log = await create_log()
        async with factory() as db:
            tech = (await db.execute(select(User).where(User.username == "synthetic-tech"))).scalar_one()
            tech.role = UserRole.documenter
            await db.commit()
        await request("tech", "GET", f"/daily-logs/{log['id']}/evidence-reviews")
        await request("tech", "POST", f"/daily-logs/{log['id']}/evidence-reviews", expected=403, json={"expected_version": 1})
        async with factory() as db:
            from app.models.user_project_link import UserProjectLink
            from sqlalchemy import delete
            tech = (await db.execute(select(User).where(User.username == "synthetic-tech"))).scalar_one()
            tech.role = UserRole.technician
            await db.execute(delete(UserProjectLink).where(UserProjectLink.user_id == tech.id))
            await db.commit()
        await request("tech", "GET", f"/daily-logs/{log['id']}/evidence-reviews", expected=403)
        await request("tech", "POST", f"/daily-logs/{log['id']}/evidence-reviews", expected=403, json={"expected_version": 1})
    asyncio.run(_run_http(monkeypatch, tmp_path, scenario))


def test_approved_history_reversal_p6_reference_and_duplicate_image_have_exact_sources(monkeypatch, tmp_path):
    async def scenario(request, photo, create_log, submit, approve, observed, factory):
        image = await photo()
        original = await create_log(image_ids=[image["id"]])
        await approve(original)
        current = await create_log(image_ids=[image["id"]])
        async with factory() as db:
            log = await db.get(DailyLog, current["id"])
            task = await db.get(WorkTask, log.work_task_id)
            task.target_quantity = 15
            imp = P6Import(project_id=log.project_id, file_name="synthetic.xer", sha256="c"*64,
                imported_at=datetime(2026, 9, 30), task_count=1)
            db.add(imp); await db.flush()
            plan = P6Task(project_id=log.project_id, import_id=imp.id, task_id="SYN-1", task_code="SYN-1",
                task_name="合成计划", planned_end=datetime(2026, 9, 30).date())
            db.add(plan); await db.flush()
            db.add(TaskPlanMapping(project_id=log.project_id, work_task_id=task.id, import_id=imp.id,
                p6_task_id=plan.id, allocation_ratio=1, confirmed_by=log.created_by, confirmed_at=datetime(2026, 9, 30)))
            await db.commit()
        result = await request("tech", "POST", f"/daily-logs/{current['id']}/evidence-reviews", json={"expected_version": 1, "use_ai": False})
        codes = {finding["code"] for finding in result["findings"]}
        assert "target_exceeded" in codes and "p6_date_reference" in codes
        assert {source["source_kind"] for source in result["context_snapshot"]["sources"]} >= {"actual_entry", "p6_task", "task_plan_mapping", "p6_import"}
        # 原批准记录正常更正后净实绩为0，不得把冲正误判为跨日“倒退”。
        await request("pm", "POST", f"/daily-logs/{original['id']}/correct-approval", json={"reason": "合成冲正回归"})
        second = await request("tech", "POST", f"/daily-logs/{current['id']}/evidence-reviews", json={"expected_version": 1, "use_ai": False})
        assert "target_exceeded" not in {finding["code"] for finding in second["findings"]}
        assert all("倒退" not in finding["title"] for finding in second["findings"])
    asyncio.run(_run_http(monkeypatch, tmp_path, scenario))
