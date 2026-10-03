"""Extract explicit KML source layers into a small offline scene.
No guessed mainline, silent XML repair, cross-folder/version merge, terrain,
project binding or model call. KML coordinates are displayed as supplied.
"""
import argparse
import hashlib
import json
import math
from pathlib import Path
import re
import xml.etree.ElementTree as ET

NS = {"k": "http://www.opengis.net/kml/2.2"}
EARTH_RADIUS = 6371008.8


def coordinates(text):
    points = []
    for token in (text or "").split():
        values = token.split(",")
        if len(values) not in (2, 3):
            raise ValueError("Invalid KML coordinate tuple")
        lon, lat = float(values[0]), float(values[1])
        if not math.isfinite(lon) or not math.isfinite(lat) or not -180 <= lon <= 180 or not -90 <= lat <= 90:
            raise ValueError("Invalid longitude or latitude")
        if len(values) == 3 and not math.isfinite(float(values[2])):
            raise ValueError("Invalid source altitude")
        points.append((lon, lat))
    return points


def chainage(name):
    match = re.fullmatch(r"CHK?(\d+)(?:\+(\d+(?:\.\d+)?))?", name.strip())
    return float(match[1]) * 1000 + float(match[2] or 0) if match else None


def _scene(data, *, source_name, title, lines, point_scope, all_placemarks, basis, selection):
    if not lines or any(len(points) < 2 for _, _, points in lines):
        raise ValueError("Selected alignment has missing or short LineStrings")
    all_points = [point for _, _, line in lines for point in line]
    lon0 = (min(p[0] for p in all_points) + max(p[0] for p in all_points)) / 2
    lat0 = (min(p[1] for p in all_points) + max(p[1] for p in all_points)) / 2

    def project(point):
        return [round(EARTH_RADIUS * math.radians(point[0] - lon0) * math.cos(math.radians(lat0)), 3),
                round(EARTH_RADIUS * math.radians(point[1] - lat0), 3)]

    projected = [project(p) for p in all_points]
    min_e, min_n = [min(p[j] for p in projected) for j in (0, 1)]
    max_e, max_n = [max(p[j] for p in projected) for j in (0, 1)]
    if max_e - min_e > 80000 or max_n - min_n > 80000:
        raise ValueError("Alignment exceeds supported local projection extent")
    markers, skipped = [], 0
    by_object = {p: i for i, p in enumerate(all_placemarks)}
    for placemark in point_scope:
        name = placemark.findtext("k:name", "", NS)
        description = placemark.findtext("k:description", "", NS)
        point_nodes = placemark.findall(".//k:Point/k:coordinates", NS)
        station = chainage(name)
        structure = bool(re.search(r"\b(?:bridge|interchange|underpass|service area|toll plaza)\b", name, re.I) or
                         any(word in description for word in ["桥梁", "通道", "收费", "涵洞"]))
        if len(point_nodes) != 1 or not name or (station is None and not structure):
            continue
        raw = coordinates(point_nodes[0].text)
        if len(raw) != 1:
            raise ValueError("Source point must have exactly one coordinate")
        point = project(raw[0])
        if not min_e - 1000 <= point[0] <= max_e + 1000 or not min_n - 1000 <= point[1] <= max_n + 1000:
            skipped += 1
            continue
        if station is None:
            # Display the station explicitly written in a structure name only;
            # no station is inferred by snapping to the line or another point.
            match = re.match(r"^(CHK?\d+(?:\+\d+(?:\.\d+)?)?)(?=\s|\(|$)", name)
            station = chainage(match[1]) if match else None
        index = by_object[placemark]
        markers.append({"id": f"point-{index}", "name": name, "point": point,
                        "chainage_m": station, "kind": "structure" if structure else "chainage",
                        "source_placemark_index": index, "longitude": raw[0][0], "latitude": raw[0][1]})
    markers.sort(key=lambda m: (m["chainage_m"] is None, m["chainage_m"] or 0, m["id"]))
    envelope = projected + [m["point"] for m in markers]
    return {
        "schema_version": 1, "title": title,
        "source": {"file_name": source_name, "sha256": hashlib.sha256(data).hexdigest(), "basis": basis,
                   "selection": selection,
                   "coordinate_specification": "https://developers.google.com/kml/documentation/kmlreference#coordinates"},
        "origin": {"longitude": lon0, "latitude": lat0},
        "paths": [{"id": f"source-line-{index}-{sub}", "name": f"总体线路要素 {i + 1}",
                   "points": [project(p) for p in points], "source_placemark_index": index,
                   "source_line_index": sub} for i, (index, sub, points) in enumerate(lines)],
        "markers": markers,
        "bounds": [min(p[0] for p in envelope), min(p[1] for p in envelope), max(p[0] for p in envelope), max(p[1] for p in envelope)],
        "limits": ["按用户指定KML展示线路资料；不替代正式批准设计或P6执行版本。",
                   "保留每个来源分段，不拼接缺口。只选同一文档的明确线路图层与点位，不混用初设或其他文档。",
                   "总体线路含支线/匝道。同桩号的不同来源点位分别保留，未核定线路编号，不自动合并。",
                   "高程、地形、路宽和结构尺寸未建模；场景抬升与线带宽度仅为显示效果。",
                   "坐标沿用KML值及局部近似投影；未核定源坐标参考系统、测绘转换或点位位置精度，不用于放样。",
                   "尚未与业务项目、施工任务或P6作业确认空间绑定，不代表现场实绩或风险。"],
        "extraction": {"line_count": len(lines), "point_count": len(all_points), "marker_count": len(markers),
                       "structure_count": sum(m["kind"] == "structure" for m in markers),
                       "excluded_outside_station_count": skipped, "model_calls": 0, "external_resources": 0},
    }


def extract(data, *, source_name, alignment_name, title):
    tree = ET.fromstring(data)
    placemarks = tree.findall(".//k:Placemark", NS)
    parents = {child: parent for parent in tree.iter() for child in parent}
    selected = [(i, p) for i, p in enumerate(placemarks) if p.findtext("k:name", "", NS) == alignment_name]
    if len(selected) != 1:
        raise ValueError("Alignment selector must match exactly one source placemark")
    index, mainline = selected[0]
    lines = [(index, sub, coordinates(line.findtext("k:coordinates", "", NS)))
             for sub, line in enumerate(mainline.findall(".//k:LineString", NS))]
    point_scope = parents[mainline].findall("k:Placemark", NS)
    return _scene(data, source_name=source_name, title=title, lines=lines, point_scope=point_scope,
                  all_placemarks=placemarks, basis=f"明确选取KML对象 {alignment_name} 及同直接容器点位",
                  selection={"mode": "named_placemark", "alignment_name": alignment_name, "source_placemark_index": index})


def extract_layers(data, *, source_name, title, folder_index=0):
    tree = ET.fromstring(data)
    placemarks = tree.findall(".//k:Placemark", NS)
    parents = {child: parent for parent in tree.iter() for child in parent}
    folders = [folder for folder in tree.findall(".//k:Folder", NS) if folder.findtext("k:name", "", NS) == "Line Features"]
    if not 0 <= folder_index < len(folders):
        raise ValueError("Explicit Line Features folder index missing")
    folder = folders[folder_index]
    point_folders = [child for child in parents[folder].findall("k:Folder", NS) if child.findtext("k:name", "", NS) == "Point Features"]
    if len(point_folders) != 1:
        raise ValueError("Exactly one sibling Point Features folder is required")
    by_object = {p: i for i, p in enumerate(placemarks)}
    selected = [p for p in folder.findall("k:Placemark", NS) if p.findtext("k:description", "", NS) == "ZHIX"
                and p.findtext(".//k:LineStyle/k:color", "", NS).lower() == "ff0000ff"]
    lines = [(by_object[p], sub, coordinates(line.findtext("k:coordinates", "", NS)))
             for p in selected for sub, line in enumerate(p.findall(".//k:LineString", NS))]
    return _scene(data, source_name=source_name, title=title, lines=lines,
                  point_scope=point_folders[0].findall("k:Placemark", NS), all_placemarks=placemarks,
                  basis="用户指定最新总体合并KML；同一doc.kml下的红色ZHIX线路图层和Point Features点位（含支线/匝道）",
                  selection={"mode": "explicit_layers", "line_folder_name": "Line Features", "line_folder_index": folder_index,
                             "description": "ZHIX", "line_color": "ff0000ff", "point_folder": "sibling Point Features",
                             "selected_placemark_indices": [by_object[p] for p in selected]})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    selectors = parser.add_mutually_exclusive_group(required=True)
    selectors.add_argument("--alignment-name")
    selectors.add_argument("--line-folder-index", type=int)
    parser.add_argument("--title", required=True)
    args = parser.parse_args()
    if args.source.resolve() == args.output.resolve() or args.output.suffix.lower() != ".json":
        parser.error("Output must be a separate JSON asset; never overwrite source KML")
    options = {"source_name": args.source.name, "title": args.title}
    result = extract(args.source.read_bytes(), alignment_name=args.alignment_name, **options) if args.alignment_name else extract_layers(args.source.read_bytes(), folder_index=args.line_folder_index, **options)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    print(json.dumps({"output": str(args.output), "bytes": args.output.stat().st_size, "source_sha256": result["source"]["sha256"], **result["extraction"]}, ensure_ascii=False))
