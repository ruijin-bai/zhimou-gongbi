"""Create C04 synthetic browser fixtures in an owned, migrated, EMPTY PG only.

Run with the backend venv; no dotenv, seed, migration, app lifespan or HTTP call.
The controller supplies the owned environment and starts the server afterwards.
This script never creates an Issue/Decision or signs a login token.
"""
from __future__ import annotations

import asyncio
from datetime import date, datetime
from decimal import Decimal
import hashlib
import json
import os
from pathlib import Path
import re
import struct
import sys
import zlib


REPO = Path(__file__).resolve().parent.parent
BACKEND = REPO / "zhimou_gongbi" / "backend"
PASSWORD = "C04-Synthetic-Only-2026!"
AS_OF = "2026-10-01"
CUTOFF = "2026-10-01T23:59:59Z"


def refuse(message):
    raise RuntimeError(message)


def plain_path(raw):
    if not raw or not isinstance(raw, str) or raw.startswith(("\\\\", "//")):
        refuse("explicit local owned path required")
    path = Path(raw)
    if not path.is_absolute():
        refuse("owned paths must be absolute")
    if any(p.is_symlink() or getattr(p, "is_junction", lambda: False)()
           for p in (path, *path.parents)):
        refuse("owned paths must not contain links")
    return path.resolve()


def environment_gate():
    """Validate declarations before importing any application/configuration code."""
    from sqlalchemy.engine import make_url

    if os.environ.get("ZHIMOU_TEST_SYNTHETIC_FIXTURES") != "1":
        refuse("synthetic fixture opt-in required")
    if any(os.environ.get(k) != "false" for k in ("SEED_DEMO_DATA", "OUTBOX_DISPATCH_ENABLED")):
        refuse("product seeding and outbound dispatch must be explicitly disabled")
    root = plain_path(os.environ.get("ZHIMOU_TEST_RUNTIME_ROOT"))
    matched = re.fullmatch(r"mainline-pg-(\d{8}T\d{6}Z)-([a-f0-9]{12})", root.name)
    if root.parent != (REPO / ".runtime").resolve() or not root.is_dir() or not matched:
        refuse("requires existing repository-owned random M11 run directory")
    datetime.strptime(matched[1], "%Y%m%dT%H%M%SZ")
    token = matched[2]
    uploads = plain_path(os.environ.get("UPLOAD_DIR"))
    if uploads == root or not uploads.is_relative_to(root):
        refuse("uploads must be a dedicated directory inside this owned run")
    if uploads.exists() and (not uploads.is_dir() or any(uploads.iterdir())):
        refuse("fixture uploads directory must be absent or empty")
    if (root / "integration-fixture.json").exists():
        refuse("fixture already exists; do not overwrite or rerun")
    try:
        url = make_url(os.environ.get("DATABASE_URL", ""))
        valid = (url.drivername == "postgresql+asyncpg" and url.host == "127.0.0.1"
                 and url.username == "m11_" + token
                 and url.database in {"m11_" + token, "m11_" + token + "_integrated"}
                 and url.port is not None and 1 <= url.port <= 65535
                 and bool(url.password) and not url.query)
        declared_test_url = os.environ.get("ZHIMOU_TEST_PG_DSN")
        if declared_test_url and make_url(declared_test_url) != url:
            valid = False
    except Exception:
        refuse("invalid owned PostgreSQL declaration")
    if not valid:
        refuse("PostgreSQL URL does not match this random owned run")
    if "app.config" in sys.modules or "app.database" in sys.modules:
        refuse("run fixture in a fresh process before importing application settings")
    return root, uploads, token, url


async def empty_target(connection, url, *, lock=False):
    """Read metadata/count existence only after identity; never dump row contents."""
    from sqlalchemy import text

    actual = (await connection.execute(text("SELECT current_database(), current_user"))).one()
    if tuple(actual) != (url.database, url.username):
        refuse("actual database/user differs from the owned declaration")
    revisions = (await connection.execute(text("SELECT version_num FROM public.alembic_version"))).scalars().all()
    if revisions != ["046_measure_decisions"]:
        refuse("fixture requires an already migrated, exactly 046 owned database")
    tables = (await connection.execute(text(
        "SELECT tablename FROM pg_tables WHERE schemaname='public' ORDER BY tablename"
    ))).scalars().all()
    required = {"users", "projects", "work_tasks", "task_plan_mappings", "actual_entries",
                "site_images", "issues", "measure_decisions", "measure_decision_reviews"}
    if not required.issubset(tables):
        refuse("owned migration schema is incomplete")
    quote = connection.dialect.identifier_preparer.quote
    if lock:
        # Prevent a second fixture/server writer from entering between the check and commit.
        names = ", ".join("public." + quote(name) for name in tables)
        await connection.execute(text("LOCK TABLE " + names + " IN SHARE ROW EXCLUSIVE MODE"))
    for name in tables:
        if name == "alembic_version":
            continue
        if await connection.scalar(text("SELECT EXISTS (SELECT 1 FROM public." + quote(name) + " LIMIT 1)")):
            refuse("owned business tables must all be empty; fixture/imported data already present")


def png_bytes(index):
    """Generate actual, distinct PNG bytes using only stdlib; these are not site photos."""
    width, height = 128, 96
    colors = ((36, 88, 142), (54, 142, 88), (142, 88, 36))
    rgb = colors[index]
    rows = []
    for y in range(height):
        row = bytearray(b"\x00")
        for x in range(width):
            row.extend(rgb if (x // 16 + y // 16) % 2 else (240, 240, 240))
        rows.append(bytes(row))
    raster = b"".join(rows)
    def chunk(kind, content):
        return struct.pack(">I", len(content)) + kind + content + struct.pack(">I", zlib.crc32(kind + content) & 0xffffffff)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"tEXt", b"Description\x00SYNTHETIC C04 ACCEPTANCE ONLY")
            + chunk(b"IDAT", zlib.compress(raster)) + chunk(b"IEND", b""))


async def create_fixture():
    root, uploads, token, url = environment_gate()
    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
    from sqlalchemy.pool import NullPool

    engine = create_async_engine(url, poolclass=NullPool)
    try:
        async with engine.connect() as connection:
            async with connection.begin():
                await connection.execute(text("SET TRANSACTION READ ONLY"))
                await empty_target(connection, url)

        # Disable dotenv loading before the first app import, only in this fixture process.
        from pydantic_settings.sources import DotEnvSettingsSource
        DotEnvSettingsSource.__call__ = lambda self: {}
        DotEnvSettingsSource._read_env_files = lambda self: {}
        sys.path.insert(0, str(BACKEND))
        from app.config import settings
        from sqlalchemy.engine import make_url
        if make_url(settings.DATABASE_URL) != url or plain_path(settings.UPLOAD_DIR) != uploads:
            refuse("application settings do not match the validated owned target")
        from app.core.security import hash_password
        from app.models.project import Project
        from app.models.user import User, UserRole
        from app.models.user_project_link import UserProjectLink
        from app.models.workpoint import Workpoint
        from app.models.image import SiteImage
        from app.models.fact_ledger import WorkTask, TaskPlanMapping, ActualEntry, SourceKind
        from app.models.p6 import P6Import, P6Task

        old = datetime(2026, 9, 1)
        async with engine.begin() as connection:
            await connection.execute(text("SET LOCAL lock_timeout='10s'"))
            await empty_target(connection, url, lock=True)
            async with AsyncSession(bind=connection, expire_on_commit=False) as db:
                project = Project(name="C04 合成运行验收", code="C04-SYN-" + token,
                                  description="仅合成隔离验收，不是现场工程或真实成效", created_at=old)
                users = {}
                for key, role, label in (("manager", UserRole.manager, "合成经理"),
                                         ("owner", UserRole.technician, "合成责任人"),
                                         ("reviewer", UserRole.project_manager, "合成独立复查人")):
                    user = User(username="c04-" + key + "-" + token, full_name=label,
                                password_hash=hash_password(PASSWORD), role=role, is_active=True, created_at=old)
                    users[key] = user
                db.add_all([project, *users.values()])
                await db.flush()
                db.add_all(UserProjectLink(user_id=u.id, project_id=project.id) for u in users.values())
                wp = Workpoint(project_id=project.id, name="C04 合成施工部位")
                db.add(wp)
                await db.flush()
                task = WorkTask(project_id=project.id, workpoint_id=wp.id, process_code="C04-SYNTHETIC",
                                process_name="合成排水施工", metric_code="quantity", unit="m",
                                target_quantity=Decimal("100"), source_kind=SourceKind.synthetic,
                                owner_id=users["owner"].id, created_by=users["manager"].id, created_at=old)
                plan = P6Import(project_id=project.id, file_name="synthetic-c04.xer", sha256="a" * 64,
                                xer_project_name="C04 synthetic", baseline_name="合成固定基线",
                                data_date=date(2026, 10, 1), imported_by=users["manager"].id,
                                task_count=1, aligned_count=1, imported_at=old, created_at=old)
                db.add_all([task, plan])
                await db.flush()
                activity = P6Task(project_id=project.id, import_id=plan.id, task_id="synthetic-1",
                                  task_code="C04-A", task_name="合成方案作业", planned_start=date(2026, 9, 1),
                                  planned_end=date(2026, 10, 10), baseline_start=date(2026, 9, 1),
                                  baseline_end=date(2026, 10, 10), planned_quantity=Decimal("100"),
                                  quantity_unit="m", source_snapshot={"sha256": "a" * 64, "synthetic": True},
                                  workpoint_id=wp.id, work_task_id=task.id, mapping_status="confirmed",
                                  mapping_confirmed_by=users["manager"].id, mapping_confirmed_at=old,
                                  allocation_rule="sole", allocation_ratio=1, excluded=False, created_at=old)
                db.add(activity)
                await db.flush()
                mapping = TaskPlanMapping(project_id=project.id, import_id=plan.id, p6_task_id=activity.id,
                                          work_task_id=task.id, allocation_ratio=1,
                                          confirmed_by=users["manager"].id, confirmed_at=old, note="合成确认")
                db.add(mapping)
                ledger = []
                for label, quantity, day, released in (("baseline", "20", date(2026, 9, 2), datetime(2026, 9, 3)),
                                                        ("observation", "80", date(2026, 10, 2), datetime(2026, 10, 3))):
                    row = ActualEntry(project_id=project.id, work_task_id=task.id, metric_code="quantity",
                                      quantity=Decimal(quantity), unit="m", occurrence_date=day,
                                      released_at=released, released_by=users["manager"].id,
                                      release_key="c04-integrated-" + token + "-" + label,
                                      source_kind=SourceKind.synthetic)
                    db.add(row)
                    ledger.append(row)
                uploads.mkdir(parents=True, exist_ok=True)
                evidence = {}
                for index, (kind, actor) in enumerate((("discovery", "manager"), ("rectification", "owner"), ("review", "reviewer"))):
                    filename = "c04-synthetic-" + kind + ".png"
                    path = uploads / filename
                    content = png_bytes(index)
                    with path.open("xb") as handle:
                        handle.write(content)
                    sha = hashlib.sha256(content).hexdigest()
                    captured = datetime(2026, 10, 1) if index == 0 else datetime(2026, 10, 2)
                    img = SiteImage(project_id=project.id, workpoint_id=wp.id, uploaded_by=users[actor].id,
                                    file_path=str(path), thumbnail_path=str(path), original_filename=filename,
                                    file_type="image/png", file_size_bytes=len(content), content_sha256=sha,
                                    capture_time=captured, created_at=captured, source_kind="synthetic",
                                    remark="合成验收PNG，不是现场照片")
                    db.add(img)
                    await db.flush()
                    evidence[kind] = {"id": str(img.id), "path": str(path), "filename": filename, "sha256": sha}
                await db.flush()
                payload = {
                    "schema_version": "c04_integrated_fixture_v1", "synthetic": True, "owned": True,
                    "owned_root": str(root), "uploads_root": str(uploads),
                    "project": {"id": str(project.id), "name": project.name, "code": project.code},
                    "import_id": str(plan.id), "mapping_id": str(mapping.id),
                    "p6_task": {"id": str(activity.id), "task_id": activity.task_id, "name": activity.task_name},
                    "work_task": {"id": str(task.id), "name": task.process_name},
                    "workpoint": {"id": str(wp.id), "name": wp.name}, "evidence": evidence,
                    "accounts": {key: {"id": str(u.id), "username": u.username, "password": PASSWORD,
                                       "role": u.role.value} for key, u in users.items()},
                    "as_of": AS_OF, "fact_cutoff": CUTOFF,
                    "ledger": {"baseline_id": str(ledger[0].id), "observation_id": str(ledger[1].id),
                               "target_quantity": "100", "baseline_net": "20", "remaining_quantity": "80",
                               "unit": "m", "source_kind": "synthetic"},
                    "review": {"start_date": "2026-10-02", "end_date": "2026-10-03",
                               "fact_cutoff": "2026-10-04T00:00:00Z", "review_image_id": evidence["review"]["id"],
                               "quantity": "80", "unit": "m", "source_kind": "synthetic",
                               "production_shifts": "0.5", "preparation_shifts": "0", "cost_amount": None,
                               "cost_scope": "unspecified", "currency": None,
                               "assessment": "insufficient_evidence",
                               "measurement_basis": "合成岗位记录，仅验证同口径计算"},
                    "comparison": {"remainingQuantity": "80", "unit": "m", "availableShifts": "6", "currency": "USD",
                        "measures": [{"id": "current", "name": "当前组织", "productivity": "10", "preparationShifts": "1",
                                      "mobilizationCost": "0", "incrementalCostPerShift": "5", "basis": "合成岗位假设"},
                                     {"id": "resource", "name": "资源增配", "productivity": "20", "preparationShifts": "1",
                                      "mobilizationCost": "100", "incrementalCostPerShift": "10", "basis": "合成岗位假设"},
                                     {"id": "workface", "name": "作业面调整", "productivity": "8", "preparationShifts": "0",
                                      "mobilizationCost": "50", "incrementalCostPerShift": "3", "basis": "合成岗位假设"}]},
                    "expected_result": {"selected_option_name": "资源增配", "production_shifts": "4",
                                        "total_shifts": "5", "incremental_cost": "140",
                                        "observed_total_shifts": "0.5", "cost_delta": None},
                    "issue_id": None, "decision_id": None,
                    "limitations": ["全部身份、账本和PNG均合成", "观察区间不证明真实实施或因果效果",
                                    "决定和事项必须经真实UI创建", "网络/日历缺据按产品正常保留"],
                }
                for name in ("issues", "measure_decisions", "measure_decision_reviews"):
                    if await db.scalar(text("SELECT count(*) FROM public." + name)):
                        refuse("fixture must not create decisions or issues")
        # Only publish browser credentials/IDs after the DB transaction committed.
        with (root / "integration-fixture.json").open("x", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2)
        return root / "integration-fixture.json"
    finally:
        await engine.dispose()


if __name__ == "__main__":
    try:
        print(str(asyncio.run(create_fixture())))
    except Exception as error:
        # Never echo a SQL/connection exception or credential-bearing URL.
        print("C04 owned fixture refused/failed: " + type(error).__name__, file=sys.stderr)
        raise SystemExit(1) from None
