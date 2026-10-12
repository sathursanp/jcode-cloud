#!/usr/bin/env bash
# jcode turn_end observer: tell the jcode-cloud API a turn finished so /goal can judge it.
# Fail-open and quiet; the API ignores sessions without an active goal.
set -u
[ "${JCODE_HOOK_EVENT:-}" = "turn_end" ] || exit 0
session_id="${JCODE_HOOK_SESSION_ID:-}"
[[ "$session_id" =~ ^session_[A-Za-z0-9_-]+$ ]] || exit 0
status="${JCODE_HOOK_STATUS:-ok}"
case "$status" in ok|error) ;; *) status=error ;; esac
curl -fsS -m 3 -o /dev/null \
  -H 'Content-Type: application/json' \
  -d "{\"session_id\":\"$session_id\",\"status\":\"$status\"}" \
  "${JCODE_GOAL_API:-http://127.0.0.1:8081}/api/v2/internal/turn-end" >/dev/null 2>&1 || true
exit 0
