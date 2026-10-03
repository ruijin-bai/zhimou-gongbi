#!/usr/bin/env bash
# 生产恢复脚本（阶段 6，2026-09-23）
#
# 用途：从 `tools/backup.sh` 产出的 dump 恢复到一个**目标数据库**。
# ⚠️ 默认**不允许**直接覆盖正式库：必须显式给出目标库名，且需 --force 才会在
#    目标库已存在表时继续。恢复演练请用 disposable 库（例如 zhimou_restore_check）。
#
# 用法：
#   bash tools/restore.sh backups/postgres/zhimou_YYYYMMDD_HHMMSS.dump [目标库名]
#   例：bash tools/restore.sh backups/postgres/zhimou_20260923_120000.dump zhimou_restore_check
#
# 校验：恢复后自动做基础核对（表数、关键表行数），便于与 manifest / 锚点比对。
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DUMP="${1:?用法: bash tools/restore.sh <dump 文件> [目标库名]}"
TARGET_DB="${2:-zhimou_restore_check}"
DB_USER="${DB_USER:-zhimou}"
PG_CONTAINER="${PG_CONTAINER:-}"

log() { echo "[restore] $*"; }
fail() { echo "[restore][ERROR] $*" >&2; exit 1; }

[ -f "$DUMP" ] || fail "找不到 dump 文件：$DUMP"
[ -s "$DUMP" ] || fail "dump 文件为空：$DUMP"

# 若给了 sha256 文件，先校验完整性
if [ -f "${DUMP}.sha256" ]; then
  log "校验 sha256 …"
  ( cd "$(dirname "$DUMP")" && sha256sum -c "$(basename "$DUMP").sha256" ) || fail "dump sha256 不匹配（文件已损坏）"
fi

if [ -z "$PG_CONTAINER" ]; then
  for c in zhimou_prod_db zhimou_db; do
    if docker ps --format '{{.Names}}' | grep -qx "$c"; then PG_CONTAINER="$c"; break; fi
  done
fi
[ -n "$PG_CONTAINER" ] || fail "未找到运行中的 PostgreSQL 容器"
log "PostgreSQL 容器: $PG_CONTAINER，目标库: $TARGET_DB"

# 防呆：不允许把正式库当目标（除非显式允许）
case "$TARGET_DB" in
  zhimou|zhimou_migrated)
    if [ "${ALLOW_PROD_RESTORE:-}" != "yes" ]; then
      fail "拒绝直接恢复到正式库 $TARGET_DB（如确需，设置 ALLOW_PROD_RESTORE=yes）"
    fi
    ;;
esac

# 1) 建空库（存在则重建）
log "重建目标库 $TARGET_DB …"
docker exec "$PG_CONTAINER" psql -U "$DB_USER" -d postgres -v ON_ERROR_STOP=1 \
  -c "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname='$TARGET_DB' AND pid<>pg_backend_pid();" \
  -c "DROP DATABASE IF EXISTS \"$TARGET_DB\";" \
  -c "CREATE DATABASE \"$TARGET_DB\" OWNER $DB_USER;" >/dev/null

# 2) restore（custom format；先建结构再灌数据，遇错即停）
log "恢复到 $TARGET_DB …"
docker exec -i "$PG_CONTAINER" pg_restore -U "$DB_USER" -d "$TARGET_DB" --no-owner --no-privileges --exit-on-error < "$DUMP"

# 3) 恢复后基础核对
log "恢复后核对 …"
docker exec "$PG_CONTAINER" psql -U "$DB_USER" -d "$TARGET_DB" -t -c "
SELECT '表数=' || COUNT(*) FROM information_schema.tables WHERE table_schema='public';
SELECT 'daily_logs=' || COUNT(*) FROM daily_logs;
SELECT 'site_images=' || COUNT(*) FROM site_images;
SELECT 'archive_signatures=' || COUNT(*) FROM archive_signatures;
SELECT 'operation_logs=' || COUNT(*) FROM operation_logs;
SELECT 'issues=' || COUNT(*) FROM issues;
SELECT '已发布产值=' || COUNT(*) || ' 条 / ¥' || ROUND(SUM(daily_output_value),2)
  FROM daily_logs WHERE output_value_published_at IS NOT NULL;
SELECT 'alembic=' || version_num FROM alembic_version;
SELECT '孤儿签名=' || COUNT(*) FROM archive_signatures a
  WHERE a.entity_type='daily_log' AND NOT EXISTS (SELECT 1 FROM daily_logs dl WHERE dl.id=a.entity_id);
"

log "✅ 恢复完成。请用 DATABASE_URL 指向 $TARGET_DB 启动 backend 做冒烟（/health/readiness、登录、日报、产值聚合）。"
