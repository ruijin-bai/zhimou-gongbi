#!/usr/bin/env bash
set -euo pipefail
source "$(dirname "$0")/common.sh"
cs_lock
cs_load_env
[[ -f "$CS_STATE/simulation-ready" ]] || { echo '演示数据尚未初始化，请先运行 setup.sh。' >&2; exit 1; }
cs_start_pg
cd "$CS_ROOT"
# A resumed codespace may contain newer source. Migrate this isolated DB only.
(cd "$CS_BACKEND" && "$CS_PY" -m alembic upgrade head) >"$CS_STATE/migration.log" 2>&1
export VITE_API_PROXY_TARGET=http://127.0.0.1:8121
export VITE_API_BASE_URL=/api/v1
# Codespaces 仅用于仿真体验：登录页显示角色按钮，点一下即以该仿真账号进入（只对 sim_ 账号生效）。
export DEV_QUICK_LOGIN=true
if ! cs_owned_process backend; then
  cs_port_free 8121
  nohup setsid "$CS_PY" -m uvicorn app.main:app --app-dir "$CS_BACKEND" \
    --host 127.0.0.1 --port 8121 --workers 1 --reload --reload-dir "$CS_BACKEND/app" \
    >"$CS_STATE/backend.log" 2>&1 < /dev/null 9>&- &
  echo "$!" >"$CS_STATE/backend.pid"
fi
cs_wait_http backend http://127.0.0.1:8121/api/v1/health
if ! cs_owned_process frontend; then
  cs_port_free 3000
  nohup setsid node "$CS_FRONTEND/node_modules/vite/bin/vite.js" "$CS_FRONTEND" \
    --config "$CS_FRONTEND/vite.config.ts" --host 0.0.0.0 --port 3000 --strictPort \
    >"$CS_STATE/frontend.log" 2>&1 < /dev/null 9>&- &
  echo "$!" >"$CS_STATE/frontend.pid"
fi
cs_wait_http frontend http://127.0.0.1:3000/
curl --silent --fail http://127.0.0.1:3000/api/v1/health >/dev/null
curl --silent --fail http://127.0.0.1:3000/mobile/ >/dev/null
if [[ -n "${CODESPACE_NAME:-}" ]]; then
  CS_URL="https://${CODESPACE_NAME}-3000.${GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN:-app.github.dev}"
else
  CS_URL=http://localhost:3000
fi
printf '\n电脑：%s/\n手机：%s/mobile/\n登录页可直接点角色进入；账号密码见 .runtime/codespaces/login.txt\n' "$CS_URL" "$CS_URL"
