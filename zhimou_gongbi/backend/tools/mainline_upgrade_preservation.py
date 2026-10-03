"""Owned, initially empty M11 PG only: prove 036 -> 044 preserves sentinels.

Environment and a read-only empty-target check precede every application/Alembic
import. This never provisions Docker or reads dotenv/original business files.
"""
import asyncio
from dataclasses import dataclass, field
import json
import os
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
import re
import uuid

from sqlalchemy import MetaData, Table, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

BACKEND = Path(__file__).resolve().parents[1]
REPOSITORY = BACKEND.parents[1]
FROM_REVISION = "036_report_sources"
TO_REVISION = "044_effect_measurement"
EFFECT_TABLES = ("effect_studies", "effect_measurements", "effect_reviews", "effect_attachments", "effect_cost_reviews")
EFFECT_TRIGGERS = {
    "effect_studies": ("trg_effect_studies_guard", "zhimou_effect_study_guard"),
    **{name: ("trg_" + name + "_append_only", "zhimou_effect_append_only") for name in EFFECT_TABLES[1:]},
}


@dataclass(frozen=True)
class OwnedTarget:
    backend: Path
    root: Path
    url: object = field(repr=False)
    user: str
    database: str
    container: str


class PreservationRefused(RuntimeError):
    """Only constant, non-sensitive refusal messages may use this type."""


def _plain_path(value):
    if not isinstance(value, str) or not value or "\x00" in value or value.startswith(("\\\\", "//")):
        raise RuntimeError("owned acceptance path is invalid")
    supplied = Path(value).absolute()
    if any(part.is_symlink() or getattr(part, "is_junction", lambda: False)() for part in (supplied, *supplied.parents)):
        raise RuntimeError("owned acceptance paths must not contain links")
    return supplied.resolve()


def assert_owned_environment(environ=None):
    """Pure validation before imports/connections; diagnostics never contain DSNs."""
    env = os.environ if environ is None else environ
    if env.get("ZHIMOU_TEST_SYNTHETIC_FIXTURES") != "1":
        raise RuntimeError("explicit synthetic fixture opt-in is required")
    if env.get("SEED_DEMO_DATA") != "false" or env.get("OUTBOX_DISPATCH_ENABLED") != "false":
        raise RuntimeError("product seeding and outbound dispatch must remain disabled")
    try:
        backend = _plain_path(env.get("ZHIMOU_ACCEPTANCE_BACKEND"))
        root = _plain_path(env.get("ZHIMOU_TEST_RUNTIME_ROOT"))
        if backend != BACKEND or not backend.is_dir():
            raise RuntimeError("acceptance backend differs from this repository")
        matched = re.fullmatch(r"mainline-pg-(\d{8}T\d{6}Z)-([0-9a-f]{12})", root.name)
        if not matched or root.parent != (REPOSITORY / ".runtime").resolve() or not root.is_dir():
            raise RuntimeError("requires one existing repository-owned M11 run directory")
        datetime.strptime(matched[1], "%Y%m%dT%H%M%SZ")
    except (OSError, ValueError, TypeError):
        raise RuntimeError("owned acceptance path or run identifier is invalid") from None
    token = matched[2]
    user, database = "m11_" + token, "m11_" + token + "_legacy036"
    container = env.get("ZHIMOU_ACCEPTANCE_CONTAINER", "")
    container_match = re.fullmatch(r"zhimou_m11_pg_([0-9a-f]{32})", container)
    if not container_match or container_match[1][:12] != token:
        raise RuntimeError("container token differs from the owned run directory")
    if env.get("DB_USER") != user or env.get("DB_NAME") != database:
        raise RuntimeError("legacy database and user differ from the owned run token")
    try:
        url = make_url(env.get("DATABASE_URL", ""))
        test_url = make_url(env.get("ZHIMOU_TEST_PG_DSN", ""))
        port = int(env.get("ZHIMOU_ACCEPTANCE_PORT", ""))
        valid = (url.drivername == "postgresql+asyncpg" and url.host == "127.0.0.1"
            and url.username == user and url.database == database and url == test_url
            and 1 <= port <= 65535 and url.port == port and not url.query
            and bool(env.get("DB_PASSWORD")) and url.password == env.get("DB_PASSWORD"))
    except Exception:
        raise RuntimeError("owned PostgreSQL connection declaration is invalid") from None
    if not valid:
        raise RuntimeError("PostgreSQL connection does not match the owned legacy target")
    return OwnedTarget(backend, root, url, user, database, container)


async def _read_only_empty_target(target):
    """Only system catalogs are read; even a populated owned DB is refused."""
    engine = None
    try:
        engine = create_async_engine(target.url, poolclass=NullPool)
        async with engine.connect() as conn:
            await conn.execute(text("SET TRANSACTION READ ONLY"))
            identity = (await conn.execute(text("SELECT current_database(), current_user"))).one()
            if tuple(identity) != (target.database, target.user):
                raise PreservationRefused("actual PG database/user differs from the owned target")
            relations = (await conn.execute(text(
                "SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace "
                "WHERE n.nspname NOT IN ('pg_catalog','information_schema') "
                "AND n.nspname !~ '^pg_' "
                "AND c.relkind IN ('r','p','v','m','S','f')"
            ))).scalars().all()
            if relations:
                raise PreservationRefused("legacy preservation requires an initially empty database; user relations found")
            return {"read_only": True, "identity_matches": True, "initial_user_relations": 0}
    except PreservationRefused:
        raise
    except Exception:
        raise RuntimeError("owned PG read-only preflight failed; no migration was attempted") from None
    finally:
        if engine is not None:
            await engine.dispose()


async def _schema_evidence(target, expected_revision):
    engine = create_async_engine(target.url, poolclass=NullPool)
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SET TRANSACTION READ ONLY"))
            revisions = (await conn.execute(text("SELECT version_num FROM alembic_version"))).scalars().all()
            if revisions != [expected_revision]:
                raise RuntimeError("actual migration revision differs from the explicit preservation target")
            present = set((await conn.execute(text("SELECT tablename FROM pg_tables WHERE schemaname='public'"))).scalars().all())
            if expected_revision == FROM_REVISION:
                if present.intersection(EFFECT_TABLES):
                    raise RuntimeError("036 database unexpectedly contains effect tables")
                return {"revision": expected_revision, "effect_tables_present": False}
            if not set(EFFECT_TABLES).issubset(present):
                raise RuntimeError("044 effect table set is incomplete")
            counts = {name: await conn.scalar(text('SELECT COUNT(*) FROM public."' + name + '"')) for name in EFFECT_TABLES}
            if any(counts.values()):
                raise RuntimeError("migration must not manufacture historical effect studies or records")
            rows = (await conn.execute(text(
                "SELECT c.relname,t.tgname,p.proname,t.tgenabled::text,t.tgtype FROM pg_trigger t "
                "JOIN pg_class c ON c.oid=t.tgrelid JOIN pg_namespace n ON n.oid=c.relnamespace "
                "JOIN pg_proc p ON p.oid=t.tgfoid JOIN pg_namespace pn ON pn.oid=p.pronamespace "
                "WHERE NOT t.tgisinternal AND n.nspname='public' AND pn.nspname='public' "
                "AND c.relname IN ('effect_studies','effect_measurements','effect_reviews','effect_attachments','effect_cost_reviews')"
            ))).all()
            installed = {}
            for table, trigger, function, enabled, trigger_type in rows:
                if table in installed or EFFECT_TRIGGERS.get(table) != (trigger, function) or enabled not in {"O", "A"} or trigger_type != 27:
                    raise RuntimeError("044 effect guard binding, state or event set differs")
                installed[table] = {"trigger": trigger, "function": function, "enabled": True, "before_update_delete_row": True}
            if set(installed) != set(EFFECT_TABLES):
                raise RuntimeError("044 must install all five effective database guards")
            return {"revision": expected_revision, "effect_table_rows": counts, "effect_guards": installed}
    finally:
        await engine.dispose()


def value_json(value):
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, (uuid.UUID, Decimal)):
        return str(value)
    if hasattr(value, "value"):
        return value.value
    return value


def _disable_dotenv():
    from pydantic_settings.sources import DotEnvSettingsSource
    DotEnvSettingsSource._read_env_files = lambda self: {}
    DotEnvSettingsSource.__call__ = lambda self: {}


async def sentinel(write=False):
    target = assert_owned_environment()
    _disable_dotenv()
    from app.models import Project, User, Workpoint, DailyLog, WeeklyReport, MonthlyReport
    from app.models.fact_ledger import WorkTask, ActualEntry, ProjectSourceMapping
    from app.models.p6 import P6Import, P6Task
    from app.models.report_source import ReportSource
    from app.models.image import SiteImage
    from app.models.issue import Issue
    from app.models.warning import Warning, OutboxDelivery
    from app.models.dictionary import ProjectDictionary
    engine = create_async_engine(target.url, poolclass=NullPool)
    saved = {}
    try:
        async with engine.begin() as conn:
            def inspect_tables(sync):
                return {model.__tablename__: Table(model.__tablename__, MetaData(), autoload_with=sync)
                        for model in (Project, User, Workpoint, DailyLog, WorkTask, ActualEntry, WeeklyReport, P6Import, P6Task, ReportSource,
                                      SiteImage, MonthlyReport, Issue, Warning, OutboxDelivery, ProjectSourceMapping, ProjectDictionary)}
            tables = await conn.run_sync(inspect_tables)
            if write:
                if await conn.scalar(select(tables["projects"].c.id).limit(1)):
                    raise RuntimeError("legacy sentinel refuses an existing populated database")
                ids = {name: uuid.uuid4() for name in tables}
                rows = [
                    (Project, dict(code="SYNTHETIC-LEGACY036", name="Synthetic migration preservation")),
                    (User, dict(username="synthetic_legacy036", full_name="Synthetic legacy sentinel", password_hash="not-a-login-hash", role="admin")),
                    (Workpoint, dict(project_id=ids["projects"], code="LEGACY-WP", name="Legacy sentinel", node_type="unit")),
                    (WorkTask, dict(project_id=ids["projects"], workpoint_id=ids["workpoints"], process_code="LEGACY",
                        unit="m³", target_quantity=100, source_kind="legacy_unknown")),
                    (DailyLog, dict(project_id=ids["projects"], workpoint_id=ids["workpoints"], created_by=ids["users"],
                        date=date(2026, 9, 1), status="submitted", quantity_done=7, quantity_unit="m³", daily_output_value=17,
                        process="Legacy approved document", source_kind="legacy_unknown", output_value_published_at=datetime(2026, 9, 2))),
                    (ActualEntry, dict(project_id=ids["projects"], work_task_id=ids["work_tasks"], metric_code="quantity",
                        quantity=5, unit="m³", occurrence_date=date(2026, 9, 1), unit_price=2, currency="CNY",
                        release_key="synthetic-legacy036", released_by=ids["users"], source_kind="legacy_unknown")),
                    (WeeklyReport, dict(project_id=ids["projects"], week_start=date(2026, 8, 31), week_end=date(2026, 9, 6),
                        status="submitted", progress="Frozen legacy report")),
                    (P6Import, dict(project_id=ids["projects"], file_name="synthetic-legacy036.xer", sha256="e"*64)),
                    (P6Task, dict(project_id=ids["projects"], import_id=ids["p6_imports"], task_id="LEGACY-1")),
                    (ReportSource, dict(project_id=ids["projects"], report_kind="weekly", report_id=ids["weekly_reports"],
                        source_kind="daily_log", source_id=ids["daily_logs"], content_sha256="f"*64, note="Frozen legacy source")),
                    (SiteImage, dict(project_id=ids["projects"], workpoint_id=ids["workpoints"], uploaded_by=ids["users"],
                        file_path="synthetic/legacy036-image-reference-only.png", original_filename="synthetic-reference-only.png",
                        content_sha256="a"*64, source_kind="legacy_unknown", remark="Synthetic path; no original file is read")),
                    (MonthlyReport, dict(project_id=ids["projects"], month="2026-09", status="submitted", progress="Frozen legacy monthly report")),
                    (Issue, dict(project_id=ids["projects"], workpoint_id=ids["workpoints"], daily_log_id=ids["daily_logs"],
                        created_by=ids["users"], title="Synthetic closed legacy issue", status="closed",
                        responsibility="Legacy responsibility text", review_note="Legacy review text, no new signature",
                        resolved_at=datetime(2026, 9, 2))),
                    (Warning, dict(project_id=ids["projects"], rule_code="SYNTHETIC_LEGACY", rule_version="1",
                        subject_type="work_task", subject_id=str(ids["work_tasks"]), title="Synthetic legacy warning",
                        dedup_key="synthetic-legacy036-warning", status="closed", evidence_sufficient=False,
                        linked_issue_id=ids["issues"], closed_by=ids["users"], closed_at=datetime(2026, 9, 2))),
                    (OutboxDelivery, dict(project_id=ids["projects"], warning_id=ids["warnings"], event_key="synthetic-legacy036-event",
                        recipient_ref=str(ids["users"]), channel="in_app", status="delivered", receipt="synthetic-legacy-receipt",
                        delivered_at=datetime(2026, 9, 2), payload='{"synthetic":true}')),
                    (ProjectSourceMapping, dict(project_id=ids["projects"], source_system="p6", external_id="SYNTHETIC-LEGACY-TASK",
                        source_version="legacy-v1", target_type="work_task", target_id=ids["work_tasks"], created_by=ids["users"],
                        note="Legacy mapping text, no new confirmation")),
                    (ProjectDictionary, dict(project_id=ids["projects"], category="unit", values='["Legacy synthetic unit"]', updated_by=ids["users"])),
                ]
                for model, supplied in rows:
                    table = tables[model.__tablename__]
                    values = {"id": ids[table.name], **supplied}
                    for column in table.c:
                        if column.name in values or column.nullable or column.server_default is not None:
                            continue
                        current = model.__table__.c[column.name]
                        if current.default is None:
                            raise RuntimeError(f"sentinel needs explicit required field: {table.name}.{column.name}")
                        default = current.default
                        result = default.arg(None) if default.is_callable else default.arg
                        values[column.name] = result.value if hasattr(result, "value") else result
                    await conn.execute(table.insert().values(**values))
            for name, table in tables.items():
                data = (await conn.execute(select(table).order_by(table.c.id))).mappings().all()
                saved[name] = [{key: value_json(value) for key, value in row.items()} for row in data]
    finally:
        await engine.dispose()
    return saved


def _perform_upgrade(target, preflight):
    if assert_owned_environment() != target:
        raise RuntimeError("owned environment changed after the read-only preflight")
    _disable_dotenv()
    from app.config import settings
    if make_url(settings.DATABASE_URL) != target.url:
        raise RuntimeError("cached application settings escaped the owned legacy target")
    from alembic import command
    from alembic.config import Config
    config = Config(str(target.backend / "alembic.ini"))
    config.set_main_option("script_location", str(target.backend / "alembic"))
    command.upgrade(config, FROM_REVISION)
    previous_schema = asyncio.run(_schema_evidence(target, FROM_REVISION))
    before = asyncio.run(sentinel(write=True))
    command.upgrade(config, TO_REVISION)
    after = asyncio.run(sentinel())
    for table, rows in before.items():
        projected = [{key: row[key] for key in rows[0]} for row in after[table]] if rows else []
        if projected != rows:
            raise RuntimeError(f"upgrade changed old sentinel contents: {table}")
    # New optional provenance is unknown for old records; upgrade must not invent it.
    assert after["actual_entries"][0]["pricing_basis"] is None
    assert after["daily_logs"][0]["work_task_id"] is None
    assert after["weekly_reports"][0]["ledger_snapshot"] is None
    assert after["p6_imports"][0]["network_metadata"] is None
    unknown = {
        "work_tasks": ("unit_price", "currency", "price_basis"),
        "daily_logs": ("work_task_id", "ai_observation_refs", "confirmed_facts"),
        "p6_imports": ("network_metadata",), "p6_tasks": ("source_snapshot", "planned_duration_hours"),
        "weekly_reports": ("ledger_snapshot", "as_of", "fact_cutoff"),
        "monthly_reports": ("ledger_snapshot", "as_of", "fact_cutoff"),
        "issues": ("work_task_id", "owner_id", "review_submitted_by", "review_submitted_at", "reviewed_by", "reviewed_at"),
        "outbox_deliveries": ("read_at",),
        "project_source_mappings": ("supersedes_id", "confirmed_by", "confirmed_at"),
    }
    for table, columns in unknown.items():
        if any(after[table][0][column] is not None for column in columns):
            raise RuntimeError("upgrade invented legacy provenance: " + table)
    for table, columns in {"issues": ("version", "round"), "warnings": ("version",),
                           "project_source_mappings": ("governance_revision",), "project_dictionaries": ("revision",)}.items():
        if any(after[table][0][column] != 1 for column in columns):
            raise RuntimeError("legacy initial revision differs: " + table)
    current_schema = asyncio.run(_schema_evidence(target, TO_REVISION))
    result = {"status": "passed", "from_revision": previous_schema["revision"], "to_revision": current_schema["revision"],
              "tables": len(before), "rows": sum(len(rows) for rows in before.values()),
              "old_columns_content_equal": True, "new_provenance_remains_unknown": True,
              "covered_tables": sorted(before), "new_unknown_columns": {name: list(columns) for name, columns in unknown.items()},
              "owned_target_preflight": preflight, "before_schema": previous_schema, "after_schema": current_schema}
    (target.root / "upgrade-preservation.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result))


def run():
    target = assert_owned_environment()
    preflight = asyncio.run(_read_only_empty_target(target))
    return _perform_upgrade(target, preflight)


if __name__ == "__main__":
    run()
