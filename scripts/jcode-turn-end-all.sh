#!/usr/bin/env bash
# jcode turn_end hook for jcode Cloud: point [hooks] turn_end in ~/.jcode/config.toml here.
# Runs each observer fail-open: the Discord handoff reply, then goal judging and push.
# Resolves symlinks, so it also works when linked into /usr/local/bin.
set -u

dir="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")" && pwd)"

"$dir/jcode-turn-end-handoff.sh" "$@" || true
"$dir/goal-turn-end.sh" "$@" || true
exit 0
