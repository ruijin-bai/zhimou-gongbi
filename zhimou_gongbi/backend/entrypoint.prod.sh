#!/bin/sh
# 生产启动入口（阶段 6，2026-09-23）
#
# 铁律：
#  1. 先等 PostgreSQL ready（不依赖 compose 的 depends_on 竞态）；
#  2. 执行 `alembic upgrade head` —— PostgreSQL 生产 schema 的**唯一权威路径**；
#  3. migration 失败 → **立即退出，绝不带病启动**（compose restart 策略会重试，日志可查）；
#  4. 单 worker（当前约束：token revoke `_revoked_jti` 是进程内状态，跨进程撤销未解决前
#     不得多 worker；见 README「已知部署限制」）。
#
# 禁止：create_all / runtime ALTER / SQLite reconcile —— 那些只属于开发/历史工具。
set -eu

log() { echo "[entrypoint] $*"; }

# ── 1. 解析数据库连接（与应用同一变量，避免两套口径）──
DB_HOST="${DB_HOST:-db}"
DB_PORT="${DB_PORT:-5432}"
WAIT_SECONDS="${DB_WAIT_SECONDS:-60}"

log "等待 PostgreSQL ${DB_HOST}:${DB_PORT} 就绪（最多 ${WAIT_SECONDS}s）…"
i=0
until python - <<'PY'
import os, socket, sys
host = os.environ.get("DB_HOST", "db")
port = int(os.environ.get("DB_PORT", "5432"))
s = socket.socket()
s.settimeout(2)
try:
    s.connect((host, port))
except Exception:
    sys.exit(1)
finally:
    s.close()
PY
do
  i=$((i + 1))
  if [ "$i" -ge "$WAIT_SECONDS" ]; then
    log "❌ PostgreSQL 在 ${WAIT_SECONDS}s 内未就绪，放弃启动（不降级、不跳过迁移）"
    exit 1
  fi
  sleep 1
done
log "✅ PostgreSQL 端口已就绪"

# ── 2. Alembic 迁移（失败即停）──
log "执行 alembic upgrade head …"
if ! alembic upgrade head; then
  log "❌ 数据库迁移失败：容器不启动（避免带病运行）。请检查 alembic 日志与 DB 状态。"
  exit 1
fi
log "✅ Alembic 迁移完成（head）"

# ── 3. 启动应用（单 worker）──
log "启动 uvicorn（workers=1，约束见 README）…"
exec uvicorn app.main:app \
  --host 0.0.0.0 \
  --port "${PORT:-8000}" \
  --workers 1 \
  --proxy-headers \
  --forwarded-allow-ips "${FORWARDED_ALLOW_IPS:-*}"
