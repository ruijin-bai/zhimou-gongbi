#!/usr/bin/env bash
# Sourced by the lifecycle scripts. Runtime state stays in the mounted workspace.
set -euo pipefail
CS_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
CS_STATE="$CS_ROOT/.runtime/codespaces"
CS_BACKEND="$CS_ROOT/zhimou_gongbi/backend"
CS_FRONTEND="$CS_ROOT/zhimou_gongbi/frontend"
CS_PY="$CS_STATE/venv/bin/python"
CS_ENV="$CS_STATE/backend.env"
CS_PGDATA="$CS_STATE/postgres"
CS_DB_NAME="zhimou_codespaces_race"
CS_DB_USER="zhimou_codespaces"
CS_DB_PORT=55435
export PATH="/usr/lib/postgresql/15/bin:$PATH"
umask 077
mkdir -p "$CS_STATE"
chmod 700 "$CS_STATE"

cs_lock() {
  exec 9>"$CS_STATE/lifecycle.lock"
  flock -w 1800 9 || { echo '另一次初始化或启动仍在运行，请稍后重试。' >&2; exit 1; }
}

cs_load_env() {
  if [[ ! -f "$CS_ENV" || ! -x "$CS_PY" ]]; then
    echo '请先运行 bash .devcontainer/setup.sh。' >&2
    exit 1
  fi
  set -a
  source "$CS_ENV"
  set +a
  # Reject edited/external database or upload destinations before any writes.
  "$CS_PY" - "$CS_STATE" <<'PY'
import os, sys
from pathlib import Path
from urllib.parse import urlsplit
state = Path(sys.argv[1]).resolve()
url = urlsplit(os.environ['DATABASE_URL'])
if (url.scheme, url.hostname, url.port, url.username, url.path) != (
    'postgresql+asyncpg', '127.0.0.1', 55435, 'zhimou_codespaces', '/zhimou_codespaces_race'
):
    raise SystemExit('拒绝连接：仅允许 Codespaces 专用仿真数据库。')
for name, subdir in [('UPLOAD_DIR', 'uploads'), ('EFFECT_ATTACHMENT_DIR', 'effect-attachments')]:
    if Path(os.environ[name]).resolve() != state / subdir:
        raise SystemExit(f'拒绝写入：{name} 必须位于 Codespaces 专用目录。')
PY
  export PGHOST=127.0.0.1 PGPORT="$CS_DB_PORT" PGUSER="$CS_DB_USER" PGPASSWORD="$DB_PASSWORD"
  # Same-origin Vite proxy handles browser API requests.
  if [[ -n "${CODESPACE_NAME:-}" ]]; then
    export CORS_ORIGINS="https://${CODESPACE_NAME}-3000.${GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN:-app.github.dev}"
  fi
}

cs_port_free() {
  "$CS_PY" - "$1" <<'PY'
import socket, sys
with socket.socket() as sock:
    # A stopped HTTP server can leave TIME_WAIT sockets without a live listener.
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        sock.bind(('127.0.0.1', int(sys.argv[1])))
    except OSError:
        raise SystemExit(f'端口 {sys.argv[1]} 被其他进程占用；不会终止未知进程。')
PY
}

cs_start_pg() {
  if [[ ! -f "$CS_PGDATA/PG_VERSION" ]]; then
    if [[ -d "$CS_PGDATA" ]] && [[ -n "$(ls -A "$CS_PGDATA")" ]]; then
      echo '数据库目录不完整；保留现场，不自动清除。请查看初始化日志。' >&2
      exit 1
    fi
    printf '%s\n' "$DB_PASSWORD" >"$CS_STATE/pg-password.tmp"
    initdb -D "$CS_PGDATA" --username="$CS_DB_USER" --pwfile="$CS_STATE/pg-password.tmp" \
      --auth-local=scram-sha-256 --auth-host=scram-sha-256 --encoding=UTF8 --locale=C.UTF-8 \
      >"$CS_STATE/initdb.log" 2>&1
    rm "$CS_STATE/pg-password.tmp"
  fi
  mkdir -p "$CS_STATE/socket"
  if ! pg_ctl -D "$CS_PGDATA" status >/dev/null 2>&1; then
    cs_port_free "$CS_DB_PORT"
    pg_ctl -D "$CS_PGDATA" -l "$CS_STATE/postgres.log" \
      -o "-h 127.0.0.1 -p $CS_DB_PORT -k '$CS_STATE/socket'" -w -t 60 start 9>&-
  fi
  psql -d postgres -v ON_ERROR_STOP=1 -Atqc 'SELECT 1' >/dev/null
  if [[ "$(psql -d postgres -v ON_ERROR_STOP=1 -Atqc "SELECT 1 FROM pg_database WHERE datname = '$CS_DB_NAME'")" != 1 ]]; then
    createdb --owner="$CS_DB_USER" "$CS_DB_NAME"
  fi
}

cs_owned_process() {
  local name="$1" pid
  [[ -f "$CS_STATE/$name.pid" ]] || return 1
  pid="$(cat "$CS_STATE/$name.pid")"
  [[ "$pid" =~ ^[0-9]+$ ]] && kill -0 "$pid" 2>/dev/null || return 1
  # Avoid a stale PID accidentally referring to another process after restart.
  [[ "$(readlink "/proc/$pid/cwd")" == "$CS_ROOT" ]] || return 1
  local command
  command="$(tr '\0' ' ' <"/proc/$pid/cmdline")"
  case "$name" in
    backend) [[ "$command" == *"$CS_PY -m uvicorn app.main:app"* ]] ;;
    frontend) [[ "$command" == *"$CS_FRONTEND/node_modules/vite/bin/vite.js"* ]] ;;
    *) return 1 ;;
  esac
}

cs_wait_http() {
  local name="$1" url="$2" i
  for ((i=0; i<120; i++)); do
    if curl --silent --fail "$url" >/dev/null && cs_owned_process "$name"; then return 0; fi
    # nohup/setsid needs a moment to exec the service before its cmdline matches.
    if ((i >= 5)) && ! cs_owned_process "$name"; then break; fi
    sleep 1
  done
  echo "$name 启动失败；请查看 .runtime/codespaces/$name.log。" >&2
  return 1
}
