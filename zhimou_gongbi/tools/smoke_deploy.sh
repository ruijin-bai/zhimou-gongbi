#!/usr/bin/env bash
# 部署后冒烟脚本（阶段 6，2026-09-23）
#
# 用途：部署完成（干净机器或升级后）跑一遍核心链，确认"能登录、能读业务数据"。
# 用法：bash tools/smoke_deploy.sh <BASE_URL> [用户名] [口令]
#   例：bash tools/smoke_deploy.sh http://localhost admin '***'
#       bash tools/smoke_deploy.sh http://localhost:8080 admin "$INITIAL_ADMIN_PASSWORD"
#
# 检查项：三服务健康（含 readiness 探库）→ 登录 → projects/workpoints/images/
#        daily-logs/issues/reports/p6/dashboard/data-assets → 复核队列筛选。
# 空库也算通过（返回空集合），本脚本验证的是"部署后可服务"，不是数据完整性。
set -uo pipefail

BASE="${1:?用法: smoke_deploy.sh <BASE_URL> [user] [password]}"
USERNAME="${2:-admin}"
PASSWORD="${3:-}"
API="$BASE/api/v1"
PASS=0; FAIL=0

chk() { if [ "$2" = "$3" ]; then echo "  ✅ $1 → $3"; PASS=$((PASS+1)); else echo "  ❌ $1 → 期望 $2 实际 $3"; FAIL=$((FAIL+1)); fi; }
code() { curl -s -o /dev/null -w '%{http_code}' -m 15 "$@"; }

echo "== 1. 三服务健康 =="
chk "backend /health"           200 "$(code "$API/health")"
chk "backend /health/liveness"  200 "$(code "$API/health/liveness")"
chk "backend /health/readiness" 200 "$(code "$API/health/readiness")"
chk "frontend /healthz"         200 "$(code "$BASE/healthz")"
chk "frontend /"                200 "$(code "$BASE/")"

AUTH=()
if [ -n "$PASSWORD" ]; then
  echo "== 2. 登录 =="
  LOGIN_JSON=$(curl -s -m 20 -X POST "$API/auth/login" -H 'Content-Type: application/json' \
    -d "{\"username\":\"$USERNAME\",\"password\":\"$PASSWORD\"}")
  TOKEN=$(echo "$LOGIN_JSON" | python -c "import sys,json;print((json.load(sys.stdin).get('data') or {}).get('access_token',''))" 2>/dev/null || true)
  if [ -n "$TOKEN" ]; then echo "  ✅ 登录成功"; PASS=$((PASS+1)); AUTH=(-H "Authorization: Bearer $TOKEN");
  else echo "  ❌ 登录失败：$(echo "$LOGIN_JSON" | head -c 160)"; FAIL=$((FAIL+1)); fi
else
  echo "== 2. 登录（未提供口令，跳过）=="
fi

echo "== 3. 核心接口 =="
P=""
if [ "${#AUTH[@]}" -gt 0 ]; then
  P=$(curl -s -m 15 "${AUTH[@]}" "$API/projects" | python -c "
import sys,json
d=json.load(sys.stdin).get('data') or []
print(d[0]['id'] if d else '')" 2>/dev/null || true)
  [ -n "$P" ] && echo "  ℹ️ current project = $P" || echo "  ℹ️ 空库：暂无项目"
fi
for ep in projects workpoints images daily-logs issues reports/weekly reports/monthly p6/tasks p6/variance dashboard/kpi data-assets/overview; do
  q="$API/$ep"; [ -n "$P" ] && q="$q?project_id=$P"
  chk "GET /$ep" 200 "$(code "${AUTH[@]:-}" "$q")"
done

echo "== 4. 复核队列（待复核筛选）=="
q="$API/daily-logs?status=pending_review"; [ -n "$P" ] && q="$q&project_id=$P"
chk "GET /daily-logs?status=pending_review" 200 "$(code "${AUTH[@]:-}" "$q")"

echo
echo "结果：通过 $PASS，失败 $FAIL"
[ "$FAIL" -eq 0 ] || exit 1
