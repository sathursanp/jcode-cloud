#!/usr/bin/env bash
set -euo pipefail

ROOT=/home/ubuntu/jcode-ui-v2
LOCK_FILE=/home/ubuntu/.jcode/ui-build.lock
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

mkdir -p "$(dirname "$LOCK_FILE")"
exec 9>"$LOCK_FILE"
printf 'Waiting for exclusive UI build lock...\n'
flock -x 9

export API_ORIGIN="${API_ORIGIN:-http://127.0.0.1:8081}"
export NODE_OPTIONS="${NODE_OPTIONS:---max-old-space-size=2048}"

if [[ "$allow_dirty" != true ]]; then
  dirty=$(git -C "$ROOT" status --porcelain -- api web)
  if [[ -n "$dirty" ]]; then
    printf 'Refusing to deploy with uncommitted changes under api/ or web/ (pass --allow-dirty to override):\n%s\n' "$dirty" >&2
    exit 1
  fi
fi

(
  cd "$ROOT/api"
  "$ROOT/api/.venv/bin/pytest" -q
)
(
  cd "$ROOT/web"
  npx tsc --noEmit
  npm run lint
)

if [[ "$check_only" == true ]]; then
  printf 'Checks passed; --check-only skips build and restarts.\n'
  exit 0
fi

memory_kib=$(awk '
  /^MemAvailable:/ { available = $2 }
  /^SwapFree:/ { swap = $2 }
  END {
    if (available == "" || swap == "") exit 1
    printf "%.0f\n", available + swap
  }
' /proc/meminfo) || {
  printf 'Could not read MemAvailable and SwapFree from /proc/meminfo.\n' >&2
  exit 1
}
if (( memory_kib < 1500 * 1024 )); then
  printf 'Insufficient memory for Next.js build: %d MiB available including swap, need at least 1500 MiB.\n' "$((memory_kib / 1024))" >&2
  exit 1
fi
printf 'Build memory check: %d MiB available including swap.\n' "$((memory_kib / 1024))"

(
  cd "$ROOT/web"
  if command -v systemd-run >/dev/null 2>&1 && command -v timeout >/dev/null 2>&1 && \
      timeout 10s systemd-run --user --scope --quiet -p MemoryMax=2400M true >/dev/null 2>&1; then
    systemd-run --user --scope -p MemoryMax=2400M npm run build
  else
    printf 'systemd user scope unavailable; running build with reduced priority.\n' >&2
    nice -n 10 npm run build
  fi
)

if [[ "$no_restart" == true ]]; then
  printf 'Build passed; --no-restart skips service restarts.\n'
  exit 0
fi

sudo -n systemctl restart jcode-api-beta.service jcode-cloud.service

api_health=http://127.0.0.1:8081/api/v2/health
ui_health=http://127.0.0.1:8080/api/v2/health
for attempt in {1..60}; do
  api_code=$(curl -sS -o /dev/null -w '%{http_code}' --max-time 3 "$api_health" || true)
  ui_code=$(curl -sS -o /dev/null -w '%{http_code}' --max-time 3 "$ui_health" || true)
  if [[ "$api_code" == 200 && "$ui_code" == 200 ]]; then
    printf 'Health checks passed: API and UI returned HTTP 200.\n'
    exit 0
  fi
  printf 'Waiting for health checks (%d/60): API=%s UI=%s\n' "$attempt" "${api_code:-no response}" "${ui_code:-no response}"
  sleep 2
done

printf 'Health checks did not return HTTP 200 within the retry window.\n' >&2
exit 1
