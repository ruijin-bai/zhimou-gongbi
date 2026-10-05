#!/usr/bin/env bash
set -euo pipefail
source "$(dirname "$0")/common.sh"
cs_lock
if [[ "$(id -u)" == 0 ]]; then
  echo '请以 devcontainer 的 vscode 用户运行，不能以 root 初始化 PostgreSQL。' >&2
  exit 1
fi
for command in python3 node npm initdb pg_ctl psql createdb flock; do
  command -v "$command" >/dev/null || { echo "缺少 $command，请重建开发容器。" >&2; exit 1; }
done
[[ "$(node -p 'process.versions.node.split(".")[0]')" == 24 ]] || { echo '需要 Node 24。' >&2; exit 1; }
python3 -c 'import sys; assert sys.version_info[:2] == (3, 11), "需要 Python 3.11"'

echo '[1/4] 安装项目依赖（首次会较慢）…'
if [[ ! -x "$CS_PY" ]]; then python3 -m venv "$CS_STATE/venv"; fi
"$CS_PY" -m pip install -r "$CS_BACKEND/requirements.txt" >"$CS_STATE/pip-install.log" 2>&1
(cd "$CS_FRONTEND" && npm ci --no-audit --no-fund) >"$CS_STATE/npm-install.log" 2>&1

echo '[2/4] 准备独立配置和登录资料…'
if [[ ! -f "$CS_ENV" ]]; then
  "$CS_PY" - "$CS_STATE" <<'PY'
import os, secrets, shlex, sys
from pathlib import Path
state = Path(sys.argv[1])
password = secrets.token_hex(24)
jwt = secrets.token_hex(32)
while jwt.startswith('9f2c'):
    jwt = secrets.token_hex(32)
demo = secrets.token_urlsafe(18)
admin = secrets.token_urlsafe(24)
values = {
    'DATABASE_URL': f'postgresql+asyncpg://zhimou_codespaces:{password}@127.0.0.1:55435/zhimou_codespaces_race',
    'DB_PASSWORD': password, 'ZHIMOU_JWT_SECRET': jwt,
    'ZHIMOU_ENCRYPTION_KEY': secrets.token_hex(32),
    'INITIAL_ADMIN_PASSWORD': admin, 'SIM_DEMO_PASSWORD': demo,
    'UPLOAD_DIR': str(state / 'uploads'), 'EFFECT_ATTACHMENT_DIR': str(state / 'effect-attachments'),
    'SEED_DEMO_DATA': 'false', 'SEED_DEMO_ACCOUNTS': 'false', 'SEED_TEST_ACCOUNTS': 'false',
    'DEBUG': 'false', 'OUTBOX_DISPATCH_ENABLED': 'false', 'OUTBOX_WEBHOOK_ENABLED': 'false',
}
# Configuration is created once; restarting never rotates passwords or signing keys.
env = state / 'backend.env'
with env.open('x', encoding='utf-8') as f:
    f.write(''.join(f'{key}={shlex.quote(value)}\n' for key, value in values.items()))
env.chmod(0o600)
login = state / 'login.txt'
with login.open('x', encoding='utf-8') as f:
    f.write('智眸工笔 · Codespaces 仿真体验登录资料（请勿提交或公开）\n\n')
    f.write(f'演示账号共用随机密码：{demo}\n')
    f.write('领导：sim_leader\n工程（LOT1）：sim_pm1\n工程（LOT2）：sim_pm2\n')
    f.write('商务：sim_commercial\n安全：sim_safety\n现场（LOT1）：sim_field1\n')
    f.write('现场（LOT2）：sim_field2\n整改班组长：sim_foreman\n\n')
    f.write(f'系统管理：admin\n管理员随机密码：{admin}\n')
login.chmod(0o600)
PY
fi
cs_load_env
mkdir -p "$UPLOAD_DIR" "$EFFECT_ATTACHMENT_DIR" "$CS_STATE/sim-out"

echo '[3/4] 启动专用 PostgreSQL，执行迁移…'
cs_start_pg
(cd "$CS_BACKEND" && "$CS_PY" -m alembic upgrade head) >"$CS_STATE/migration.log" 2>&1

echo '[4/4] 首次生成 LOT1/LOT2 仿真数据（约 5 分钟）…'
CS_COUNT="$(psql -d "$CS_DB_NAME" -v ON_ERROR_STOP=1 -Atqc 'SELECT COUNT(*) FROM projects')"
if [[ -f "$CS_STATE/simulation-ready" ]]; then
  CS_SIM_COUNT="$(psql -d "$CS_DB_NAME" -v ON_ERROR_STOP=1 -Atqc "SELECT COUNT(*) FROM projects WHERE code IN ('LEKKI-LOT1-SIM', 'LEKKI-LOT2-SIM')")"
  if [[ "$CS_SIM_COUNT" != 2 ]]; then
    echo '演示项目缺失；保留数据，请人工检查，不自动灌数。' >&2
    exit 1
  fi
  echo '已有演示数据，保留所有操作记录。'
elif [[ "$CS_COUNT" != 0 ]]; then
  echo '检测到未完成初始化或已有项目；不会覆盖或重复灌数。请查看 simulation.log。' >&2
  exit 1
else
  (
    cd "$CS_BACKEND"
    # The seed and simulation intentionally do not call any real model.
    unset AI_API_KEY ZHIMOU_AI_API_KEY
    "$CS_PY" -c 'import asyncio; from seed import seed; asyncio.run(seed())'
    "$CS_PY" -m tools.siteloop_sim.lekki_sim --confirm-isolated-db \
      --emit-synthetic-ledger --as-of 2026-10-03 --out-dir "$CS_STATE/sim-out"
  ) >"$CS_STATE/simulation.log" 2>&1
  printf '%s\n' 'siteloop-sim:2026-10-03' >"$CS_STATE/simulation-ready"
fi
echo '初始化完成。登录资料在 .runtime/codespaces/login.txt；服务由 postStart 自动启动。'
