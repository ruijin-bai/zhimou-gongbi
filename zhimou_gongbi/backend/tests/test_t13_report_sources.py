"""T13 报告来源冻结、证据包校验与更正传播的行为测试。

依据 R06（更正保留旧内容）、R10（已发布报告不可被重算覆盖）、R14（完整性校验须含文件内容摘要）、
R15（哈希不构成真实性证明）。覆盖清单 T13 的验收项：
- 逐项可跳回原记录；
- 文件字节被换掉时**检出失败**，而不是"ID 还在就算通过"；
- 无摘要的历史报告标为"无法判定"，不得当作通过；
- 更正后生成新修订，旧件不被覆盖，且能反查受影响报告。
"""
import asyncio
import hashlib
import uuid
from datetime import date, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.exceptions import ConflictException, ValidationException
from app.database import async_session_factory
from app.main import app
from app.models.daily_log import DailyLog, DailyLogStatus
from app.models.fact_ledger import ActualEntry, ActualEntryKind, WorkTask
from app.models.image import SiteImage
from app.models.project import Project
from app.models.report import MonthlyReport, ReportStatus, WeeklyReport
from app.models.report_source import ReportSource, ReportSourceKind
from app.models.user import User, UserRole
from app.services.fact_ledger_service import FactLedgerService
from app.services.report_source_service import ReportSourceService


@pytest.fixture(autouse=True)
def _synthetic_evidence_root(tmp_path, monkeypatch):
    from app.config import settings
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path))


@pytest.fixture(scope="module", autouse=True)
def _prepare_tables():
    from tests.test_workpoint_tree import login
    with TestClient(app) as client:
        login(client, "admin", "admin123")
        yield


async def _project():
    async with async_session_factory() as db:
        admin = (await db.execute(select(User).where(User.role == UserRole.admin))).scalars().first()
        # 账本的服务端编审分离要求「发布人 ≠ 日报编制人」(R05)：
        # 用例里若让 admin 既当编制人又当发布人，会被（正确地）拒绝，所以单独取一个技术员。
        tech = (await db.execute(select(User).where(User.role != UserRole.admin))).scalars().first()
        project = Project(
            name=f"T13-{uuid.uuid4().hex[:6]}", code=f"T13-{uuid.uuid4().hex[:6]}",
            status="active", is_active=True,
        )
        db.add(project)
        await db.commit()
        return str(project.id), str(admin.id), str(tech.id)


def test_freeze_sources_is_idempotent_and_links_back(tmp_path):
    """冻结来源：重复冻结不新增行；每条都能给出跳回路径。"""
    async def run():
        project_id, admin_id, tech_id = await _project()
        async with async_session_factory() as db:
            from app.models.workpoint import Workpoint

            wp = Workpoint(project_id=project_id, name="T13 分项", code=f"T13-{uuid.uuid4().hex[:4]}",
                           node_type="subdivision", status="active")
            db.add(wp)
            await db.flush()
            log = DailyLog(project_id=project_id, workpoint_id=wp.id, date=date(2026, 6, 1),
                           created_by=admin_id, status=DailyLogStatus.submitted, process="p", completion="c",
                           version=3)
            evidence_file = tmp_path / "evidence.jpg"
            evidence_file.write_bytes(b"original-bytes")
            digest = hashlib.sha256(evidence_file.read_bytes()).hexdigest()
            image = SiteImage(
                project_id=project_id, workpoint_id=wp.id,
                file_path=str(evidence_file), original_filename="evidence.jpg",
                uploaded_by=admin_id, content_sha256=digest,
            )
            report = WeeklyReport(
                project_id=project_id, week_start=date(2026, 6, 1), week_end=date(2026, 6, 7),
                status=ReportStatus.submitted, scope_key="project", revision_number=1,
            )
            db.add_all([log, image, report])
            await db.commit()

            first = await ReportSourceService.freeze_sources(
                db, report_kind="weekly", report_id=str(report.id), project_id=project_id,
                report_revision=1, daily_logs=[log], images=[image],
            )
            await db.commit()
            second = await ReportSourceService.freeze_sources(
                db, report_kind="weekly", report_id=str(report.id), project_id=project_id,
                report_revision=1, daily_logs=[log], images=[image],
            )
            await db.commit()
            assert first["created"] == 2
            assert second["created"] == 0, "同一来源重复冻结不得新增行"

            listed = await ReportSourceService.list_sources(
                db, report_kind="weekly", report_id=str(report.id),
            )
            assert len(listed) == 2
            by_kind = {item["source_kind"]: item for item in listed}
            assert by_kind[ReportSourceKind.daily_log]["link"].startswith("/daily-logs/")
            assert by_kind[ReportSourceKind.image]["link"].startswith("/images?focus=")
            assert by_kind[ReportSourceKind.image]["content_sha256"] == digest
    asyncio.run(run())


def test_integrity_detects_changed_bytes_and_missing_file(tmp_path):
    """R14：图片字节被换掉必须检出失败 —— 只校验 ID 是过不了关的。"""
    async def run():
        project_id, admin_id, tech_id = await _project()
        async with async_session_factory() as db:
            from app.models.workpoint import Workpoint

            wp = Workpoint(project_id=project_id, name="T13B 分项", code=f"T13B-{uuid.uuid4().hex[:4]}",
                           node_type="subdivision", status="active")
            db.add(wp)
            await db.flush()
            file_path = tmp_path / "photo.jpg"
            file_path.write_bytes(b"first-version")
            digest = hashlib.sha256(file_path.read_bytes()).hexdigest()
            image = SiteImage(
                project_id=project_id, workpoint_id=wp.id, file_path=str(file_path),
                original_filename="photo.jpg", uploaded_by=admin_id, content_sha256=digest,
            )
            report = MonthlyReport(
                project_id=project_id, month="2026-06", status=ReportStatus.submitted,
                scope_key="project", revision_number=1,
            )
            db.add_all([image, report])
            await db.commit()
            await ReportSourceService.freeze_sources(
                db, report_kind="monthly", report_id=str(report.id), project_id=project_id,
                report_revision=1, images=[image],
            )
            await db.commit()

            ok = await ReportSourceService.verify_integrity(
                db, report_kind="monthly", report_id=str(report.id),
            )
            assert ok["verdict"] == "intact"
            assert ok["intact"] == 1

            # 字节被换掉
            file_path.write_bytes(b"tampered-version")
            changed = await ReportSourceService.verify_integrity(
                db, report_kind="monthly", report_id=str(report.id),
            )
            assert changed["verdict"] == "changed"
            assert "字节" in changed["changed"][0]["reason"]
            assert changed["changed"][0]["expected_sha256"] == digest

            # 文件被删
            file_path.unlink()
            missing = await ReportSourceService.verify_integrity(
                db, report_kind="monthly", report_id=str(report.id),
            )
            assert missing["verdict"] == "changed"
            assert "缺失" in missing["changed"][0]["reason"]

            # 限制声明里必须写清"哈希不等于真实性证明"（R15）
            assert any("不构成工程真实性证明" in item for item in missing["limits"])
    asyncio.run(run())


def test_history_without_digest_is_unverifiable_not_passed():
    """历史报告没有摘要：只能标'无法判定'，**不得**当作通过。"""
    async def run():
        project_id, admin_id, tech_id = await _project()
        async with async_session_factory() as db:
            from app.models.workpoint import Workpoint

            wp = Workpoint(project_id=project_id, name="T13C 分项", code=f"T13C-{uuid.uuid4().hex[:4]}",
                           node_type="subdivision", status="active")
            db.add(wp)
            await db.flush()
            legacy_image = SiteImage(
                project_id=project_id, workpoint_id=wp.id, file_path="/nonexistent/legacy.jpg",
                original_filename="legacy.jpg", uploaded_by=admin_id, content_sha256=None,
            )
            report = MonthlyReport(
                project_id=project_id, month="2026-07", status=ReportStatus.submitted,
                scope_key="project", revision_number=1,
            )
            db.add_all([legacy_image, report])
            await db.commit()
            await ReportSourceService.freeze_sources(
                db, report_kind="monthly", report_id=str(report.id), project_id=project_id,
                report_revision=1, images=[legacy_image],
            )
            await db.commit()

            result = await ReportSourceService.verify_integrity(
                db, report_kind="monthly", report_id=str(report.id),
            )
            assert result["verdict"] == "unverifiable"
            assert "无法比对字节" in result["unverifiable"][0]["reason"]
            assert result["intact"] == 0
    asyncio.run(run())


def test_freeze_rejects_unknown_report_kind():
    async def run():
        project_id, _admin, _tech = await _project()
        async with async_session_factory() as db:
            with pytest.raises(ValidationException, match="weekly 或 monthly"):
                await ReportSourceService.freeze_sources(
                    db, report_kind="daily", report_id=str(uuid.uuid4()),
                    project_id=project_id, report_revision=1,
                )
    asyncio.run(run())


def test_correction_propagation_creates_new_revision_without_touching_old():
    """实绩更正后：引用了它的已发布报告生成**新修订草稿**，旧件保持不变。"""
    async def run():
        project_id, admin_id, tech_id = await _project()
        async with async_session_factory() as db:
            from app.models.workpoint import Workpoint

            wp = Workpoint(project_id=project_id, name="T13D 分项", code=f"T13D-{uuid.uuid4().hex[:4]}",
                           node_type="subdivision", status="active")
            db.add(wp)
            await db.flush()
            task = await FactLedgerService.create_work_task(
                db, project_id=project_id, workpoint_id=str(wp.id),
                process_code="FILL", unit="m3", created_by=admin_id,
            )
            log = DailyLog(project_id=project_id, workpoint_id=wp.id, date=date(2026, 6, 5),
                           created_by=tech_id, status=DailyLogStatus.submitted, process="p", completion="c")
            db.add(log)
            await db.flush()
            entry = await FactLedgerService.release_actual_entry(
                db, work_task_id=str(task.id), quantity=100, unit="m3",
                occurrence_date=date(2026, 6, 5), released_by=admin_id, source_log_id=str(log.id),
            )
            report = WeeklyReport(
                project_id=project_id, week_start=date(2026, 6, 1), week_end=date(2026, 6, 7),
                status=ReportStatus.submitted, scope_key="project", revision_number=1,
                revision_reason=None,
            )
            db.add(report)
            await db.commit()

            await ReportSourceService.freeze_sources(
                db, report_kind="weekly", report_id=str(report.id), project_id=project_id,
                report_revision=1, actual_entries=[entry],
            )
            await db.commit()

            # 先做更正（冲正 + 替代）
            await FactLedgerService.correct_actual_entry(
                db, entry_id=str(entry.id), reason="复核后按 80 计入",
                corrected_by=admin_id, new_quantity=80, propagate_reports=False,
            )
            await db.commit()

            result = await ReportSourceService.propagate_correction(
                db, original_entry_id=str(entry.id),
                correction_reason="复核后按 80 计入", actor_id=admin_id,
            )
            await db.commit()

            assert result["affected"] == 1
            assert len(result["created_revisions"]) == 1
            created = result["created_revisions"][0]
            assert created["original_report_id"] == str(report.id)
            assert created["new_revision_number"] == 2

            # 旧件不死：仍是 submitted，内容未变
            await db.refresh(report)
            assert report.status == ReportStatus.submitted
            assert report.revision_number == 1

            # 新修订是草稿且指回原件
            draft = (await db.execute(
                select(WeeklyReport).where(WeeklyReport.id == created["new_revision_id"])
            )).scalars().one()
            assert draft.status == ReportStatus.draft
            assert str(draft.revision_of_id) == str(report.id)
            assert "实绩更正传播" in (draft.revision_reason or "")

            # 新修订也冻结了更正行来源（可追溯"为什么改了"）
            new_sources = await ReportSourceService.list_sources(
                db, report_kind="weekly", report_id=str(draft.id),
            )
            assert any(item["source_kind"] == ReportSourceKind.actual_entry for item in new_sources)
    asyncio.run(run())


def test_correction_propagation_skips_draft_reports():
    """草稿报告本来就会重算：不生成修订，如实说明跳过原因。"""
    async def run():
        project_id, admin_id, tech_id = await _project()
        async with async_session_factory() as db:
            from app.models.workpoint import Workpoint

            wp = Workpoint(project_id=project_id, name="T13E 分项", code=f"T13E-{uuid.uuid4().hex[:4]}",
                           node_type="subdivision", status="active")
            db.add(wp)
            await db.flush()
            task = await FactLedgerService.create_work_task(
                db, project_id=project_id, workpoint_id=str(wp.id),
                process_code="BASE", unit="m3", created_by=admin_id,
            )
            log = DailyLog(project_id=project_id, workpoint_id=wp.id, date=date(2026, 6, 6),
                           created_by=tech_id, status=DailyLogStatus.submitted, process="p", completion="c")
            db.add(log)
            await db.flush()
            entry = await FactLedgerService.release_actual_entry(
                db, work_task_id=str(task.id), quantity=50, unit="m3",
                occurrence_date=date(2026, 6, 6), released_by=admin_id, source_log_id=str(log.id),
            )
            report = WeeklyReport(
                project_id=project_id, week_start=date(2026, 6, 1), week_end=date(2026, 6, 7),
                status=ReportStatus.draft, scope_key="project", revision_number=1,
            )
            db.add(report)
            await db.commit()
            await ReportSourceService.freeze_sources(
                db, report_kind="weekly", report_id=str(report.id), project_id=project_id,
                report_revision=1, actual_entries=[entry],
            )
            await db.commit()

            result = await ReportSourceService.propagate_correction(
                db, original_entry_id=str(entry.id), correction_reason="测试", actor_id=admin_id,
            )
            assert result["affected"] == 1
            assert result["created_revisions"] == []
            assert "草稿" in result["skipped"][0]["reason"]
    asyncio.run(run())


def test_correction_propagation_without_references_is_noop():
    async def run():
        project_id, admin_id, tech_id = await _project()
        async with async_session_factory() as db:
            result = await ReportSourceService.propagate_correction(
                db, original_entry_id=str(uuid.uuid4()), correction_reason="无引用", actor_id=admin_id,
            )
            assert result["affected"] == 0
            assert "没有已发布报告引用" in result["note"]
    asyncio.run(run())


# ============================================================ 生成链路接线（T13 收口）

def test_generating_report_freezes_sources_automatically():
    """接线验证：走真实接口生成周报后，来源必须**自动**落 `report_sources`。

    这是 T13 之前的主要缺口 —— 服务层实现了但生成链路没调用它。
    """
    async def run():
        from fastapi.testclient import TestClient

        from tests.test_workpoint_tree import BASE, auth_header, create_project, create_workpoint, login

        with TestClient(app) as client:
            admin = login(client, "admin", "admin123")
            project = create_project(client, admin, f"T13W-{uuid.uuid4().hex[:8]}")
            workpoint = create_workpoint(client, admin, {
                "project_id": project, "name": "T13 接线分项",
                "code": f"T13W-{uuid.uuid4().hex[:8]}", "node_type": "subdivision",
            })
            me = client.get(f"{BASE}/auth/me", headers=auth_header(admin)).json()["data"]["id"]

            async with async_session_factory() as db:
                log = DailyLog(
                    project_id=project, workpoint_id=workpoint["id"], date=date(2026, 9, 21),
                    created_by=me, status=DailyLogStatus.submitted, process="填筑",
                    completion="完成", personnel_count=5, machinery_count=1,
                    quantity_done=100, quantity_unit="m3", version=2,
                )
                db.add(log)
                await db.commit()
                log_id = str(log.id)

            response = client.post(
                f"{BASE}/reports/weekly/generate", headers=auth_header(admin),
                json={"project_id": project, "week_start": "2026-09-21"},
            )
            assert response.status_code == 200, response.text
            report_id = response.json()["data"]["id"]

            async with async_session_factory() as db:
                sources = await ReportSourceService.list_sources(
                    db, report_kind="weekly", report_id=report_id,
                )
                verdict = await ReportSourceService.verify_integrity(
                    db, report_kind="weekly", report_id=report_id,
                )
            kinds = {item["source_kind"] for item in sources}
            assert ReportSourceKind.daily_log in kinds, "生成周报必须自动冻结来源日报"
            log_source = next(item for item in sources if item["source_kind"] == ReportSourceKind.daily_log)
            assert log_source["source_id"] == log_id
            assert log_source["source_version"] == 2
            assert log_source["link"] == f"/daily-logs/{log_id}"
            assert verdict["verdict"] == "intact"
            assert verdict["total_sources"] >= 1
    asyncio.run(run())
