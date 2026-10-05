#!/usr/bin/env bash
# Codespaces/云端开发机：跟随远端分支自动更新，并按改动类型让服务生效。
#
#   bash tools/codespace/live-sync.sh --env /path/to/backend.env --serve
#
# 每 N 秒 fetch 当前分支；远端有新提交且本地已跟踪文件无改动时 fast-forward，然后：
#   前端源码   → Vite 热更新，刷新浏览器即可
#   后端 .py   → uvicorn --reload 自动重载（--serve 模式由本脚本以 --reload 启动）
#   依赖清单   → 自动 pip install / npm install，--serve 模式下重启对应服务
#   迁移脚本   → 仅当 DATABASE_URL 库名含 race 或 sim 时自动 alembic upgrade head，否则只提示
# 不 reset、不 rebase、不覆盖本地改动；分叉或本地有改动时只提示、不拉取。
set -uo pipefail

ENV_FILE=""
INTERVAL=20
SERVE=0
ONCE=0
REPLACE=0
BACKEND_PORT=8121
FRONTEND_PORT=3000

usage() {
  sed -n '2,11p' "$0" | sed 's/^# \{0,1\}//'
  cat <<'EOF'

参数：
  --env FILE           后端配置；省略时在仓库、$HOME、/workspaces 下找库名含 race/sim 的唯一 env 文件
  --serve              由本脚本启动后端(uvicorn --reload)与前端(vite)
  --replace            与 --serve 合用：先停掉已在同端口运行的 uvicorn/vite
  --interval N         检查间隔秒数，默认 20
  --backend-port N     默认 8121
  --frontend-port N    默认 3000
  --once               只检查一次后退出
EOF
}

while [ $# -gt 0 ]; do
  case "$1" in
    --env) ENV_FILE="${2:?--env 需要路径}"; shift 2 ;;
    --interval) INTERVAL="${2:?}"; shift 2 ;;
    --serve) SERVE=1; shift ;;
    --once) ONCE=1; shift ;;
    --replace) REPLACE=1; shift ;;
    --backend-port) BACKEND_PORT="${2:?}"; shift 2 ;;
    --frontend-port) FRONTEND_PORT="${2:?}"; shift 2 ;;
    -h|--help) usage; exit 0 ;;
    *) echo "未知参数：$1" >&2; usage; exit 2 ;;
  esac
done

ROOT="$(git rev-parse --show-toplevel 2>/dev/null)" || { echo "请在仓库目录内运行" >&2; exit 2; }
BACKEND="$ROOT/zhimou_gongbi/backend"
FRONTEND="$ROOT/zhimou_gongbi/frontend"
LOG_DIR="${TMPDIR:-/tmp}/zhimou-live-sync"
mkdir -p "$LOG_DIR"

log() { printf '[%s] %s\n' "$(date +%H:%M:%S)" "$*"; }

if [ -n "${PYTHON:-}" ]; then PY="$PYTHON"
elif [ -x "$BACKEND/venv/bin/python" ]; then PY="$BACKEND/venv/bin/python"
elif [ -x "$BACKEND/.venv/bin/python" ]; then PY="$BACKEND/.venv/bin/python"
elif [ -x "$ROOT/.venv/bin/python" ]; then PY="$ROOT/.venv/bin/python"
else PY="$(command -v python3 || command -v python)"
fi

db_name_of() {
  "$PY" -c 'import sys,urllib.parse as u;print(u.urlparse(sys.argv[1].strip().strip("\x27\x22").replace("+asyncpg","")).path.lstrip("/"))' "$1" 2>/dev/null
}

find_env() {
  local f url hits=()
  while IFS= read -r f; do
    url="$(grep -m1 -E '^(export )?DATABASE_URL=' "$f" 2>/dev/null | sed -E 's/^(export )?DATABASE_URL=//')"
    [ -n "$url" ] || continue
    case "$(db_name_of "$url")" in *race*|*sim*) hits+=("$f") ;; esac
  done < <(find "$ROOT" "$HOME" /workspaces -maxdepth 4 \( -name node_modules -o -name .git \) -prune -o \
             -type f \( -name '*.env' -o -name '.env' \) -print 2>/dev/null | sort -u)
  if [ "${#hits[@]}" -eq 1 ]; then ENV_FILE="${hits[0]}"; return 0; fi
  if [ "${#hits[@]}" -eq 0 ]; then echo "没找到库名含 race/sim 的 env 文件，请用 --env 指定" >&2
  else echo "找到多个候选 env 文件，请用 --env 指定其一：" >&2; printf '  %s\n' "${hits[@]}" >&2; fi
  return 1
}

if [ -z "$ENV_FILE" ] && [ "$SERVE" = 1 ]; then
  find_env || exit 2
fi
if [ -n "$ENV_FILE" ]; then
  [ -f "$ENV_FILE" ] || { echo "找不到 $ENV_FILE" >&2; exit 2; }
  ENV_FILE="$(cd "$(dirname "$ENV_FILE")" && pwd)/$(basename "$ENV_FILE")"
  set -a; . "$ENV_FILE"; set +a
  log "使用配置 $ENV_FILE"
fi

port_busy() { (exec 3<>"/dev/tcp/127.0.0.1/$1") 2>/dev/null; }

BACK_PID=""
FRONT_PID=""

start_backend() {
  ( cd "$BACKEND" && exec "$PY" -m uvicorn app.main:app --host 0.0.0.0 --port "$BACKEND_PORT" \
      --reload --reload-dir app ) >>"$LOG_DIR/backend.log" 2>&1 &
  BACK_PID=$!
  log "后端已启动 :$BACKEND_PORT（--reload），日志 $LOG_DIR/backend.log"
}

start_frontend() {
  ( cd "$FRONTEND" && VITE_API_PROXY_TARGET="http://127.0.0.1:$BACKEND_PORT" \
      exec npx vite --port "$FRONTEND_PORT" ) >>"$LOG_DIR/frontend.log" 2>&1 &
  FRONT_PID=$!
  log "前端已启动 :$FRONTEND_PORT（热更新），日志 $LOG_DIR/frontend.log"
}

stop_pid() {
  [ -n "$1" ] || return 0
  pkill -TERM -P "$1" 2>/dev/null
  kill -TERM "$1" 2>/dev/null
  wait "$1" 2>/dev/null
}

cleanup() {
  stop_pid "$BACK_PID"
  stop_pid "$FRONT_PID"
}
trap 'cleanup; exit 0' INT TERM
trap cleanup EXIT

db_is_isolated() {
  [ -n "${DATABASE_URL:-}" ] || return 1
  local name
  name="$(db_name_of "$DATABASE_URL")"
  case "$name" in *race*|*sim*) return 0 ;; *) return 1 ;; esac
}

apply_changes() {
  local changed="$1" restart_back=0 restart_front=0

  if grep -qx 'zhimou_gongbi/backend/requirements.txt' <<<"$changed"; then
    log "后端依赖变化 → pip install"
    "$PY" -m pip install -q -r "$BACKEND/requirements.txt" || log "pip install 失败，请查看上方输出"
    restart_back=1
  fi
  if grep -qE '^zhimou_gongbi/frontend/package(-lock)?\.json$' <<<"$changed"; then
    log "前端依赖变化 → npm install"
    ( cd "$FRONTEND" && npm install --no-audit --no-fund ) || log "npm install 失败，请查看上方输出"
    restart_front=1
  fi
  if grep -q '^zhimou_gongbi/backend/alembic/versions/' <<<"$changed"; then
    if db_is_isolated; then
      log "新迁移 → alembic upgrade head"
      ( cd "$BACKEND" && "$PY" -m alembic upgrade head ) || log "迁移失败，服务可能报错，请查看上方输出"
    else
      log "有新迁移，但未提供 --env 或库名不含 race/sim，未自动执行；请确认后手动 alembic upgrade head"
    fi
  fi
  if grep -qE '^zhimou_gongbi/frontend/(vite\.config\.ts|index\.html|mobile/index\.html)$' <<<"$changed"; then
    restart_front=1
  fi

  if [ "$SERVE" = 1 ]; then
    if [ "$restart_back" = 1 ]; then stop_pid "$BACK_PID"; start_backend; fi
    if [ "$restart_front" = 1 ]; then stop_pid "$FRONT_PID"; start_frontend; fi
  else
    if grep -q '^zhimou_gongbi/backend/' <<<"$changed"; then
      if [ "$restart_back" = 1 ] || ! pgrep -f 'uvicorn.*--reload' >/dev/null; then
        log "后端有改动：请重启 uvicorn（建议加 --reload，或改用本脚本 --serve）"
      fi
    fi
    [ "$restart_front" = 1 ] && log "前端依赖/配置有改动：请重启 vite"
  fi
}

LAST_WARN=""
warn_once() { [ "$1" = "$LAST_WARN" ] || { log "$1"; LAST_WARN="$1"; }; }

check_once() {
  local branch upstream_ref head remote changed
  branch="$(git -C "$ROOT" branch --show-current)"
  [ -n "$branch" ] || { warn_once "当前不在分支上（detached HEAD），不自动更新"; return; }
  git -C "$ROOT" fetch -q origin "$branch" 2>/dev/null || { warn_once "fetch 失败，稍后重试"; return; }
  upstream_ref="origin/$branch"
  head="$(git -C "$ROOT" rev-parse HEAD)"
  remote="$(git -C "$ROOT" rev-parse "$upstream_ref")"
  [ "$head" = "$remote" ] && return
  if git -C "$ROOT" merge-base --is-ancestor "$upstream_ref" HEAD; then
    warn_once "本地比远端新（有未推送提交），不拉取"
    return
  fi
  if ! git -C "$ROOT" merge-base --is-ancestor HEAD "$upstream_ref"; then
    warn_once "本地与远端已分叉，不自动合并；请人工处理"
    return
  fi
  if ! git -C "$ROOT" diff --quiet || ! git -C "$ROOT" diff --cached --quiet; then
    warn_once "远端有更新，但本地已跟踪文件有改动，暂不拉取（git status 查看）"
    return
  fi
  changed="$(git -C "$ROOT" diff --name-only HEAD "$upstream_ref")"
  if git -C "$ROOT" merge -q --ff-only "$upstream_ref"; then
    LAST_WARN=""
    log "已更新到 $(git -C "$ROOT" log -1 --format='%h %s')"
    apply_changes "$changed"
  else
    warn_once "fast-forward 失败，请人工处理"
  fi
}

listener_pids() {
  if command -v ss >/dev/null; then
    ss -ltnpH "sport = :$1" 2>/dev/null | grep -o 'pid=[0-9]*' | cut -d= -f2
  elif command -v lsof >/dev/null; then
    lsof -t -iTCP:"$1" -sTCP:LISTEN 2>/dev/null
  elif command -v fuser >/dev/null; then
    fuser "$1/tcp" 2>/dev/null | tr -s ' ' '\n'
  fi
}

# 只停监听目标端口、且命令行像 uvicorn/vite 的进程；其他服务占端口时拒绝动它。
stop_existing() {
  local port pid cmd pids=""
  for port in "$BACKEND_PORT" "$FRONTEND_PORT"; do
    for pid in $(listener_pids "$port" | sort -u); do
      [ "$pid" = "$$" ] && continue
      cmd="$(tr '\0' ' ' <"/proc/$pid/cmdline" 2>/dev/null)"
      case "$cmd" in
        *uvicorn*|*vite*|*node*) pids="$pids $pid"; log "停止 :$port 上的 $pid（${cmd:0:80}）" ;;
        *) log ":$port 被非 uvicorn/vite 进程 $pid 占用（${cmd:0:80}），不自动停止" ;;
      esac
    done
  done
  [ -n "$pids" ] || return 0
  kill -TERM $pids 2>/dev/null
  for _ in 1 2 3 4 5 6 7 8 9 10; do
    port_busy "$BACKEND_PORT" || port_busy "$FRONTEND_PORT" || return 0
    sleep 1
  done
}

if [ "$SERVE" = 1 ]; then
  [ "$REPLACE" = 1 ] && stop_existing
  for p in "$BACKEND_PORT" "$FRONTEND_PORT"; do
    if port_busy "$p"; then
      echo "端口 $p 仍被占用：加 --replace，或先手动停掉该端口上的服务" >&2
      exit 2
    fi
  done
  start_backend
  start_frontend
fi

log "跟随 origin/$(git -C "$ROOT" branch --show-current)，每 ${INTERVAL}s 检查一次（Ctrl+C 退出）"
while true; do
  check_once
  [ "$ONCE" = 1 ] && break
  if [ "$SERVE" = 1 ]; then
    [ -n "$BACK_PID" ] && ! kill -0 "$BACK_PID" 2>/dev/null && { log "后端进程退出，重启（看日志排查）"; start_backend; }
    [ -n "$FRONT_PID" ] && ! kill -0 "$FRONT_PID" 2>/dev/null && { log "前端进程退出，重启"; start_frontend; }
  fi
  sleep "$INTERVAL"
done
