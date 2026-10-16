#!/usr/bin/env bash
# jcode turn_end observer: send the turn's reply to the Discord handoff thread.
# Posts {session_id, text, status, duration_ms, error} to the API's loopback
# listener; the API ignores sessions without a handoff (404). Fail-open and quiet.
set -u

# Observability: record the invocation before the guards below, so "the hook
# never ran" stays distinguishable from "it ran and took the no-op path".
# Bounded to the last 200 lines and never allowed to affect the turn.
if [ -n "${HOME:-}" ]; then
  log="$HOME/.jcode/handoff-hook.log"
  printf '%s EVENT=%s SID=%s STATUS=%s DISABLED=%s\n' \
    "$(date -Is)" "${JCODE_HOOK_EVENT:-none}" "${JCODE_HOOK_SESSION_ID:-none}" \
    "${JCODE_HOOK_STATUS:-none}" "${JCODE_HOOKS_DISABLED:-unset}" >>"$log" 2>/dev/null || true
  if [ "$(wc -l <"$log" 2>/dev/null || echo 0)" -gt 500 ]; then
    tail -n 200 "$log" >"$log.tmp" 2>/dev/null && mv "$log.tmp" "$log" 2>/dev/null || true
  fi
fi

[ "${JCODE_HOOK_EVENT:-}" = "turn_end" ] || exit 0
[[ "${JCODE_HOOK_SESSION_ID:-}" =~ ^session_[A-Za-z0-9_-]+$ ]] || exit 0

# The hook must not hold up the turn. The child has both a socket timeout and a
# SIGALRM cap, and all of its output is discarded because handoff is optional.
python3 - <<'PY' >/dev/null 2>&1 &
import json
import os
import signal
from urllib.request import Request, urlopen


def stop(_signum, _frame):
    raise TimeoutError("handoff post timed out")


signal.signal(signal.SIGALRM, stop)
signal.alarm(2)
try:
    try:
        duration_ms = max(0, int(os.environ.get("JCODE_HOOK_DURATION_MS", "0")))
    except ValueError:
        duration_ms = 0
    # jcode exports at most the first 4000 characters; the API reads the full
    # reply from the session file when this text was cut off.
    body = json.dumps({
        "session_id": os.environ.get("JCODE_HOOK_SESSION_ID", "").strip(),
        "text": os.environ.get("JCODE_HOOK_LAST_ASSISTANT_TEXT", ""),
        "status": os.environ.get("JCODE_HOOK_STATUS", "").strip() or "unknown",
        "duration_ms": duration_ms,
        "error": os.environ.get("JCODE_HOOK_ERROR", "").strip(),
    }).encode("utf-8")
    port = os.environ.get("JCODE_HANDOFF_PORT", "8090")
    request = Request(
        f"http://127.0.0.1:{port}/handoff/post",
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urlopen(request, timeout=1.5) as response:
        response.read()
except Exception:
    pass
finally:
    signal.alarm(0)
PY

exit 0
