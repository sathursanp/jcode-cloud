#!/usr/bin/env bash
# Deploy the backend, then the UI, under one lock. Flags pass through to both scripts.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
LOCK_FILE=/home/ubuntu/.jcode/ui-build.lock

HAS_CHECK_ONLY=false
for arg in "$@"; do
  case "$arg" in
    --check-only) HAS_CHECK_ONLY=true ;;
    --no-restart|--allow-dirty) ;;
    *) printf 'Usage: %s [--check-only] [--no-restart] [--allow-dirty]\n' "$0" >&2; exit 2 ;;
  esac
done

mkdir -p "$(dirname "$LOCK_FILE")"
exec 9>"$LOCK_FILE"
printf 'Waiting for exclusive deploy lock...\n'
flock -x 9
export JCODE_DEPLOY_LOCK_HELD=1

printf '== Units ==\n'
if [[ "$HAS_CHECK_ONLY" == true ]]; then
  "$HERE/sync-units.sh" --check   # set -e stops here when a unit differs from the repo
else
  "$HERE/sync-units.sh"           # installs changed units; never restarts services
fi
printf '== Backend ==\n'
"$HERE/deploy-api.sh" "$@"   # set -e stops here on failure, so the UI never ships against a broken API
printf '== UI ==\n'
"$HERE/deploy-ui.sh" "$@"
