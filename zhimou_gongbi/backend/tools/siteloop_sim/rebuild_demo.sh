#!/usr/bin/env bash
# 重建【独立】仿真演示库：删除并重建指定数据库 → 迁移 → 生成莱基 LOT1/LOT2 仿真数据。
# 只用于本赛马/演示专用库；库名必须包含 race 或 sim，脚本拒绝其他库名。
# 需要：backend.env（DATABASE_URL/ZHIMOU_JWT_SECRET/UPLOAD_DIR/INITIAL_ADMIN_PASSWORD 等）、
#       SIM_PG_ADMIN_URL（有建库权限的连接串，如 postgresql://postgres@127.0.0.1:55440/postgres）。
set -euo pipefail
ENV_FILE="${1:?用法: rebuild_demo.sh <backend.env路径>}"
set -a; . "$ENV_FILE"; set +a
: "${SIM_PG_ADMIN_URL:?请设置 SIM_PG_ADMIN_URL}"
DB_NAME="$(python3 -c 'import os,urllib.parse as u;print(u.urlparse(os.environ["DATABASE_URL"].replace("+asyncpg","")).path.lstrip("/"))')"
DB_USER="$(python3 -c 'import os,urllib.parse as u;print(u.urlparse(os.environ["DATABASE_URL"].replace("+asyncpg","")).username)')"
case "$DB_NAME" in *race*|*sim*) ;; *) echo "拒绝：库名 $DB_NAME 不含 race/sim" >&2; exit 2;; esac
cd "$(dirname "$0")/../.."
PY="${PYTHON:-python}"
psql "$SIM_PG_ADMIN_URL" -v ON_ERROR_STOP=1 -c "DROP DATABASE IF EXISTS \"$DB_NAME\";" -c "CREATE DATABASE \"$DB_NAME\" OWNER \"$DB_USER\";"
"$PY" -m alembic upgrade head
rm -rf "${UPLOAD_DIR:?}/simulation"
export DEBUG=false
# 首次启动引导（admin + 全局模板），不灌任何旧演示项目
"$PY" - <<'PY'
import asyncio, os
os.environ.setdefault("SEED_DEMO_DATA", "false")
from seed import seed
asyncio.run(seed())
PY
"$PY" -m tools.siteloop_sim.lekki_sim --confirm-isolated-db --emit-synthetic-ledger "${@:2}"
