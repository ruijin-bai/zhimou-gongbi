"""第二配置复用核验（T18）—— 换一个项目/配置，核心算法与权限隔离是否还成立。

## 这个脚本要回答什么
T18 的验收点是"换项目不改核心算法、权限仍隔离"，并要区分
**"第二配置可运行"** 和 **"第二真实项目已推广"** —— 这两件事经常被混为一谈。

因此本脚本用一套与演示数据**不同的配置**（不同的项目编码、国家、计量单位、分项命名、
以及"只归属项目 A 的技术员"）跑一遍真实业务链：
建项目 → 建分项树（含演示数据里没有的单位）→ 上传影像 → 建日报并提交 → 导入 P6 并对齐 → 扫描偏差。
全程**只用既有接口**，不新增任何业务代码 —— 若某一步需要改核心算法，就说明"配置复用"不成立。

## 安全闸门
只允许指向本机回环地址，且必须显式设置 `ZHIMOU_T18_ALLOW_WRITES=1`；
拒绝日常端口（3000/8000/8001），避免"对着正式库跑了一遍造数"。默认目标是隔离环境 8021。

用法：
    ZHIMOU_T18_ALLOW_WRITES=1 python tools/second_config_check.py --base http://127.0.0.1:8021
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import uuid
from typing import Any, Dict, List
from urllib.parse import urlparse

import httpx

FORBIDDEN_PORTS = {"3000", "8000", "8001"}
STEPS: List[Dict[str, Any]] = []


def record(name: str, ok: bool, detail: str = "") -> bool:
    STEPS.append({"step": name, "ok": bool(ok), "detail": str(detail)[:300]})
    print(f"{'✅' if ok else '❌'} {name}{(' — ' + str(detail)[:160]) if detail else ''}")
    return bool(ok)


def assert_disposable(base: str) -> None:
    if os.getenv("ZHIMOU_T18_ALLOW_WRITES") != "1":
        raise SystemExit(
            "拒绝启动：本脚本会真实写入业务数据。\n"
            "请确认目标是隔离的一次性环境后，显式设置 ZHIMOU_T18_ALLOW_WRITES=1。"
        )
    parsed = urlparse(base)
    if parsed.hostname not in {"127.0.0.1", "localhost", "::1"}:
        raise SystemExit(f"拒绝启动：目标 {base} 不是本机回环地址")
    port = str(parsed.port or (443 if parsed.scheme == "https" else 80))
    if port in FORBIDDEN_PORTS:
        raise SystemExit(f"拒绝启动：端口 {port} 属于日常环境；隔离环境请另起端口（默认 8021）")


class Api:
    def __init__(self, base: str) -> None:
        self.client = httpx.Client(base_url=f"{base}/api/v1", timeout=30.0)
        self.token = ""

    def login(self, username: str, password: str) -> str:
        res = self.client.post("/auth/login", json={"username": username, "password": password})
        res.raise_for_status()
        self.token = res.json()["data"]["access_token"]
        return self.token

    def _headers(self) -> Dict[str, str]:
        return {"Authorization": f"Bearer {self.token}"} if self.token else {}

    def get(self, path: str, **kw) -> httpx.Response:
        return self.client.get(path, headers=self._headers(), **kw)

    def post(self, path: str, **kw) -> httpx.Response:
        return self.client.post(path, headers=self._headers(), **kw)

    def patch(self, path: str, **kw) -> httpx.Response:
        return self.client.patch(path, headers=self._headers(), **kw)


def data_of(res: httpx.Response) -> Any:
    try:
        return res.json().get("data")
    except Exception:  # noqa: BLE001
        return None


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default=os.getenv("ZHIMOU_T18_BASE", "http://127.0.0.1:8021"))
    parser.add_argument("--xer", default=os.path.join(os.path.dirname(__file__), "..", "tests", "fixtures", "leki_sample.xer"))
    args = parser.parse_args()
    assert_disposable(args.base)

    admin = Api(args.base)
    admin.login("admin", "admin123")
    suffix = uuid.uuid4().hex[:6]

    # ── 1. 第二配置：新项目（编码/国家/命名都与演示数据不同） ──
    created = admin.post("/projects", json={
        "name": f"T18 第二配置验证项目 {suffix}",
        "code": f"T18-CFG-{suffix}",
        "country": "肯尼亚",
        "location": "内罗毕",
        "manager": "验证负责人",
        "status": "active",
        "description": "T18 第二配置复用核验（非真实项目）",
    })
    project = data_of(created)
    record("第二配置：仅用既有接口建项目（无代码改动）", created.status_code in (200, 201) and bool(project),
           f"HTTP {created.status_code} code={project.get('code') if project else '-'}")
    if not project:
        return finish(1)
    cfg_id = project["id"]

    # ── 2. 第二配置：演示数据里没有的计量单位与命名 ──
    wp_res = admin.post("/workpoints", json={
        "project_id": cfg_id,
        "name": f"K18 桥梁下部结构-{suffix}",
        "node_type": "unit",
        "location": "K18+200",
        "manager": "验证负责人",
        "quantity_unit": "延米",          # 演示数据里没有
        "quantity_value": 1200,
        "output_value": 960000,
    })
    wp = data_of(wp_res)
    record("第二配置：新计量单位（延米）建分项", wp_res.status_code in (200, 201) and bool(wp),
           f"HTTP {wp_res.status_code} unit={(wp or {}).get('quantity_unit')}")
    if not wp:
        return finish(1)
    wp_id = wp["id"]

    # ── 3. 全链复用：上传 → 日报 → 提交 —— 只用既有接口 ──
    jpeg = bytes.fromhex(
        "ffd8ffe000104a46494600010100000100010000ffdb004300ffd9"
    )
    img_res = admin.post(
        "/images/upload",
        files={"files": ("t18.jpg", jpeg, "image/jpeg")},
        data={"project_id": cfg_id, "workpoint_id": wp_id, "capture_method": "phone",
              "idempotency_key": f"t18-{suffix}"},
    )
    image = (data_of(img_res) or [None])[0]
    record("第二配置：上传影像走既有上传接口", img_res.status_code == 200 and bool(image),
           f"HTTP {img_res.status_code}")

    log_res = admin.post("/daily-logs", json={
        "project_id": cfg_id, "workpoint_id": wp_id,
        "date": "2026-09-25", "weather": "晴",
        "construction_part": f"T18 第二配置-桥墩-{suffix}",
        "process": "墩柱浇筑", "personnel_count": 6, "machinery_count": 2,
        "quantity_done": 12, "quantity_unit": "延米", "completion_percent": 30,
        "daily_output_value": 96000, "completion": "完成 2 根墩柱浇筑",
        "issues": "", "next_day_plan": "继续浇筑",
    })
    log = data_of(log_res)
    record("第二配置：建日报（产值/工程量按该项目单位）", log_res.status_code == 200 and bool(log),
           f"HTTP {log_res.status_code}")
    if log and image:
        admin.post(f"/daily-logs/{log['id']}/images", json={"image_ids": [image["id"]]})
    if log:
        sub = admin.post(f"/daily-logs/{log['id']}/submit")
        record("第二配置：提交复核（状态机不因项目而变）", data_of(sub, ) is not None and (sub.json().get("data", {}) or {}).get("status") == "pending_review",
               f"status={(sub.json().get('data') or {}).get('status')}")

    # ── 4. P6 映射对第二项目同样成立 ──
    if os.path.exists(args.xer):
        with open(args.xer, "rb") as fh:
            imp = admin.post("/p6/imports", files={"file": ("leki_sample.xer", fh, "application/octet-stream")},
                             data={"project_id": cfg_id})
        tasks = data_of(admin.get(f"/p6/tasks?project_id={cfg_id}&aligned=no")) or []
        align_items = [{"task_id": tasks[0]["id"], "workpoint_id": wp_id, "excluded": False}] if tasks else []
        aligned = admin.post("/p6/alignments", json={"items": align_items}) if align_items else None
        record("第二配置：P6 导入 + 对齐可用（映射按项目隔离）",
               imp.status_code == 201 and bool(aligned) and aligned.status_code == 200,
               f"import HTTP {imp.status_code}、对齐 {len(align_items)} 条")
        scan = admin.post("/warnings/scan", json={"project_id": cfg_id, "cutoff_mode": "strict"})
        ids = (data_of(scan) or {}).get("warning_ids", [])
        record("第二配置：偏差扫描在第二项目上产出预警", scan.status_code == 200 and len(ids) > 0,
               f"created={(data_of(scan) or {}).get('created')}")
    else:
        record("找到 P6 样例基线", False, args.xer)

    # ── 5. 权限隔离：只归属项目 A 的技术员不得访问第二配置 ──
    tech = Api(args.base)
    tech.login("technician", "tech123")
    leak = tech.get(f"/daily-logs?project_id={cfg_id}&page_size=5")
    body = leak.json().get("data") if leak.status_code == 200 else None
    total = (body or {}).get("total") if isinstance(body, dict) else None
    blocked = leak.status_code == 403 or (leak.status_code == 200 and (total in (0, None)))
    record("权限隔离：只归属项目 A 的技术员看不到第二配置的数据", blocked,
           f"HTTP {leak.status_code} total={total}")
    cross = tech.post("/workpoints", json={"project_id": cfg_id, "name": "越权分项", "node_type": "unit"})
    record("权限隔离：技术员不能往第二配置写分项", cross.status_code in (401, 403),
           f"HTTP {cross.status_code}")

    # ── 6. 管理员视角能同时看到两套配置（不是"切了项目就丢数据"） ──
    projects = data_of(admin.get("/projects")) or []
    items = projects.get("items") if isinstance(projects, dict) else projects
    codes = {p.get("code") for p in (items or [])}
    record("管理员可同时看到演示配置与第二配置",
           any(c and c.startswith("IBETO") for c in codes) and any(c and c.startswith("T18") for c in codes),
           f"项目数={len(items or [])}")

    return finish(0)


def finish(code: int) -> int:
    passed = sum(1 for s in STEPS if s["ok"])
    print(f"\n=== 第二配置核验：{passed}/{len(STEPS)} 项通过 ===")
    print("\n边界（不得当成已推广）：本核验只证明**第二配置可运行**；\n"
          "它不证明第二真实项目已推广，也不构成任何真实业务结论。")
    out = os.getenv("ZHIMOU_T18_OUT")
    if out:
        with open(out, "w", encoding="utf-8") as fh:
            json.dump({"steps": STEPS, "passed": passed, "total": len(STEPS)}, fh, ensure_ascii=False, indent=2)
        print(f"证据已写入 {out}")
    return 0 if passed == len(STEPS) else 1


if __name__ == "__main__":
    sys.exit(main())
