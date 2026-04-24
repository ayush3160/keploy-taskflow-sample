#!/usr/bin/env bash
# Smoke test: hit ~20 representative routes, fail fast on any 5xx.
# Requires: jq, curl. Assumes app is running on $BASE (default http://127.0.0.1:8080).
set -uo pipefail

BASE="${BASE:-http://127.0.0.1:8080}"
JSON='Content-Type: application/json'

pass=0
fail=0
failed=()

hit() {
  local method="$1"; shift
  local path="$1"; shift
  local body="${1:-}"
  local args=(-sS -o /tmp/taskflow_smoke_body -w "%{http_code}" -X "$method" "$BASE$path")
  if [[ -n "$body" ]]; then
    args+=(-H "$JSON" -d "$body")
  fi
  local code
  code="$(curl "${args[@]}")"
  if [[ "$code" =~ ^2 ]] || [[ "$code" =~ ^4 ]]; then
    printf "  OK  %s %-55s -> %s\n" "$method" "$path" "$code"
    pass=$((pass+1))
  else
    printf "FAIL  %s %-55s -> %s\n" "$method" "$path" "$code"
    cat /tmp/taskflow_smoke_body; echo
    failed+=("$method $path -> $code")
    fail=$((fail+1))
  fi
}

echo "== health =="
hit GET /health
hit GET /ready
hit GET /openapi.json

echo "== users =="
hit GET /users/me
hit GET "/users?limit=5"
hit GET "/users/search?q=user"

echo "== orgs =="
hit GET "/orgs?limit=5"
hit GET /memberships/mine

# try to grab an org id from listing and drive follow-up calls
ORG_ID="$(curl -sS "$BASE/orgs?limit=1" | python3 -c 'import sys,json; d=json.load(sys.stdin); print(d[0]["id"] if d else "")')"

echo "== projects =="
hit GET "/projects?limit=5"
PROJ_ID="$(curl -sS "$BASE/projects?limit=1" | python3 -c 'import sys,json; d=json.load(sys.stdin); print(d[0]["id"] if d else "")')"
if [[ -n "$PROJ_ID" ]]; then
  hit GET "/projects/$PROJ_ID"
  hit GET "/projects/$PROJ_ID/stats"
  hit GET "/projects/$PROJ_ID/tasks?limit=5"
fi

echo "== tasks =="
hit GET "/tasks?limit=5"
hit GET "/tasks/search?q=user&limit=5"
TASK_ID="$(curl -sS "$BASE/tasks?limit=1" | python3 -c 'import sys,json; d=json.load(sys.stdin); print(d[0]["id"] if d else "")')"
if [[ -n "$TASK_ID" ]]; then
  hit GET "/tasks/$TASK_ID"
  hit GET "/comments/task/$TASK_ID"
fi

echo "== search =="
hit GET "/search/global?q=test"
hit GET "/search/tasks?q=user"

echo "== analytics =="
hit GET /analytics/overview
hit GET /analytics/by-status
hit GET /analytics/completion-rate
hit GET /analytics/velocity
hit GET /analytics/leaderboard
hit GET /analytics/time-tracking
if [[ -n "$PROJ_ID" ]]; then
  hit GET "/analytics/burndown/$PROJ_ID"
  hit GET "/analytics/project-health/$PROJ_ID"
fi
if [[ -n "$ORG_ID" ]]; then
  hit GET "/analytics/org-breakdown/$ORG_ID"
fi

echo "== notifications/tags/settings/admin =="
hit GET /notifications
hit GET /notifications/unread-count
hit GET /notifications/settings
hit GET "/tags?limit=5"
hit GET /activity/global
hit GET /api-keys
hit GET /admin/stats
hit GET /admin/feature-flags
hit GET /admin/audit-log

echo
echo "== summary =="
echo "pass: $pass   fail: $fail"
if (( fail > 0 )); then
  printf '  %s\n' "${failed[@]}"
  exit 1
fi
exit 0
