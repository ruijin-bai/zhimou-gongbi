"""Read fixed spatial assets only after an exact, trusted project binding."""
import hashlib
import json
import math
import re
from pathlib import Path
from uuid import UUID

from app.core.ids import normalize_uuid
from app.models.project import Project


SPATIAL_DIR = Path(__file__).resolve().parents[1] / "data" / "spatial"
# Registry entries cannot reassign an asset to another project or code.
ASSET_OWNERS = {
    "lekki-route.json": ("d835e63b-cb84-44c6-b6c6-2172c79c2b37", "LEKKI-LOT1-LOT2"),
}
ALLOWED_ASSET_FILES = frozenset(ASSET_OWNERS)
_MAX_FILE_BYTES = 8 * 1024 * 1024
_SHA256 = re.compile(r"^[0-9a-fA-F]{64}$")
_CATALOG_FIELDS = ("schema_version", "title", "source", "origin", "paths", "markers", "bounds", "limits")
UNAVAILABLE_MESSAGE = "线路资料读取或校验失败，请联系管理员核对项目资料。"


class SpatialCatalogUnavailable(Exception):
    """A fixed asset is unavailable; never expose its path or raw contents."""


def _require(condition: bool) -> None:
    if not condition:
        raise SpatialCatalogUnavailable(UNAVAILABLE_MESSAGE)


def _text(value) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _number(value) -> bool:
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:
        return False


def _point(value) -> bool:
    return isinstance(value, list) and len(value) == 2 and all(_number(v) for v in value)


def _read_json(file_name: str) -> tuple[dict, bytes]:
    """The caller chooses a constant or a registry-validated whitelist entry."""
    try:
        directory = SPATIAL_DIR.resolve(strict=True)
        target = (directory / file_name).resolve(strict=True)
        _require(target.parent == directory and target.is_file())
        _require(target.stat().st_size <= _MAX_FILE_BYTES)
        with target.open("rb") as stream:
            raw = stream.read(_MAX_FILE_BYTES + 1)
        _require(len(raw) <= _MAX_FILE_BYTES)
        value = json.loads(raw.decode("utf-8-sig"))
        _require(isinstance(value, dict))
        return value, raw
    except (OSError, UnicodeError, ValueError, RecursionError, OverflowError) as exc:
        raise SpatialCatalogUnavailable(UNAVAILABLE_MESSAGE) from exc


def _bindings() -> list[dict]:
    registry, _ = _read_json("catalogs.json")
    _require(type(registry.get("schema_version")) is int and registry["schema_version"] == 1)
    entries = registry.get("catalogs")
    _require(isinstance(entries, list))
    seen_projects, seen_catalogs, seen_assets = set(), set(), set()
    for entry in entries:
        _require(isinstance(entry, dict))
        _require(_text(entry.get("catalog_id")) and _text(entry.get("project_code")))
        _require(isinstance(entry.get("project_id"), str))
        try:
            project_id = normalize_uuid(UUID(entry["project_id"]))
        except (ValueError, TypeError, AttributeError) as exc:
            raise SpatialCatalogUnavailable(UNAVAILABLE_MESSAGE) from exc
        _require(project_id not in seen_projects and entry["catalog_id"] not in seen_catalogs)
        asset_file = entry.get("asset_file")
        _require(isinstance(asset_file, str) and asset_file in ALLOWED_ASSET_FILES)
        _require(asset_file not in seen_assets)
        owner_id, owner_code = ASSET_OWNERS[asset_file]
        _require(project_id == owner_id and entry["project_code"] == owner_code)
        seen_projects.add(project_id)
        seen_catalogs.add(entry["catalog_id"])
        seen_assets.add(asset_file)
        entry["project_id"] = project_id
    return entries


def _validate_catalog(value: dict) -> dict:
    _require(type(value.get("schema_version")) is int and value["schema_version"] == 1)
    _require(_text(value.get("title")))
    source, origin = value.get("source"), value.get("origin")
    _require(isinstance(source, dict) and isinstance(origin, dict))
    _require(_text(source.get("file_name")) and _text(source.get("basis")))
    _require(isinstance(source.get("sha256"), str) and bool(_SHA256.fullmatch(source["sha256"])))
    _require(_number(origin.get("longitude")) and -180 <= origin["longitude"] <= 180)
    _require(_number(origin.get("latitude")) and -90 <= origin["latitude"] <= 90)
    bounds = value.get("bounds")
    _require(isinstance(bounds, list) and len(bounds) == 4 and all(_number(v) for v in bounds))
    _require(bounds[0] <= bounds[2] and bounds[1] <= bounds[3])
    paths, markers, limits = value.get("paths"), value.get("markers"), value.get("limits")
    _require(isinstance(paths, list) and bool(paths) and isinstance(markers, list))
    _require(isinstance(limits, list) and all(isinstance(v, str) for v in limits))
    path_ids, marker_ids = set(), set()
    for path in paths:
        _require(isinstance(path, dict) and _text(path.get("id")) and _text(path.get("name")))
        _require(path["id"] not in path_ids)
        path_ids.add(path["id"])
        points = path.get("points")
        _require(isinstance(points, list) and len(points) >= 2 and all(_point(v) for v in points))
    for marker in markers:
        _require(isinstance(marker, dict) and _text(marker.get("id")) and _text(marker.get("name")))
        _require(marker["id"] not in marker_ids and _point(marker.get("point")))
        marker_ids.add(marker["id"])
        _require(marker.get("kind") in ("chainage", "structure"))
        _require("chainage_m" in marker and (marker["chainage_m"] is None or _number(marker["chainage_m"])))
    # Return only the scene contract, rather than accidentally exposing future asset metadata.
    result = {field: value[field] for field in _CATALOG_FIELDS}
    result["source"] = {field: source[field] for field in ("file_name", "sha256", "basis")}
    result["origin"] = {field: origin[field] for field in ("longitude", "latitude")}
    result["paths"] = [{field: path[field] for field in ("id", "name", "points")} for path in paths]
    result["markers"] = [{field: marker[field] for field in ("id", "name", "point", "chainage_m", "kind")} for marker in markers]
    return result


def get_catalog_for_project(project: Project) -> dict | None:
    """Accept a database Project, not a client-supplied name, catalog or file path."""
    if not project.is_active:
        return None
    project_id = normalize_uuid(project.id)
    binding = next((entry for entry in _bindings()
                    if entry["project_id"] == project_id and entry["project_code"] == project.code), None)
    if binding is None:
        return None
    value, raw = _read_json(binding["asset_file"])
    catalog = _validate_catalog(value)
    return {**catalog, "catalog_id": binding["catalog_id"], "asset_sha256": hashlib.sha256(raw).hexdigest()}
