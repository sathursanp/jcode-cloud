#!/usr/bin/env bash
# Deploy the backend only: sync Python deps, run the API tests, restart jcode-api-beta.
set -euo pipefail

ROOT="${JCODE_UI_ROOT:-/home/ubuntu/jcode-ui-v2}"
LOCK_FILE=/home/ubuntu/.jcode/ui-build.lock
API_SERVICE=jcode-api-beta.service
HANDOFF_PORT="${JCODE_HANDOFF_PORT:-8090}"
check_only=false
no_restart=false
allow_dirty=false

usage() {
  printf 'Usage: %s [--check-only] [--no-restart] [--allow-dirty]\n' "$0" >&2
}

while (($#)); do
  case "$1" in
    --check-only) check_only=true ;;
    --no-restart) no_restart=true ;;
    --allow-dirty) allow_dirty=true ;;
    *) usage; exit 2 ;;
  esac
  shift
done

# deploy.sh holds the lock for the whole run; re-locking here would deadlock.
if [[ "${JCODE_DEPLOY_LOCK_HELD:-}" != 1 ]]; then
  mkdir -p "$(dirname "$LOCK_FILE")"
  exec 9>"$LOCK_FILE"
  printf 'Waiting for exclusive deploy lock...\n'
  flock -x 9
fi

if [[ "$allow_dirty" != true ]]; then
  dirty=$(git -C "$ROOT" status --porcelain -- api)
  if [[ -n "$dirty" ]]; then
    printf 'Refusing to deploy with uncommitted changes under api/ (pass --allow-dirty to override):\n%s\n' "$dirty" >&2
    exit 1
  fi
fi

(
  cd "$ROOT/api"
  if [[ ! -x .venv/bin/python ]]; then
    printf 'Creating api/.venv...\n'
    python3 -m venv .venv
  fi
  printf 'Syncing Python dependencies...\n'
  .venv/bin/pip install -q -r requirements.txt pytest
  .venv/bin/pytest -q
)

if [[ "$check_only" == true ]]; then
  printf 'API checks passed; --check-only skips the restart.\n'
  exit 0
fi
if [[ "$no_restart" == true ]]; then
  printf 'API checks passed; --no-restart skips the restart.\n'
  exit 0
fi

sudo -n systemctl restart "$API_SERVICE"

api_health=http://127.0.0.1:8081/api/v2/health
healthy=false
for attempt in {1..60}; do
  api_code=$(curl -sS -o /dev/null -w '%{http_code}' --max-time 3 "$api_health" || true)
  if [[ "$api_code" == 200 ]]; then
    printf 'Health check passed: API returned HTTP 200.\n'
    healthy=true
    break
  fi
  printf 'Waiting for API health check (%d/60): %s\n' "$attempt" "${api_code:-no response}"
  sleep 2
done
if [[ "$healthy" != true ]]; then
  printf 'API health check did not return HTTP 200 within the retry window.\n' >&2
  exit 1
fi

# The Discord turn-end hook posts to this port. If another process holds it, the API
# started without its listener and that process posts replies instead (unfiltered).
if command -v ss >/dev/null 2>&1; then
  main_pid=$(systemctl show -p MainPID --value "$API_SERVICE" 2>/dev/null || true)
  holder=$(ss -ltnpH "sport = :$HANDOFF_PORT" 2>/dev/null | grep -o 'pid=[0-9]*' | head -n 1 | cut -d= -f2 || true)
  if [[ -n "$holder" && -n "$main_pid" && "$holder" != "$main_pid" ]]; then
    printf 'Warning: port %s is held by PID %s, not %s (PID %s). Discord replies may bypass the API; stop that process and rerun.\n' \
      "$HANDOFF_PORT" "$holder" "$API_SERVICE" "$main_pid" >&2
  elif [[ -z "$holder" ]]; then
    printf 'Note: nothing is listening on the handoff port %s (normal when the Discord handoff is disabled).\n' "$HANDOFF_PORT"
  fi
fi
