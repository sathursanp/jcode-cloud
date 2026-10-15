#!/usr/bin/env bash
# Deploy the backend, then the UI, under one lock. Flags pass through to both scripts.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
LOCK_FILE=/home/ubuntu/.jcode/ui-build.lock

for arg in "$@"; do
  case "$arg" in
    --check-only|--no-restart|--allow-dirty) ;;
    *) printf 'Usage: %s [--check-only] [--no-restart] [--allow-dirty]\n' "$0" >&2; exit 2 ;;
  esac
done

mkdir -p "$(dirname "$LOCK_FILE")"
exec 9>"$LOCK_FILE"
printf 'Waiting for exclusive deploy lock...\n'
flock -x 9
export JCODE_DEPLOY_LOCK_HELD=1

printf '== Backend ==\n'
"$HERE/deploy-api.sh" "$@"   # set -e stops here on failure, so the UI never ships against a broken API
printf '== UI ==\n'
"$HERE/deploy-ui.sh" "$@"
