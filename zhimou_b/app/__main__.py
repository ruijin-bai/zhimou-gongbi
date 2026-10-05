"""命令行：python -m app init | serve | adduser | backtest"""
from __future__ import annotations

import argparse
import getpass
import json
import sys


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app", description="智眸工笔 B 版")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_init = sub.add_parser("init", help="初始化数据库、项目和管理员账号")
    p_init.add_argument("--project", required=True, help="项目名称")
    p_init.add_argument("--code", default="P1", help="项目编码")
    p_init.add_argument("--admin", default="admin")
    p_init.add_argument("--name", default="管理员")

    p_user = sub.add_parser("adduser", help="新增账号")
    p_user.add_argument("username")
    p_user.add_argument("--name", required=True)
    p_user.add_argument("--role", choices=["tech", "manager", "admin"], default="tech")
    p_user.add_argument("--scope", default="", help="技术员负责的 WBS/作业代码前缀，逗号分隔")
    p_user.add_argument("--project-code", default=None)

    p_serve = sub.add_parser("serve", help="启动服务")
    p_serve.add_argument("--host", default=None)
    p_serve.add_argument("--port", type=int, default=None)

    sub.add_parser("check", help="检查交融大模型连通性（文本 + 多模态各一次，使用合成图片）")

    p_bt = sub.add_parser("backtest", help="用多期 P6 .xer 更新文件回测关键路径预警")
    p_bt.add_argument("files", nargs="+")
    p_bt.add_argument("--tolerance", type=float, default=0.0)
    p_bt.add_argument("--rows", action="store_true", help="输出逐条样本")

    args = parser.parse_args(argv)

    if args.cmd == "serve":
        import uvicorn

        from .config import settings
        uvicorn.run("app.main:app", host=args.host or settings.host, port=args.port or settings.port, log_level="info")
        return 0

    if args.cmd == "check":
        return _check()

    if args.cmd == "backtest":
        from pathlib import Path

        from .services import p6, progress
        snaps = []
        for f in args.files:
            meta, acts, rels = p6.activities_from_xer(p6.decode(Path(f).read_bytes()))
            if not meta.get("data_date"):
                print(f"{f}: 未读取到数据日期", file=sys.stderr)
                return 2
            snaps.append((meta, acts, rels))
        res = progress.backtest(snaps, tolerance_days=args.tolerance)
        if not args.rows:
            res.pop("rows")
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0

    from .db import connect, init_db, insert, now_iso, one
    from .security import hash_password
    init_db()
    conn = connect()
    try:
        if args.cmd == "init":
            proj = one(conn, "SELECT * FROM projects WHERE code=?", (args.code,))
            pid = proj["id"] if proj else insert(conn, "projects", {"name": args.project, "code": args.code, "config_json": "{}", "created_at": now_iso()})
            if one(conn, "SELECT 1 FROM users WHERE username=?", (args.admin,)):
                print(f"项目 {args.project} 已就绪；账号 {args.admin} 已存在")
                return 0
            pw = getpass.getpass(f"设置 {args.admin} 的密码（至少6位）：")
            if len(pw) < 6:
                print("密码太短", file=sys.stderr)
                return 2
            insert(conn, "users", {"username": args.admin, "name": args.name, "role": "admin", "password_hash": hash_password(pw),
                                   "project_id": pid, "wbs_scope": "", "email": "", "active": 1, "created_at": now_iso()})
            print(f"已创建项目「{args.project}」与管理员 {args.admin}")
            return 0
        if args.cmd == "adduser":
            proj = one(conn, "SELECT * FROM projects WHERE code=?", (args.project_code,)) if args.project_code else one(conn, "SELECT * FROM projects ORDER BY id LIMIT 1")
            if not proj:
                print("请先运行 init", file=sys.stderr)
                return 2
            pw = getpass.getpass(f"设置 {args.username} 的密码（至少6位）：")
            if len(pw) < 6:
                print("密码太短", file=sys.stderr)
                return 2
            insert(conn, "users", {"username": args.username, "name": args.name, "role": args.role, "password_hash": hash_password(pw),
                                   "project_id": proj["id"], "wbs_scope": args.scope, "email": "", "active": 1, "created_at": now_iso()})
            print(f"已创建账号 {args.username}（{args.role}）")
            return 0
    finally:
        conn.close()
    return 1


def _check() -> int:
    """用一张程序生成的色块图验证多模态通道，不涉及任何业务数据。"""
    import tempfile

    from PIL import Image, ImageDraw

    from .ai.client import AIError, call_json, provider_status
    from .db import init_db
    init_db()
    st = provider_status()
    print(f"模型：{st['label']} 视觉={st['vision_model']} 文本={st['text_model']} 就绪={st['ready']} {st.get('reason', '')}")
    if not st["ready"]:
        return 2
    ok = True
    try:
        r = call_json("ai.check.text", system="只输出JSON。", user='输出 {"ok": true}', prompt_version="check",
                      mock=lambda: {"ok": True}, max_tokens=50)
        print(f"文本通道：成功 {r.latency_ms}ms → {r.data}")
    except AIError as exc:
        ok = False
        print(f"文本通道：失败 {exc}")
    with tempfile.TemporaryDirectory() as d:
        path = f"{d}/check.jpg"
        img = Image.new("RGB", (320, 240), (200, 40, 40))
        ImageDraw.Draw(img).rectangle([160, 0, 320, 240], fill=(40, 60, 200))
        img.save(path, "JPEG")
        try:
            r = call_json("ai.check.vision", system="只输出JSON。", user='图片左右两半分别是什么颜色？输出 {"left": "颜色", "right": "颜色"}',
                          prompt_version="check", images=[path], mock=lambda: {"left": "红", "right": "蓝"}, max_tokens=80)
            print(f"多模态通道：成功 {r.latency_ms}ms → {r.data}")
        except AIError as exc:
            ok = False
            print(f"多模态通道：失败 {exc}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
