#!/usr/bin/env bash
# 备份定时任务封装（阶段 6，2026-09-23）
#
# 用法（宿主机 crontab，每天 02:30 备份）：
#   30 2 * * * /path/to/zhimou_gongbi/tools/backup-cron.sh >> /path/to/zhimou_gongbi/backups/backup-cron.log 2>&1
#
# 也可用容器化 cron（不需要时不必引入），本脚本只做：
#   1) 调 backup.sh；
#   2) 把结果追加写日志（成功/失败都留痕）；
#   3) 失败以非 0 退出（便于外部监控捕获）。
set -uo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
LOG_DIR="$REPO_DIR/backups"
mkdir -p "$LOG_DIR"
STAMP="$(date '+%Y-%m-%d %H:%M:%S')"

if bash "$REPO_DIR/tools/backup.sh" >> "$LOG_DIR/backup.log" 2>&1; then
  echo "[$STAMP] backup OK" >> "$LOG_DIR/backup-cron.log"
  exit 0
else
  echo "[$STAMP] backup FAILED（详见 backup.log）" >> "$LOG_DIR/backup-cron.log"
  exit 1
fi
