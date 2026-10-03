#!/usr/bin/env bash
# 生产备份脚本（阶段 6，2026-09-23）
#
# 备份三件套：
#   1) PostgreSQL   → pg_dump custom format（可 pg_restore --list 校验）
#   2) 上传影像      → tar.gz（数据库备份**不能**替代文件证据备份）
#   3) 部署配置模板  → 仅 .example / compose（**不含任何 secret**）
#
# 每次备份后立即校验：文件存在、大小 > 0、`pg_restore --list` 可读、生成 sha256 与 manifest。
# 保留策略：按 BACKUP_KEEP（默认 14）保留最近 N 份，不无限堆积。
#
# 用法：bash tools/backup.sh
# 环境变量：
#   PG_CONTAINER   PostgreSQL 容器名（默认自动探测 zhimou_prod_db / zhimou_db）
#   DB_NAME/DB_USER 数据库名与用户（默认 zhimou/zhimou）
#   UPLOAD_VOLUME  上传影像所在卷或目录（默认自动探测 docker volume zhimou_uploads）
#   BACKUP_DIR     备份根目录（默认 <repo>/backups）
#   BACKUP_KEEP    保留份数（默认 14）
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BACKUP_DIR="${BACKUP_DIR:-$REPO_DIR/backups}"
DB_USER="${DB_USER:-zhimou}"
DB_NAME="${DB_NAME:-}"   # 空 = 自动探测（选表数最多的候选库）
BACKUP_KEEP="${BACKUP_KEEP:-14}"
TS="$(date +%Y%m%d_%H%M%S)"

PG_DIR="$BACKUP_DIR/postgres"
UP_DIR="$BACKUP_DIR/uploads"
CFG_DIR="$BACKUP_DIR/config"
mkdir -p "$PG_DIR" "$UP_DIR" "$CFG_DIR"

log() { echo "[backup] $*"; }
fail() { echo "[backup][ERROR] $*" >&2; exit 1; }

# ── 探测 PG 容器 ──
if [ -z "${PG_CONTAINER:-}" ]; then
  for c in zhimou_prod_db zhimou_db; do
    if docker ps --format '{{.Names}}' | grep -qx "$c"; then PG_CONTAINER="$c"; break; fi
  done
fi
[ -n "${PG_CONTAINER:-}" ] || fail "未找到运行中的 PostgreSQL 容器（zhimou_prod_db / zhimou_db）"
log "PostgreSQL 容器: $PG_CONTAINER"

# ── 自动探测数据库名：候选 zhimou_migrated（本机演示库）/ zhimou（生产默认），取表数最多者 ──
if [ -z "$DB_NAME" ]; then
  best=""; best_n=-1
  for cand in zhimou_migrated zhimou; do
    n=$(docker exec "$PG_CONTAINER" psql -U "$DB_USER" -d "$cand" -tAc \
        "SELECT COUNT(*) FROM information_schema.tables WHERE table_schema='public';" 2>/dev/null || echo "")
    case "$n" in ''|*[!0-9]*) n=0 ;; esac
    if [ "$n" -gt "$best_n" ]; then best="$cand"; best_n="$n"; fi
  done
  [ "$best_n" -gt 0 ] || fail "未找到含表的数据库（试过 zhimou_migrated / zhimou）；请显式设置 DB_NAME"
  DB_NAME="$best"
  log "自动探测数据库: $DB_NAME（public 表数 $best_n）"
fi

DUMP="$PG_DIR/zhimou_${TS}.dump"

# ── 1) 数据库备份（custom format）──
log "导出数据库 $DB_NAME → $DUMP"
docker exec "$PG_CONTAINER" pg_dump -U "$DB_USER" -d "$DB_NAME" -Fc > "$DUMP" \
  || fail "pg_dump 失败（DB 未启动？凭据错误？）"

# ── 校验 1：文件存在且非空 ──
[ -s "$DUMP" ] || fail "dump 文件为空：$DUMP"
SIZE=$(wc -c < "$DUMP" | tr -d ' ')
log "dump 大小: ${SIZE} bytes"

# ── 校验 2：pg_restore --list 可读（证明归档结构完整，不是损坏的空壳）──
if ! docker exec -i "$PG_CONTAINER" pg_restore --list < "$DUMP" > /tmp/zhimou_restore_list_$$.txt 2>/dev/null; then
  fail "pg_restore --list 读取失败：dump 可能损坏"
fi
TABLES=$(grep -c "TABLE DATA" /tmp/zhimou_restore_list_$$.txt || true)
rm -f /tmp/zhimou_restore_list_$$.txt
log "pg_restore 校验通过，含 TABLE DATA 段: ${TABLES}"
[ "$TABLES" -gt 0 ] || fail "dump 中未发现表数据段，疑似异常"

# ── 校验 3：SHA-256 ──
SHA="$(sha256sum "$DUMP" | awk '{print $1}')"
echo "$SHA  $(basename "$DUMP")" > "${DUMP}.sha256"
log "sha256: $SHA"

# ── 2) 上传影像备份（卷 → tar.gz）──
UPLOAD_ARCHIVE="$UP_DIR/uploads_${TS}.tar.gz"
VOLUME="${UPLOAD_VOLUME:-zhimou_uploads}"
if docker volume inspect "$VOLUME" >/dev/null 2>&1; then
  log "打包上传卷 $VOLUME → $UPLOAD_ARCHIVE"
  docker run --rm -v "${VOLUME}:/data:ro" -v "${UP_DIR}:/out" alpine \
    tar czf "/out/$(basename "$UPLOAD_ARCHIVE")" -C /data . \
    || fail "上传卷打包失败"
  # 影像备份校验：文件数 + 总大小 + manifest
  FILE_COUNT=$(tar tzf "$UPLOAD_ARCHIVE" 2>/dev/null | grep -vc '/$' || true)
  UP_SIZE=$(wc -c < "$UPLOAD_ARCHIVE" | tr -d ' ')
  UP_SHA="$(sha256sum "$UPLOAD_ARCHIVE" | awk '{print $1}')"
  echo "$UP_SHA  $(basename "$UPLOAD_ARCHIVE")" > "${UPLOAD_ARCHIVE}.sha256"
  log "影像备份：文件 ${FILE_COUNT} 个，归档 ${UP_SIZE} bytes，sha256 ${UP_SHA:0:12}…"
else
  # 目录型存储（开发/单机部署常见）：按候选路径探测
  UPLOAD_DIR_FOUND=""
  for cand in "$REPO_DIR/backend/uploads" "$REPO_DIR/uploads"; do
    if [ -d "$cand" ]; then UPLOAD_DIR_FOUND="$cand"; break; fi
  done
  [ -n "$UPLOAD_DIR_FOUND" ] || { log "⚠️ 未找到上传影像存储（volume $VOLUME / 候选目录），跳过文件备份"; FILE_COUNT=0; UP_SIZE=0; UP_SHA="-"; }
  if [ -n "$UPLOAD_DIR_FOUND" ]; then
  log "未发现 docker volume，改打包目录 $UPLOAD_DIR_FOUND → $UPLOAD_ARCHIVE"
  tar czf "$UPLOAD_ARCHIVE" -C "$(dirname "$UPLOAD_DIR_FOUND")" "$(basename "$UPLOAD_DIR_FOUND")" || fail "上传目录打包失败"
  FILE_COUNT=$(tar tzf "$UPLOAD_ARCHIVE" | grep -vc '/$' || true)
  UP_SIZE=$(wc -c < "$UPLOAD_ARCHIVE" | tr -d ' ')
  UP_SHA="$(sha256sum "$UPLOAD_ARCHIVE" | awk '{print $1}')"
  echo "$UP_SHA  $(basename "$UPLOAD_ARCHIVE")" > "${UPLOAD_ARCHIVE}.sha256"
  log "影像备份：文件 ${FILE_COUNT} 个，归档 ${UP_SIZE} bytes，sha256 ${UP_SHA:0:12}…"
  fi
fi

# ── 3) 配置模板备份（绝不含 secret）──
CFG_ARCHIVE="$CFG_DIR/config_${TS}.tar.gz"
CONFIG_FILES="docker-compose.prod.yml backend/entrypoint.prod.sh frontend/nginx.prod.conf frontend/Dockerfile.prod .env.prod.example"
( cd "$REPO_DIR" && tar czf "$CFG_ARCHIVE" $CONFIG_FILES 2>/dev/null ) \
  || log "⚠️ 部分配置文件缺失，已跳过缺失项"
log "配置模板备份: $(basename "$CFG_ARCHIVE")"

# ── manifest ──
MANIFEST="$BACKUP_DIR/manifest_${TS}.txt"
{
  echo "backup_time=$TS"
  echo "pg_container=$PG_CONTAINER"
  echo "db_name=$DB_NAME"
  echo "dump=$(basename "$DUMP") size=$SIZE sha256=$SHA tables=$TABLES"
  echo "uploads_volume=$VOLUME files=$FILE_COUNT size=$UP_SIZE sha256=$UP_SHA"
  echo "config=$(basename "$CFG_ARCHIVE")"
} > "$MANIFEST"
log "manifest: $(basename "$MANIFEST")"

# ── 保留策略：最近 BACKUP_KEEP 份 ──
prune() {
  local dir="$1" pattern="$2"
  # shellcheck disable=SC2012
  ls -1t "$dir"/$pattern 2>/dev/null | tail -n +"$((BACKUP_KEEP + 1))" | while read -r old; do
    rm -f "$old" "$old.sha256"
    log "清理旧备份: $(basename "$old")"
  done
}
prune "$PG_DIR" "zhimou_*.dump"
prune "$UP_DIR" "uploads_*.tar.gz"
prune "$CFG_DIR" "config_*.tar.gz"
ls -1t "$BACKUP_DIR"/manifest_*.txt 2>/dev/null | tail -n +"$((BACKUP_KEEP + 1))" | xargs -r rm -f

log "✅ 备份完成（保留最近 ${BACKUP_KEEP} 份）"
log "   数据库: $DUMP"
log "   影像:   $UPLOAD_ARCHIVE"
log "   清单:   $MANIFEST"
