#!/usr/bin/env bash
set -euo pipefail
source "$(dirname "$0")/common.sh"
cs_lock
cs_load_env
for name in frontend backend; do
  if cs_owned_process "$name"; then
    pid="$(cat "$CS_STATE/$name.pid")"
    # start.sh uses setsid: stop the owned reloader and its child together.
    kill -TERM -- "-$pid"
    for ((i=0; i<30; i++)); do
      if ! cs_owned_process "$name"; then break; fi
      sleep 1
    done
    if cs_owned_process "$name"; then
      echo "$name 尚未退出；保留 PID 记录，请检查日志。" >&2
      exit 1
    fi
  fi
  rm -f "$CS_STATE/$name.pid"
done
if pg_ctl -D "$CS_PGDATA" status >/dev/null 2>&1; then
  pg_ctl -D "$CS_PGDATA" -m fast -w -t 60 stop
fi
echo '服务已停止，数据库、照片和登录资料均已保留。'
