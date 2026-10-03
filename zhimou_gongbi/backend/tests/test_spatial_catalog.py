"""Project isolation using synthetic assets and an independent in-memory database."""
import asyncio
import copy
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID, uuid4

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import event, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.api import spatial
from app.core.exceptions import AppException, app_exception_handler
from app.database import Base
from app.dependencies import get_current_user, get_db
from app.models import Project, User, UserProjectLink, UserRole
from app.services import spatial_catalog_service as service


OWNER_ID = UUID("d835e63b-cb84-44c6-b6c6-2172c79c2b37")
OWNER_CODE = "LEKKI-LOT1-LOT2"


def _scene():
    return {
        "schema_version": 1, "title": "合成项目线路",
        "source": {"file_name": "synthetic.kml", "sha256": "a" * 64, "basis": "合成设计资料"},
        "origin": {"longitude": 3.5, "latitude": 6.4},
        "paths": [
            {"id": "segment-a", "name": "合成分段甲", "points": [[0, 0], [10, 20]]},
            {"id": "segment-b", "name": "合成反向分段乙", "points": [[30, 40], [20, 30]]},
        ],
        "markers": [{"id": "chainage-a", "name": "合成K0+020", "point": [10, 20],
                     "chainage_m": 20, "kind": "chainage"}],
        "bounds": [0, 0, 30, 40], "limits": ["不代表测绘高程或正式实绩"],
    }


def _registry():
    return {"schema_version": 1, "catalogs": [{"catalog_id": "lekki-overall", "project_id": str(OWNER_ID),
            "project_code": OWNER_CODE, "asset_file": "lekki-route.json"}]}


def _write(path, value):
    raw = json.dumps(value, ensure_ascii=False).encode("utf-8")
    path.write_bytes(raw)
    return raw


@pytest.fixture
def assets(tmp_path, monkeypatch):
    directory = tmp_path / "synthetic-spatial"
    directory.mkdir()
    _write(directory / "catalogs.json", _registry())
    raw = _write(directory / "lekki-route.json", _scene())
    monkeypatch.setattr(service, "SPATIAL_DIR", directory)
    return directory, raw


async def _http_world(scenario):
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    @event.listens_for(engine.sync_engine, "connect")
    def foreign_keys(connection, _):
        connection.execute("PRAGMA foreign_keys=ON")
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with factory() as db:
            # A same-name project must not acquire ownership by its display name.
            owner = Project(id=OWNER_ID, name="合成同名项目", code=OWNER_CODE, is_active=True)
            other = Project(id=uuid4(), name=owner.name, code="SYNTHETIC-OTHER", is_active=True)
            inactive = Project(id=uuid4(), name="合成停用项目", code="SYNTHETIC-INACTIVE", is_active=False)
            member = User(id=uuid4(), username="synthetic-spatial-member", full_name="合成多项目成员",
                          password_hash="synthetic", role=UserRole.project_manager)
            outsider = User(id=uuid4(), username="synthetic-spatial-outsider", full_name="合成另一项目成员",
                            password_hash="synthetic", role=UserRole.technician)
            admin = User(id=uuid4(), username="synthetic-spatial-admin", full_name="合成管理员",
                         password_hash="synthetic", role=UserRole.admin)
            db.add_all([owner, other, inactive, member, outsider, admin])
            await db.flush()
            db.add_all([UserProjectLink(user_id=member.id, project_id=p.id) for p in (owner, other, inactive)])
            db.add(UserProjectLink(user_id=outsider.id, project_id=other.id))
            await db.commit()

        application = FastAPI()
        application.include_router(spatial.router, prefix="/api/v1/spatial")
        application.add_exception_handler(AppException, app_exception_handler)
        identity = {"user": member}
        async def current_user():
            return identity["user"]
        async def current_db():
            async with factory() as db:
                yield db
        application.dependency_overrides[get_current_user] = current_user
        application.dependency_overrides[get_db] = current_db
        statements = []
        event.listen(engine.sync_engine, "before_cursor_execute",
                     lambda c, cur, sql, p, ctx, many: statements.append(sql))
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=application), base_url="http://synthetic") as client:
            await scenario(dict(client=client, app=application, identity=identity, factory=factory,
                                owner=owner, other=other, inactive=inactive, member=member,
                                outsider=outsider, admin=admin, statements=statements))
    finally:
        await engine.dispose()


async def _get(w, project_id, **extra):
    return await w["client"].get("/api/v1/spatial/route", params={"project_id": str(project_id), **extra})


def test_http_exact_owner_other_admin_and_canonical_id_are_read_only(assets):
    directory, raw = assets
    before_files = {p.name: p.read_bytes() for p in directory.iterdir()}
    async def scenario(w):
        response = await _get(w, OWNER_ID)
        assert response.status_code == 200, response.text
        assert response.headers["cache-control"] == "private, no-store"
        payload = response.json()
        assert payload["code"] == 200 and payload["data"]["project_id"] == str(OWNER_ID)
        catalog = payload["data"]["catalog"]
        assert catalog == {**_scene(), "catalog_id": "lekki-overall", "asset_sha256": hashlib.sha256(raw).hexdigest()}
        assert catalog["source"]["sha256"] != catalog["asset_sha256"]
        assert catalog["paths"][1]["points"] == [[30, 40], [20, 30]], "Keep original segment order; do not connect gaps"
        for identifier in (str(OWNER_ID).upper(), OWNER_ID.hex.upper()):
            normalized = await _get(w, identifier)
            assert normalized.status_code == 200 and normalized.json()["data"] == payload["data"]
        for actor in (w["member"], w["admin"]):
            w["identity"]["user"] = actor
            empty = await _get(w, w["other"].id, catalog_id="lekki-overall", file_path="../../lekki-route.json")
            assert empty.status_code == 200
            assert empty.json()["data"] == {"project_id": str(w["other"].id), "catalog": None}
            assert empty.headers["cache-control"] == "private, no-store"
            assert "synthetic.kml" not in empty.text and "合成项目线路" not in empty.text and "segment-a" not in empty.text
        assert not [s for s in w["statements"] if s.lstrip().upper().startswith(("INSERT ", "UPDATE ", "DELETE "))]
        assert not directory.joinpath("anything-new").exists()
    asyncio.run(_http_world(scenario))
    assert {p.name: p.read_bytes() for p in directory.iterdir()} == before_files


def test_http_auth_scope_missing_invalid_and_inactive(assets):
    async def scenario(w):
        w["identity"]["user"] = w["outsider"]
        denied = await _get(w, OWNER_ID)
        assert denied.status_code == 403 and "合成项目线路" not in denied.text
        own_empty = await _get(w, w["other"].id)
        assert own_empty.status_code == 200 and own_empty.json()["data"]["catalog"] is None
        w["identity"]["user"] = SimpleNamespace(id=uuid4(), role="synthetic-no-permission")
        assert (await _get(w, OWNER_ID)).status_code == 403
        w["identity"]["user"] = w["admin"]
        assert (await w["client"].get("/api/v1/spatial/route")).status_code == 422
        for invalid in ("not-a-uuid", "", "../../lekki-route.json"):
            assert (await _get(w, invalid)).status_code == 422
        assert (await _get(w, uuid4())).status_code == 404
        assert (await _get(w, w["inactive"].id)).status_code == 404
        assert (await w["client"].post("/api/v1/spatial/route", json={"project_id": str(OWNER_ID)})).status_code == 405
        # Exercise the actual missing-Bearer dependency, without login/config/lifespan.
        del w["app"].dependency_overrides[get_current_user]
        anonymous = await _get(w, OWNER_ID)
        assert anonymous.status_code == 401 and "合成项目线路" not in anonymous.text
    asyncio.run(_http_world(scenario))


def test_http_project_code_changed_does_not_inherit_catalog(assets):
    async def scenario(w):
        async with w["factory"]() as db:
            project = (await db.execute(select(Project).where(Project.id == OWNER_ID))).scalar_one()
            project.code = "SYNTHETIC-REASSIGNED"
            await db.commit()
        w["statements"].clear()
        result = await _get(w, OWNER_ID)
        assert result.status_code == 200
        assert result.json()["data"] == {"project_id": str(OWNER_ID), "catalog": None}
        assert not [s for s in w["statements"] if s.lstrip().upper().startswith(("INSERT ", "UPDATE ", "DELETE "))]
    asyncio.run(_http_world(scenario))


def test_http_asset_unavailable_is_explicit_503_and_no_fallback(assets):
    directory, _ = assets
    (directory / "lekki-route.json").unlink()
    async def scenario(w):
        unbound = await _get(w, w["other"].id)
        assert unbound.status_code == 200 and unbound.json()["data"]["catalog"] is None
        unavailable = await _get(w, OWNER_ID)
        assert unavailable.status_code == 503
        assert unavailable.headers["cache-control"] == "private, no-store"
        assert unavailable.json() == {"code": 503, "message": service.UNAVAILABLE_MESSAGE, "data": None}
        assert str(directory) not in unavailable.text and "lekki-route.json" not in unavailable.text
        assert not [s for s in w["statements"] if s.lstrip().upper().startswith(("INSERT ", "UPDATE ", "DELETE "))]
    asyncio.run(_http_world(scenario))


def test_registry_exact_id_and_code_both_required(assets):
    exact = Project(id=OWNER_ID, code=OWNER_CODE, name="任意显示名", is_active=True)
    assert service.get_catalog_for_project(exact)["catalog_id"] == "lekki-overall"
    assert service.get_catalog_for_project(Project(id=OWNER_ID, code="WRONG", name=exact.name, is_active=True)) is None
    assert service.get_catalog_for_project(Project(id=uuid4(), code=OWNER_CODE, name=exact.name, is_active=True)) is None
    assert service.get_catalog_for_project(Project(id=OWNER_ID, code=OWNER_CODE, name=exact.name, is_active=False)) is None


@pytest.mark.parametrize("changed", ["id", "code", "id_and_code"])
def test_registered_asset_cannot_be_reassigned_to_another_owner(assets, monkeypatch, changed):
    directory, _ = assets
    registry = _registry()
    entry = registry["catalogs"][0]
    if changed in ("id", "id_and_code"):
        entry["project_id"] = str(uuid4())
    if changed in ("code", "id_and_code"):
        entry["project_code"] = "SYNTHETIC-OTHER"
    _write(directory / "catalogs.json", registry)
    reads = []
    original = service._read_json
    def recorded(file_name):
        reads.append(file_name)
        return original(file_name)
    monkeypatch.setattr(service, "_read_json", recorded)
    with pytest.raises(service.SpatialCatalogUnavailable):
        service.get_catalog_for_project(Project(id=UUID(entry["project_id"]),
                                               code=entry["project_code"], is_active=True))
    assert reads == ["catalogs.json"], "Reject an invalid owner before opening protected geometry"


@pytest.mark.parametrize("alias_first", [False, True])
def test_duplicate_asset_under_another_catalog_alias_rejected(assets, monkeypatch, alias_first):
    directory, _ = assets
    registry = _registry()
    alias = {**registry["catalogs"][0], "catalog_id": "synthetic-alias",
             "project_id": str(uuid4()), "project_code": "SYNTHETIC-OTHER"}
    registry["catalogs"].insert(0 if alias_first else 1, alias)
    _write(directory / "catalogs.json", registry)
    reads = []
    original = service._read_json
    def recorded(file_name):
        reads.append(file_name)
        return original(file_name)
    monkeypatch.setattr(service, "_read_json", recorded)
    for project in (Project(id=OWNER_ID, code=OWNER_CODE, is_active=True),
                    Project(id=UUID(alias["project_id"]), code=alias["project_code"], is_active=True)):
        with pytest.raises(service.SpatialCatalogUnavailable):
            service.get_catalog_for_project(project)
    assert reads == ["catalogs.json", "catalogs.json"]


@pytest.mark.parametrize("identifier", [str(OWNER_ID).upper(), OWNER_ID.hex.upper()])
def test_registered_asset_owner_id_is_canonicalized(assets, identifier):
    directory, raw = assets
    registry = _registry()
    registry["catalogs"][0]["project_id"] = identifier
    _write(directory / "catalogs.json", registry)
    result = service.get_catalog_for_project(Project(id=OWNER_ID, code=OWNER_CODE, is_active=True))
    assert result == {**_scene(), "catalog_id": "lekki-overall", "asset_sha256": hashlib.sha256(raw).hexdigest()}


@pytest.mark.parametrize("failure", ["bad_json", "schema", "hash", "nan_point", "inf_origin", "bool_bound",
                                    "huge_number", "wrong_bounds", "bad_marker", "duplicate_marker", "missing_source"])
def test_invalid_asset_rejected_without_fabricated_geometry(assets, failure):
    directory, _ = assets
    value = _scene()
    if failure == "bad_json":
        (directory / "lekki-route.json").write_bytes(b"not JSON")
    else:
        if failure == "schema": value["schema_version"] = True
        elif failure == "hash": value["source"]["sha256"] = "not-a-hash"
        elif failure == "nan_point": value["paths"][0]["points"][0][0] = float("nan")
        elif failure == "inf_origin": value["origin"]["latitude"] = float("inf")
        elif failure == "bool_bound": value["bounds"][0] = False
        elif failure == "huge_number": value["paths"][0]["points"][0][0] = 10 ** 500
        elif failure == "wrong_bounds": value["bounds"] = [30, 40, 0, 0]
        elif failure == "bad_marker": value["markers"][0]["kind"] = "imaginary"
        elif failure == "duplicate_marker": value["markers"].append(copy.deepcopy(value["markers"][0]))
        elif failure == "missing_source": del value["source"]["file_name"]
        _write(directory / "lekki-route.json", value)
    with pytest.raises(service.SpatialCatalogUnavailable, match="线路资料读取或校验失败"):
        service.get_catalog_for_project(Project(id=OWNER_ID, code=OWNER_CODE, is_active=True))


@pytest.mark.parametrize("failure", ["missing", "bad_json", "bad_uuid", "unknown_file", "traversal", "duplicate_project", "duplicate_catalog"])
def test_invalid_registry_never_falls_back(assets, failure):
    directory, _ = assets
    registry = _registry()
    if failure == "missing":
        (directory / "catalogs.json").unlink()
    elif failure == "bad_json":
        (directory / "catalogs.json").write_bytes(b"bad JSON")
    else:
        item = registry["catalogs"][0]
        if failure == "bad_uuid": item["project_id"] = "wrong"
        elif failure == "unknown_file": item["asset_file"] = "unregistered.json"
        elif failure == "traversal": item["asset_file"] = "../lekki-route.json"
        elif failure == "duplicate_project": registry["catalogs"].append({**item, "catalog_id": "ambiguous"})
        elif failure == "duplicate_catalog": registry["catalogs"].append({**item, "project_id": str(uuid4())})
        _write(directory / "catalogs.json", registry)
    with pytest.raises(service.SpatialCatalogUnavailable):
        service.get_catalog_for_project(Project(id=OWNER_ID, code=OWNER_CODE, is_active=True))


def test_unbound_project_never_opens_other_catalog_file(assets, monkeypatch):
    reads = []
    original = service._read_json
    def recorded(file_name):
        reads.append(file_name)
        return original(file_name)
    monkeypatch.setattr(service, "_read_json", recorded)
    assert service.get_catalog_for_project(Project(id=uuid4(), code=OWNER_CODE, is_active=True)) is None
    assert reads == ["catalogs.json"]


def test_extra_asset_metadata_not_exposed(assets):
    directory, _ = assets
    value = _scene()
    value["private_future_notes"] = "do not expose"
    value["source"]["internal_path"] = "do not expose"
    value["paths"][0]["private_future_notes"] = "do not expose"
    _write(directory / "lekki-route.json", value)
    result = service.get_catalog_for_project(Project(id=OWNER_ID, code=OWNER_CODE, is_active=True))
    assert "do not expose" not in json.dumps(result)


def test_source_asset_has_no_public_static_copy():
    application_root = Path(__file__).resolve().parents[2]
    public_asset = application_root / "frontend" / "public" / "spatial" / "lekki-route.json"
    assert not public_asset.exists(), "Protected geometry must not remain available through a public static URL"
