#!/usr/bin/env bash
# Deploy the web UI only: typecheck, lint, build, restart jcode-cloud.
set -euo pipefail

ROOT="${JCODE_UI_ROOT:-/home/ubuntu/jcode-ui-v2}"
LOCK_FILE=/home/ubuntu/.jcode/ui-build.lock
UI_SERVICE=jcode-cloud.service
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

export API_ORIGIN="${API_ORIGIN:-http://127.0.0.1:8081}"
export NODE_OPTIONS="${NODE_OPTIONS:---max-old-space-size=2048}"

if [[ "$allow_dirty" != true ]]; then
  dirty=$(git -C "$ROOT" status --porcelain -- web)
  if [[ -n "$dirty" ]]; then
    printf 'Refusing to deploy with uncommitted changes under web/ (pass --allow-dirty to override):\n%s\n' "$dirty" >&2
    exit 1
  fi
fi

(
  cd "$ROOT/web"
  # Reinstall only when node_modules is missing or a package npm installs on this
  # platform is absent or at another version than package-lock.json. Comparing
  # content instead of mtimes avoids reinstalling a tree that is already current.
  if ! node -e '
    const fs = require("fs");
    const packages = (file) => JSON.parse(fs.readFileSync(file, "utf8")).packages;
    let lock, installed;
    try { lock = packages("package-lock.json"); installed = packages("node_modules/.package-lock.json"); }
    catch { process.exit(1); }
    for (const [key, entry] of Object.entries(lock)) {
      if (!key.startsWith("node_modules/") || entry.link) continue;
      const have = installed[key];
      if (have ? have.version === entry.version : (entry.optional || entry.os || entry.cpu)) continue;
      process.exit(1);
    }
  '; then
    printf 'Installing web dependencies with npm ci...\n'
    npm ci
  fi
  npx tsc --noEmit
  npm run lint
)

if [[ "$check_only" == true ]]; then
  printf 'UI checks passed; --check-only skips build and restart.\n'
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
  printf 'Build passed; --no-restart skips the restart.\n'
  exit 0
fi

sudo -n systemctl restart "$UI_SERVICE"

# Health through the Next.js proxy: also proves the UI can reach the API.
ui_health=http://127.0.0.1:8080/api/v2/health
for attempt in {1..60}; do
  ui_code=$(curl -sS -o /dev/null -w '%{http_code}' --max-time 3 "$ui_health" || true)
  if [[ "$ui_code" == 200 ]]; then
    printf 'Health check passed: UI returned HTTP 200.\n'
    exit 0
  fi
  printf 'Waiting for UI health check (%d/60): %s\n' "$attempt" "${ui_code:-no response}"
  sleep 2
done

printf 'UI health check did not return HTTP 200 within the retry window.\n' >&2
exit 1
