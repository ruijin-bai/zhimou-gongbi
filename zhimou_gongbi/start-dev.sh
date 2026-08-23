#!/usr/bin/env bash
# 智眸-工笔 本地开发环境 一键启动 (Git Bash / WSL / macOS)
set -e

ROOT="$(cd "$(dirname "$0")" && pwd)"

echo "===================================================="
echo "  智眸-工笔  本地开发环境 一键启动"
echo "  后端 API : http://localhost:8001   (Swagger: /docs)"
echo "  前端页面 : http://localhost:3000"
echo "===================================================="
echo

if [ -x "$ROOT/backend/venv/bin/python" ]; then
  PYTHON="$ROOT/backend/venv/bin/python"
elif [ -x "$ROOT/backend/venv/Scripts/python.exe" ]; then
  PYTHON="$ROOT/backend/venv/Scripts/python.exe"
elif command -v python3 >/dev/null 2>&1; then
  PYTHON="$(command -v python3)"
else
  echo "未找到 Python，请先创建 backend/venv。" >&2
  exit 1
fi

echo "[1/2] 启动后端 (uvicorn :8001, 自动重载) ..."
( cd "$ROOT/backend" && "$PYTHON" -m uvicorn app.main:app --host 0.0.0.0 --port 8001 --reload ) &
BACK_PID=$!

echo "[2/2] 启动前端 (vite :3000) ..."
( cd "$ROOT/frontend" && npm run dev ) &
FRONT_PID=$!

echo
echo "后端 PID=$BACK_PID  前端 PID=$FRONT_PID"
echo "浏览器访问 http://localhost:3000   (Ctrl+C 停止全部)"
echo

cleanup() {
  echo
  echo "正在停止服务..."
  kill $BACK_PID $FRONT_PID 2>/dev/null || true
}
trap cleanup EXIT INT TERM

wait
