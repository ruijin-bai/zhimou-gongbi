"""Owned empty-046 fixture for real HTTP J03/Q01 UI acceptance, never production.

Only creates synthetic input records and a normally frozen draft report. No AI
observation, evidence-review result, narrative, or successful AI state is seeded.
"""
import asyncio
from datetime import date, datetime
from decimal import Decimal
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("c04_owned_guard", ROOT / "c04_integrated_fixture.py")
guard = importlib.util.module_from_spec(spec)
spec.loader.exec_module(guard)
PASSWORD = "R07-Synthetic-Only-2026!"


async def create_fixture():
    root, uploads, token, url = guard.environment_gate()
    destination = root / "r07-fixture.json"
    if destination.exists():
        guard.refuse("R07 fixture already exists")
    port = int(os.environ.get("ZHIMOU_R07_PROVIDER_PORT", "0"))
    if not 1024 <= port <= 65535 or port in {3000, 8001}:
        guard.refuse("explicit independent receiver port required")
    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
    from sqlalchemy.pool import NullPool
    engine = create_async_engine(url, poolclass=NullPool)
    try:
        async with engine.connect() as conn:
            async with conn.begin():
                await conn.execute(text("SET TRANSACTION READ ONLY"))
                await guard.empty_target(conn, url)
        from pydantic_settings.sources import DotEnvSettingsSource
        DotEnvSettingsSource.__call__ = lambda self: {}
        DotEnvSettingsSource._read_env_files = lambda self: {}
        sys.path.insert(0, str(guard.BACKEND))
        from app.config import settings
        from sqlalchemy.engine import make_url
        if make_url(settings.DATABASE_URL) != url or guard.plain_path(settings.UPLOAD_DIR) != uploads:
            guard.refuse("application settings differ from validated owned target")
        from app.core.security import hash_password
        from app.models.user import User, UserRole
        from app.models.project import Project
        from app.models.user_project_link import UserProjectLink
        from app.models.workpoint import Workpoint
        from app.models.fact_ledger import WorkTask, ActualEntry, TaskPlanMapping, SourceKind
        from app.models.image import SiteImage
        from app.models.daily_log import DailyLog, DailyLogImage, DailyLogStatus
        from app.models.p6 import P6Import, P6Task
        from app.models.report import WeeklyReport
        from app.services.report_service import ReportService
        old = datetime(2026, 9, 1)
        day = date(2026, 10, 1)
        async with engine.begin() as conn:
            await conn.execute(text("SET LOCAL lock_timeout='10s'"))
            await guard.empty_target(conn, url, lock=True)
            async with AsyncSession(bind=conn, expire_on_commit=False) as db:
                project = Project(name="R07 联合核查与报告合成验收", code="R07-SYN-" + token,
                                  description="全部输入合成；本机受控协议不是实际模型或现场证据", created_at=old)
                manager = User(username="r07-manager-" + token, full_name="合成经理", role=UserRole.manager,
                               password_hash=hash_password(PASSWORD), is_active=True, created_at=old)
                author = User(username="r07-author-" + token, full_name="合成编制人", role=UserRole.technician,
                              password_hash=hash_password(PASSWORD), is_active=True, created_at=old)
                db.add_all([project, manager, author]); await db.flush()
                db.add_all([UserProjectLink(project_id=project.id, user_id=u.id) for u in (manager, author)])
                wp = Workpoint(project_id=project.id, name="R07 合成排水部位", code="R07-WP")
                db.add(wp); await db.flush()
                task = WorkTask(project_id=project.id, workpoint_id=wp.id, process_code="R07-DRAIN",
                                process_name="合成排水施工", metric_code="quantity", unit="m", target_quantity=100,
                                source_kind=SourceKind.synthetic, created_by=manager.id, owner_id=author.id,
                                created_at=old, updated_at=old)
                db.add(task); await db.flush()
                plan = P6Import(project_id=project.id, file_name="r07-synthetic.xer", sha256="b" * 64,
                                imported_by=manager.id, imported_at=old, created_at=old, task_count=1,
                                aligned_count=1, data_date=day, baseline_name="合成日期参考")
                db.add(plan); await db.flush()
                activity = P6Task(project_id=project.id, import_id=plan.id, task_id="R07-A", task_code="R07-A",
                                  task_name="合成排水作业", planned_start=date(2026, 9, 1), planned_end=date(2026, 9, 30),
                                  planned_quantity=100, quantity_unit="m", workpoint_id=wp.id, work_task_id=task.id,
                                  mapping_status="confirmed", mapping_confirmed_at=old, mapping_confirmed_by=manager.id,
                                  allocation_rule="sole", allocation_ratio=1, excluded=False,
                                  source_snapshot={"synthetic": True, "sha256": "b" * 64}, created_at=old)
                db.add(activity); await db.flush()
                db.add(TaskPlanMapping(project_id=project.id, import_id=plan.id, p6_task_id=activity.id,
                                       work_task_id=task.id, allocation_ratio=1, confirmed_by=manager.id, confirmed_at=old))
                log = DailyLog(project_id=project.id, workpoint_id=wp.id, work_task_id=task.id, created_by=author.id,
                               date=day, status=DailyLogStatus.draft, version=1, source_kind="synthetic",
                               process="合成排水施工", construction_part="R07 合成排水部位",
                               completion="合成申报文字，完成工程量尚待核实。", issues="原件与申报范围需现场复核。",
                               next_day_plan="人工次日计划原稿", quantity_done=None, quantity_unit="m",
                               personnel_count=None, machinery_count=None, created_at=datetime(2026, 10, 1, 9),
                               updated_at=datetime(2026, 10, 1, 9))
                db.add(log); await db.flush()
                history = DailyLog(project_id=project.id, workpoint_id=wp.id, work_task_id=task.id,
                    created_by=author.id, date=date(2026, 9, 30), status=DailyLogStatus.submitted,
                    version=1, revision_number=1, source_kind="synthetic", process="合成排水施工",
                    completion="仅供验收的合成历史批准记录", quantity_done=Decimal("17"), quantity_unit="m",
                    approved_by=manager.id, approved_at=datetime(2026, 9, 30, 12),
                    output_value_published_by=manager.id, output_value_published_at=datetime(2026, 9, 30, 12),
                    created_at=datetime(2026, 9, 30, 8), updated_at=datetime(2026, 9, 30, 12))
                db.add(history); await db.flush()
                uploads.mkdir(parents=True, exist_ok=True)
                images = []
                for index in range(2):
                    content = guard.png_bytes(index)
                    path = uploads / ("r07-synthetic-" + str(index) + ".png")
                    with path.open("xb") as handle: handle.write(content)
                    sha = hashlib.sha256(content).hexdigest()
                    image = SiteImage(project_id=project.id, workpoint_id=wp.id, uploaded_by=author.id,
                                      file_path=str(path), thumbnail_path=str(path), original_filename=path.name,
                                      content_sha256=sha, file_size_bytes=len(content), file_type="image/png",
                                      source_kind="synthetic", capture_time=datetime(2026, 10, 1, 8),
                                      created_at=datetime(2026, 10, 1, 9), remark="原生合成PNG，非现场照片")
                    db.add(image); await db.flush()
                    db.add(DailyLogImage(daily_log_id=log.id, image_id=image.id))
                    images.append({"id": str(image.id), "path": str(path), "sha256": sha})
                replacement = uploads / "r07-synthetic-replacement.png"
                replacement_content = guard.png_bytes(2)
                with replacement.open("xb") as handle: handle.write(replacement_content)
                # Minimal synthetic approved-ledger inputs, as in existing report tests.
                # Only historical synthetic approval is seeded, never the current draft.
                entries = []
                for index, (quantity, price, currency) in enumerate((("10", "2", "USD"), ("5", "3", "NGN"), ("2", None, None))):
                    row = ActualEntry(project_id=project.id, work_task_id=task.id, quantity=Decimal(quantity),
                                      source_log_id=history.id, source_revision=1,
                                      unit="m", metric_code="quantity", source_kind=SourceKind.synthetic,
                                      unit_price=Decimal(price) if price else None, currency=currency,
                                      occurrence_date=date(2026, 9, 30), released_at=datetime(2026, 9, 30, 12),
                                      released_by=manager.id, release_key="r07-" + token + "-" + str(index))
                    db.add(row); entries.append(row)
                await db.flush()
                start, end, cutoff = date(2026, 9, 28), date(2026, 10, 4), datetime(2026, 10, 5)
                generated = await ReportService.generate_weekly_report(start.isoformat(), None, db,
                    project_id=str(project.id), as_of=end, fact_cutoff=cutoff)
                report = await db.get(WeeklyReport, generated["id"])
                report.progress = "人工周报进展原稿"
                report.next_week_plan = "人工下周计划原稿"
                await db.flush()
                for table in ("evidence_reviews", "ai_observations", "recognition_results"):
                    if await db.scalar(text("SELECT count(*) FROM " + table)):
                        guard.refuse("fixture must not insert successful AI outputs")
                payload = {"schema_version": "r07_joint_report_fixture_v1", "owned": True, "synthetic": True,
                    "owned_root": str(root), "uploads_root": str(uploads),
                    "project": {"id": str(project.id), "name": project.name, "code": project.code},
                    "workpoint": {"id": str(wp.id), "name": wp.name},
                    "work_task": {"id": str(task.id), "name": task.process_name},
                    "import_id": str(plan.id), "p6_task_id": str(activity.id),
                    "accounts": {key: {"id": str(u.id), "username": u.username, "password": PASSWORD,
                                       "role": u.role.value} for key, u in (("manager", manager), ("author", author))},
                    "daily_log": {"id": str(log.id), "date": day.isoformat(), "version": log.version,
                                  "status": "draft", "process": log.process, "completion": log.completion,
                                  "next_day_plan": log.next_day_plan},
                    "historical_log_id": str(history.id),
                    "images": images, "ledger_ids": [str(row.id) for row in entries],
                    "weekly_report": {"id": str(report.id), "week_start": start.isoformat(), "week_end": end.isoformat(),
                                      "as_of": end.isoformat(), "fact_cutoff": cutoff.isoformat() + "Z",
                                      "progress": report.progress, "next_week_plan": report.next_week_plan},
                    "expected": {"net_quantity": "17", "unit": "m", "source_kind": "synthetic",
                                 "amounts": {"USD": "20", "NGN": "15"}, "entries_without_price": 1,
                                 "current_quantity_done": None, "ai_outputs_preseeded": False,
                                 "target_quantity": "100", "joint_image_count": 2},
                    "joint_expected": {"title": "合成原件与申报范围待核",
                        "suggestion_text": "请核对本次申报范围与原件，补充现场复核记录。",
                        "cited_image_ids": [item["id"] for item in images], "cited_image_field": "byte_sha256",
                        "daily_log_field": "completion"},
                    "report_expected": {"next_plan_explanation": "建议核对合成排水施工的范围与缺价依据。"},
                    "invalidation": {"image_id": images[0]["id"], "path": images[0]["path"],
                        "original_sha256": images[0]["sha256"], "replacement_path": str(replacement),
                        "replacement_sha256": hashlib.sha256(replacement_content).hexdigest()},
                    "provider": {"kind": "controlled_loopback_http", "port": port,
                                 "key": "r07-synthetic-only-key-" + str(port),
                                 "base_url": "http://127.0.0.1:" + str(port) + "/v1",
                                 "ai_provider": "gpt-4o", "model_protocol": "gpt-4o",
                                 "limitations": "合成协议响应，不是真实模型或语义准确率验收"}}
        with destination.open("x", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2)
        return destination
    finally:
        await engine.dispose()


if __name__ == "__main__":
    try: print(str(asyncio.run(create_fixture())))
    except Exception as error:
        print("R07 fixture refused/failed: " + type(error).__name__, file=sys.stderr)
        raise SystemExit(1) from None
