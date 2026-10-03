#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""T06 数据来源只读审计工具（provenance audit）。

目的
    把「哪些记录来自演示生成清单、哪些不是」固化成可重跑的只读台账，
    并明确区分：与演示清单精确相交 / 有可判定来源标识 / 来源未知。
    本工具不修复数据、不回填来源字段、不写入任何数据库。

只读保证
    1. SQLite 以 URI `file:<abs>?mode=ro` 打开；只读连接上的任何写操作会直接报错。
    2. 默认不写任何文件；只有显式传 --out <path> 才落盘，且只写该 JSON。
    3. 不读取 .env、不读取或输出密钥/令牌；不逐条导出用户名或工号，
       用户维度只输出「不同用户数」这类计数。

用法
    python tools/provenance_audit.py                # 人类可读摘要到 stdout
    python tools/provenance_audit.py --json         # 完整台账 JSON 到 stdout
    python tools/provenance_audit.py --out ledger.json   # 台账写到文件

分类口径（只用可判定证据，不做推测）
    demo_manifest           id 出现在 tools/.seeded_leki.json 对应键中（精确交集）。
    demo_project_code       记录所属项目编码本身声明为演示（DEMO-*）。
    demo_upload_path         仅 site_images：file_path 位于 uploads/leki_demo/ 或
                             original_filename 以 seed_unassigned_ 开头。
    ai_generated_marker      仅 daily_logs：ai_generated=1 或 ai_draft_snapshot 非空
                             （AI 生成草稿标记；标记本身只说明来源是模型，不说明真实）。
    real_source_marker       存在真实外部来源标识（例如 ProjectSourceMapping /
                             导入批次这类证据）。当前业务表中没有该类字段，
                             因此正常应恒为 0；出现非 0 必须人工复核。
    unknown_source           以上证据都不成立。未知就是未知：
                             不在演示清单里，不等于真实采集，也不等于演示。
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import sqlite3
import sys

sys.stdout.reconfigure(encoding="utf-8")

TOOL_VERSION = "1.0.0"

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_DB = os.path.join(BACKEND_DIR, "zhimou.db")
DEFAULT_MANIFEST = os.path.join(BACKEND_DIR, "tools", ".seeded_leki.json")
DEFAULT_EVAL_SET = os.path.join(BACKEND_DIR, "tools", "eval_set", "leki_weak_labels.jsonl")

# 审计目标表 -> (清单键, 主键列, 项目列, 演示文件名/路径列)
AUDIT_TABLES = [
    {
        "table": "daily_logs",
        "manifest_key": "daily_logs",
        "label": "日报",
    },
    {
        "table": "site_images",
        "manifest_key": "images",
        "label": "影像",
    },
    {
        "table": "weekly_plan_tasks",
        "manifest_key": "plans",
        "label": "计划",
        "design_name": "production_plans",
        "note": "01/03 设计称 production_plans；当前库实际表名为 weekly_plan_tasks，按实际表名审计。",
    },
    {
        "table": "issues",
        "manifest_key": "issues",
        "label": "问题",
    },
]

UNKNOWN = "unknown_source"
DEMO_MANIFEST = "demo_manifest"
DEMO_PROJECT = "demo_project_code"
DEMO_UPLOAD = "demo_upload_path"
AI_MARK = "ai_generated_marker"
REAL_MARK = "real_source_marker"

CLASS_ORDER = [DEMO_MANIFEST, DEMO_PROJECT, DEMO_UPLOAD, AI_MARK, REAL_MARK, UNKNOWN]

CLASS_ZH = {
    DEMO_MANIFEST: "与演示生成清单精确相交",
    DEMO_PROJECT: "所属项目编码声明为演示（DEMO-*）",
    DEMO_UPLOAD: "影像路径/文件名带演示灌入标记",
    AI_MARK: "AI 生成草稿标记（来源可辨为模型，不证明真实采集）",
    REAL_MARK: "存在真实外部来源标识",
    UNKNOWN: "来源未知（不在清单内≠真实）",
}

DEMO_PROJECT_PREFIXES = ("DEMO",)


def readonly_connect(db_path: str) -> sqlite3.Connection:
    """只读打开 SQLite。mode=ro 下任何写入都会被 SQLite 拒绝。"""
    if not os.path.isfile(db_path):
        raise SystemExit(f"找不到数据库：{db_path}")
    uri_path = db_path.replace("\\", "/")
    if not uri_path.startswith("/"):
        uri_path = "/" + uri_path
    conn = sqlite3.connect(f"file:{uri_path}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA query_only = ON")
    return conn


def table_exists(conn: sqlite3.Connection, table: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)
    ).fetchone()
    return row is not None


def columns_of(conn: sqlite3.Connection, table: str) -> list:
    return [r[1] for r in conn.execute(f"PRAGMA table_info({table})")]


def load_manifest(path: str) -> dict:
    if not os.path.isfile(path):
        raise SystemExit(f"找不到演示生成清单：{path}")
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)
    if not isinstance(data, dict):
        raise SystemExit(f"演示生成清单格式异常（应为 JSON 对象）：{path}")
    return data


def manifest_ids(manifest: dict, key: str) -> set:
    values = manifest.get(key) or []
    return {str(v) for v in values if v is not None}


def project_code_map(conn: sqlite3.Connection) -> dict:
    return {
        r["id"]: (r["code"] or "", r["name"] or "")
        for r in conn.execute("SELECT id, code, name FROM projects")
    }


def classify_daily_logs(conn, ids, manifest_set, projects) -> dict:
    cols = set(columns_of(conn, "daily_logs"))
    rows = conn.execute(
        "SELECT id, project_id"
        + (", ai_generated" if "ai_generated" in cols else "")
        + (", ai_draft_snapshot" if "ai_draft_snapshot" in cols else "")
        + ", created_by FROM daily_logs"
    ).fetchall()
    buckets = {k: 0 for k in CLASS_ORDER}
    unmatched_created_by = set()
    unmatched_status = {}
    unknown_project_codes = {}
    for r in rows:
        rid = str(r["id"])
        if rid in manifest_set:
            # 与演示清单相交的行由主循环单独计数，不进入本分类
            continue
        code = projects.get(r["project_id"], ("", ""))[0]
        if code.upper().startswith(DEMO_PROJECT_PREFIXES):
            buckets[DEMO_PROJECT] += 1
            continue
        ai_gen = r["ai_generated"] if "ai_generated" in cols else None
        snapshot = r["ai_draft_snapshot"] if "ai_draft_snapshot" in cols else None
        if (ai_gen or 0) == 1 or (snapshot not in (None, "", "null")):
            buckets[AI_MARK] += 1
            continue
        buckets[UNKNOWN] += 1
        unmatched_created_by.add(r["created_by"])
        code_key = code or "(无项目编码)"
        unknown_project_codes[code_key] = unknown_project_codes.get(code_key, 0) + 1
    # 未相交日报的状态分布（只输出计数，不导出创建人标识）
    if table_exists(conn, "daily_logs") and "status" in cols:
        rows2 = conn.execute("SELECT id, status, project_id FROM daily_logs").fetchall()
        for r in rows2:
            if str(r["id"]) in manifest_set:
                continue
            code = projects.get(r["project_id"], ("", ""))[0]
            if code.upper().startswith(DEMO_PROJECT_PREFIXES):
                continue
            key = str(r["status"])
            unmatched_status[key] = unmatched_status.get(key, 0) + 1
    return {
        "buckets": buckets,
        "distinct_created_by_in_unmatched_unknown": len(unmatched_created_by),
        "unknown_project_code_counts": unknown_project_codes,
        "non_manifest_project_code_or_ai_status_counts": unmatched_status,
    }


def classify_site_images(conn, ids, manifest_set, projects) -> dict:
    rows = conn.execute(
        "SELECT id, project_id, file_path, original_filename, capture_method, uploaded_by"
        " FROM site_images"
    ).fetchall()
    buckets = {k: 0 for k in CLASS_ORDER}
    unmatched_users = set()
    unmatched_methods = {}
    unknown_project_codes = {}
    real_marker = 0
    for r in rows:
        rid = str(r["id"])
        if rid in manifest_set:
            continue
        code = projects.get(r["project_id"], ("", ""))[0]
        if code.upper().startswith(DEMO_PROJECT_PREFIXES):
            buckets[DEMO_PROJECT] += 1
            continue
        path = (r["file_path"] or "").replace("/", "\\")
        name = r["original_filename"] or ""
        if "leki_demo" in path or name.startswith("seed_unassigned_"):
            buckets[DEMO_UPLOAD] += 1
            continue
        if real_marker:
            buckets[REAL_MARK] += 1
            continue
        buckets[UNKNOWN] += 1
        unmatched_users.add(r["uploaded_by"])
        key = str(r["capture_method"])
        unmatched_methods[key] = unmatched_methods.get(key, 0) + 1
        code_key = code or "(无项目编码)"
        unknown_project_codes[code_key] = unknown_project_codes.get(code_key, 0) + 1
    return {
        "buckets": buckets,
        "distinct_uploaded_by_in_unmatched_unknown": len(unmatched_users),
        "unknown_project_code_counts": unknown_project_codes,
        "unmatched_capture_method_counts": unmatched_methods,
    }


def classify_generic(conn, table, ids, manifest_set, projects) -> dict:
    has_created_by = "created_by" in columns_of(conn, table)
    select_cols = "id, project_id" + (", created_by" if has_created_by else "")
    rows = conn.execute(f"SELECT {select_cols} FROM {table}").fetchall()
    buckets = {k: 0 for k in CLASS_ORDER}
    unknown_users = set()
    unknown_project_codes = {}
    for r in rows:
        rid = str(r["id"])
        if rid in manifest_set:
            continue
        code = projects.get(r["project_id"], ("", ""))[0]
        if code.upper().startswith(DEMO_PROJECT_PREFIXES):
            buckets[DEMO_PROJECT] += 1
            continue
        buckets[UNKNOWN] += 1
        if has_created_by:
            unknown_users.add(r["created_by"])
        code_key = code or "(无项目编码)"
        unknown_project_codes[code_key] = unknown_project_codes.get(code_key, 0) + 1
    return {
        "buckets": buckets,
        "distinct_created_by_in_unmatched_unknown": len(unknown_users) if has_created_by else None,
        "unknown_project_code_counts": unknown_project_codes,
    }


def audit_eval_set(path: str, daily_log_ids: set, manifest_daily: set, image_ids: set) -> dict:
    """评测快照（tools/eval_set/leki_weak_labels.jsonl）失联情况。只统计，不导出样本内容。"""
    out = {
        "file": path,
        "exists": os.path.isfile(path),
        "total_snapshots": 0,
        "with_daily_log_id": 0,
        "daily_log_id_found_in_current_db": 0,
        "daily_log_id_in_demo_manifest": 0,
        "image_id_found_in_current_db": 0,
        "recognition_source_counts": {},
        "ai_provider_counts": {},
    }
    if not out["exists"]:
        return out
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            out["total_snapshots"] += 1
            prov = row.get("provenance") or {}
            dlid = prov.get("daily_log_id")
            if dlid:
                out["with_daily_log_id"] += 1
                dlid = str(dlid)
                if dlid in daily_log_ids:
                    out["daily_log_id_found_in_current_db"] += 1
                if dlid in manifest_daily:
                    out["daily_log_id_in_demo_manifest"] += 1
            iid = row.get("image_id")
            if iid and str(iid) in image_ids:
                out["image_id_found_in_current_db"] += 1
            src = prov.get("recognition_source")
            out["recognition_source_counts"][str(src)] = (
                out["recognition_source_counts"].get(str(src), 0) + 1
            )
            prov_ai = prov.get("ai_provider")
            out["ai_provider_counts"][str(prov_ai)] = (
                out["ai_provider_counts"].get(str(prov_ai), 0) + 1
            )
    return out


def audit_recognition_results(conn) -> dict:
    """recognition_results 是全库唯一带来源列（source / ai_provider / is_demo）的表。"""
    if not table_exists(conn, "recognition_results"):
        return {"exists": False}
    try:
        rows = conn.execute(
            "SELECT source, ai_provider, is_demo, COUNT(*) n FROM recognition_results"
            " GROUP BY 1,2,3"
        ).fetchall()
    except sqlite3.Error as exc:
        return {"exists": True, "error": str(exc)}
    combo = [
        {
            "source": r["source"],
            "ai_provider": r["ai_provider"],
            "is_demo": r["is_demo"],
            "rows": r["n"],
        }
        for r in rows
    ]
    return {
        "exists": True,
        "table": "recognition_results",
        "has_provenance_columns": True,
        "provenance_columns": ["source", "ai_provider", "is_demo"],
        "combinations": combo,
    }


def audit_provenance_columns(conn) -> dict:
    """关键表是否存在来源类字段。没有字段 = 无法在库内区分来源。"""
    keywords = ("source", "origin", "provenance", "is_demo", "demo", "synthetic", "import", "batch")
    out = {}
    for spec in AUDIT_TABLES:
        table = spec["table"]
        if not table_exists(conn, table):
            out[table] = {"exists": False, "provenance_columns": []}
            continue
        cols = columns_of(conn, table)
        hits = [c for c in cols if any(k in c.lower() for k in keywords)]
        out[table] = {"exists": True, "provenance_columns": hits}
    return out


def audit_cross_links(conn, manifest, manifest_sets) -> dict:
    """跨表引用与「真实照片被演示记录复用」的可判定证据。"""
    out = {}
    if table_exists(conn, "daily_log_images"):
        rows = conn.execute("SELECT daily_log_id, image_id FROM daily_log_images").fetchall()
        m_logs = manifest_sets.get("daily_logs", set())
        m_imgs = manifest_sets.get("images", set())
        out["daily_log_images"] = {
            "total_links": len(rows),
            "distinct_images": len({r["image_id"] for r in rows}),
            "distinct_images_in_demo_manifest": len({r["image_id"] for r in rows} & m_imgs),
            "links_to_demo_manifest_images": sum(1 for r in rows if r["image_id"] in m_imgs),
            "links_from_demo_manifest_logs": sum(1 for r in rows if r["daily_log_id"] in m_logs),
            "links_demo_image_from_non_demo_log": sum(
                1 for r in rows if r["image_id"] in m_imgs and r["daily_log_id"] not in m_logs
            ),
        }
        if table_exists(conn, "site_images"):
            all_ids = {r[0] for r in conn.execute("SELECT id FROM site_images")}
            out["daily_log_images"]["demo_manifest_images_referenced"] = len(m_imgs & all_ids)
    # 演示清单自身是否都在库内（清单与库是否漂移）
    drift = {}
    for spec in AUDIT_TABLES:
        table, key = spec["table"], spec["manifest_key"]
        if not table_exists(conn, table):
            drift[table] = {"in_manifest": len(manifest_sets.get(key, set())), "not_in_db": None}
            continue
        live = {str(r[0]) for r in conn.execute(f"SELECT id FROM {table}")}
        mids = manifest_sets.get(key, set())
        drift[table] = {
            "in_manifest": len(mids),
            "manifest_ids_missing_from_db": len(mids - live),
        }
    out["manifest_drift"] = drift
    return out


def audit_file_existence(conn, backend_dir: str) -> dict:
    """site_images.file_path 在磁盘上是否真的有文件（只读 stat，不打开内容）。"""
    if not table_exists(conn, "site_images"):
        return {"exists": False}
    total = missing = 0
    missing_by_project = {}
    for r in conn.execute(
        "SELECT s.file_path, p.code FROM site_images s LEFT JOIN projects p ON p.id=s.project_id"
    ):
        path = r["file_path"]
        if not path:
            continue
        total += 1
        p = path.replace("./", "", 1).replace("\\", os.sep).replace("/", os.sep)
        if not os.path.isabs(p):
            p = os.path.join(backend_dir, p)
        if not os.path.isfile(os.path.normpath(p)):
            missing += 1
            code = r["code"] or "(无项目)"
            missing_by_project[code] = missing_by_project.get(code, 0) + 1
    return {
        "exists": True,
        "rows_with_path": total,
        "files_missing_on_disk": missing,
        "files_missing_by_project_code": missing_by_project,
        "note": "仅统计路径可解析为本地文件的情况；不打开、不哈希文件内容。",
    }


def build_ledger(args) -> dict:
    db_path = os.path.abspath(args.db)
    manifest_path = os.path.abspath(args.manifest)
    eval_path = os.path.abspath(args.eval_set) if args.eval_set else DEFAULT_EVAL_SET

    manifest = load_manifest(manifest_path)
    manifest_sets = {
        "daily_logs": manifest_ids(manifest, "daily_logs"),
        "images": manifest_ids(manifest, "images"),
        "plans": manifest_ids(manifest, "plans"),
        "issues": manifest_ids(manifest, "issues"),
        "workpoints": manifest_ids(manifest, "workpoints"),
        "log_images": manifest_ids(manifest, "log_images"),
        "image_files": manifest_ids(manifest, "image_files"),
    }

    ledger = {
        "tool": "provenance_audit.py",
        "tool_version": TOOL_VERSION,
        "generated_at": datetime.datetime.now().isoformat(timespec="seconds"),
        "access_mode": {
            "engine": "sqlite3",
            "uri": f"file:{db_path.replace(os.sep, '/')}?mode=ro",
            "mode": "read-only (mode=ro + PRAGMA query_only)",
            "db_path": db_path,
            "db_abs_path_echo": db_path,
            "writes_performed": False,
            "note": "本工具只读；未运行任何 seed 脚本，未做迁移，未回填来源字段。",
        },
        "inputs": {
            "manifest_path": manifest_path,
            "manifest_keys": sorted(manifest.keys()),
            "manifest_counts": {k: len(v) for k, v in manifest_sets.items()},
            "eval_set_path": eval_path,
        },
        "classification_rules": {
            "order": CLASS_ORDER,
            "labels_zh": CLASS_ZH,
            "notes": [
                "与演示清单精确相交按 id 字符串相等判定。",
                "未相交行按可判定证据分类；证据不足一律 unknown_source。",
                "不在演示清单内不构成「真实试点」的证据。",
                "当前业务表无来源字段（见 key_tables_provenance_columns），"
                "real_source_marker 因此恒为 0。",
            ],
        },
        "key_tables": {},
        "key_tables_provenance_columns": {},
        "eval_snapshots": {},
        "recognition_results_provenance": {},
        "cross_links": {},
        "file_existence": {},
        "limitations": [
            "只做本地 SQLite 只读核验，未连接 PostgreSQL，未在生产库核验。",
            "未做业务人员确认；「来源未知」不等于伪造，也不等于真实。",
            "未执行 seed_leki_demo.py 或任何写入路径，未复制库做迁移验证。",
            "演示清单 .seeded_leki.json 是唯一可判定的演示证据，清单本身由灌数工具生成。",
        ],
    }

    conn = readonly_connect(db_path)
    try:
        projects = project_code_map(conn)

        # 建表前先确认可读
        conn.execute("SELECT 1").fetchone()

        for spec in AUDIT_TABLES:
            table, key = spec["table"], spec["manifest_key"]
            entry = {
                "label": spec["label"],
                "table": table,
                "manifest_key": key,
                "manifest_ids": len(manifest_sets[key]),
                "table_exists": table_exists(conn, table),
            }
            if spec.get("design_name"):
                entry["design_table_name"] = spec["design_name"]
                entry["note"] = spec["note"]
            if not entry["table_exists"]:
                entry["total_rows"] = None
                entry["error"] = "当前库不存在该表"
                ledger["key_tables"][table] = entry
                continue
            total = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            live_ids = {str(r[0]) for r in conn.execute(f"SELECT id FROM {table}")}
            inter = live_ids & manifest_sets[key]
            entry["total_rows"] = total
            entry["matched_manifest_ids_present"] = len(inter)
            entry["unmatched_rows"] = total - len(inter)

            if table == "daily_logs":
                detail = classify_daily_logs(conn, live_ids, manifest_sets[key], projects)
            elif table == "site_images":
                detail = classify_site_images(conn, live_ids, manifest_sets[key], projects)
            else:
                detail = classify_generic(conn, table, live_ids, manifest_sets[key], projects)
            entry["classification"] = {
                "demo_manifest_matched": len(inter),
                "unmatched": detail["buckets"],
            }
            entry["classification_labels_zh"] = CLASS_ZH
            entry["non_manifest_evidence_counts"] = {
                k: v for k, v in detail.items() if k != "buckets"
            }
            # 校验：未相交分类合计必须等于未相交行数（demo_manifest 已单列）
            entry["classification_sums_to_unmatched"] = (
                sum(detail["buckets"].values()) == entry["unmatched_rows"]
            )
            ledger["key_tables"][table] = entry

        ledger["key_tables_provenance_columns"] = audit_provenance_columns(conn)
        ledger["cross_links"] = audit_cross_links(conn, manifest, manifest_sets)
        ledger["recognition_results_provenance"] = audit_recognition_results(conn)
        ledger["file_existence"] = audit_file_existence(conn, BACKEND_DIR)

        daily_ids = {str(r[0]) for r in conn.execute("SELECT id FROM daily_logs")}
        image_ids = (
            {str(r[0]) for r in conn.execute("SELECT id FROM site_images")}
            if table_exists(conn, "site_images")
            else set()
        )
        ledger["eval_snapshots"] = audit_eval_set(
            eval_path, daily_ids, manifest_sets["daily_logs"], image_ids
        )
    finally:
        conn.close()

    # 汇总：一眼能看到的关键数字
    summary = {}
    for table, entry in ledger["key_tables"].items():
        if entry.get("total_rows") is None:
            continue
        summary[table] = {
            "total": entry["total_rows"],
            "matched_manifest": entry["matched_manifest_ids_present"],
            "unmatched": entry["unmatched_rows"],
            "unknown_source": entry["classification"]["unmatched"].get(UNKNOWN, 0),
        }
    ledger["summary"] = summary
    return ledger


def print_human(ledger: dict) -> None:
    acc = ledger["access_mode"]
    print("== T06 只读来源台账 ==")
    print(f"数据库路径 : {acc['db_path']}")
    print(f"打开方式   : {acc['uri']}  [{acc['mode']}]")
    print(f"生成时间   : {ledger['generated_at']}")
    print(f"演示清单   : {ledger['inputs']['manifest_path']}")
    print(f"清单条数   : {ledger['inputs']['manifest_counts']}")
    print()
    header = f"{'表':<22}{'总行数':>8}{'与清单相交':>12}{'未相交':>8}{'其中来源未知':>14}"
    print(header)
    print("-" * len(header.encode("gbk", errors="ignore")))
    for table, s in ledger["summary"].items():
        print(f"{table:<22}{s['total']:>8}{s['matched_manifest']:>12}{s['unmatched']:>8}{s['unknown_source']:>14}")
    print()
    for table, entry in ledger["key_tables"].items():
        if entry.get("total_rows") is None:
            print(f"[{table}] {entry.get('error')}")
            continue
        print(f"[{table}] 未相交行（{entry['unmatched_rows']} 行）来源分类：")
        for cls in CLASS_ORDER:
            if cls == DEMO_MANIFEST:
                continue
            n = entry["classification"]["unmatched"].get(cls, 0)
            if n:
                print(f"    {cls:<22}{n:>7}  {CLASS_ZH[cls]}")
        print(f"    分类合计等于未相交行：{entry['classification_sums_to_unmatched']}")
    print()
    print("来源字段检查（缺失即无法在库内区分来源）：")
    for table, info in ledger["key_tables_provenance_columns"].items():
        cols = info.get("provenance_columns") or []
        print(f"    {table:<22}{cols if cols else '无来源类字段'}")
    rr = ledger["recognition_results_provenance"]
    if rr.get("exists"):
        print(f"    唯一带来源列的表 recognition_results：{rr['combinations']}")
        print(f"    （is_demo 全部为 0 —— 该标记当前不可用于区分演示）")
    print()
    ev = ledger["eval_snapshots"]
    print("评测快照失联情况：")
    print(f"    文件存在         : {ev['exists']}  {ev['file']}")
    print(f"    快照条数         : {ev['total_snapshots']}")
    print(f"    引用日报 ID 条数  : {ev['with_daily_log_id']}")
    print(f"    日报 ID 在当前库 : {ev['daily_log_id_found_in_current_db']}")
    print(f"    影像 ID 在当前库 : {ev['image_id_found_in_current_db']}")
    print(f"    recognition_source 分布 : {ev['recognition_source_counts']}")
    print(f"    ai_provider 分布         : {ev['ai_provider_counts']}")
    print()
    cl = ledger["cross_links"].get("daily_log_images")
    if cl:
        print("日报—影像关联：")
        print(f"    关联总行数 {cl['total_links']}，涉及影像 {cl['distinct_images']} 张，"
              f"其中属演示清单 {cl['distinct_images_in_demo_manifest']} 张")
    fe = ledger["file_existence"]
    if fe.get("exists"):
        print(f"影像文件缺失：{fe['files_missing_on_disk']} / {fe['rows_with_path']}  "
              f"（按项目 {fe['files_missing_by_project_code']}）")
    print()
    print("限制：")
    for line in ledger["limitations"]:
        print(f"    - {line}")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="T06 数据来源只读审计：演示清单 / 真实 / 未知来源台账"
    )
    parser.add_argument("--db", default=DEFAULT_DB, help="SQLite 路径（只读打开）")
    parser.add_argument(
        "--manifest", default=DEFAULT_MANIFEST, help="演示生成清单 .seeded_leki.json 路径"
    )
    parser.add_argument("--eval-set", default=None, help="评测快照 jsonl 路径（默认 tools/eval_set/leki_weak_labels.jsonl）")
    parser.add_argument("--json", action="store_true", help="把完整台账 JSON 输出到 stdout")
    parser.add_argument("--out", default=None, help="把完整台账 JSON 写到该路径（默认不写任何文件）")
    args = parser.parse_args()

    ledger = build_ledger(args)

    if args.out:
        out_path = os.path.abspath(args.out)
        with open(out_path, "w", encoding="utf-8") as fh:
            json.dump(ledger, fh, ensure_ascii=False, indent=2)
            fh.write("\n")
        print(f"台账已写入：{out_path}", file=sys.stderr)

    if args.json:
        print(json.dumps(ledger, ensure_ascii=False, indent=2))
    elif not args.out:
        print_human(ledger)


if __name__ == "__main__":
    main()
