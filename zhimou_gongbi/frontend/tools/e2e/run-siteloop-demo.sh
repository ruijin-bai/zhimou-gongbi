#!/usr/bin/env bash
# 一键重放四项验收演示：先为场景②追加一张仿真隐患照片，再跑 Playwright。
# 用法：tools/e2e/run-siteloop-demo.sh <backend.env> [截图目录]
set -euo pipefail
ENV_FILE="${1:?需要 backend.env}"
SHOTS="${2:-$(pwd)/demo-shots}"
HERE="$(cd "$(dirname "$0")/../.." && pwd)"
( cd "$HERE/../backend" && set -a && . "$ENV_FILE" && set +a && "${PYTHON:-python}" -m tools.siteloop_sim.demo_photo )
PHOTO="${DEMO_PHOTO:-$SHOTS/demo-photo.jpg}"
mkdir -p "$SHOTS"
if [ ! -f "$PHOTO" ]; then
  ( cd "$HERE/../backend" && "${PYTHON:-python}" -c "from app.services.siteloop.sim_images import render; open('$PHOTO','wb').write(render(title='演示上传照片', subtitle='仿真演示（Playwright上传）', process_group='fill', seed=7))" ) 2>/dev/null
fi
cd "$HERE" && DEMO_SHOTS="$SHOTS" DEMO_PHOTO="$PHOTO" node tools/e2e/siteloop-demo.mjs
