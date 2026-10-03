"""Non-live guards only; fake PG cannot prove real migration preservation."""
import asyncio
import builtins
from datetime import datetime, timezone
from pathlib import Path
import uuid

import pytest
from sqlalchemy.engine import URL

from tools import mainline_upgrade_preservation as preservation


SYNTHETIC_PASSWORD = "SYNTHETIC-MIGRATION-GUARD-PASSWORD-DO-NOT-PRINT"


@pytest.fixture
def declared_environment():
    token = uuid.uuid4().hex
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    runtime = preservation.REPOSITORY / ".runtime" / ("mainline-pg-" + stamp + "-" + token[:12])
    runtime.mkdir(parents=True, exist_ok=False)
    user, database = "m11_" + token[:12], "m11_" + token[:12] + "_legacy036"
    url = URL.create("postgresql+asyncpg", username=user, password=SYNTHETIC_PASSWORD,
        host="127.0.0.1", port=49123, database=database)
    env = {
        "ZHIMOU_TEST_SYNTHETIC_FIXTURES": "1", "SEED_DEMO_DATA": "false", "OUTBOX_DISPATCH_ENABLED": "false",
        "ZHIMOU_ACCEPTANCE_BACKEND": str(preservation.BACKEND), "ZHIMOU_TEST_RUNTIME_ROOT": str(runtime),
        "ZHIMOU_ACCEPTANCE_CONTAINER": "zhimou_m11_pg_" + token, "ZHIMOU_ACCEPTANCE_PORT": "49123",
        "DB_USER": user, "DB_NAME": database, "DB_PASSWORD": SYNTHETIC_PASSWORD,
        "DATABASE_URL": url.render_as_string(hide_password=False), "ZHIMOU_TEST_PG_DSN": url.render_as_string(hide_password=False),
    }
    try:
        yield env
    finally:
        # Guard-only cases never create artifacts or touch data. Empty-directory
        # cleanup avoids deleting other runs or any computed recursive target.
        runtime.rmdir()


def _install_environment(monkeypatch, env):
    keys = {"ZHIMOU_TEST_SYNTHETIC_FIXTURES", "SEED_DEMO_DATA", "OUTBOX_DISPATCH_ENABLED", "ZHIMOU_ACCEPTANCE_BACKEND",
        "ZHIMOU_TEST_RUNTIME_ROOT", "ZHIMOU_ACCEPTANCE_CONTAINER", "ZHIMOU_ACCEPTANCE_PORT", "DB_USER", "DB_NAME",
        "DB_PASSWORD", "DATABASE_URL", "ZHIMOU_TEST_PG_DSN"}
    for key in keys:
        monkeypatch.delenv(key, raising=False)
    for key, value in env.items():
        monkeypatch.setenv(key, value)


def _forbid_application_imports(monkeypatch, events):
    original = builtins.__import__
    def guarded(name, *args, **kwargs):
        if name == "app" or name.startswith("app.") or name == "alembic" or name.startswith("alembic."):
            events.append("forbidden import")
            raise AssertionError("application or migration module imported before safe preflight")
        return original(name, *args, **kwargs)
    monkeypatch.setattr(builtins, "__import__", guarded)


BAD_DECLARATIONS = (
    "missing_opt_in", "wrong_opt_in", "product_seed", "outbound_dispatch", "missing_backend", "other_backend",
    "missing_runtime", "outside_runtime", "nested_runtime", "uncreated_runtime", "wrong_root_token", "invalid_stamp",
    "missing_container", "other_container", "wrong_container_token", "wrong_user", "wrong_database", "not_legacy",
    "missing_url", "malformed_url", "sqlite_url", "other_driver", "localhost", "remote_host", "ipv6_host",
    "url_other_user", "url_other_database", "url_wrong_password", "url_query", "missing_port", "wrong_port",
    "bad_port", "missing_test_dsn", "different_test_dsn", "missing_password",
)


def _bad_declaration(env, case):
    changed = dict(env)
    from sqlalchemy.engine import make_url
    url = make_url(changed["DATABASE_URL"])
    if case.startswith("missing_"):
        name = {"missing_opt_in": "ZHIMOU_TEST_SYNTHETIC_FIXTURES", "missing_backend": "ZHIMOU_ACCEPTANCE_BACKEND",
            "missing_runtime": "ZHIMOU_TEST_RUNTIME_ROOT", "missing_container": "ZHIMOU_ACCEPTANCE_CONTAINER",
            "missing_url": "DATABASE_URL", "missing_port": "ZHIMOU_ACCEPTANCE_PORT",
            "missing_test_dsn": "ZHIMOU_TEST_PG_DSN", "missing_password": "DB_PASSWORD"}[case]
        del changed[name]
    elif case == "wrong_opt_in": changed["ZHIMOU_TEST_SYNTHETIC_FIXTURES"] = "0"
    elif case == "product_seed": changed["SEED_DEMO_DATA"] = "true"
    elif case == "outbound_dispatch": changed["OUTBOX_DISPATCH_ENABLED"] = "true"
    elif case == "other_backend": changed["ZHIMOU_ACCEPTANCE_BACKEND"] = str(preservation.REPOSITORY)
    elif case == "outside_runtime": changed["ZHIMOU_TEST_RUNTIME_ROOT"] = str(preservation.BACKEND)
    elif case == "nested_runtime": changed["ZHIMOU_TEST_RUNTIME_ROOT"] = str(Path(changed["ZHIMOU_TEST_RUNTIME_ROOT"]) / "nested")
    elif case == "uncreated_runtime": changed["ZHIMOU_TEST_RUNTIME_ROOT"] = str(preservation.REPOSITORY / ".runtime" / "mainline-pg-20261002T123000Z-aaaaaaaaaaaa")
    elif case == "wrong_root_token": changed["ZHIMOU_TEST_RUNTIME_ROOT"] = str(Path(changed["ZHIMOU_TEST_RUNTIME_ROOT"]).with_name("mainline-pg-20261002T123000Z-bbbbbbbbbbbb"))
    elif case == "invalid_stamp": changed["ZHIMOU_TEST_RUNTIME_ROOT"] = str(Path(changed["ZHIMOU_TEST_RUNTIME_ROOT"]).with_name("mainline-pg-20261399T993000Z-aaaaaaaaaaaa"))
    elif case == "other_container": changed["ZHIMOU_ACCEPTANCE_CONTAINER"] = "business-postgres"
    elif case == "wrong_container_token": changed["ZHIMOU_ACCEPTANCE_CONTAINER"] = "zhimou_m11_pg_" + "f" * 32
    elif case == "wrong_user": changed["DB_USER"] = "business_user"
    elif case == "wrong_database": changed["DB_NAME"] = "business_database"
    elif case == "not_legacy": changed["DB_NAME"] = changed["DB_USER"]
    elif case == "malformed_url": changed["DATABASE_URL"] = "not-a-url:" + SYNTHETIC_PASSWORD
    elif case == "sqlite_url": url = URL.create("sqlite+aiosqlite", database="synthetic.db")
    elif case == "other_driver": url = url.set(drivername="postgresql+psycopg")
    elif case == "localhost": url = url.set(host="localhost")
    elif case == "remote_host": url = url.set(host="synthetic.invalid")
    elif case == "ipv6_host": url = url.set(host="::1")
    elif case == "url_other_user": url = url.set(username="business_user")
    elif case == "url_other_database": url = url.set(database="business_database")
    elif case == "url_wrong_password": url = url.set(password="SYNTHETIC-WRONG-SECRET")
    elif case == "url_query": url = url.set(query={"host": "synthetic.invalid"})
    elif case == "wrong_port": changed["ZHIMOU_ACCEPTANCE_PORT"] = "49124"
    elif case == "bad_port": changed["ZHIMOU_ACCEPTANCE_PORT"] = "not-a-port:" + SYNTHETIC_PASSWORD
    elif case == "different_test_dsn": changed["ZHIMOU_TEST_PG_DSN"] = url.set(database="business_database").render_as_string(hide_password=False)
    else: raise AssertionError(case)
    if case in {"sqlite_url", "other_driver", "localhost", "remote_host", "ipv6_host", "url_other_user", "url_other_database", "url_wrong_password", "url_query"}:
        changed["DATABASE_URL"] = url.render_as_string(hide_password=False)
    return changed


@pytest.mark.parametrize("case", BAD_DECLARATIONS)
def test_invalid_declaration_refused_before_app_migration_or_connection(monkeypatch, declared_environment, capsys, case):
    _install_environment(monkeypatch, _bad_declaration(declared_environment, case))
    events = []
    _forbid_application_imports(monkeypatch, events)
    def forbidden_engine(*args, **kwargs):
        events.append("forbidden connection")
        raise AssertionError("invalid declaration reached a connection")
    monkeypatch.setattr(preservation, "create_async_engine", forbidden_engine)
    monkeypatch.setattr(preservation, "_perform_upgrade", lambda *args: events.append("forbidden migration"))
    with pytest.raises(RuntimeError) as failure:
        preservation.run()
    assert events == []
    output = capsys.readouterr()
    assert SYNTHETIC_PASSWORD not in str(failure.value) + output.out + output.err
    assert "SYNTHETIC-WRONG-SECRET" not in str(failure.value) + output.out + output.err
    assert failure.value.__cause__ is None


def test_valid_declaration_has_matching_token_and_hides_secret_repr(declared_environment):
    target = preservation.assert_owned_environment(declared_environment)
    assert target.backend == preservation.BACKEND and target.root.is_dir()
    assert target.database == target.user + "_legacy036"
    assert target.root.name.endswith(target.user.removeprefix("m11_"))
    assert target.container.removeprefix("zhimou_m11_pg_").startswith(target.user.removeprefix("m11_"))
    assert SYNTHETIC_PASSWORD not in repr(target)


def test_direct_sentinel_invalid_environment_refused_before_app_or_dotenv(monkeypatch, declared_environment):
    _install_environment(monkeypatch, _bad_declaration(declared_environment, "missing_opt_in"))
    events = []
    _forbid_application_imports(monkeypatch, events)
    monkeypatch.setattr(preservation, "_disable_dotenv", lambda: events.append("dotenv setup"))
    with pytest.raises(RuntimeError): asyncio.run(preservation.sentinel(write=True))
    assert events == []


def test_parent_directory_junction_refused_without_import_or_connection(monkeypatch, declared_environment):
    _install_environment(monkeypatch, declared_environment)
    events = []
    _forbid_application_imports(monkeypatch, events)
    monkeypatch.setattr(Path, "is_junction", lambda path: path == preservation.BACKEND.parent, raising=False)
    monkeypatch.setattr(preservation, "create_async_engine", lambda *args, **kwargs: events.append("connection"))
    with pytest.raises(RuntimeError): preservation.run()
    assert events == []


@pytest.mark.parametrize("field", ["ZHIMOU_ACCEPTANCE_BACKEND", "ZHIMOU_TEST_RUNTIME_ROOT"])
def test_linked_scoped_path_refused_before_imports(tmp_path, monkeypatch, declared_environment, field):
    link = tmp_path / "synthetic-alias"
    try:
        link.symlink_to(declared_environment[field], target_is_directory=True)
    except OSError:
        pytest.skip("account cannot create a synthetic directory symlink")
    env = {**declared_environment, field: str(link)}
    _install_environment(monkeypatch, env)
    events = []
    _forbid_application_imports(monkeypatch, events)
    monkeypatch.setattr(preservation, "create_async_engine", lambda *args, **kwargs: events.append("connection"))
    with pytest.raises(RuntimeError): preservation.run()
    assert events == []


class Result:
    def __init__(self, rows): self.rows = rows
    def one(self): return self.rows[0]
    def all(self): return self.rows
    def scalars(self): return self


class FakeEngine:
    """Records SQL only; does not establish a connection or simulate migration."""
    def __init__(self, target, events, *, relations=(), identity=None, fail=False,
                 revision=preservation.TO_REVISION, tables=None, counts=None, triggers=None, raw_char_codec=False):
        self.target, self.events, self.relations = target, events, list(relations)
        self.identity = identity if identity is not None else (target.database, target.user)
        self.fail, self.revision = fail, revision
        self.tables = list(preservation.EFFECT_TABLES if tables is None else tables)
        self.counts = counts or {}
        self.triggers = triggers if triggers is not None else [(table, names[0], names[1], "O", 27) for table, names in preservation.EFFECT_TRIGGERS.items()]
        self.raw_char_codec = raw_char_codec
    def connect(self): return self
    async def __aenter__(self): return self
    async def __aexit__(self, *args): self.events.append("context exit")
    async def dispose(self): self.events.append("dispose")
    async def execute(self, statement):
        sql = str(statement)
        self.events.append(sql)
        if sql == "SET TRANSACTION READ ONLY": return Result([])
        if self.fail: raise RuntimeError("synthetic connection error " + SYNTHETIC_PASSWORD)
        if "current_database()" in sql: return Result([self.identity])
        if "version_num FROM alembic_version" in sql: return Result([self.revision])
        if "FROM pg_tables" in sql: return Result(self.tables)
        if "FROM pg_trigger" in sql:
            if self.raw_char_codec and "t.tgenabled::text" in sql:
                return Result([(table, trigger, function, state.decode("ascii"), events) for table, trigger, function, state, events in self.triggers])
            return Result(self.triggers)
        if "FROM pg_class" in sql: return Result(self.relations)
        raise AssertionError("unexpected synthetic SQL")
    async def scalar(self, statement):
        self.events.append(str(statement))
        return next((value for name, value in self.counts.items() if '"' + name + '"' in str(statement)), 0)


def test_valid_preflight_is_read_only_and_precedes_migration(monkeypatch, declared_environment):
    _install_environment(monkeypatch, declared_environment)
    target = preservation.assert_owned_environment()
    events = []
    engine = FakeEngine(target, events)
    monkeypatch.setattr(preservation, "create_async_engine", lambda *args, **kwargs: engine)
    _forbid_application_imports(monkeypatch, events)
    def perform(received, evidence):
        assert received == target and evidence == {"read_only": True, "identity_matches": True, "initial_user_relations": 0}
        events.append("migration may begin")
        return "synthetic validation only"
    monkeypatch.setattr(preservation, "_perform_upgrade", perform)
    assert preservation.run() == "synthetic validation only"
    assert events[0] == "SET TRANSACTION READ ONLY"
    assert "current_database()" in events[1] and "FROM pg_class" in events[2]
    assert "relkind IN ('r','p','v','m','S','f')" in events[2]
    assert events[-1] == "migration may begin" and "dispose" in events[:-1]


@pytest.mark.parametrize("case", ["populated", "wrong_database", "wrong_user", "connection_error"])
def test_pg_preflight_refuses_existing_relations_or_identity_without_importing_app(monkeypatch, declared_environment, capsys, case):
    _install_environment(monkeypatch, declared_environment)
    target = preservation.assert_owned_environment()
    events = []
    identity = ("other_synthetic_database", target.user) if case == "wrong_database" else (target.database, "other_synthetic_user") if case == "wrong_user" else None
    engine = FakeEngine(target, events, relations=("synthetic_business_table",) if case == "populated" else (), identity=identity, fail=case == "connection_error")
    monkeypatch.setattr(preservation, "create_async_engine", lambda *args, **kwargs: engine)
    _forbid_application_imports(monkeypatch, events)
    monkeypatch.setattr(preservation, "_perform_upgrade", lambda *args: events.append("forbidden migration"))
    with pytest.raises(RuntimeError) as failure: preservation.run()
    assert "forbidden import" not in events and "forbidden migration" not in events
    assert events[0] == "SET TRANSACTION READ ONLY" and events[-1] == "dispose"
    output = capsys.readouterr()
    assert SYNTHETIC_PASSWORD not in str(failure.value) + output.out + output.err


@pytest.mark.parametrize("enabled", ["O", "A"])
def test_044_evidence_requires_empty_tables_and_enabled_exact_guard_bindings(monkeypatch, declared_environment, enabled):
    target = preservation.assert_owned_environment(declared_environment)
    events = []
    triggers = [(table, names[0], names[1], enabled, 27) for table, names in preservation.EFFECT_TRIGGERS.items()]
    monkeypatch.setattr(preservation, "create_async_engine", lambda *args, **kwargs: FakeEngine(target, events, triggers=triggers))
    proof = asyncio.run(preservation._schema_evidence(target, preservation.TO_REVISION))
    assert proof["revision"] == "044_effect_measurement"
    assert proof["effect_table_rows"] == {name: 0 for name in preservation.EFFECT_TABLES}
    assert len(proof["effect_guards"]) == 5
    assert all(guard["enabled"] and guard["before_update_delete_row"] for guard in proof["effect_guards"].values())
    assert events[0] == "SET TRANSACTION READ ONLY"
    assert any("t.tgenabled::text" in event for event in events)


@pytest.mark.parametrize("enabled", [b"O", b"A", "D", "R", b"D", b"R", "", b"", "OO", b"OO", "o", b"o", " O", b"O ", b"\xff", None, True, 1])
def test_044_guard_codec_does_not_turn_disabled_invalid_or_ambiguous_state_into_enabled(monkeypatch, declared_environment, enabled):
    target = preservation.assert_owned_environment(declared_environment)
    triggers = [(table, names[0], names[1], "O", 27) for table, names in preservation.EFFECT_TRIGGERS.items()]
    triggers[0] = (*triggers[0][:3], enabled, 27)
    monkeypatch.setattr(preservation, "create_async_engine", lambda *args, **kwargs: FakeEngine(target, [], triggers=triggers))
    with pytest.raises(RuntimeError): asyncio.run(preservation._schema_evidence(target, preservation.TO_REVISION))


@pytest.mark.parametrize("raw_state", [b"O", b"A"])
def test_text_projection_normalizes_pg_internal_char_without_accepting_raw_bytes(monkeypatch, declared_environment, raw_state):
    target = preservation.assert_owned_environment(declared_environment)
    events = []
    triggers = [(table, names[0], names[1], raw_state, 27) for table, names in preservation.EFFECT_TRIGGERS.items()]
    engine = FakeEngine(target, events, triggers=triggers, raw_char_codec=True)
    # A driver decoding PG's internal "char" supplies bytes for an uncast
    # projection; only an SQL text projection changes that result contract.
    raw = asyncio.run(engine.execute("SELECT t.tgenabled FROM pg_trigger t")).all()
    assert all(row[3] == raw_state and isinstance(row[3], bytes) for row in raw)
    events.clear()
    monkeypatch.setattr(preservation, "create_async_engine", lambda *args, **kwargs: engine)
    proof = asyncio.run(preservation._schema_evidence(target, preservation.TO_REVISION))
    assert len(proof["effect_guards"]) == 5
    assert all(guard["enabled"] for guard in proof["effect_guards"].values())
    assert events[0] == "SET TRANSACTION READ ONLY"
    assert any("t.tgenabled::text" in event for event in events)


@pytest.mark.parametrize("case", ["wrong_revision", "missing_table", "manufactured_records", "missing_guard", "disabled_guard", "wrong_trigger", "wrong_function", "wrong_events", "duplicate_guard"])
def test_incomplete_044_schema_evidence_is_not_accepted(monkeypatch, declared_environment, case):
    target = preservation.assert_owned_environment(declared_environment)
    options = {}
    if case == "wrong_revision": options["revision"] = "043_evidence_review"
    elif case == "missing_table": options["tables"] = preservation.EFFECT_TABLES[:-1]
    elif case == "manufactured_records": options["counts"] = {"effect_studies": 1}
    else:
        triggers = [(table, names[0], names[1], "O", 27) for table, names in preservation.EFFECT_TRIGGERS.items()]
        if case == "missing_guard": triggers.pop()
        elif case == "disabled_guard": triggers[0] = (*triggers[0][:3], "D", 27)
        elif case == "wrong_trigger": triggers[0] = (triggers[0][0], "synthetic_wrong_trigger", triggers[0][2], "O", 27)
        elif case == "wrong_function": triggers[0] = (triggers[0][0], triggers[0][1], "synthetic_wrong_function", "O", 27)
        elif case == "duplicate_guard": triggers.append(triggers[0])
        else: triggers[0] = (*triggers[0][:4], 19)
        options["triggers"] = triggers
    monkeypatch.setattr(preservation, "create_async_engine", lambda *args, **kwargs: FakeEngine(target, [], **options))
    with pytest.raises(RuntimeError): asyncio.run(preservation._schema_evidence(target, preservation.TO_REVISION))


def test_036_evidence_refuses_effect_tables_that_would_hide_legacy_schema_drift(monkeypatch, declared_environment):
    target = preservation.assert_owned_environment(declared_environment)
    monkeypatch.setattr(preservation, "create_async_engine", lambda *args, **kwargs: FakeEngine(target, [], revision=preservation.FROM_REVISION))
    with pytest.raises(RuntimeError): asyncio.run(preservation._schema_evidence(target, preservation.FROM_REVISION))
